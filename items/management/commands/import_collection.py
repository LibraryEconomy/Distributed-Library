"""Read the collection review sheet back into the catalog.

The rules the sheet depends on, all of them restated in the messages this command writes:

* An ``id`` that is blank means **create**. An ``id`` that is present must resolve,
  or the row is an error rather than an insert.

* A row absent from the sheet is not a command. Nothing here deletes.
  ``keep=no`` is how a row leaves the collection, and sets ``retired``
  rather than removing the row. ``keep=no`` on a row with no ``id``
  means the thing was offered and not taken, so it is never entered.
  Both cases are reported.

* Any error means **nothing is written**. The whole run is one transaction.

* An empty cell means different things in different columns, so it is answered per column rather
  than by one rule. Text is cleared, because the sheet is what a librarian edits. A flag is left
  alone, because the export always writes a word and a blank means somebody deleted it. A holder
  address is left alone, because the export writes blank when there is no holder.

* ``name`` is required on every row, but on an existing item it identifies the row rather than
  restating the title. Fixing a typo in that column changes nothing.
"""

import csv
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from items.models import Item, ItemType
from users.models import User

# The eleven columns the importer reads, in the order the export writes them.
IMPORTED = (
    "id",
    "name",
    "item_type",
    "category",
    "description",
    "current_holder_email",
    "bottomliner_email",
    "in_circulation",
    "keep",
    "needs_repair",
    "notes",
)
# Read so the unknown-column warning stays quiet about the four the export adds. Never written.
IGNORED = ("current_holder_name", "bottomliner_name", "last_exchanged", "loan_count")

CATEGORY_CODES = {label: code for code, label in ItemType.Categories.choices}
# Matched case-folded, because a spreadsheet lowercases a label as easily as a person does. Safe to
# do: no two of the eleven labels collide once folded.
FOLDED_CODES = {label.lower(): code for label, code in CATEGORY_CODES.items()}


class RowError(Exception):
    """One row's problem, phrased for somebody reading a spreadsheet rather than a traceback."""


def column_name(header):
    """``name (required)`` becomes ``name``.

    The export writes the instruction into every header because a CSV cannot hold a comment, which
    is what lets this recover the columns without a second list of names to keep in sync.
    """
    return header.split(" (", 1)[0].strip().lower()


def yes_or_no(value, *, number, column):
    """The sheet says yes and no. Anything else is a row error rather than a guess at intent.

    ``true`` and ``false`` are accepted because a spreadsheet coerces the column to booleans and
    writes them. Single letters are not, and the refusal says what to type instead.
    """
    text = (value or "").strip().lower()
    if text in {"yes", "true"}:
        return True
    if text in {"no", "false"}:
        return False
    raise RowError(f"row {number}: {column} says {value!r}; the sheet wants yes or no")


def category_code(label, *, number):
    """The sheet holds the label, so the four-character code never reaches a person.

    Rejecting what is not a known label is deliberate. ``get_category_display()`` answers an unknown
    code with the code itself rather than failing, and importing that habit would store nonsense.
    """
    code = FOLDED_CODES.get((label or "").strip().lower())
    if code is None:
        known = ", ".join(sorted(CATEGORY_CODES))
        raise RowError(f"row {number}: category {label!r} is not one the library uses. It is one of: {known}")
    return code


def member_for(email, *, number, column):
    """The member whose address is in this cell, or an error naming the row.
    Deliberately not an invitation. Membership goes through a librarian's signed link.
    """
    text = (email or "").strip()
    if not text:
        return None
    member = User.objects.filter(email=text).first()
    if member is None:
        raise RowError(
            f"row {number}: {column} is {text!r}, which is not a member's address. "
            "Send the invitation first, then import the row."
        )
    return member


def item_type_for(name, category_label, *, number, report):
    """The vocabulary row for this pair, created if the meeting is naming a new kind of thing."""
    code = category_code(category_label, number=number)
    name = name.strip()
    item_type = ItemType.objects.filter(name__iexact=name, category=code).first()
    if item_type is None:
        item_type, created = ItemType.objects.get_or_create(name=name, category=code)
        if created:
            report.created_types.append(str(item_type))
    return item_type


class Report:
    """Counts and messages for one run, so the command body stays about rows."""

    def __init__(self):
        self.created = 0
        self.updated = 0
        self.skipped = []
        self.warnings = []
        self.errors = []
        # A list, not a set: two rows cannot name the same new type twice (``ItemType`` is unique on
        # the pair), and sheet order is the order a person wants to read them in.
        self.created_types = []


def target_item(identifier, *, number):
    """The item this row is about, or ``None`` when the row is offering something new."""
    if not identifier:
        return None
    if not identifier.isdecimal():
        raise RowError(f"row {number}: id {identifier!r} is not a number. The id column is written by the export.")
    item = Item.objects.filter(pk=int(identifier)).first()
    if item is None:
        raise RowError(
            f"row {number}: id {identifier} is not in the catalog. Export again rather than editing ids, "
            "and leave the column blank to add a new item."
        )
    return item


