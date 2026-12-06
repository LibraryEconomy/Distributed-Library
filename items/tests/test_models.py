"""Tests for items.models.

Most of these use SimpleTestCase, which forbids database access, so they can run
before there is a database to talk to. Anything needing rows goes in a TestCase.
"""

from datetime import UTC, date, datetime
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings

from items.models import Item, ItemType
from loans.models import Loan
from users.models import User

SAM = User(first_name="Sam", last_name="Agnew", email="sam@example.com")


def unsaved_item(**overrides):
    """An Item that has never touched the database.

    `pk` is set by hand so get_absolute_url() has something to reverse with.

    The custody fields are assigned *unsaved* User instances. Reading an unassigned
    foreign key issues a SELECT to resolve it, which SimpleTestCase (correctly)
    refuses; assigning an object instead of an id populates the descriptor cache.
    """
    defaults = {
        "pk": 7,
        "name": "DeWalt cordless drill",
        "item_type": ItemType(name="Drill", category=ItemType.Categories.TOOLS),
        "current_holder": SAM,
        "bottomliner": SAM,
    }
    defaults.update(overrides)
    return Item(**defaults)


class ItemTypeTests(SimpleTestCase):
    def test_str_names_and_categorizes(self):
        assert str(ItemType(name="Drill", category="tool")) == "Drill (tool)"

    def test_categories_cover_the_faq_examples(self):
        """The FAQ advertises kitchen appliances and tools; keep those categories alive."""
        categories = {choice for choice, _label in ItemType.Categories.choices}
        assert {"tool", "kchn"} <= categories


class ItemTests(SimpleTestCase):
    def test_str_names_the_item_and_its_bottomliner(self):
        item = unsaved_item(name="Food dehydrator")
        assert str(item) == "Food dehydrator, bottomliner: Sam Agnew, sam@example.com"

    def test_get_absolute_url_matches_the_detail_route(self):
        assert unsaved_item().get_absolute_url() == "/items/7/"

    def test_needs_repair_is_off_by_default(self):
        assert unsaved_item().needs_repair is False

    def test_an_item_awaiting_repair_is_out_of_circulation(self):
        """A librarian marks it broken and it leaves the shelf, usable or not.

        Only needs_repair is read here: it short-circuits ahead of the loans query, so
        this stays a SimpleTestCase. The loan half lives in AvailabilityTests.
        """
        assert unsaved_item(needs_repair=True).get_availability_status() == Item.Availability.UNAVAILABLE

    def test_loan_duration_is_unlimited_until_a_librarian_says_otherwise(self):
        """max_loan_duration is currently written by nothing; policy will own it."""
        assert unsaved_item().max_loan_duration is None

    def test_str_says_so_when_there_is_no_bottomliner(self):
        """An item has no fixed home until somebody agrees to bottomline it."""
        item = unsaved_item(name="Food dehydrator", bottomliner=None)
        assert str(item) == "Food dehydrator, no bottomliner yet"

    def test_custody_is_unknown_until_somebody_is_named(self):
        """Neither field defaults, so an untriaged item says so rather than
        pointing at whoever happens to hold id 1."""
        item = Item(name="Wheelchair", item_type=ItemType(name="Wheelchair", category="medi"))
        assert item.current_holder_id is None
        assert item.bottomliner_id is None

    def test_only_an_item_with_a_holder_can_be_requested(self):
        """A request is answered by the holder, so custody is a precondition."""
        assert unsaved_item().can_be_requested() is True
        assert unsaved_item(current_holder=None).can_be_requested() is False


class CustodyTests(TestCase):
    """What the database says about an item nobody has claimed."""

    @classmethod
    def setUpTestData(cls):
        cls.donatello = User.objects.create(
            username="donnie", first_name="Donatello", last_name="Hamato", email="donnie@example.com"
        )
        cls.drill_type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.wheelchair_type = ItemType.objects.create(name="Wheelchair", category=ItemType.Categories.MEDICAL)

    def test_a_donated_item_can_wait_for_triage(self):
        """Intake records the thing before anybody has agreed to keep it."""
        item = Item.objects.create(name="Donated wheelchair", item_type=self.wheelchair_type)
        assert item.current_holder is None
        assert item.bottomliner is None

    def test_losing_a_member_leaves_their_items_without_a_holder(self):
        """SET_NULL, so a departed member's items stay in the catalog unassigned
        instead of being handed to a stranger or blocking the delete."""
        item = Item.objects.create(
            name="DeWalt cordless drill",
            item_type=self.drill_type,
            current_holder=self.donatello,
            bottomliner=self.donatello,
        )
        self.donatello.delete()
        item.refresh_from_db()
        assert item.current_holder is None
        assert item.bottomliner is None


@override_settings(TIME_ZONE="America/New_York")
class AvailabilityTests(TestCase):
    """get_availability_status() across the day boundary.

    The instant is frozen at 2026-12-05 03:48 UTC, which is 2026-12-04 22:48 in
    New York -- the four hours a day when the two calendars disagree, and the
    window in which availability used to be wrong every evening. TIME_ZONE is
    pinned rather than inherited so the test means the same thing in Dublin.
    """

    MOMENT_UTC = datetime(2026, 12, 5, 3, 48, tzinfo=UTC)

    @classmethod
    def setUpTestData(cls):
        cls.holder = User.objects.create(
            username="april", first_name="April", last_name="O'Neil", email="april@example.com"
        )
        cls.requester = User.objects.create(
            username="casey", first_name="Casey", last_name="Jones", email="casey@example.com"
        )
        cls.item_type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)

    def setUp(self):
        self.enterContext(mock.patch("django.utils.timezone.now", return_value=self.MOMENT_UTC))

    def item_requested_between(self, start, end):
        item = Item.objects.create(
            name="DeWalt cordless drill",
            item_type=self.item_type,
            current_holder=self.holder,
            bottomliner=self.holder,
        )
        Loan.objects.create(
            item=item,
            from_member=self.holder,
            to_member=self.requester,
            start_date=start,
            end_date=end,
        )
        return item

    def test_still_unavailable_until_midnight_in_new_york(self):
        """Requested for the 4th. It is the 4th here, so somebody has it."""
        item = self.item_requested_between(date(2026, 12, 4), date(2026, 12, 4))
        assert item.get_availability_status() == Item.Availability.UNAVAILABLE

    def test_the_utc_date_is_not_the_librarys_today(self):
        """Requested for the 5th, which has not started here yet.

        This is the regression pin. Reading the clock as UTC would put the
        library on the 5th and report the item unavailable.
        """
        item = self.item_requested_between(date(2026, 12, 5), date(2026, 12, 5))
        assert item.get_availability_status() == Item.Availability.AVAILABLE

    def test_no_loans_means_available(self):
        """The seam between the two above: with no rows, neither date matters."""
        item = Item.objects.create(
            name="Digital level",
            item_type=ItemType.objects.create(name="Level", category=ItemType.Categories.TOOLS),
            current_holder=self.holder,
            bottomliner=self.holder,
        )
        assert item.get_availability_status() == Item.Availability.AVAILABLE
