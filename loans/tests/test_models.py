"""What a Loan row owes the database: a defined order, surviving an attempt to delete what it
points at, and a signed link that names exactly one request.

Rows are inserted oldest-first below so the assertions cannot pass by accident
of storage order.
"""

from datetime import date, timedelta

from django.core import signing
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.utils import timezone

from items.models import Item, ItemType
from loans.models import Loan
from users.models import Invite, User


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


class AnswerLinkTests(TestCase):
    """The signed link the holder answers, before any view reads it.

    The token says which request a click is about and nothing else, so everything the link is
    worth sits in these four methods: that it names this row, that nothing else reads as this
    row, and that a decision nobody can still change is not offered.
    """

    @classmethod
    def setUpTestData(cls):
        cls.holder = User.objects.create(first_name="April", last_name="O'Neil", email="april@example.com")
        cls.requester = User.objects.create(first_name="Casey", last_name="Jones", email="casey@example.com")
        item_type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.item = Item.objects.create(name="DeWalt cordless drill", item_type=item_type, current_holder=cls.holder)

    def ask(self, **overrides):
        """A request open for an answer today, which is the state the holder reads the link in."""
        today = timezone.localdate()
        data = {
            "item": self.item,
            "from_member": self.holder,
            "to_member": self.requester,
            "start_date": today - timedelta(days=1),
            "end_date": today + timedelta(days=2),
        }
        data.update(overrides)
        return Loan.objects.create(**data)

    def test_the_token_names_the_request_it_was_minted_for(self):
        """The link and the row have to find each other, or the holder is answering a different
        neighbor's request than the one in their inbox. The reason it is two requests is that
        a token that ignored the row it came from would still resolve to the only one present."""
        first = self.ask()
        second = self.ask(start_date=timezone.localdate(), end_date=timezone.localdate() + timedelta(days=5))

        assert Loan.from_answer_token(first.answer_token()) == first
        assert Loan.from_answer_token(second.answer_token()) == second

    def test_one_features_token_does_not_open_the_others(self):
        """Both features sign with the same SECRET_KEY, so the namespace is the only thing that
        keeps an invitation's link from answering a request and a request's link from minting a
        member."""
        loan = self.ask()
        invite = Invite.objects.create(
            email="april@example.com", pk=loan.pk, expires_at=timezone.now() + timedelta(days=7)
        )

        assert Loan.from_answer_token(invite.token()) is None
        assert Invite.from_token(loan.answer_token()) is None
        with self.assertRaises(signing.BadSignature):
            signing.loads(loan.answer_token())

    def test_a_tampered_token_opens_nothing(self):
        """Somebody guessing at the pk must not be able to consent for a holder."""
        loan = self.ask()
        token = loan.answer_token()
        head, _, tail = token.partition(":")

        assert Loan.from_answer_token(f"{head[:-1]}{'a' if head[-1] != 'a' else 'b'}:{tail}") is None

    def test_a_token_for_a_request_that_is_gone_opens_nothing(self):
        """The row can be deleted while a mail is in flight, and a link to it is a dead link, not
        an error page."""
        loan = self.ask()
        token = loan.answer_token()
        loan.delete()

        assert Loan.from_answer_token(token) is None

    def test_a_request_still_open_still_wants_an_answer(self):
        """The positive control. Every refusal below reads green if this stops being true."""
        loan = self.ask()
        assert loan.can_be_answered()
        assert loan.answer_refusal() is None

        today = timezone.localdate()
        ending_today = self.ask(start_date=today - timedelta(days=2), end_date=today)
        assert ending_today.can_be_answered()

    def test_a_request_already_answered_refuses_to_be_answered_again(self):
        """A holder clicking twice, or twice from two tabs, changes nothing the second time. The
        sentence names who answered, because the honest answer to a second click is a person."""
        for status in Loan.Statuses:
            if status == Loan.Statuses.REQUEST:
                continue
            loan = self.ask(status=status)

            assert not loan.can_be_answered(), status
            assert loan.answer_refusal() == "April O'Neil already answered this request for DeWalt cordless drill."

    def test_a_request_whose_dates_have_passed_is_closed(self):
        """Nobody has to close a request for its window to stop meaning something."""
        today = timezone.localdate()
        loan = self.ask(start_date=today - timedelta(days=9), end_date=today - timedelta(days=7))

        assert not loan.can_be_answered()
        assert loan.answer_refusal() == (
            "The dates asked for on DeWalt cordless drill have passed, so this request is closed."
        )


