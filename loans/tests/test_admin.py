"""The loan admin, which is where a status gets set today."""

from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from items.models import Item, ItemType
from loans.models import Loan
from users.models import User

PASSWORD = "one-twenty-two-and-an-eighth"


class LoanAdminStatusTests(TestCase):
    """Closing a request by hand, the way a librarian does it today."""

    @classmethod
    def setUpTestData(cls):
        cls.librarian = User.objects.create_superuser(
            email="sam@example.com", password=PASSWORD, first_name="Sam", last_name="Agnew"
        )
        cls.holder = User.objects.create_user(
            "april@example.com", password=PASSWORD, first_name="April", last_name="O'Neil"
        )
        cls.borrower = User.objects.create_user(
            "casey@example.com", password=PASSWORD, first_name="Casey", last_name="Jones"
        )
        item_type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.loan = Loan.objects.create(
            item=Item.objects.create(
                name="DeWalt cordless drill",
                item_type=item_type,
                current_holder=cls.holder,
            ),
            from_member=cls.holder,
            to_member=cls.borrower,
            start_date=timezone.localdate(),
            end_date=timezone.localdate() + timedelta(days=3),
        )

    def change_page(self):
        self.client.force_login(self.librarian)
        response = self.client.get(reverse("admin:loans_loan_change", args=[self.loan.pk]))
        assert response.status_code == 200, "signed in as staff, so this should not be a login redirect"
        return response

    def post_change(self, **overrides):
        self.client.force_login(self.librarian)
        data = {
            "start_date": self.loan.start_date.isoformat(),
            "end_date": self.loan.end_date.isoformat(),
            "item": self.loan.item.pk,
            "from_member": self.loan.from_member.pk,
            "to_member": self.loan.to_member.pk,
            "status": self.loan.status,
        }
        data.update(overrides)
        return self.client.post(reverse("admin:loans_loan_change", args=[self.loan.pk]), data)

    def test_a_librarian_closes_a_request_by_choosing_declined(self):
        """The admin is the only screen with these states on it, so it has to show them as
        words and save whichever one a librarian picks."""
        choices = dict(self.change_page().context["adminform"].form.fields["status"].choices)
        assert list(choices.values()) == ["Requested", "Accepted", "Completed", "Declined"]

        self.post_change(status=Loan.Statuses.DECLINED)
        self.loan.refresh_from_db()
        assert self.loan.status == Loan.Statuses.DECLINED
