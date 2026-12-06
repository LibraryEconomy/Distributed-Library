"""Tests for requesting a loan.

The request view is the one place that reads an item's holder, so both branches of
custody are covered here: an item somebody is holding, and an item that arrived with
nobody named for it.
"""

from datetime import date

from django.test import TestCase
from django.urls import reverse

from items.models import Item, ItemType
from loans.models import Loan
from users.models import User


class LoanCreateTests(TestCase):
    START = date(2026, 12, 12)
    END = date(2026, 12, 14)

    @classmethod
    def setUpTestData(cls):
        cls.holder = User.objects.create(
            username="april", first_name="April", last_name="O'Neil", email="april@example.com"
        )
        cls.member = User.objects.create(
            username="casey", first_name="Casey", last_name="Jones", email="casey@example.com"
        )
        cls.drill_type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.wheelchair_type = ItemType.objects.create(name="Wheelchair", category=ItemType.Categories.MEDICAL)

    def request(self, item):
        self.client.force_login(self.member)
        return self.client.post(
            reverse("loans:create", args=[item.pk]),
            {"start_date": self.START, "end_date": self.END},
        )

    def test_a_request_names_the_holder_and_the_requester(self):
        """The positive control: the request the library actually runs."""
        item = Item.objects.create(
            name="DeWalt cordless drill",
            item_type=self.drill_type,
            current_holder=self.holder,
            bottomliner=self.holder,
        )
        response = self.request(item)
        assert response.status_code == 302
        loan = Loan.objects.get()
        assert loan.from_member == self.holder
        assert loan.to_member == self.member

    def test_an_item_with_no_holder_is_not_requested(self):
        """Nobody is holding it, so there is nobody to accept, and a request that
        cannot be answered is worse than no request at all."""
        item = Item.objects.create(name="Donated wheelchair", item_type=self.wheelchair_type)
        response = self.request(item)
        assert response.status_code == 200
        assert Loan.objects.count() == 0
        assert any("no holder" in error for error in response.context["form"].non_field_errors())
