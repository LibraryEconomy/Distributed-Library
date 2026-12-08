"""Write the catalog out as the sheet the collection review is done in.

The sheet is generated from the database, so that it doesn't become a second source of truth.
Re-importing what this writes is meant to change nothing, so the header carries its own
instructions in parentheses. A CSV cannot hold a comment, and the header is the only text
A librarian is guaranteed to read. Columns marked read-only exist so two identically-named
rows can be told apart in the sheet.
"""

import csv
import io
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count
from django.utils import timezone

from items.models import Item

# The imported columns first, then the context columns the importer ignores.
HEADERS = (
    "id (blank = new item; never typed)",
    "name (required)",
    "item_type (the name, not the four-character code)",
    "category (the label, not the four-character code)",
    "description (what members read)",
    "current_holder_email (must be a member's address)",
    "bottomliner_email (must be a member's address)",
    "in_circulation (yes or no)",
    "keep (no = retire this item on import)",
    "needs_repair (yes or no)",
    "notes (librarian-facing, never shown to members)",
    "current_holder_name (read-only)",
    "bottomliner_name (read-only)",
    "last_exchanged (read-only)",
    "loan_count (read-only)",
)

# Nothing retires itself: a librarian writes "no" here by hand, after the meeting decides to.
# `import_collection` reads it as retire rather than delete, so the review stays auditable.
KEEP = "yes"


def yes_no(value):
    """The sheet says yes and no, because a person types it."""
    return "yes" if value else "no"


def review_row(item):
    """One item as one row, in ``HEADERS`` order."""
    holder = item.current_holder
    bottomliner = item.bottomliner
    return [
        item.pk,
        item.name,
        item.item_type.name,
        item.item_type.get_category_display(),
        item.description,
        holder.email if holder else "",
        bottomliner.email if bottomliner else "",
        yes_no(item.in_circulation),
        KEEP,
        yes_no(item.needs_repair),
        item.notes,
        holder.get_full_name() if holder else "",
        bottomliner.get_full_name() if bottomliner else "",
        timezone.localtime(item.last_exchanged).strftime("%Y-%m-%d") if item.last_exchanged else "",
        item.loan_count,
    ]


class Command(BaseCommand):
    """``manage.py export_collection``."""

    help = "Write the catalog as the CSV the collection review is done in, to standard output or --output."

    def add_arguments(self, parser):
        parser.add_argument(
            "--output",
            type=Path,
            help="Write to this file instead of standard output. UTF-8, no byte-order mark.",
        )

    def handle(self, *args, **options):
        # One query for the whole sheet: the joins are selected and the loan count is annotated.
        items = Item.objects.select_related("item_type", "current_holder", "bottomliner").annotate(
            loan_count=Count("loans")
        )
        # Ordered by Item.Meta.ordering rather than a second order picked here.
        rows = [review_row(item) for item in items]

        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(HEADERS)
        writer.writerows(rows)
        text = buffer.getvalue()

        output = options["output"]
        if output is None:
            self.stdout.write(text, ending="")
            return

        try:
            output.write_text(text, encoding="utf-8")
        except OSError as error:
            raise CommandError(f"Could not write {output}: {error}") from error
        self.stdout.write(self.style.SUCCESS(f"Wrote {len(rows)} items to {output}."))
