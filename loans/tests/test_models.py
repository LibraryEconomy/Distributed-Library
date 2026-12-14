"""What a Loan row owes the database: a defined order, and surviving an attempt to delete its item.

Rows are inserted oldest-first below so the assertions cannot pass by accident
of storage order.
"""

from datetime import date

from django.db.models.deletion import ProtectedError
from django.test import TestCase

from items.models import Item, ItemType
from loans.models import Loan
from users.models import User


class LoanOrderingTests(TestCase):
    """The order a loan queryset comes back in."""

    @classmethod
    def setUpTestData(cls):
        cls.holder = User.objects.create(first_name="April", last_name="O'Neil", email="april@example.com")
        cls.requester = User.objects.create(first_name="Casey", last_name="Jones", email="casey@example.com")
        item_type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.item = Item.objects.create(
            name="DeWalt cordless drill",
            item_type=item_type,
            current_holder=cls.holder,
        )

    def request(self, start, end):
        return Loan.objects.create(
            item=self.item,
            from_member=self.holder,
            to_member=self.requester,
            start_date=start,
            end_date=end,
        )

    def test_the_newest_request_comes_back_first(self):
        """Inserted oldest-first, so a queryset with no ORDER BY returns them the other
        way round and this fails rather than riding along with storage order."""
        older = self.request(date(2026, 12, 1), date(2026, 12, 3))
        newer = self.request(date(2026, 12, 20), date(2026, 12, 22))
        assert list(Loan.objects.all()) == [newer, older]

    def test_requests_sharing_a_start_date_keep_the_order_they_were_asked_in(self):
        """The tiebreaker. Two requests opening the same day are the normal case for a
        popular item, and their order is what a member reading the list sees first."""
        first = self.request(date(2026, 12, 20), date(2026, 12, 22))
        second = self.request(date(2026, 12, 20), date(2026, 12, 26))
        assert list(Loan.objects.all()) == [first, second]


class LoanDeletionTests(TestCase):
    """Whether deleting what a hold points at takes the hold with it."""

    @classmethod
    def setUpTestData(cls):
        cls.holder = User.objects.create(first_name="April", last_name="O'Neil", email="april@example.com")
        cls.requester = User.objects.create(first_name="Casey", last_name="Jones", email="casey@example.com")
        item_type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.item = Item.objects.create(
            name="DeWalt cordless drill",
            item_type=item_type,
            current_holder=cls.holder,
        )

    def hold(self):
        """One ask between the two members, which is the row that must survive."""
        return Loan.objects.create(
            item=self.item,
            from_member=self.holder,
            to_member=self.requester,
            start_date=date(2026, 12, 20),
            end_date=date(2026, 12, 22),
        )

    def test_an_item_with_a_hold_on_it_refuses_to_be_deleted(self):
        """A catalog entry cannot be deleted while a hold on it is on the books."""
        loan = self.hold()

        with self.assertRaises(ProtectedError):
            self.item.delete()

        assert Loan.objects.filter(pk=loan.pk).exists()

    def test_a_member_with_a_hold_on_either_side_refuses_to_be_deleted(self):
        """Neither the neighbor holding the item nor the one who asked for it can be deleted
        out from under a hold."""
        loan = self.hold()

        with self.assertRaises(ProtectedError):
            self.holder.delete()

        with self.assertRaises(ProtectedError):
            self.requester.delete()

        assert Loan.objects.filter(pk=loan.pk).exists()