def apply_row(row, *, number, report):
    """Write one sheet row, creating or updating as its ``id`` says."""
    values = {column_name(key): (value or "").strip() for key, value in row.items() if key}
    item = target_item(values.get("id", ""), number=number)

    name = values.get("name", "")
    if not name:
        raise RowError(f"row {number}: name is blank, and every item is named.")

    type_name, category_label = values.get("item_type", ""), values.get("category", "")
    keep = values.get("keep", "")

    if item is None:
        if keep and not yes_or_no(keep, number=number, column="keep"):
            report.skipped.append(f"row {number}: {name!r} is marked keep=no, so nothing was entered")
            return
        if not type_name or not category_label:
            raise RowError(f"row {number}: a new item needs both item_type and category.")
        item = Item(name=name, item_type=item_type_for(type_name, category_label, number=number, report=report))
        created = True
    else:
        if type_name or category_label:
            if not (type_name and category_label):
                raise RowError(f"row {number}: item_type and category travel together, so change both or neither.")
            if (item.item_type.name, ItemType.Categories(item.item_type.category).label) != (
                type_name,
                category_label,
            ):
                item.item_type = item_type_for(type_name, category_label, number=number, report=report)
        if keep:
            item.retired = not yes_or_no(keep, number=number, column="keep")
        created = False

    # One pass for both paths. A fresh Item carries the model's own defaults for the flags, so
    # leaving a blank cell alone here means the same rule the update path intends -- and this stops
    # being the second place that has to know what ``in_circulation`` and ``needs_repair`` default to.
    for column in ("in_circulation", "needs_repair"):
        cell = values.get(column, "")
        if cell:
            setattr(item, column, yes_or_no(cell, number=number, column=column))
    item.description = values.get("description", item.description)
    item.notes = values.get("notes", item.notes)

    for column, field in (("current_holder_email", "current_holder"), ("bottomliner_email", "bottomliner")):
        member = member_for(values.get(column, ""), number=number, column=column)
        if member is not None:
            setattr(item, field, member)

    item.save()
    if created:
        report.created += 1
        if Item.objects.exclude(pk=item.pk).filter(name__iexact=name).exists():
            report.warnings.append(
                f"row {number}: {name!r} already exists under that name. Both are in the catalog; "
                "the meeting may want one row for two things."
            )
    else:
        report.updated += 1


class Command(BaseCommand):
    """``manage.py import_collection review.csv``."""

    help = "Read the collection review sheet back into the catalog. Nothing is written unless every row is sound."

    def add_arguments(self, parser):
        parser.add_argument("sheet", type=Path, help="The CSV to read, as written by export_collection.")
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report what would happen and write nothing.",
        )

    def handle(self, *args, **options):
        sheet = options["sheet"]
        try:
            handle = sheet.open(newline="", encoding="utf-8-sig")
        except OSError as error:
            raise CommandError(f"Could not read {sheet}: {error.strerror or error}") from error

        with handle:
            reader = csv.DictReader(handle)
            headers = [column_name(header) for header in reader.fieldnames or ()]
            rows = list(reader)

        if not rows:
            self.stdout.write("The sheet has no rows, so nothing was written.")
            return

        report = Report()
        for column in sorted(set(headers) - set(IMPORTED) - set(IGNORED)):
            report.warnings.append(f"column {column!r} is not one the importer reads, so it was ignored")

        # Rows are numbered the way a spreadsheet numbers them, header included, so the message
        # points at the line a person is looking at.
        with transaction.atomic():
            for offset, row in enumerate(rows):
                try:
                    apply_row(row, number=offset + 2, report=report)
                except RowError as error:
                    report.errors.append(str(error))
            if report.errors or options["dry_run"]:
                transaction.set_rollback(True)

        # Chosen once, so a dry run never announces in the past tense a thing it has rolled back.
        if options["dry_run"]:
            create_verb, write_verb = "would create", "would write"
        else:
            create_verb, write_verb = "created", "wrote"

        for warning in report.warnings:
            self.stdout.write(self.style.WARNING(warning))
        for message in report.skipped:
            self.stdout.write(message)
        for message in report.created_types:
            self.stdout.write(self.style.WARNING(f"{create_verb} the item type {message}"))
        for error in report.errors:
            self.stdout.write(self.style.ERROR(error))

        if report.errors:
            raise CommandError(
                f"Nothing was written: {len(report.errors)} of {len(rows)} rows need fixing. "
                "Correct them in the sheet and run it again."
            )

        total = report.created + report.updated
        items = "item" if total == 1 else "items"
        self.stdout.write(
            self.style.SUCCESS(
                f"{write_verb} {total} {items} ({report.created} new, {report.updated} updated) from {sheet}."
            )
        )
