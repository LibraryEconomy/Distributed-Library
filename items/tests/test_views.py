"""Tests for the catalog pages members see.

The model tests say what availability computes; these say what a member reads, which
is the only place a status code leaking into prose, or a librarian's note reaching a
stranger, would actually be noticed.
"""

from django.test import TestCase
from django.urls import reverse

from items.models import Item, ItemType
from users.models import User


class ItemDetailTests(TestCase):
    """The item page, and what a member is allowed to see on it."""

    @classmethod
    def setUpTestData(cls):
        holder = User.objects.create(first_name="Raphael", last_name="Hamato", email="raphael@example.com")
        cls.item = Item.objects.create(
            name="DeWalt cordless drill",
            item_type=ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS),
            current_holder=holder,
            description="Cordless drill with two batteries and a charger.",
            notes="Often borrowed alongside the digital level.",
        )

    def body(self):
        response = self.client.get(self.item.get_absolute_url())
        assert response.status_code == 200
        return response.content.decode()

    def test_availability_is_a_word(self):
        """The stored column this page used to print showed members the raw code."""
        assert "Availability:" in self.body()
        assert "Available" in self.body()

    def test_librarian_notes_stay_off_the_page(self):
        """description is the member-facing field; notes is where a librarian writes
        what they would otherwise say out loud at a meeting."""
        assert "Often borrowed alongside" not in self.body()

    def test_a_broken_item_says_why_it_is_unavailable(self):
        """The word Available or Unavailable alone cannot tell a member anything they can act on."""
        broken = Item.objects.create(
            name="Steamer",
            item_type=ItemType.objects.create(name="Steamer", category=ItemType.Categories.GARDENING),
            current_holder=self.item.current_holder,
            needs_repair=True,
        )
        response = self.client.get(broken.get_absolute_url())
        assert response.status_code == 200
        body = response.content.decode()
        assert "Unavailable" in body
        assert "needs repair" in body

    def test_a_borrowable_item_is_not_annotated(self):
        """An empty reason adds nothing, so the page of a thing you can borrow reads plainly."""
        assert "needs repair" not in self.body()


class CatalogListTests(TestCase):
    """The page a newcomer judges the whole library by."""

    @classmethod
    def setUpTestData(cls):
        cls.tool = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        mixer = ItemType.objects.create(name="Stand mixer", category=ItemType.Categories.KITCHEN)
        Item.objects.create(name="Cordless drill", item_type=cls.tool)
        Item.objects.create(name="Broken curling iron", item_type=cls.tool, retired=True)
        Item.objects.create(name="Stand mixer", item_type=mixer, needs_repair=True)

    def body(self, **query):
        response = self.client.get(reverse("items:inventory"), query)
        assert response.status_code == 200
        return response.content.decode()

    def test_a_retired_item_is_not_offered_to_members(self):
        """It stays reachable by its own URL, because a link printed in a digest should not
        rot, but it stops appearing where somebody decides what to ask for."""
        assert "Cordless drill" in self.body()
        assert "Broken curling iron" not in self.body()

    def test_search_does_not_leak_retired_items(self):
        """The q= filter narrows the list; it must not become the way back in."""
        assert "Broken curling iron" not in self.body(q="curling")

    def test_searching_still_finds_what_the_library_kept(self):
        assert "Cordless drill" in self.body(q="drill")

    def test_a_broken_item_stays_listed_and_says_what_is_wrong(self):
        """Hide the gone-for-good but keep the fixable findable and marked,
        because the member browsing who could repair it is the one the flag exists for.
        Unavailable on its own cannot make that distinction."""
        body = self.body()
        assert "Stand mixer" in body
        assert "needs repair" in body

    def test_the_annotation_travels_with_its_own_row(self):
        """Three items, one broken. An annotation printed on every row is decoration that teaches
        members to ignore it."""
        assert self.body().count("needs repair") == 1

    def test_search_finds_the_broken_one_too(self):
        assert "Stand mixer" in self.body(q="mixer")