class HandoffTests(TestCase):
    """This write records that an item has changed hands."""

    @classmethod
    def setUpTestData(cls):
        cls.lender = User.objects.create(first_name="April", last_name="O'Neil", email="april@example.com")
        cls.borrower = User.objects.create(first_name="Casey", last_name="Jones", email="casey@example.com")
        cls.outsider = User.objects.create(first_name="Miwa", last_name="Fujii", email="miwa@example.com")
        cls.librarian = User.objects.create(
            first_name="Splinter", last_name="Yoshi", email="splinter@example.com", role=User.Roles.LIBRARIAN
        )
        item_type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.item = Item.objects.create(name="DeWalt cordless drill", item_type=item_type, current_holder=cls.lender)

    def hold(self, **overrides):
        """An accepted hold whose window covers today is the state a handoff is confirmed in."""
        today = timezone.localdate()
        data = {
            "item": self.item,
            "from_member": self.lender,
            "to_member": self.borrower,
            "start_date": today - timedelta(days=1),
            "end_date": today + timedelta(days=2),
            "status": Loan.Statuses.ACCEPTED,
        }
        data.update(overrides)
        return Loan.objects.create(**data)

    def test_confirming_names_the_member_the_item_reached(self):
        """The catalog does not know about an exchange until someone records it."""
        hold = self.hold()
        hold.confirm_handoff()

        hold.refresh_from_db()
        item = Item.objects.get(pk=self.item.pk)
        assert hold.exchanged is True
        assert item.current_holder == self.borrower
        assert item.last_exchanged is not None

    def test_a_confirmed_handoff_is_not_offered_again(self):
        """A handoff is recorded once. After the first confirmation nobody is offered the button
        again."""
        hold = self.hold()
        hold.confirm_handoff()
        assert not hold.can_be_confirmed_by(self.borrower)

    def test_a_recorded_handoff_leaves_the_awaiting_list(self):
        """A row whose move is on the record is off the list of handoffs still waiting to be recorded."""
        hold = self.hold()
        hold.confirm_handoff()
        assert list(Loan.objects.awaiting_handoff(item=self.item)) == []

    def test_an_ask_nobody_answered_cannot_be_confirmed(self):
        """Nobody agreed to anything, so nothing is allowed to move."""
        assert not self.hold(status=Loan.Statuses.REQUEST).can_be_confirmed_by(self.borrower)

    def test_the_member_the_item_came_to_is_the_one_who_confirms(self):
        """Whoever received the item is the one who knows it arrived."""
        hold = self.hold()
        assert hold.can_be_confirmed_by(self.borrower)
        assert not hold.can_be_confirmed_by(self.lender)
        assert not hold.can_be_confirmed_by(self.outsider)

    def test_a_librarian_may_confirm_for_either_of_them(self):
        """A librarian stands in for the neighbor who never opens the app."""
        assert self.hold().can_be_confirmed_by(self.librarian)

    def test_the_member_cannot_confirm_after_their_window_has_passed(self):
        """Their word counts while the window covers today. Months later anyone could have asked for
        the item, so it takes a librarian to say what really happened."""
        today = timezone.localdate()
        hold = self.hold(start_date=today - timedelta(days=9), end_date=today - timedelta(days=7))
        assert not hold.can_be_confirmed_by(self.borrower)

    def test_a_librarian_may_confirm_after_the_window_has_passed(self):
        """A real exchange nobody recorded is a hole in the record, so a librarian
        may fill it in whenever they learn the truth."""
        today = timezone.localdate()
        hold = self.hold(start_date=today - timedelta(days=9), end_date=today - timedelta(days=7))
        assert hold.can_be_confirmed_by(self.librarian)

    def test_a_hold_nobody_confirmed_can_still_be_closed(self):
        """Closing a hold does not require confirming the handoff first. A member who never records
        the meeting can still end the hold."""
        hold = self.hold()
        hold.complete()

        hold.refresh_from_db()
        assert hold.status == Loan.Statuses.COMPLETE
        assert hold.exchanged is False
