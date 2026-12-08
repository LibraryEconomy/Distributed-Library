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


class CatalogListTests(TestCase):
    """The page a newcomer judges the whole library by."""

    @classmethod
    def setUpTestData(cls):
        cls.tool = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        Item.objects.create(name="Cordless drill", item_type=cls.tool)
        Item.objects.create(name="Broken curling iron", item_type=cls.tool, retired=True)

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
