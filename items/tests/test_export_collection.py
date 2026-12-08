"""Tests for the export_collection management command.

The sheet is where a librarian reviews the collection, so these read it back with ``csv.reader`` rather
than matching strings: what has to be true is that a spreadsheet application recovers the same
values the database holds.
"""

import csv
import io
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings

from items.management.commands.export_collection import HEADERS
from items.models import Item, ItemType
from loans.models import Loan
from users.models import User


def export_rows(*args, **options):
    """Run the command and hand back the parsed sheet plus the raw text."""
    out = io.StringIO()
    call_command("export_collection", *args, stdout=out, **options)
    return list(csv.reader(io.StringIO(out.getvalue()))), out.getvalue()


def export_text(*args, **options):
    """The same, unparsed, for assertions about the raw characters."""
    out = io.StringIO()
    call_command("export_collection", *args, stdout=out, **options)
    return out.getvalue()


class HeaderTests(SimpleTestCase):
    """The header is the contract the importer will have to match, so it is pinned as a whole."""

    def test_the_header_is_the_agreed_columns_in_order(self):
        assert HEADERS == (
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

    def test_every_column_carries_its_instruction_in_parentheses(self):
        """Matching on the text before the first ``(`` only works if every column has one."""
        assert all(" (" in header and header.endswith(")") for header in HEADERS)


class EmptyCatalogTests(TestCase):
    def test_an_empty_catalog_still_writes_a_header(self):
        """So a librarian gets a sheet to fill in rather than nothing back."""
        rows, _ = export_rows()
        assert rows == [list(HEADERS)]


class ExportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.raphael = User.objects.create(first_name="Raphael", last_name="Hamato", email="raphael@example.com")
        cls.hector = User.objects.create(first_name="Héctor", last_name="Vega", email="hector@example.com")
        cls.borrower = User.objects.create(first_name="Casey", last_name="Jones", email="casey@example.com")
        cls.drill_type = ItemType.objects.create(name="Cordless drill", category=ItemType.Categories.TOOLS)
        cls.mixer_type = ItemType.objects.create(name="Stand mixer", category=ItemType.Categories.KITCHEN)
        cls.crate_type = ItemType.objects.create(name="Dog crate", category=ItemType.Categories.ANIMAL)
        cls.drill = Item.objects.create(
            name="Cordless drill",
            item_type=cls.drill_type,
            description='Cordless drill, "two batteries", and the charger.',
            notes="Goes out with the digital level\nalmost every time.",
            current_holder=cls.raphael,
            bottomliner=cls.raphael,
        )
        cls.spare = Item.objects.create(name="Cordless drill", item_type=cls.drill_type)
        cls.mixer = Item.objects.create(
            name="Stand mixer",
            item_type=cls.mixer_type,
            description="Tilt-head mixer.",
            notes="Dough hook missing.",
            current_holder=cls.hector,
            in_circulation=False,
            needs_repair=True,
        )
        for _ in range(2):
            cls.loan(cls.drill, cls.raphael)
        cls.loan(cls.mixer, cls.hector)

    @classmethod
    def loan(cls, item, holder):
        return Loan.objects.create(
            item=item,
            from_member=holder,
            to_member=cls.borrower,
            start_date=date(2026, 11, 1),
            end_date=date(2026, 11, 8),
        )

    def row_for(self, item, rows=None):
        """The one row carrying this item's id, parsed."""
        if rows is None:
            rows, _ = export_rows()
        matches = [row for row in rows[1:] if row[0] == str(item.pk)]
        assert len(matches) == 1, f"expected one row for {item}, found {len(matches)}"
        return matches[0]

    def test_every_field_survives_the_round_trip_through_a_spreadsheet(self):
        """The description holds commas and quotes and the notes hold a newline, which is what
        breaks naive CSV writing."""
        rows, _ = export_rows()
        row = self.row_for(self.drill, rows)
        assert row[1] == "Cordless drill"
        assert row[4] == 'Cordless drill, "two batteries", and the charger.'
        assert row[10] == "Goes out with the digital level\nalmost every time."

    def test_an_item_waiting_for_triage_exports_empty_cells_not_the_word_none(self):
        row = self.row_for(self.spare)
        assert row[5] == ""
        assert row[6] == ""
        assert row[11] == ""
        assert row[12] == ""
        assert row[13] == ""
        assert "None" not in export_text()

    def test_the_category_is_the_label_and_not_the_stored_code(self):
        assert self.row_for(self.mixer)[3] == "Kitchen"
        assert "kchn" not in export_text()

    def test_the_item_type_is_the_name_without_the_admin_label(self):
        """ItemType.__str__ renders "Cordless drill (tool)"; the sheet is for a person."""
        assert self.row_for(self.drill)[2] == "Cordless drill"
        assert "(tool)" not in export_text()

    def test_the_conditions_are_yes_and_no(self):
        assert self.row_for(self.drill)[7:10] == ["yes", "yes", "no"]
        assert self.row_for(self.mixer)[7:10] == ["no", "yes", "yes"]

    def test_everything_is_kept_until_a_person_says_otherwise(self):
        """Nothing retires itself. The column exists for a librarian to write "no" into, which
        `import_collection` will read as retire rather than delete."""
        rows, _ = export_rows()
        assert {row[8] for row in rows[1:]} == {"yes"}

    def test_a_retired_item_exports_keep_no(self):
        """The mirror runs both ways: `no` on the sheet is `retired` in the database, so writing
        `yes` back over there and importing it is how an item comes back into the collection."""
        retired = Item.objects.create(name="Curling iron", item_type=self.mixer_type, retired=True)
        assert self.row_for(retired)[8] == "no"

    def test_items_that_cannot_be_borrowed_are_still_on_the_sheet(self):
        """The review covers the whole collection, not the borrowable part of it."""
        assert self.row_for(self.mixer)[7] == "no"
        assert self.row_for(self.mixer)[9] == "yes"

    def test_two_identical_drills_are_two_rows_with_two_ids(self):
        """Identity is the pk. The name and the type agree, which is the whole point of the id column."""
        assert self.spare.name == self.drill.name
        assert self.spare.item_type_id == self.drill.item_type_id
        rows, _ = export_rows()
        assert self.row_for(self.spare, rows)[0] != self.row_for(self.drill, rows)[0]

    def test_the_loan_count_counts_only_that_items_loans(self):
        assert self.row_for(self.drill)[14] == "2"
        assert self.row_for(self.mixer)[14] == "1"
        assert self.row_for(self.spare)[14] == "0"

    def test_the_holder_is_an_address_to_import_and_a_name_to_read(self):
        row = self.row_for(self.mixer)
        assert row[5] == "hector@example.com"
        assert row[11] == "Héctor Vega"

    def test_a_name_that_is_not_ascii_survives_the_sheet(self):
        """A mangled accent turns a neighbor into a stranger."""
        assert "Héctor Vega" in export_text()

    @override_settings(TIME_ZONE="America/New_York")
    def test_last_exchanged_is_written_on_the_libraries_own_calendar(self):
        """2026-12-05 03:48 UTC is the previous evening in New York. Availability already reads
        "today" from this zone, so the sheet has to agree with it."""
        self.drill.last_exchanged = datetime(2026, 12, 5, 3, 48, tzinfo=UTC)
        self.drill.save()
        assert self.row_for(self.drill)[13] == "2026-12-04"

    def test_last_exchanged_is_empty_when_an_item_has_never_moved(self):
        assert self.row_for(self.spare)[13] == ""

    def test_rows_follow_the_models_ordering(self):
        """Alphabetical by name, from Item.Meta.ordering rather than a second order chosen here."""
        Item.objects.create(name="Apple peeler", item_type=self.crate_type)
        rows, _ = export_rows()
        assert [row[1] for row in rows[1:]] == ["Apple peeler", "Cordless drill", "Cordless drill", "Stand mixer"]

    def test_the_whole_sheet_is_one_query(self):
        """The list page already pays for N+1; the exporter should not."""
        with self.assertNumQueries(1):
            export_rows()

    def test_the_sheet_can_be_redirected_straight_into_a_file(self):
        """`export_collection > sheet.csv` is how this gets used, so what lands on stdout has to be
        the sheet and nothing else: no trailing blank line, no progress chatter."""
        text = export_text()
        assert text.endswith("\n")
        assert not text.endswith("\n\n")
        assert not text.startswith("Wrote")


class OutputFileTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        item_type = ItemType.objects.create(name="Wheelchair", category=ItemType.Categories.MEDICAL)
        cls.wheelchair = Item.objects.create(name="Folding wheelchair", item_type=item_type, description="Folds.")

    def test_output_writes_the_same_sheet_to_a_file(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "collection-review.csv"
            out = io.StringIO()
            call_command("export_collection", "--output", str(target), stdout=out)
            assert target.read_text(encoding="utf-8") == export_text()
            assert "Wrote 1 items to" in out.getvalue()

    def test_a_nonexistent_directory_is_reported_rather_than_raised(self):
        """A librarian pointing --output at a path they have not made deserves a sentence."""
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "sheets" / "collection-review.csv"
            with self.assertRaises(CommandError) as captured:
                call_command("export_collection", "--output", str(missing), stdout=io.StringIO())
        assert "Could not write" in str(captured.exception)

    def test_the_file_is_utf_8_so_an_accented_name_reads_back(self):
        self.wheelchair.notes = "Donado por Héctor."
        self.wheelchair.save()
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "collection-review.csv"
            call_command("export_collection", "--output", str(target), stdout=io.StringIO())
            assert "Héctor" in target.read_text(encoding="utf-8")
