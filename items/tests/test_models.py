"""Tests for items.models.

Most of these use SimpleTestCase, which forbids database access, so they can run
before there is a database to talk to. Anything needing rows goes in a TestCase.
"""

from datetime import UTC, date, datetime, timedelta
from itertools import product
from unittest import mock

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from django.utils.formats import date_format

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
    """A name and a category, which together are the vocabulary."""

    def test_str_names_and_categorizes(self):
        """The parenthetical disambiguates the two Routers, and says it in words."""
        assert str(ItemType(name="Drill", category="tool")) == "Drill (Building/Power tools)"

    def test_categories_cover_the_faq_examples(self):
        """The FAQ advertises kitchen appliances and tools; keep those categories alive."""
        categories = {choice for choice, _label in ItemType.Categories.choices}
        assert {"tool", "kchn"} <= categories


class ItemTests(SimpleTestCase):
    """What an item says about itself, without a database in the way."""

    def test_str_names_the_item_and_its_bottomliner(self):
        """This is what the admin and the command reports print, and we want to
        prevent it from leaking the bottomliner's email address."""
        item = unsaved_item(name="Food dehydrator")
        assert str(item) == "Food dehydrator, bottomliner: Sam Agnew"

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

    def test_in_circulation_is_on_by_default(self):
        """An item is here unless somebody says it isn't, so being absent is the
        thing that has to be typed in."""
        assert unsaved_item().in_circulation is True

    def test_an_item_that_left_the_shelf_is_not_available(self):
        """Whoever keeps it moved away, or it is in the back of a closet. It stays in
        the catalog -- 'we used to have one' should be answerable -- but nobody can
        borrow it today."""
        assert unsaved_item(in_circulation=False).get_availability_status() == Item.Availability.UNAVAILABLE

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

    def test_an_ask_needs_a_holder_and_a_borrowable_item(self):
        """A request is answered by the holder, so custody is a precondition, and a thing voted
        out, broken, or carried off by somebody who moved away is not borrowable no matter whose
        shelf it is on."""
        assert unsaved_item().can_be_requested() is True
        assert unsaved_item(retired=True).can_be_requested() is False
        assert unsaved_item(needs_repair=True).can_be_requested() is False
        assert unsaved_item(in_circulation=False).can_be_requested() is False
        assert unsaved_item(current_holder=None).can_be_requested() is False

    def test_the_ask_refusal_and_the_boolean_read_the_same_columns(self):
        """``ask_refusal()`` is the sentence and ``can_be_requested()`` is the yes or no beside it,
        so the page's link and the form's refusal cannot point different ways. The vote is the
        most decisive, so a retired thing with nobody named for it says that first."""
        for overrides in (
            {},
            {"retired": True},
            {"needs_repair": True},
            {"in_circulation": False},
            {"current_holder": None},
        ):
            item = unsaved_item(**overrides)
            assert (item.ask_refusal() is None) is item.can_be_requested()
            assert bool(item.ask_refusal()) is bool(overrides)
        assert "voted" in unsaved_item(retired=True, current_holder=None).ask_refusal()


