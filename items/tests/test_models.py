"""Tests for items.models.

These use SimpleTestCase, which forbids database access, so they can run before
there is a database to talk to. Anything needing rows goes in a TestCase.
"""

from django.test import SimpleTestCase

from items.models import Item, ItemType
from users.models import User

SAM = User(first_name="Sam", last_name="Agnew", email="sam@example.com")


def unsaved_item(**overrides):
    """An Item that has never touched the database.

    `pk` is set by hand so get_absolute_url() has something to reverse with.

    current_holder/bottomliner are assigned *unsaved* User instances. They carry
    default=1, which Django applies at __init__ time, so a plain Item(...) ends
    up with bottomliner_id == 1 and any access to `.bottomliner` issues a SELECT
    to resolve the foreign key -- which SimpleTestCase (correctly) refuses.
    Assigning an object instead of an id populates the descriptor cache. See the
    characterization test at the bottom for why that default is a problem.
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

    def test_new_items_are_available_by_default(self):
        assert unsaved_item().status == Item.Statuses.AVAILABLE

    def test_needs_repair_is_off_by_default(self):
        """Nothing sets this today; it becomes meaningful once donated items get a
        condition assessment before being shelved."""
        assert unsaved_item().needs_repair is False

    def test_loan_duration_is_unlimited_until_a_librarian_says_otherwise(self):
        """max_loan_duration is currently written by nothing; policy will own it."""
        assert unsaved_item().max_loan_duration is None

    def test_str_assumes_a_non_null_bottomliner(self):
        """CHARACTERIZATION TEST -- documents a landmine, not desired behavior.

        `bottomliner` is non-nullable today, so __str__ can assume it resolves.
        It should probably be nullable: an item has no fixed home until someone
        agrees to bottomline it. Making it nullable would make this raise
        RelatedObjectDoesNotExist, and __str__ would then have to handle None.
        This test is written to fail on purpose when that change lands.
        """
        item = unsaved_item(bottomliner=None)
        with self.assertRaises(Item.bottomliner.RelatedObjectDoesNotExist):
            str(item)

    def test_custody_fields_currently_default_to_user_id_1(self):
        """CHARACTERIZATION TEST -- documents a bug, not desired behavior.

        current_holder and bottomliner are `default=1, on_delete=SET_DEFAULT`,
        so the app depends on a user with id 1 existing: delete that user and
        every item insert raises IntegrityError. The default is also applied at
        __init__ time, which is why unsaved_item() above has to assign users by
        hand. The fix is to drop the default, make current_holder explicit, and
        give bottomliner an on_delete that doesn't silently hand items to a
        stranger -- at which point this test is expected to fail on purpose.
        """
        item = Item(name="Wheelchair", item_type=ItemType(name="Wheelchair", category="medi"))
        assert item.current_holder_id == 1
        assert item.bottomliner_id == 1
