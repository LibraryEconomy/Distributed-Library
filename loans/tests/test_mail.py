"""The mail that gets sent for the item request flow, checked as a message rather than as a page.

The holder reads this in a mail client, not in the app.
"""

import re
from datetime import timedelta
from smtplib import SMTPRecipientsRefused
from unittest import mock

from django.core import mail
from django.core.exceptions import NON_FIELD_ERRORS
from django.core.mail import EmailMessage
from django.test import TestCase
from django.urls import reverse
from django.utils import formats, timezone

from items.models import Item, ItemType
from loans.models import Loan
from users.models import User


class AskMailTests(TestCase):
    """What goes out when a member requests to borrow an item from somebody."""

    @classmethod
    def setUpTestData(cls):
        cls.holder = User.objects.create(first_name="April", last_name="O'Neil", email="april@example.com")
        cls.member = User.objects.create(first_name="Casey", last_name="Jones", email="casey@example.com")
        cls.drill_type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.item = Item.objects.create(
            name="DeWalt cordless drill", item_type=cls.drill_type, current_holder=cls.holder
        )

    def ask(self, item=None, **overrides):
        """A submitted ask, which is the only way this mail is produced."""
        self.client.force_login(self.member)
        today = timezone.localdate()
        data = {"start_date": today, "end_date": today + timedelta(days=2)}
        data.update(overrides)
        return self.client.post(reverse("loans:create", args=[(item or self.item).pk]), data)

    def body(self):
        return mail.outbox[0].body

    def test_asking_sends_exactly_one_message(self):
        """Only a single email should be sent, otherwise holders would grow to ignore them."""
        self.ask()
        assert len(mail.outbox) == 1

    def test_the_message_goes_to_the_holder_and_not_the_requester(self):
        """The holder is the one whose answer is wanted, and a copy to the asker would read as
        already answered."""
        self.ask()
        assert mail.outbox[0].to == [self.holder.email]
        assert self.member.email not in mail.outbox[0].to

    def test_the_reply_goes_to_the_neighbor_who_asked(self):
        """A holder hitting Reply should reach the person who asked.
        This is where the two addresses change hands, since no page shows either."""
        self.ask()
        assert mail.outbox[0].reply_to == [self.member.email]

    def test_the_subject_names_the_item_and_the_requester(self):
        """A holder decides whether to open a message from its subject line,
        so the subject should contain the relevant information for them."""
        self.ask()
        assert "DeWalt cordless drill" in mail.outbox[0].subject
        assert "Casey Jones" in mail.outbox[0].subject

    def test_the_body_carries_both_links_and_both_are_this_ask(self):
        """A token copied from another row would let a holder answer a request they were never
        asked about."""
        self.ask()
        accept = Loan.from_answer_token(re.search(r"/loans/([^/\s]+)/accept/", self.body()).group(1))
        decline = Loan.from_answer_token(re.search(r"/loans/([^/\s]+)/decline/", self.body()).group(1))
        assert accept == Loan.objects.get()
        assert decline == Loan.objects.get()

    def test_the_links_in_the_mail_open_the_pages_that_answer(self):
        """The route a link points at is decided here, and a wrong one is a dead button in a
        holder's hand with nothing on our side to show it."""
        self.ask()
        for verb in ("accept", "decline"):
            path = re.search(rf"(https?://[^/\s]+/loans/[^/\s]+/{verb}/)", self.body()).group(1)
            assert self.client.get(path).status_code == 200

    def test_the_links_are_built_from_the_site_the_library_is_reached_at(self):
        """A link to a hostname only this machine knows works for nobody, so the
        host comes from the deployment settings."""
        with self.settings(SITE_URL="https://libraryeconomy.nyc/"):
            self.ask()
        assert "https://libraryeconomy.nyc/loans/" in self.body()

    def test_the_body_says_which_days_were_asked_for(self):
        """A holder answering yes to the wrong week has agreed to something they never saw, and the
        dates have to arrive in the reader's own calendar rather than UTC's."""
        today = timezone.localdate()
        self.ask(start_date=today, end_date=today + timedelta(days=2))
        assert formats.date_format(today, "F j") in self.body()

    def test_a_name_with_an_apostrophe_arrives_as_written(self):
        """A text part is not HTML, and a member whose name has an apostrophe in it should display correctly."""
        self.ask()
        assert "April O'Neil," in self.body()
        assert "&#x27;" not in self.body()

    def test_the_subject_arrives_unescaped_too(self):
        """The one line a holder reads before deciding to open the message spells names the same
        way the body does."""
        self.member.last_name = "O'Malley"
        self.member.save()
        self.ask()
        assert "Casey O'Malley" in mail.outbox[0].subject
        assert "&#x27;" not in mail.outbox[0].subject

    def test_the_message_is_plain_text_with_no_html_alternative(self):
        """Every client renders plain text, and an HTML part means keeping two copies of one
        message in agreement forever."""
        self.ask()
        assert type(mail.outbox[0]) is EmailMessage
        assert mail.outbox[0].content_subtype == "plain"

    def test_a_dead_relay_costs_the_ask_and_leaves_the_dates_behind(self):
        """A request nobody received is not a request. The member is told so plainly, and the boxes keep
        what they typed so a retry is one click."""
        today = timezone.localdate()
        with mock.patch("loans.views.send_ask", side_effect=OSError("the relay is down")):
            response = self.ask(start_date=today, end_date=today + timedelta(days=2))

        assert response.status_code == 200
        assert Loan.objects.count() == 0
        assert mail.outbox == []
        form = response.context["form"]
        assert form["start_date"].value() == today.isoformat()
        assert form["end_date"].value() == (today + timedelta(days=2)).isoformat()
        assert "Nobody was asked, and nothing was recorded" in response.content.decode()

    def test_a_bounced_address_costs_the_ask_and_names_the_address_in_the_log(self):
        """Retrying a bad email address never works, so the member gets the fact rather than an
        invitation to try again, and the log gets the address a librarian can put right."""
        refused = SMTPRecipientsRefused({self.holder.email: (550, b"no such user", b"")})
        today = timezone.localdate()
        with (
            mock.patch("loans.views.send_ask", side_effect=refused),
            self.assertLogs("loans.views", level="ERROR") as logged,
        ):
            response = self.ask(start_date=today, end_date=today + timedelta(days=2))

        assert Loan.objects.count() == 0
        assert response.context["form"].errors[NON_FIELD_ERRORS] == [
            "Nobody was asked, and nothing was recorded: April O'Neil's email address did not work. "
            "A librarian can address this issue."
        ]
        assert any(self.holder.email in line for line in logged.output)

    def test_a_dead_relay_leaves_a_trace_somebody_can_find(self):
        """The member sees a warning and nothing more, so the only durable record of why a holder was
        never told is the line the server writes."""
        with (
            mock.patch("loans.views.send_ask", side_effect=OSError("the relay is down")),
            self.assertLogs("loans.views", level="ERROR") as logged,
        ):
            self.ask()
        assert any("DeWalt cordless drill" in line for line in logged.output)

    def test_an_ask_that_is_refused_sends_nothing(self):
        """A held item nobody can ask for must not wake a holder with a request the form refused,
        which is the same sentence the page says."""
        self.item.needs_repair = True
        self.item.save()
        assert self.ask().status_code == 200
        assert Loan.objects.count() == 0
        assert mail.outbox == []