class CustodyTests(TestCase):
    """What the database says about an item nobody has claimed."""

    @classmethod
    def setUpTestData(cls):
        cls.donatello = User.objects.create(first_name="Donatello", last_name="Hamato", email="donatello@example.com")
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
    New York, the four hours a day when the two calendars disagree. TIME_ZONE is
    pinned rather than inherited so the test means the same thing in Dublin.
    """

    MOMENT_UTC = datetime(2026, 12, 5, 3, 48, tzinfo=UTC)

    @classmethod
    def setUpTestData(cls):
        cls.holder = User.objects.create(first_name="April", last_name="O'Neil", email="april@example.com")
        cls.requester = User.objects.create(first_name="Casey", last_name="Jones", email="casey@example.com")
        cls.item_type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)

    def setUp(self):
        self.enterContext(mock.patch("django.utils.timezone.now", return_value=self.MOMENT_UTC))

    def item_held_between(self, start, end):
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
            status=Loan.Statuses.ACCEPTED,
        )
        return item

    def test_still_unavailable_until_midnight_in_new_york(self):
        """Accepted for the 4th. It is the 4th here, so somebody has it."""
        item = self.item_held_between(date(2026, 12, 4), date(2026, 12, 4))
        assert item.get_availability_status() == Item.Availability.UNAVAILABLE

    def test_the_utc_date_is_not_the_librarys_today(self):
        """Accepted for the 5th, which has not started here yet.

        This is the regression pin. Reading the clock as UTC would put the
        library on the 5th and report the item unavailable.
        """
        item = self.item_held_between(date(2026, 12, 5), date(2026, 12, 5))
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


class ItemTypeUniquenessTests(TestCase):
    """The catalog can hold two drills; the vocabulary cannot have two Drills."""

    @classmethod
    def setUpTestData(cls):
        ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)

    def test_the_same_type_cannot_be_recorded_twice(self):
        """The mistake this stops is importing the collection review sheet twice: identical rows
        that then split every later count of the collection in two.

        Two layers, because the importer reaches the second one directly. save() does
        not call full_clean(), so a form or an admin edit is caught by the model and
        an importer calling create() only meets Postgres.
        """
        duplicate = ItemType(name="Drill", category=ItemType.Categories.TOOLS)
        with self.assertRaises(ValidationError):
            duplicate.full_clean()

        with self.assertRaises(IntegrityError), transaction.atomic():
            ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)

    def test_one_name_can_cover_two_different_things(self):
        """One name, two objects: "Router" for woodworking and "Router" for a network
        are different things, which is why the category is part of the key."""
        ItemType.objects.create(name="Router", category=ItemType.Categories.TOOLS)
        ItemType.objects.create(name="Router", category=ItemType.Categories.ELECTRONICS)
        assert [t.category for t in ItemType.objects.filter(name="Router")] == ["elec", "tool"]


class CatalogOrderingTests(TestCase):
    """There is no sort control anywhere, so Meta.ordering *is* the order of the catalog."""

    @classmethod
    def setUpTestData(cls):
        tool = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        medical = ItemType.objects.create(name="Wheelchair", category=ItemType.Categories.MEDICAL)
        # Deliberately created out of alphabetical order.
        Item.objects.create(name="Wheelchair", item_type=medical)
        Item.objects.create(name="Digital level", item_type=tool)
        Item.objects.create(name="Bicycle pump", item_type=tool)

    def test_items_are_listed_by_name(self):
        assert [item.name for item in Item.objects.all()] == ["Bicycle pump", "Digital level", "Wheelchair"]

    def test_types_are_listed_by_name_then_category(self):
        """The tiebreak is what makes the uniqueness constraint livable: two types
        sharing a name still land next to each other, in a predictable order."""
        ItemType.objects.create(name="Drill", category=ItemType.Categories.KITCHEN)
        assert [(t.name, t.category) for t in ItemType.objects.all()] == [
            ("Drill", "kchn"),
            ("Drill", "tool"),
            ("Wheelchair", "medi"),
        ]


class ReviewQueryTests(SimpleTestCase):
    """The one query the collection review runs, checked as SQL rather than as rows."""

    def test_it_carries_an_order(self):
        """``annotate()`` with an aggregate drops the model's default ordering from the SQL, and a
        grouped query with no ``ORDER BY`` returns rows in whatever order it likes. Asserted on the
        compiled query because the export test that checks row order is not proof of it."""
        assert "ORDER BY" in str(Item.objects.for_review().query)


class UnavailabilityReasonTests(TestCase):
    """The sentence beside the status, and the rule that the two agree."""

    @classmethod
    def setUpTestData(cls):
        cls.tool = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.holder = User.objects.create(first_name="April", last_name="O'Neil", email="april@example.com")
        cls.borrower = User.objects.create(first_name="Casey", last_name="Jones", email="casey@example.com")

    def item(self, **overrides):
        borrowed = overrides.pop("borrowed", False)
        defaults = {"name": "Cordless drill", "item_type": self.tool, "current_holder": self.holder}
        defaults.update(overrides)
        item = Item.objects.create(**defaults)
        if borrowed:
            today = timezone.localdate()
            self.lend(item, today, today)
        return item

    def lend(self, item, start, end, status=Loan.Statuses.ACCEPTED):
        """A hold over the given window, consented to unless a test says otherwise."""
        return Loan.objects.create(
            item=item,
            from_member=self.holder,
            to_member=self.borrower,
            start_date=start,
            end_date=end,
            status=status,
        )

    def reason_for(self, **overrides):
        return self.item(**overrides).get_unavailability_reason()

    def test_an_item_that_can_be_borrowed_gives_no_reason(self):
        assert self.reason_for() is None

    def test_a_broken_item_says_so_rather_than_just_unavailable(self):
        """The reason this exists. A member with the skills to fix a steamer cannot use the word
        Unavailable to find one, and the flag had no reader anywhere outside the model."""
        assert self.reason_for(needs_repair=True) == "needs repair"

    def test_a_retired_item_says_the_group_let_it_go(self):
        assert self.reason_for(retired=True) == "no longer in the collection"

    def test_an_item_that_is_not_here_says_that(self):
        assert self.reason_for(in_circulation=False) == "out of circulation"

    def test_an_item_out_today_says_when_it_is_back(self):
        """The date is the part a member can act on, and it comes from the same query as the
        word, so the catalog prints one sentence instead of a word with a tuple beside it."""
        today = timezone.localdate()
        assert self.reason_for(borrowed=True) == f"on loan until {date_format(today, 'j M')}"

    def test_the_later_end_is_told_when_two_holds_overlap(self):
        """The next member can have asked while the current one still has it, so promising the
        earlier date would send somebody to a thing that is still out."""
        today = timezone.localdate()
        later = today + timedelta(days=9)
        item = self.item()
        self.lend(item, today, today + timedelta(days=2))
        self.lend(item, today, later)
        assert item.get_unavailability_reason() == f"on loan until {date_format(later, 'j M')}"

    def test_a_loan_that_does_not_cover_today_is_not_a_reason(self):
        """Yesterday's loan is history and next week's is a plan, and neither is an obstacle
        today. This is the rule that keeps the sentence and the word beside it in agreement."""
        for offset in (-1, 7):
            with self.subTest(offset=offset):
                day = timezone.localdate() + timedelta(days=offset)
                item = self.item()
                self.lend(item, day, day)
                assert item.get_unavailability_reason() is None

    def test_a_hold_nobody_agreed_to_is_not_a_reason(self):
        """An unanswered request hides nothing, so one member cannot
        squat a thing by asking for it, and a refusal never took it anywhere."""
        today = timezone.localdate()
        for status in (Loan.Statuses.REQUEST, Loan.Statuses.DECLINED):
            with self.subTest(status=status):
                item = self.item()
                self.lend(item, today, today + timedelta(days=3), status=status)
                assert item.get_unavailability_reason() is None

    def test_the_most_decisive_condition_is_the_one_shown(self):
        """Voted out is the group's answer, so it wins over the item's condition."""
        assert self.reason_for(retired=True, needs_repair=True) == "no longer in the collection"

    def test_the_status_and_the_reason_never_disagree(self):
        """Status is derived from the reason, so this asserts the derivation over
        every combination of the four conditions rather than trusting it."""
        for retired, here, working, borrowed in product((False, True), repeat=4):
            with self.subTest(retired=retired, in_circulation=here, needs_repair=working, borrowed=borrowed):
                item = self.item(retired=retired, in_circulation=here, needs_repair=working, borrowed=borrowed)
                unavailable = item.get_availability_status() == Item.Availability.UNAVAILABLE
                assert unavailable is (item.get_unavailability_reason() is not None)


class RetirementTests(TestCase):
    """What it means for the group to vote something out of the collection."""

    @classmethod
    def setUpTestData(cls):
        cls.tool = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)

    def item(self, **overrides):
        defaults = {"name": "Cordless drill", "item_type": self.tool}
        defaults.update(overrides)
        return Item.objects.create(**defaults)

    def test_a_retired_item_is_never_available(self):
        """Without this it keeps offering itself to members after the meeting said no."""
        assert self.item(retired=True).get_availability_status() == Item.Availability.UNAVAILABLE

    def test_the_three_conditions_are_independent_columns(self):
        """Retired is a decision, in_circulation is where the thing physically is, needs_repair
        is its condition. A broken thing voted out and left for someone to fix is a real state."""
        item = self.item(retired=True, in_circulation=True, needs_repair=True)
        assert (item.retired, item.in_circulation, item.needs_repair) == (True, True, True)

    def test_retiring_sets_nothing_else(self):
        """A retired item can still be physically here. Availability hides it either way, so
        there is no reason to overwrite a fact about where the thing is with a decision."""
        item = self.item(retired=True)
        assert item.in_circulation is True
        assert item.needs_repair is False
