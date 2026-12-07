"""Tests for the catalog pages members see.

The model tests say what availability computes; these say what a member reads, which
is the only place a status code leaking into prose, or a librarian's note reaching a
stranger, would actually be noticed.
"""

from django.test import TestCase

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
