"""Tests for the import_collection management command.

The sheet is the interface, so these assert on the sentences a librarian is handed as much as on the
rows that land in the database. The column names come from ``HEADERS`` rather than being typed out
again here, so the two commands cannot drift apart without a test failing.
"""

import csv
import io
import tempfile
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase

from items.management.commands.export_collection import HEADERS
from items.management.commands.import_collection import IGNORED, IMPORTED, column_name
from items.models import Item, ItemType
from users.models import User

SHEET_COLUMNS = IMPORTED + IGNORED


class HeaderPairingTests(SimpleTestCase):
    """The importer reads by name, so the two commands have to agree about the columns."""

    def test_the_export_header_and_the_importer_column_lists_line_up(self):
        assert len(HEADERS) == len(SHEET_COLUMNS)
        assert [column_name(header) for header in HEADERS] == list(SHEET_COLUMNS)


def sheet_text(*rows):
    """A CSV carrying one header row and the given rows, keyed by short column name."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(HEADERS)
    for row in rows:
        writer.writerow([row.get(column, "") for column in SHEET_COLUMNS])
    return buffer.getvalue()


def sheet_without(*rows, without):
    """The same, minus the named columns -- which is not the same as those columns being empty."""
    kept = [pair for pair in zip(HEADERS, SHEET_COLUMNS, strict=True) if pair[1] not in without]
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow([header for header, _ in kept])
    for row in rows:
        writer.writerow([row.get(name, "") for _, name in kept])
    return buffer.getvalue()


def import_text(text, **options):
    """Run the command over the sheet and hand back what it printed, plus its refusal if it refused.

    The per-row messages are printed and the refusal is raised, so the transcript here is both: a
    librarian sees them interleaved in one terminal, and splitting them across assertions would only
    make a test say which stream it expected them on.
    """
    out = io.StringIO()
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "collection-review.csv"
        path.write_text(text, encoding="utf-8")
        error = None
        try:
            call_command("import_collection", str(path), stdout=out, **options)
        except CommandError as raised:
            error = str(raised)
            out.write(f"{error}\n")
    return out.getvalue(), error


def catalog():
    """Everything the sheet can reach, in a form two runs can be compared against."""
    return [
        (
            item.pk,
            item.name,
            item.item_type.name,
            item.item_type.category,
            item.description,
            item.notes,
            item.current_holder_id,
            item.bottomliner_id,
            item.in_circulation,
            item.needs_repair,
            item.retired,
        )
        for item in Item.objects.order_by("pk")
    ]


class SheetTestCase(TestCase):
    """Rows to point a sheet at, including the ones a round trip has to leave alone.

    The mixer's holder is named ``Héctor`` so the export writes a non-ASCII ``current_holder_name``:
    a column the import reads but never writes, which is the distinction the ignored columns exist
    to keep.
    """

    @classmethod
    def setUpTestData(cls):
        cls.raphael = User.objects.create(first_name="Raphael", last_name="Hamato", email="raphael@example.com")
        cls.hector = User.objects.create(first_name="Héctor", last_name="Vega", email="hector@example.com")
        cls.drill_type = ItemType.objects.create(name="Cordless drill", category=ItemType.Categories.TOOLS)
        cls.mixer_type = ItemType.objects.create(name="Stand mixer", category=ItemType.Categories.KITCHEN)
        cls.drill = Item.objects.create(
            name="Cordless drill",
            item_type=cls.drill_type,
            description='Cordless drill, "two batteries", and the charger.',
            notes="Goes out with the digital level\nalmost every time.",
            current_holder=cls.raphael,
            bottomliner=cls.raphael,
        )
        cls.mixer = Item.objects.create(
            name="Stand mixer",
            item_type=cls.mixer_type,
            description="Tilt-head mixer.",
            current_holder=cls.hector,
            in_circulation=False,
            needs_repair=True,
        )
        cls.retired = Item.objects.create(name="Curling iron", item_type=cls.mixer_type, retired=True)

    def exported(self):
        """What the command writes, so a round trip is the same bytes a librarian would edit."""
        out = io.StringIO()
        call_command("export_collection", stdout=out)
        return out.getvalue()


class RoundTripTests(SheetTestCase):
    """Importing what the export just wrote is meant to be the thing that changes nothing."""

    def test_the_sheet_the_export_writes_imports_without_changing_anything(self):
        before = catalog()
        output, error = import_text(self.exported())
        assert error is None, output + (error or "")
        assert catalog() == before
        assert "wrote 3 items (0 new, 3 updated)" in output

    def test_importing_twice_is_the_same_as_once(self):
        text = self.exported()
        import_text(text)
        after_first = catalog()
        import_text(text)
        assert catalog() == after_first

    def test_quotes_commas_and_newlines_survive_the_round_trip(self):
        """The description carries quotes and commas and the notes carry a newline.
        ``catalog()`` would also catch this, but only while it projects those
        two columns, and this is the rule worth keeping on its own name."""
        import_text(self.exported())
        drill = Item.objects.get(pk=self.drill.pk)
        assert drill.description == 'Cordless drill, "two batteries", and the charger.'
        assert drill.notes == "Goes out with the digital level\nalmost every time."


class AbsentRowTests(SheetTestCase):
    """Rows left out of the sheet are not instructions."""

    def test_items_left_out_of_the_sheet_are_still_there_afterwards(self):
        """The round-trip tests always carry every row."""
        output, error = import_text(sheet_text({"id": str(self.drill.pk), "name": "Cordless drill"}))
        assert error is None
        assert Item.objects.filter(pk=self.mixer.pk).exists()
        assert Item.objects.filter(pk=self.retired.pk).exists()
        assert Item.objects.count() == 3
        assert "1 updated" in output


class NewItemTests(SheetTestCase):
    def test_a_blank_id_creates_the_item(self):
        _, error = import_text(
            sheet_text({"name": "Stepladder", "item_type": "Ladder", "category": "Building/Power tools"})
        )
        assert error is None
        created = Item.objects.get(name="Stepladder")
        assert created.item_type.name == "Ladder"
        assert created.in_circulation is True
        assert created.needs_repair is False
        assert created.retired is False

    def test_a_new_row_carries_its_description_notes_and_condition(self):
        """The create path sets its own defaults, so it needs its own test. An item the meeting voted
        in as broken has to arrive marked broken, not arrive as the default."""
        _, error = import_text(
            sheet_text(
                {
                    "name": "Clothes iron",
                    "item_type": "Iron",
                    "category": "Home & Gardening",
                    "description": "Cord frayed near the handle.",
                    "notes": "Anyone who can re-cord it, take it.",
                    "in_circulation": "no",
                    "needs_repair": "yes",
                }
            )
        )
        assert error is None
        created = Item.objects.get(name="Clothes iron")
        assert created.description == "Cord frayed near the handle."
        assert created.notes == "Anyone who can re-cord it, take it."
        assert created.in_circulation is False
        assert created.needs_repair is True

    def test_a_blank_name_is_a_row_error(self):
        output, error = import_text(sheet_text({"item_type": "Ladder", "category": "Building/Power tools"}))
        assert error is not None
        assert "name is blank" in output

    def test_a_new_item_needs_both_the_type_and_the_category(self):
        """They are one key, so a row carrying only half of it cannot be resolved."""
        output, error = import_text(sheet_text({"name": "Wheelchair", "category": "Medical Equipment"}))
        assert error is not None
        assert "item_type and category" in output

    def test_a_new_row_named_like_something_in_the_catalog_warns_rather_than_fails(self):
        """Two drills is ordinary; a second 'Cordless drill' may also be the same thing typed twice.
        Ambiguity deserves a report, not a rejection."""
        output, error = import_text(
            sheet_text({"name": "Cordless drill", "item_type": "Cordless drill", "category": "Building/Power tools"})
        )
        assert error is None
        assert Item.objects.filter(name="Cordless drill").count() == 2
        assert "already exists under that name" in output

    def test_two_new_rows_naming_one_type_are_two_items_over_one_type(self):
        """The constraint the whole vocabulary rests on: the pair is unique, the items are not."""
        for name in ("Bike pump", "Second pump"):
            _, error = import_text(sheet_text({"name": name, "item_type": "Pump", "category": "Sports Gear"}))
            assert error is None
        assert ItemType.objects.filter(name="Pump").count() == 1
        assert Item.objects.filter(item_type__name="Pump").count() == 2


class IdTests(SheetTestCase):
    def test_an_id_that_is_not_a_number_is_a_row_error(self):
        output, error = import_text(sheet_text({"id": "14a", "name": "Cordless drill"}))
        assert error is not None
        assert "not a number" in output

    def test_an_id_not_in_the_catalog_is_a_row_error_rather_than_an_insert(self):
        """The id is the whole matching mechanism, so a sheet carrying a stale one must stop rather
        than mint a duplicate of an item that is already there."""
        output, error = import_text(sheet_text({"id": "9999", "name": "Cordless drill"}))
        assert error is not None
        assert "9999" in output and "not in the catalog" in output
        assert Item.objects.count() == 3

    def test_an_id_a_spreadsheet_pasted_as_a_superscript_is_refused_in_a_sentence(self):
        """``isdigit`` admits characters ``int()`` refuses, and a spreadsheet pastes exactly those back.
        Uncaught, the librarian reads a traceback instead of the sentence two lines below it."""
        output, error = import_text(sheet_text({"id": "1²", "name": "Cordless drill"}))
        assert error is not None
        assert "not a number" in output
        assert Item.objects.count() == 3

    def test_the_row_number_counts_the_header_and_the_rows_before_it(self):
        output, error = import_text(
            sheet_text(
                {"id": str(self.drill.pk), "name": "Cordless drill"},
                {"id": str(self.mixer.pk), "name": "Stand mixer"},
                {"id": "not-a-number", "name": "Bad row"},
            )
        )
        assert error is not None
        assert "row 4:" in output


class CategoryTests(SheetTestCase):
    def test_the_category_is_read_as_a_label(self):
        _, error = import_text(
            sheet_text(
                {
                    "id": str(self.drill.pk),
                    "name": "Cordless drill",
                    "item_type": "Hacksaw",
                    "category": "Building/Power tools",
                }
            )
        )
        assert error is None
        assert Item.objects.get(pk=self.drill.pk).item_type.category == "tool"

    def test_the_stored_code_is_rejected_rather_than_accepted(self):
        """The sheet is for a person, and the export never writes the code. Accepting it here would
        let a code creep back into a document members and librarians read."""
        output, error = import_text(
            sheet_text({"id": str(self.drill.pk), "name": "Cordless drill", "item_type": "X", "category": "tool"})
        )
        assert error is not None
        assert "is not one the library uses" in output

    def test_a_made_up_category_names_the_ones_that_exist(self):
        """A librarian correcting this should not have to open the code to find the allowed words."""
        output, error = import_text(
            sheet_text({"id": str(self.drill.pk), "name": "Cordless drill", "item_type": "X", "category": "Gardening"})
        )
        assert error is not None
        assert "Home & Gardening" in output

    def test_a_label_typed_in_the_wrong_case_is_accepted(self):
        """Case is not a meaningful difference in a label somebody types, and no two labels collide once
        folded. The words themselves still have to be right -- a wrong word is refused, not fuzzed."""
        _, error = import_text(
            sheet_text({"id": str(self.drill.pk), "name": "Cordless drill", "item_type": "X", "category": "kitchen"})
        )
        assert error is None
        assert Item.objects.get(pk=self.drill.pk).item_type.category == "kchn"

        output, error = import_text(
            sheet_text({"id": str(self.drill.pk), "name": "Cordless drill", "item_type": "X", "category": "kitcen"})
        )
        assert error is not None
        assert "is not one the library uses" in output

    def test_an_unknown_category_stores_nothing(self):
        """This is the case get_category_display() would wave through: it answers an unknown code
        with the code itself, and importing that habit would put nonsense in a column."""
        _, error = import_text(
            sheet_text(
                {"id": str(self.drill.pk), "name": "Cordless drill", "item_type": "X", "category": "Gardening Tools"}
            )
        )
        assert error is not None
        assert Item.objects.get(pk=self.drill.pk).item_type_id == self.drill_type.pk


class ItemTypeTests(SheetTestCase):
    def test_a_type_the_catalog_has_never_seen_is_created_and_said_out_loud(self):
        """A row moving an item to a new kind of thing is how the vocabulary grows, and a silent typo
        there splits the collection across two types that mean one thing."""
        output, error = import_text(
            sheet_text(
                {"id": str(self.mixer.pk), "name": "Stand mixer", "item_type": "Pressure cooker", "category": "Kitchen"}
            )
        )
        assert error is None
        assert ItemType.objects.filter(name="Pressure cooker", category="kchn").exists()
        assert "created the item type Pressure cooker (Kitchen)" in output

    def test_a_type_the_catalog_already_has_is_reused_not_duplicated(self):
        """Two rows naming one type are two items over one vocabulary row, which is the constraint
        the whole model leans on."""
        _, error = import_text(
            sheet_text(
                {
                    "id": str(self.mixer.pk),
                    "name": "Stand mixer",
                    "item_type": "Cordless drill",
                    "category": "Building/Power tools",
                }
            )
        )
        assert error is None
        assert Item.objects.get(pk=self.mixer.pk).item_type_id == self.drill_type.pk
        assert ItemType.objects.filter(name="Cordless drill").count() == 1

    def test_a_type_typed_in_the_wrong_case_is_reused_not_forked(self):
        """Postgres compares names case-sensitively, so without the case-insensitive lookup this mints a
        second vocabulary row for a type the catalog already holds."""
        _, error = import_text(
            sheet_text(
                {
                    "id": str(self.drill.pk),
                    "name": "Cordless drill",
                    "item_type": "cordless drill",
                    "category": "building/power tools",
                }
            )
        )
        assert error is None
        assert Item.objects.get(pk=self.drill.pk).item_type_id == self.drill_type.pk
        assert ItemType.objects.filter(name__iexact="cordless drill").count() == 1

    def test_a_type_is_only_touched_when_a_cell_says_so(self):
        """Both columns arrive from the export unchanged, which must read as no opinion about the
        type rather than as a request to re-key it."""
        before = Item.objects.get(pk=self.mixer.pk).item_type_id
        _, error = import_text(self.exported())
        assert error is None
        assert Item.objects.get(pk=self.mixer.pk).item_type_id == before
        assert ItemType.objects.count() == 2

    def test_half_a_type_key_is_a_row_error(self):
        """They are one key, so a row carrying only half of it cannot be resolved."""
        output, error = import_text(
            sheet_text({"id": str(self.mixer.pk), "name": "Stand mixer", "category": "Kitchen"})
        )
        assert error is not None
        assert "travel together" in output

    def test_a_sheet_with_the_type_columns_deleted_leaves_the_type_alone(self):
        """Absent is not empty here: no column says nothing about the type."""
        _, error = import_text(
            sheet_without(
                {"id": str(self.mixer.pk), "name": "Stand mixer"},
                without=("item_type", "category"),
            )
        )
        assert error is None
        assert Item.objects.get(pk=self.mixer.pk).item_type_id == self.mixer_type.pk


class HolderTests(SheetTestCase):
    def test_an_unknown_holder_address_is_a_row_error(self):
        """Not an invitation. Membership is a librarian's act with a signed link attached, and the
        sheet must not become a side door into it."""
        output, error = import_text(
            sheet_text({"id": str(self.drill.pk), "name": "Cordless drill", "current_holder_email": "dave@example.com"})
        )
        assert error is not None
        assert "not a member's address" in output
        assert "Send the invitation first" in output

    def test_the_error_names_the_row_and_the_address_it_could_not_match(self):
        output, error = import_text(
            sheet_text({"id": str(self.drill.pk), "name": "Cordless drill", "bottomliner_email": "dave@example.com"})
        )
        assert error is not None
        assert "row 2:" in output and "dave@example.com" in output
        assert "bottomliner_email" in output

    def test_an_address_typed_in_the_wrong_case_still_finds_the_member(self):
        """Mail does not care about the case of an address and neither does the column, so a sheet
        typed by hand should not fail on it."""
        _, error = import_text(
            sheet_text(
                {"id": str(self.drill.pk), "name": "Cordless drill", "current_holder_email": "RAPHAEL@EXAMPLE.COM"}
            )
        )
        assert error is None
        assert Item.objects.get(pk=self.drill.pk).current_holder_id == self.raphael.pk

    def test_a_blank_holder_cell_leaves_the_holder_alone(self):
        """A blank cell is ambiguous -- the export writes blank when there is no holder, and a person
        may have cleared it meaning anything -- so it is not treated as unassigning somebody."""
        _, error = import_text(
            sheet_text({"id": str(self.drill.pk), "name": "Cordless drill", "current_holder_email": ""})
        )
        assert error is None
        assert Item.objects.get(pk=self.drill.pk).current_holder_id == self.raphael.pk

    def test_a_holder_can_be_corrected_from_the_sheet(self):
        _, error = import_text(
            sheet_text(
                {"id": str(self.drill.pk), "name": "Cordless drill", "current_holder_email": "hector@example.com"}
            )
        )
        assert error is None
        assert Item.objects.get(pk=self.drill.pk).current_holder_id == self.hector.pk

    def test_a_bottomliner_can_be_filled_in_from_the_sheet(self):
        """Intake leaves an item with no fixed home. The review is where it gets one."""
        _, error = import_text(
            sheet_text({"id": str(self.mixer.pk), "name": "Stand mixer", "bottomliner_email": "raphael@example.com"})
        )
        assert error is None
        assert Item.objects.get(pk=self.mixer.pk).bottomliner_id == self.raphael.pk


class KeepTests(SheetTestCase):
    def test_keep_no_retires_an_item_without_removing_the_row(self):
        """Recorded as retired rather than deleted, so the review stays auditable and a member can
        still open the page a digest pointed them at."""
        _, error = import_text(sheet_text({"id": str(self.drill.pk), "name": "Cordless drill", "keep": "no"}))
        assert error is None
        assert Item.objects.filter(pk=self.drill.pk).exists()
        assert Item.objects.get(pk=self.drill.pk).retired is True

    def test_keep_yes_brings_an_item_back(self):
        """The mirror runs both ways, which is why the export writes the column at all."""
        _, error = import_text(sheet_text({"id": str(self.retired.pk), "name": "Curling iron", "keep": "yes"}))
        assert error is None
        assert Item.objects.get(pk=self.retired.pk).retired is False

    def test_keep_no_on_a_new_row_enters_nothing_and_says_so(self):
        """The founders' sheet will list things they were offered and turned down. Typing the row
        makes the offer visible at the meeting; the no keeps it out of the catalog."""
        output, error = import_text(
            sheet_text({"name": "Treadmill", "item_type": "Treadmill", "category": "Sports Gear", "keep": "no"})
        )
        assert error is None
        assert not Item.objects.filter(name="Treadmill").exists()
        assert "marked keep=no, so nothing was entered" in output

    def test_a_blank_keep_on_an_existing_item_leaves_it_as_it_was(self):
        _, error = import_text(sheet_text({"id": str(self.retired.pk), "name": "Curling iron", "keep": ""}))
        assert error is None
        assert Item.objects.get(pk=self.retired.pk).retired is True

    def test_an_unparseable_keep_is_a_row_error(self):
        """Silence is not consent in the catalog either: a librarian who writes maybe has not decided."""
        output, error = import_text(sheet_text({"id": str(self.drill.pk), "name": "Cordless drill", "keep": "maybe"}))
        assert error is not None
        assert "wants yes or no" in output
        assert Item.objects.get(pk=self.drill.pk).retired is False

    def test_keep_tolerates_case_and_space_but_not_abbreviations(self):
        """The export writes yes and no, but this is the column a person types into. Case and stray
        spaces are forgiven, and so is a spreadsheet that coerced the column to booleans. A single
        letter is not, and the refusal says what to type instead."""
        _, error = import_text(sheet_text({"id": str(self.drill.pk), "name": "Cordless drill", "keep": " NO "}))
        assert error is None
        assert Item.objects.get(pk=self.drill.pk).retired is True

        _, error = import_text(sheet_text({"id": str(self.drill.pk), "name": "Cordless drill", "keep": "TRUE"}))
        assert error is None
        assert Item.objects.get(pk=self.drill.pk).retired is False

        output, error = import_text(sheet_text({"id": str(self.drill.pk), "name": "Cordless drill", "keep": "y"}))
        assert error is not None
        assert "wants yes or no" in output
        # A refused value writes nothing, so this is still what the row above wrote.
        assert Item.objects.get(pk=self.drill.pk).retired is False


class CellTests(SheetTestCase):
    def test_a_blank_description_clears_it(self):
        """The sheet is the surface a librarian edits, so what they delete is deleted."""
        _, error = import_text(sheet_text({"id": str(self.drill.pk), "name": "Cordless drill", "description": ""}))
        assert error is None
        assert Item.objects.get(pk=self.drill.pk).description == ""

    def test_a_description_survives_a_sheet_that_has_no_description_column(self):
        """A librarian who deletes the column is not the same as one who empties the cell. The first
        says nothing about the description; the second says it is gone."""
        _, error = import_text(
            sheet_without(
                {"id": str(self.drill.pk), "name": "Cordless drill", "description": "DROPPED"},
                without=("description",),
            )
        )
        assert error is None
        assert Item.objects.get(pk=self.drill.pk).description == 'Cordless drill, "two batteries", and the charger.'

    def test_notes_survive_a_sheet_that_has_no_notes_column(self):
        """The same rule as the description, its own test because the two fail separately and a
        librarian reading a failure should learn which column the command broke."""
        _, error = import_text(
            sheet_without(
                {"id": str(self.drill.pk), "name": "Cordless drill", "notes": "DROPPED"},
                without=("notes",),
            )
        )
        assert error is None
        assert Item.objects.get(pk=self.drill.pk).notes == "Goes out with the digital level\nalmost every time."

    def test_notes_are_written_back_from_the_sheet(self):
        _, error = import_text(sheet_text({"id": str(self.drill.pk), "name": "Cordless drill", "notes": "New note"}))
        assert error is None
        assert Item.objects.get(pk=self.drill.pk).notes == "New note"

    def test_a_blank_condition_cell_leaves_the_condition_alone(self):
        """Unlike text, a flag has a meaning when absent. The export always writes one, so a blank
        here means somebody deleted it, which is not the same as writing no."""
        _, error = import_text(sheet_text({"id": str(self.mixer.pk), "name": "Stand mixer", "needs_repair": ""}))
        assert error is None
        assert Item.objects.get(pk=self.mixer.pk).needs_repair is True

    def test_a_condition_can_be_changed_from_the_sheet(self):
        _, error = import_text(sheet_text({"id": str(self.mixer.pk), "name": "Stand mixer", "needs_repair": "no"}))
        assert error is None
        assert Item.objects.get(pk=self.mixer.pk).needs_repair is False

    def test_being_back_in_circulation_is_written_from_the_sheet(self):
        """The thing the spreadsheet could never answer, answered by whoever has the item."""
        _, error = import_text(sheet_text({"id": str(self.mixer.pk), "name": "Stand mixer", "in_circulation": "yes"}))
        assert error is None
        assert Item.objects.get(pk=self.mixer.pk).in_circulation is True

    def test_a_name_on_an_existing_row_is_not_a_rename(self):
        """The name identifies the row, so fixing a typo in that column changes nothing. Pinned because
        the alternative was silence. If the group decides the sheet may rename, this is the test to
        change, and the duplicate-name warning on the create path has to start running here too."""
        _, error = import_text(sheet_text({"id": str(self.drill.pk), "name": "Cordless drill (the good one)"}))
        assert error is None
        assert Item.objects.get(pk=self.drill.pk).name == "Cordless drill"

    def test_the_read_only_columns_are_ignored(self):
        """They exist so two identically-named rows can be told apart in the sheet."""
        _, error = import_text(
            sheet_text(
                {
                    "id": str(self.drill.pk),
                    "name": "Cordless drill",
                    "current_holder_name": "Nobody At All",
                    "loan_count": "99",
                }
            )
        )
        assert error is None
        assert Item.objects.get(pk=self.drill.pk).current_holder_id == self.raphael.pk


class OneBadRowTests(SheetTestCase):
    """Either the whole review applies or none of it does."""

    def sheet_with_one_bad_row(self):
        return sheet_text(
            {"id": str(self.drill.pk), "name": "Cordless drill", "notes": "Applies if it lands"},
            {"id": str(self.mixer.pk), "name": "Stand mixer", "current_holder_email": "nobody@example.com"},
            {"id": str(self.retired.pk), "name": "Curling iron", "keep": "no"},
        )

    def test_one_bad_row_writes_nothing_at_all(self):
        """A half-applied review leaves a librarian guessing which rows the meeting meant, and the
        ones that did land cannot be told apart from the ones that did not."""
        before = catalog()
        import_text(self.sheet_with_one_bad_row())
        assert catalog() == before

    def test_the_error_is_reported_with_every_other_error_it_found(self):
        """Fixing a sheet one row at a time, when it has three problems, is the failure mode to
        avoid: find all of them on the first run."""
        output, error = import_text(
            sheet_text(
                {"id": str(self.drill.pk), "name": "Cordless drill", "keep": "sure"},
                {"id": str(self.mixer.pk), "name": "Stand mixer", "category": "Nonsense", "item_type": "X"},
                {"id": str(self.retired.pk), "name": "Curling iron", "current_holder_email": "nobody@example.com"},
            )
        )
        assert error is not None
        assert "3 of 3 rows need fixing" in output
        assert "Correct them in the sheet and run it again" in output

    def test_a_second_run_after_fixing_the_sheet_succeeds(self):
        """The failure has to be survivable, or the sheet stops being usable as an interface. This is
        not the rollback's guard -- ``test_one_bad_row_writes_nothing_at_all`` is -- but nothing else
        here says that being refused once leaves the next run free to work."""
        import_text(sheet_text({"id": str(self.drill.pk), "name": "Cordless drill", "keep": "sure"}))
        _, error = import_text(sheet_text({"id": str(self.drill.pk), "name": "Cordless drill", "keep": "no"}))
        assert error is None
        assert Item.objects.get(pk=self.drill.pk).retired is True


class DryRunTests(SheetTestCase):
    def test_a_dry_run_reports_without_writing(self):
        """Somebody at the meeting will ask what it would do before trusting it, and that question
        should not cost a restore."""
        before = catalog()
        output, error = import_text(
            sheet_text({"id": str(self.drill.pk), "name": "Cordless drill", "keep": "no"}), dry_run=True
        )
        assert error is None
        assert catalog() == before
        assert "would write 1 item (0 new, 1 updated)" in output

    def test_a_dry_run_describes_a_type_it_would_create_in_the_future_tense(self):
        """The item type is rolled back with everything else, so "created the item type" tells the
        meeting something already happened. The summary got the tense right and the type line did not."""
        output, error = import_text(
            sheet_text({"name": "Soldering iron", "item_type": "Soldering iron", "category": "Home & Gardening"}),
            dry_run=True,
        )
        assert error is None
        assert "would create the item type Soldering iron" in output
        assert not ItemType.objects.filter(name="Soldering iron").exists()

    def test_a_dry_run_still_reports_the_rows_that_would_fail(self):
        output, error = import_text(
            sheet_text({"id": str(self.drill.pk), "name": "Cordless drill", "keep": "sure"}), dry_run=True
        )
        assert error is not None
        assert "wants yes or no" in output


class SheetFileTests(SheetTestCase):
    def test_a_missing_file_is_a_sentence_rather_than_a_traceback(self):
        out = io.StringIO()
        with self.assertRaises(CommandError) as captured:
            call_command("import_collection", "/nope/does-not-exist.csv", stdout=out)
        assert "Could not read" in str(captured.exception)

    def test_a_sheet_with_only_a_header_writes_nothing(self):
        output, error = import_text(sheet_text())
        assert error is None
        assert "no rows" in output
        assert Item.objects.count() == 3

    def test_a_column_the_importer_does_not_read_is_reported_and_ignored(self):
        """A librarian who adds a column has a reason. Saying so is the difference between a sheet
        working and a sheet quietly losing what they typed."""
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow([*HEADERS, "why_we_kept_it"])
        writer.writerow([*sheet_reader_rows(self.drill), "Broke in 2019"])
        output, error = import_text(buffer.getvalue())
        assert error is None
        assert "why_we_kept_it" in output

    def test_a_byte_order_mark_from_a_spreadsheet_application_does_not_hide_the_first_column(self):
        """Sheets and Excel write one, and it lands in front of the id header, which is the column
        the whole match depends on."""
        _, error = import_text("\ufeff" + sheet_text({"id": str(self.drill.pk), "name": "Cordless drill"}))
        assert error is None
        assert Item.objects.get(pk=self.drill.pk).retired is False

    def test_headers_a_spreadsheet_application_capitalized_still_match(self):
        """Sheets and Excel like to sentence-case a typed header. If the id column stopped matching,
        every row would be refused as having no id -- the one failure a sheet must not be allowed to
        cause quietly, since the obvious reading is that the catalog lost its items."""
        rows = list(csv.reader(io.StringIO(sheet_text({"id": str(self.drill.pk), "name": "Cordless drill"}))))
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow([header.capitalize() for header in HEADERS])
        writer.writerows(rows[1:])
        _, error = import_text(buffer.getvalue())
        assert error is None
        assert Item.objects.count() == 3


def sheet_reader_rows(item):
    """The export's own cells for one row, as a list, so a test can append a column to them."""
    out = io.StringIO()
    call_command("export_collection", stdout=out)
    for row in csv.reader(io.StringIO(out.getvalue())):
        if row and row[0] == str(item.pk):
            return row
    raise AssertionError(f"{item!r} is not in the export")
