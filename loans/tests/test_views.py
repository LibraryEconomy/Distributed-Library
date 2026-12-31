"""Tests for asking to borrow something, for the holder answering, and for saying a hold is over.

The request page is the one place that reads an item's holder, so every branch of the ask is
covered here."""

import re
from datetime import date, timedelta

from django.core import mail
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.formats import date_format

from items.models import Item, ItemType
from loans.models import Loan
from users.models import User


class LoanCreateTests(TestCase):
    """Asking to borrow something, from the request form outward."""

    START = date(2026, 12, 12)
    END = date(2026, 12, 14)

    @classmethod
    def setUpTestData(cls):
        cls.holder = User.objects.create(first_name="April", last_name="O'Neil", email="april@example.com")
        cls.member = User.objects.create(first_name="Casey", last_name="Jones", email="casey@example.com")
        cls.drill_type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.wheelchair_type = ItemType.objects.create(name="Wheelchair", category=ItemType.Categories.MEDICAL)

    def request(self, item, follow=False, **overrides):
        self.client.force_login(self.member)
        data = {"start_date": self.START, "end_date": self.END}
        data.update(overrides)
        return self.client.post(reverse("loans:create", args=[item.pk]), data, follow=follow)

    def held_wheelchair(self):
        """The kind of thing the library exists for, and it is costly to replace."""
        return Item.objects.create(
            name="Folding wheelchair",
            item_type=self.wheelchair_type,
            current_holder=self.holder,
        )

    def asked_as(self, user, item, follow=False):
        """The same ask, posted as somebody other than the usual member."""
        self.client.force_login(user)
        data = {"start_date": self.START, "end_date": self.END}
        return self.client.post(reverse("loans:create", args=[item.pk]), data, follow=follow)

    def test_any_member_may_ask_for_any_item(self):
        """Whose turn it is to hold an item is not the ask page's question, so the gate is
        signing in. The member the catalog names as holding it is the one exception, below."""
        item = self.held_wheelchair()
        assert self.request(item).status_code == 302
        assert Loan.objects.get(item=item).to_member == self.member

    def test_the_member_who_holds_it_cannot_ask_themself_for_it(self):
        """An ask records a handoff between two people and emails one of them. From the member the
        catalog already names it records nobody new, blocks the item, and sends a neighbor a message
        asking themselves for their own thing."""
        item = self.held_wheelchair()
        response = self.asked_as(self.holder, item)

        assert response.status_code == 200
        assert not Loan.objects.filter(item=item).exists()
        assert mail.outbox == []

    def test_the_ask_page_says_who_the_catalog_thinks_has_it(self):
        """The form has to say why it is refusing an ask, so that a member
        who requests to borrow an item they already hold isn't left in ambiguity.
        """
        item = self.held_wheelchair()
        body = self.asked_as(self.holder, item).content.decode()

        assert "The catalog says Folding wheelchair is with you, so there is nobody to ask for it." in body

    def test_a_librarian_holding_an_item_is_refused_like_anyone_else(self):
        """An exemption for librarians would record the same empty handoff, for one more pair of hands."""
        librarian = User.objects.create(
            first_name="Splinter", last_name="Yoshi", email="splinter@example.com", role=User.Roles.LIBRARIAN
        )
        item = self.held_wheelchair()
        Item.objects.filter(pk=item.pk).update(current_holder=librarian)

        assert self.asked_as(librarian, item).status_code == 200
        assert not Loan.objects.filter(item=item).exists()

    def test_the_form_offers_the_window_and_nothing_else(self):
        """A field on a form implies it does something, and a member setting
        their own ``acpt`` would be the holder consenting for the holder."""
        item = self.held_wheelchair()
        self.client.force_login(self.member)
        form = self.client.get(reverse("loans:create", args=[item.pk])).context["form"]
        assert list(form.fields) == ["start_date", "end_date"]

    def test_the_ask_page_names_the_item_being_asked_for(self):
        """Two date fields and a button say nothing about which item a member is standing in
        front of, and the page opens from the item rather than from a list."""
        item = self.held_wheelchair()
        self.client.force_login(self.member)
        body = self.client.get(reverse("loans:create", args=[item.pk])).content.decode()
        assert "<h1>Ask to borrow Folding wheelchair</h1>" in body
        assert "Ask for it" in body

    def test_a_successful_ask_lands_back_on_the_item(self):
        """The request is only worth making if the member can see it, and the item page is where
        the holds on an item are listed."""
        item = self.held_wheelchair()
        response = self.request(item)

        assert response.status_code == 302
        assert response["Location"] == reverse("items:detail", args=[item.pk])

    def test_the_member_is_told_who_was_asked(self):
        """The app initiates the exchange, so the page says the ask went to a named neighbor
        rather than into a queue. Read off the message rather than the HTML, because what the
        app promised is the sentence and not how the template escaped the apostrophe."""
        item = self.held_wheelchair()
        response = self.request(item, follow=True)

        assert "Asked April O'Neil for Folding wheelchair." in [str(m) for m in response.context["messages"]]

    def test_the_window_is_picked_from_a_calendar(self):
        """Typing a date by hand is the worst way to answer this question, so both boxes are the
        browser's own date control rather than text."""
        item = self.held_wheelchair()
        self.client.force_login(self.member)
        body = self.client.get(reverse("loans:create", args=[item.pk])).content.decode()
        assert body.count('type="date"') == 2

    def test_a_refused_submit_keeps_the_dates_on_the_page(self):
        """What a member just typed has to survive a refusal, and a date input shows an empty box
        unless the value handed back to it is YYYY-MM-DD. The refusal here is a missing date, so
        this says nothing about which other rules the window has."""
        item = self.held_wheelchair()
        body = self.request(item, end_date="").content.decode()
        assert f'value="{self.START}"' in body

    def test_the_dates_survive_a_chapter_running_another_locale(self):
        """A ``<input type="date">`` ignores a value its browser cannot read, and the locale a
        chapter runs is what decides what that value looks like: "20.12.2026" shows a member
        nothing where their date was."""
        item = self.held_wheelchair()
        with translation.override("de"):
            body = self.request(item, end_date="").content.decode()
        assert f'value="{self.START}"' in body
        assert "20.12.2026" not in body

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

    def test_a_retired_item_is_not_asked_for(self):
        """A member with a bookmark reaches the form for a thing the group voted out, so the
        refusal has to say it was voted out rather than claim nobody is holding it."""
        item = self.held_wheelchair()
        Item.objects.filter(pk=item.pk).update(retired=True)
        response = self.request(item)
        assert response.status_code == 200
        assert Loan.objects.count() == 0
        assert any("voted" in error for error in response.context["form"].non_field_errors())

    def test_a_broken_item_is_not_asked_for(self):
        """The reason to refuse this one is chaining: a neighbor who inherits a broken thing
        silently cannot use it, and the ask is where that gets caught today."""
        item = self.held_wheelchair()
        Item.objects.filter(pk=item.pk).update(needs_repair=True)
        response = self.request(item)
        assert response.status_code == 200
        assert Loan.objects.count() == 0
        assert any("needs repair" in error for error in response.context["form"].non_field_errors())

    def test_an_item_not_here_is_not_asked_for(self):
        """Held by somebody who moved away, so an accepted ask would end with two people agreeing
        to meet around a thing that is not in the neighborhood."""
        item = self.held_wheelchair()
        Item.objects.filter(pk=item.pk).update(in_circulation=False)
        response = self.request(item)
        assert response.status_code == 200
        assert Loan.objects.count() == 0
        assert any("not here to borrow" in error for error in response.context["form"].non_field_errors())

    def test_a_window_that_ends_before_it_starts_is_refused(self):
        """The end is the day the thing becomes visible to others,
        so a reversed pair would hide an item before it was ever lent."""
        item = self.held_wheelchair()
        response = self.request(item, start_date=self.END, end_date=self.START)
        assert response.status_code == 200
        assert Loan.objects.count() == 0
        assert any("ends before it starts" in error for error in response.context["form"].non_field_errors())

    def test_the_window_a_member_typed_is_the_window_recorded(self):
        """The dates a member asked for are the dates the row carries, since every availability
        rule downstream reads these two columns."""
        item = self.held_wheelchair()
        assert self.request(item).status_code == 302
        loan = Loan.objects.get(item=item)
        assert (loan.start_date, loan.end_date) == (self.START, self.END)
        assert loan.status == Loan.Statuses.REQUEST


class LoanAcceptTests(TestCase):
    """The link the holder answers.

    Nobody signs in to use it, so the token is the whole authorization and these tests ask what a
    stranger with a guessed link can do, and what a mail scanner that follows links can do.
    """

    @classmethod
    def setUpTestData(cls):
        cls.holder = User.objects.create(first_name="April", last_name="O'Neil", email="april@example.com")
        cls.member = User.objects.create(first_name="Casey", last_name="Jones", email="casey@example.com")
        cls.drill_type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.item = Item.objects.create(
            name="DeWalt cordless drill", item_type=cls.drill_type, current_holder=cls.holder
        )

    def ask(self, **overrides):
        """A request open for an answer today, which is the state the holder finds the link in."""
        today = timezone.localdate()
        data = {
            "item": self.item,
            "from_member": self.holder,
            "to_member": self.member,
            "start_date": today - timedelta(days=1),
            "end_date": today + timedelta(days=2),
        }
        data.update(overrides)
        return Loan.objects.create(**data)

    def link(self, loan):
        return reverse("loans:accept", args=[loan.answer_token()])

    def status(self, loan):
        """Read the row rather than the page, which is where the answer actually lives."""
        return Loan.objects.get(pk=loan.pk).status

    def test_the_link_opens_without_an_account(self):
        """The holder is a neighbor reading their mail, not a member of this site's session, and
        the link is what proves who they are."""
        loan = self.ask()
        response = self.client.get(self.link(loan))

        assert response.status_code == 200
        assert "Casey Jones" in response.content.decode()

    def test_the_page_shows_no_email_address(self):
        """The app introduces the two and stays on the thread. The page hands over a name and
        never an email address, which is why the mail exists."""
        loan = self.ask()
        body = self.client.get(self.link(loan)).content.decode()

        assert "casey@example.com" not in body
        assert "april@example.com" not in body

    def test_the_yes_page_offers_no_box(self):
        """A yes has nothing to explain, and a box here could only ever be thrown away, so the page
        that records consent carries one control and nothing else."""
        loan = self.ask()
        body = self.client.get(self.link(loan)).content.decode()

        assert 'name="decline_reason"' not in body

    def test_reading_the_link_does_not_answer_it(self):
        """A mail scanner follows every link in a message it delivers, and if opening the page
        recorded a yes then the scanner consented on the holder's behalf."""
        loan = self.ask()
        assert self.client.get(self.link(loan)).status_code == 200
        assert self.status(loan) == Loan.Statuses.REQUEST

    def test_saying_yes_records_the_hold(self):
        """The one write this page has, and the reason the flow exists."""
        loan = self.ask()
        assert self.client.post(self.link(loan), {}).status_code == 302
        assert self.status(loan) == Loan.Statuses.ACCEPTED

    def test_a_yes_lands_back_on_the_item(self):
        """The holder has nothing left to do here, and the item page is where the arrangement
        they just agreed to is visible."""
        loan = self.ask()
        response = self.client.post(self.link(loan), {})

        assert response["Location"] == reverse("items:detail", args=[self.item.pk])

    def test_the_holder_is_told_the_answer_was_recorded(self):
        """Silence after a click is indistinguishable from a broken button. Read off the message
        rather than the HTML, since what was promised is the sentence."""
        loan = self.ask()
        response = self.client.post(self.link(loan), {}, follow=True)

        assert "You said yes to lending DeWalt cordless drill." in [str(m) for m in response.context["messages"]]

    def test_a_forged_link_opens_nothing(self):
        """Somebody guessing at a token must not be able to consent for a holder, by reading the
        page or by posting to it."""
        loan = self.ask()
        token = loan.answer_token()
        forged = f"{token[:-1]}{'a' if token[-1] != 'a' else 'b'}"
        url = reverse("loans:accept", args=[forged])

        assert self.client.get(url).status_code == 404
        assert self.client.post(url, {}).status_code == 404
        assert self.status(loan) == Loan.Statuses.REQUEST

    def test_a_request_whose_dates_have_passed_cannot_be_answered(self):
        """A yes to dates already gone would be a hold nobody can honor, and the window closes
        without anyone having to notice it closed."""
        today = timezone.localdate()
        loan = self.ask(start_date=today - timedelta(days=9), end_date=today - timedelta(days=7))
        assert self.client.post(self.link(loan), {}).status_code == 302
        assert self.status(loan) == Loan.Statuses.REQUEST

    def test_a_closed_request_shows_why_and_offers_no_button(self):
        """A holder opening an old link deserves the reason rather than a button that cannot work,
        and the reason is the sentence the model already has."""
        loan = self.ask(status=Loan.Statuses.DECLINED)
        body = self.client.get(self.link(loan)).content.decode()

        assert "already answered this request for DeWalt cordless drill" in body
        assert 'type="submit"' not in body

    def test_a_late_click_does_not_reopen_a_hold_a_librarian_closed(self):
        """The row a holder answers may have moved on while the page sat open. Their click is
        theirs to make, while reopening a closed exchange is not."""
        loan = self.ask(status=Loan.Statuses.COMPLETE)
        assert self.client.post(self.link(loan), {}).status_code == 302
        assert self.status(loan) == Loan.Statuses.COMPLETE

    def test_a_post_without_the_form_token_is_refused(self):
        """Consent is the act this page performs, so a foreign page must not be able to make a
        holder's browser post a link they merely have open."""
        loan = self.ask()
        enforcing = Client(enforce_csrf_checks=True)

        assert enforcing.post(self.link(loan), {}).status_code == 403
        assert self.status(loan) == Loan.Statuses.REQUEST

    def test_the_button_is_submittable_by_a_real_browser(self):
        """The other half: the page has to hand a browser the token Django will demand, or the
        holder clicks Accept and is refused by the very middleware the last test relies on."""
        loan = self.ask()
        body = self.client.get(self.link(loan)).content.decode()

        assert 'name="csrfmiddlewaretoken"' in body


class LoanDeclineTests(TestCase):
    """This is the other half of the path a holder can take when answering
    a request to borrow an item, the case where they decline.

    This page is held to the same standard as the accept page by the same kinds of tests.
    """

    @classmethod
    def setUpTestData(cls):
        cls.holder = User.objects.create(first_name="April", last_name="O'Neil", email="april@example.com")
        cls.member = User.objects.create(first_name="Casey", last_name="Jones", email="casey@example.com")
        cls.drill_type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.item = Item.objects.create(
            name="DeWalt cordless drill", item_type=cls.drill_type, current_holder=cls.holder
        )

    def ask(self, **overrides):
        """A request open for an answer today, which is the state the holder finds the link in."""
        today = timezone.localdate()
        data = {
            "item": self.item,
            "from_member": self.holder,
            "to_member": self.member,
            "start_date": today - timedelta(days=1),
            "end_date": today + timedelta(days=2),
        }
        data.update(overrides)
        return Loan.objects.create(**data)

    def link(self, loan):
        return reverse("loans:decline", args=[loan.answer_token()])

    def row(self, loan):
        """Read the row rather than the page. The answer lives in these two columns."""
        return Loan.objects.get(pk=loan.pk)

    def test_the_link_opens_without_an_account(self):
        """The holder is a neighbor reading their mail, and the token is the whole proof of who
        they are."""
        loan = self.ask()
        response = self.client.get(self.link(loan))

        assert response.status_code == 200
        assert "Casey Jones" in response.content.decode()

    def test_the_page_shows_no_email_address(self):
        """The app introduces the two and stays on the thread, so this page hands over a name and
        never an email address."""
        loan = self.ask()
        body = self.client.get(self.link(loan)).content.decode()

        assert "casey@example.com" not in body
        assert "april@example.com" not in body

    def test_the_page_offers_a_box_and_a_button(self):
        """The reason is what the requester gets out of a no, so the box is on the page and not
        hidden behind a click."""
        loan = self.ask()
        body = self.client.get(self.link(loan)).content.decode()

        assert 'name="decline_reason"' in body
        assert 'type="submit"' in body

    def test_reading_the_link_does_not_decline_it(self):
        """A mail scanner follows every link in a message it delivers. If opening this page recorded
        a no, the scanner refused on the holder's behalf."""
        loan = self.ask()
        assert self.client.get(self.link(loan)).status_code == 200
        assert self.row(loan).status == Loan.Statuses.REQUEST

    def test_saying_no_records_the_refusal(self):
        """The one write this page has, and the only place ``dcln`` comes from outside the admin."""
        loan = self.ask()
        response = self.client.post(self.link(loan), {"decline_reason": "I need it that week."})

        assert response.status_code == 302
        assert self.row(loan).status == Loan.Statuses.DECLINED
        assert self.row(loan).decline_reason == "I need it that week."

    def test_the_post_cannot_choose_which_state_is_written(self):
        """One class answers both links, so the URL it was mounted at is the only thing allowed to
        decide the state. A post carrying somebody else's answer gets this page's answer anyway."""
        loan = self.ask()
        self.client.post(self.link(loan), {"status": "acpt", "decline_reason": "I need it that week."})

        assert self.row(loan).status == Loan.Statuses.DECLINED
        assert self.row(loan).decline_reason == "I need it that week."

    def test_a_no_needs_no_reason(self):
        """Saying no is the record the library needs."""
        loan = self.ask()
        assert self.client.post(self.link(loan), {}).status_code == 302
        assert self.row(loan).status == Loan.Statuses.DECLINED
        assert self.row(loan).decline_reason == ""

    def test_a_reason_too_long_for_the_column_is_refused_without_losing_it(self):
        """A rejected submission hands the user's words back rather than
        making somebody retype a sentence they already wrote."""
        loan = self.ask()
        words = "a" * 301
        response = self.client.post(self.link(loan), {"decline_reason": words})

        assert response.status_code == 200
        assert self.row(loan).status == Loan.Statuses.REQUEST
        assert words in response.content.decode()

    def test_a_no_lands_back_on_the_item(self):
        """Same landing as a yes: the item page is where the holder can see what the collection
        thinks the thing is doing now."""
        loan = self.ask()
        response = self.client.post(self.link(loan), {})

        assert response["Location"] == reverse("items:detail", args=[self.item.pk])

    def test_the_holder_is_told_the_no_was_recorded(self):
        """Silence after a click is indistinguishable from a broken button, and a holder who is not
        sure will click it again or write to the meeting."""
        loan = self.ask()
        response = self.client.post(self.link(loan), {}, follow=True)

        assert "You said no to lending DeWalt cordless drill." in [str(m) for m in response.context["messages"]]

    def test_a_declined_request_is_not_a_hold(self):
        """Refusing is the opposite of holding a thing, so the row must not be what keeps the item out
        of everyone else's sight."""
        loan = self.ask()
        self.client.post(self.link(loan), {})

        assert loan not in Loan.objects.holding_today()

    def test_a_forged_link_opens_nothing(self):
        """Somebody guessing at a token must not be able to refuse a request on a holder's behalf,
        by reading the page or by posting to it."""
        loan = self.ask()
        token = loan.answer_token()
        forged = f"{token[:-1]}{'a' if token[-1] != 'a' else 'b'}"
        url = reverse("loans:decline", args=[forged])

        assert self.client.get(url).status_code == 404
        assert self.client.post(url, {}).status_code == 404
        assert self.row(loan).status == Loan.Statuses.REQUEST

    def test_a_request_whose_dates_have_passed_cannot_be_declined(self):
        """A window already gone has put the item back in front of people by itself, so there is no
        decision left for this click to make."""
        today = timezone.localdate()
        loan = self.ask(start_date=today - timedelta(days=9), end_date=today - timedelta(days=7))
        assert self.client.post(self.link(loan), {}).status_code == 302
        assert self.row(loan).status == Loan.Statuses.REQUEST

    def test_a_closed_request_shows_why_and_offers_no_button(self):
        """A holder opening an old link deserves the reason rather than a button that cannot work."""
        loan = self.ask(status=Loan.Statuses.ACCEPTED)
        body = self.client.get(self.link(loan)).content.decode()

        assert "already answered this request for DeWalt cordless drill" in body
        assert 'type="submit"' not in body

    def test_a_late_click_does_not_decline_a_hold_a_librarian_closed(self):
        """The row may have moved on while the page sat open. Their click is theirs to make, while
        undoing an exchange a librarian closed is not."""
        loan = self.ask(status=Loan.Statuses.COMPLETE)
        assert self.client.post(self.link(loan), {}).status_code == 302
        assert self.row(loan).status == Loan.Statuses.COMPLETE

    def test_a_post_without_the_form_token_is_refused(self):
        """A foreign page must not be able to make a holder's browser
        post one for a link they merely have open."""
        loan = self.ask()
        enforcing = Client(enforce_csrf_checks=True)

        assert enforcing.post(self.link(loan), {}).status_code == 403
        assert self.row(loan).status == Loan.Statuses.REQUEST

    def test_the_button_is_submittable_by_a_real_browser(self):
        """The other half: the page has to hand a browser the token Django will demand, or the holder
        clicks Decline and is refused by the very middleware the last test relies on."""
        loan = self.ask()
        body = self.client.get(self.link(loan)).content.decode()

        assert 'name="csrfmiddlewaretoken"' in body


class LoanConfirmTests(TestCase):
    """Saying the handoff happened, from the item page inward.

    This button is the only thing that moves the catalog's answer to who has the thing now, so these
    ask what each pair of eyes is offered and what each is allowed to post.
    """

    @classmethod
    def setUpTestData(cls):
        cls.lender = User.objects.create(first_name="April", last_name="O'Neil", email="april@example.com")
        cls.borrower = User.objects.create(first_name="Casey", last_name="Jones", email="casey@example.com")
        cls.outsider = User.objects.create(first_name="Miwa", last_name="Fujii", email="miwa@example.com")
        cls.librarian = User.objects.create(
            first_name="Splinter", last_name="Yoshi", email="splinter@example.com", role=User.Roles.LIBRARIAN
        )
        cls.drill_type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.item = Item.objects.create(
            name="DeWalt cordless drill", item_type=cls.drill_type, current_holder=cls.lender
        )

    def hold(self, **overrides):
        """An accepted hold whose window covers today: April lent it and Casey has it."""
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

    def page(self, user=None):
        """The item page as this member sees it. No user means nobody signed in."""
        self.client.force_login(user) if user is not None else self.client.logout()
        return self.client.get(self.item.get_absolute_url())

    def posted(self, user, hold, follow=False):
        self.client.force_login(user)
        return self.client.post(reverse("loans:handoff", args=[hold.pk]), {}, follow=follow)

    def row(self, hold):
        """The row and the item, which are where a handoff is recorded."""
        return Loan.objects.get(pk=hold.pk), Item.objects.get(pk=self.item.pk)

    def test_the_member_the_item_came_to_is_offered_the_button(self):
        """The reason the button exists is for the borrower to confirm they received the item."""
        hold = self.hold()
        response = self.page(self.borrower)

        assert [h.pk for h in response.context["confirmable_holds"]] == [hold.pk]
        assert "We met, and I have it" in response.content.decode()

    def test_the_member_who_lent_it_is_offered_no_button(self):
        """The lender said their half of the exchange already, and a stranger knows nothing about it."""
        self.hold()
        for user in (self.lender, self.outsider):
            with self.subTest(member=user.first_name):
                response = self.page(user)
                assert list(response.context["confirmable_holds"]) == []
                assert "We met, and I have it" not in response.content.decode()

    def test_confirming_records_the_move_and_says_so(self):
        """One POST writes who has the item and when it moved, and the member is told what the
        catalog now says."""
        hold = self.hold()
        response = self.posted(self.borrower, hold, follow=True)

        row, item = self.row(hold)
        assert row.exchanged is True
        assert item.current_holder == self.borrower
        assert item.last_exchanged is not None
        said = [str(m) for m in response.context["messages"]]
        assert "You said DeWalt cordless drill reached you, and the catalog names you as holding it." in said

    def test_a_librarians_confirm_names_the_member_who_received_it(self):
        """A librarian recording the move does not claim the borrower said it. The catalog names the
        borrower as the holder and the message says who it reached."""
        hold = self.hold()
        response = self.posted(self.librarian, hold, follow=True)

        _, item = self.row(hold)
        assert item.current_holder == self.borrower
        said = [str(m) for m in response.context["messages"]]
        assert "Recorded that DeWalt cordless drill reached Casey Jones." in said

    def test_a_librarian_is_offered_the_button_after_the_window_has_passed(self):
        """The row that needs fixing has to be on the page for the one person who can fix it."""
        today = timezone.localdate()
        hold = self.hold(start_date=today - timedelta(days=9), end_date=today - timedelta(days=7))
        response = self.page(self.librarian)

        assert [h.pk for h in response.context["confirmable_holds"]] == [hold.pk]
        assert "Record the handoff" in response.content.decode()

    def test_the_member_who_lent_it_cannot_confirm_by_post(self):
        """Not showing the lender the button is not the protection. Posting the URL directly has to
        be refused."""
        hold = self.hold()
        assert self.posted(self.lender, hold).status_code == 403

        row, item = self.row(hold)
        assert row.exchanged is False
        assert item.current_holder == self.lender

    def test_an_anonymous_post_records_nothing(self):
        """A handoff is recorded by a named member, so a click from nobody is turned away to sign in."""
        hold = self.hold()
        self.client.logout()
        assert self.client.post(reverse("loans:handoff", args=[hold.pk]), {}).status_code == 302

        row, item = self.row(hold)
        assert row.exchanged is False
        assert item.current_holder == self.lender

    def test_a_second_click_leaves_the_first_record_alone(self):
        """The first word sets when the item moved, and a later click leaves that record alone."""
        hold = self.hold()
        self.posted(self.borrower, hold)
        _, item = self.row(hold)
        first = item.last_exchanged

        assert self.posted(self.borrower, hold).status_code == 403
        _, item = self.row(hold)
        assert item.last_exchanged == first

    def test_the_next_ask_goes_to_the_member_who_received_the_item(self):
        """The catalog names whoever the last handoff reached, so the next member's email goes to
        them rather than to the member who lent it first."""
        hold = self.hold()
        self.posted(self.borrower, hold)
        today = timezone.localdate()
        self.client.force_login(self.outsider)
        self.client.post(
            reverse("loans:create", args=[self.item.pk]),
            {"start_date": today, "end_date": today + timedelta(days=2)},
        )

        assert Loan.objects.order_by("pk").last().from_member == self.borrower
        assert mail.outbox[-1].to == [self.borrower.email]


class LoanCompleteTests(TestCase):
    """Saying a hold is over, from the item page inward.

    The button is the word of the member who has the thing, and it is the only way a finished exchange
    reaches the catalog before its dates run out. Who may say it is the interesting half, so these ask
    what each pair of eyes is offered and what each of them is allowed to post.
    """

    @classmethod
    def setUpTestData(cls):
        cls.lender = User.objects.create(first_name="April", last_name="O'Neil", email="april@example.com")
        cls.borrower = User.objects.create(first_name="Casey", last_name="Jones", email="casey@example.com")
        cls.member = User.objects.create(first_name="Miwa", last_name="Fujii", email="miwa@example.com")
        cls.librarian = User.objects.create(
            first_name="Splinter", last_name="Yoshi", email="splinter@example.com", role=User.Roles.LIBRARIAN
        )
        cls.drill_type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.item = Item.objects.create(
            name="DeWalt cordless drill", item_type=cls.drill_type, current_holder=cls.lender
        )

    def hold(self, **overrides):
        """A hold whose window covers today: April lent it and Casey has it. The state the button
        appears in."""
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

    def page(self, user=None):
        """The item page as this member sees it. No user means nobody signed in."""
        self.client.force_login(user) if user is not None else self.client.logout()
        return self.client.get(self.item.get_absolute_url())

    def posted(self, user, hold):
        self.client.force_login(user)
        return self.client.post(reverse("loans:complete", args=[hold.pk]), {})

    def row(self, hold):
        """Read the row rather than the page, which is where the answer actually lives."""
        return Loan.objects.get(pk=hold.pk)

    def test_the_member_holding_it_is_offered_the_button(self):
        """They are the one who knows they are done, which is the reason the button exists."""
        hold = self.hold()
        response = self.page(self.borrower)

        assert [h.pk for h in response.context["closable_holds"]] == [hold.pk]
        body = response.content.decode()
        assert "I'm done with it" in body
        # The chrome's logout form carries a csrf token too, so the claim has to be about this form.
        form = re.search(rf'<form method="post" action="/loans/{hold.pk}/complete/">.*?</form>', body, re.S).group()
        assert 'name="csrfmiddlewaretoken"' in form

    def test_the_member_who_lent_it_is_offered_no_button(self):
        """The lender's half of the exchange is over, and the thing has moved on."""
        self.hold()
        response = self.page(self.lender)

        assert list(response.context["closable_holds"]) == []
        assert "I'm done with it" not in response.content.decode()

    def test_a_librarian_is_offered_it_and_not_told_they_are_holding_it(self):
        """Closing a hold nobody closed is the stewardship write a non-admin librarian lacks, and the
        button they press says closing, because they are not the one who is done with it."""
        hold = self.hold()
        response = self.page(self.librarian)

        assert [h.pk for h in response.context["closable_holds"]] == [hold.pk]
        body = response.content.decode()
        assert "Close this hold" in body
        assert "I'm done with it" not in body

    def test_a_stranger_sees_no_button_and_posting_needs_an_account(self):
        """The item page is public, so the button has to be the part that isn't."""
        hold = self.hold()

        assert list(self.page().context["closable_holds"]) == []
        assert self.client.post(reverse("loans:complete", args=[hold.pk]), {}).status_code == 302
        assert self.row(hold).status == Loan.Statuses.ACCEPTED

    def test_saying_you_are_done_closes_the_hold_and_frees_the_item(self):
        """The row stops being a hold and the catalog stops counting it as one."""
        hold = self.hold()
        self.client.force_login(self.borrower)
        response = self.client.post(reverse("loans:complete", args=[hold.pk]), {}, follow=True)

        assert self.row(hold).status == Loan.Statuses.COMPLETE
        assert self.item.loans.holding_today().count() == 0
        assert self.item.get_availability_status() == Item.Availability.AVAILABLE
        said = [str(m) for m in response.context["messages"]]
        assert "You said you were done with DeWalt cordless drill, and it is available again." in said

    def test_a_librarians_close_says_who_closed_it(self):
        """The holder did not say they were done, and a message claiming they did would leave the
        librarian reading a lie about a neighbour."""
        hold = self.hold()
        self.client.force_login(self.librarian)
        response = self.client.post(reverse("loans:complete", args=[hold.pk]), {}, follow=True)

        assert self.row(hold).status == Loan.Statuses.COMPLETE
        said = [str(m) for m in response.context["messages"]]
        assert "Closed the hold on DeWalt cordless drill, and it is available again." in said

    def test_the_dates_two_people_agreed_survive_the_close(self):
        """The window is what the holder said yes to. Shortening it to today would free the item the
        same way and leave a librarian no way to tell an early handback from a window that ran out."""
        hold = self.hold()
        self.posted(self.borrower, hold)
        row = self.row(hold)

        assert (row.start_date, row.end_date) == (hold.start_date, hold.end_date)

    def test_neither_the_lender_nor_an_outsider_can_close_it(self):
        """The button not appearing is not the protection. This is, for the pair of members who have
        the clearest reason to want the row closed and no say in it."""
        hold = self.hold()

        assert self.posted(self.lender, hold).status_code == 403
        assert self.posted(self.member, hold).status_code == 403
        assert self.row(hold).status == Loan.Statuses.ACCEPTED

    def test_a_holder_closes_their_own_hold_and_not_another_members(self):
        """Two neighbours can be holding the same thing on the catalog's books, back to back. Each
        button is its own row's, or one member's done becomes another's."""
        own = self.hold()
        others = self.hold(to_member=self.member)

        assert self.posted(self.borrower, own).status_code == 302
        assert self.posted(self.borrower, others).status_code == 403
        assert self.row(own).status == Loan.Statuses.COMPLETE
        assert self.row(others).status == Loan.Statuses.ACCEPTED

    def test_a_window_not_covering_today_is_nothing_to_close(self):
        """A hold that has not started cannot be finished, and one that ran out has already put the item
        back in front of people by itself."""
        today = timezone.localdate()
        later = self.hold(start_date=today + timedelta(days=3), end_date=today + timedelta(days=6))
        past = self.hold(start_date=today - timedelta(days=9), end_date=today - timedelta(days=7))

        assert list(self.page(self.borrower).context["closable_holds"]) == []
        assert self.posted(self.borrower, later).status_code == 403
        assert self.posted(self.borrower, past).status_code == 403
        assert self.row(later).status == Loan.Statuses.ACCEPTED
        assert self.row(past).status == Loan.Statuses.ACCEPTED

    def test_an_unanswered_ask_is_nothing_to_close(self):
        """Nobody agreed to those dates, so there is no hold here to end. Completing it would be the
        squat's shape wearing this button's clothes."""
        ask = self.hold(status=Loan.Statuses.REQUEST)

        assert list(self.page(self.borrower).context["closable_holds"]) == []
        assert self.posted(self.borrower, ask).status_code == 403
        assert self.row(ask).status == Loan.Statuses.REQUEST

    def test_the_button_closes_the_hold_it_names_when_two_cover_today(self):
        """With two holds covering today the page offers two buttons, so the click closes the row in the
        URL rather than whichever the query hands back first."""
        first = self.hold()
        second = self.hold(to_member=self.member)

        self.client.force_login(self.librarian)
        assert [h.pk for h in self.client.get(self.item.get_absolute_url()).context["closable_holds"]] == [
            first.pk,
            second.pk,
        ]
        assert self.client.post(reverse("loans:complete", args=[second.pk]), {}).status_code == 302
        assert self.row(second).status == Loan.Statuses.COMPLETE
        assert self.row(first).status == Loan.Statuses.ACCEPTED
        assert list(self.item.loans.holding_today()) == [first]


class MyHeldItemsTests(TestCase):
    """The member's own custody page: what the catalog names them as holding."""

    @classmethod
    def setUpTestData(cls):
        cls.keeper = User.objects.create(first_name="April", last_name="O'Neil", email="april@example.com")
        cls.other = User.objects.create(first_name="Casey", last_name="Jones", email="casey@example.com")
        cls.librarian = User.objects.create(
            first_name="Splinter", last_name="Yoshi", email="splinter@example.com", role=User.Roles.LIBRARIAN
        )
        cls.drill_type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.mine = Item.objects.create(
            name="DeWalt cordless drill", item_type=cls.drill_type, current_holder=cls.keeper
        )
        cls.theirs = Item.objects.create(name="Milwaukee level", item_type=cls.drill_type, current_holder=cls.other)
        cls.library_held = Item.objects.create(
            name="Bosch rotation laser", item_type=cls.drill_type, current_holder=cls.librarian
        )

    def body(self, user=None):
        """The page as this member sees it. No user means nobody signed in."""
        if user is not None:
            self.client.force_login(user)
        else:
            self.client.logout()
        return self.client.get(reverse("loans:held")).content.decode()

    def test_the_page_lists_only_the_items_that_name_you(self):
        page = self.body(self.keeper)
        assert "DeWalt cordless drill" in page
        assert "Milwaukee level" not in page

    def test_a_librarian_gets_their_own_list(self):
        page = self.body(self.librarian)
        assert "Bosch rotation laser" in page
        assert "DeWalt cordless drill" not in page

    def test_the_page_wants_a_member(self):
        response = self.client.get(reverse("loans:held"))
        assert response.status_code == 302
        assert "/accounts/login/" in response.headers["Location"]

    def test_a_recorded_arrival_says_when(self):
        self.mine.last_exchanged = timezone.now()
        self.mine.save(update_fields=["last_exchanged"])
        assert "with you since" in self.body(self.keeper)

    def test_an_unrecorded_arrival_admits_it(self):
        assert "no record of when it reached you" in self.body(self.keeper)

    def test_a_retired_item_still_shows_where_it_sits(self):
        self.mine.retired = True
        self.mine.save(update_fields=["retired"])
        assert "DeWalt cordless drill" in self.body(self.keeper)


class LoanQueueTests(TestCase):
    """The librarian's list of asks nobody has answered."""

    @classmethod
    def setUpTestData(cls):
        cls.lender = User.objects.create(first_name="April", last_name="O'Neil", email="april@example.com")
        cls.requester = User.objects.create(first_name="Casey", last_name="Jones", email="casey@example.com")
        cls.member = User.objects.create(first_name="Miwa", last_name="Fujii", email="miwa@example.com")
        cls.librarian = User.objects.create(
            first_name="Splinter", last_name="Yoshi", email="splinter@example.com", role=User.Roles.LIBRARIAN
        )
        item_type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.items = {}
        for pk, name in {
            "old": "DeWalt cordless drill",
            "new": "Milwaukee level",
            "answered": "Bosch rotation laser",
            "declined": "Stanley staple gun",
            "done": "Ryobi impact driver",
        }.items():
            cls.items[pk] = Item.objects.create(name=name, item_type=item_type, current_holder=cls.lender)

        def ask(which, start, end, status=Loan.Statuses.REQUEST):
            return Loan.objects.create(
                item=cls.items[which],
                from_member=cls.lender,
                to_member=cls.requester,
                start_date=start,
                end_date=end,
                status=status,
            )

        ask("old", date(2026, 12, 5), date(2026, 12, 7))
        ask("new", date(2026, 12, 20), date(2026, 12, 22))
        ask("answered", date(2026, 12, 10), date(2026, 12, 12), Loan.Statuses.ACCEPTED)
        ask("declined", date(2026, 12, 11), date(2026, 12, 13), Loan.Statuses.DECLINED)
        ask("done", date(2026, 12, 1), date(2026, 12, 3), Loan.Statuses.COMPLETE)

    def body(self, user):
        self.client.force_login(user)
        return self.client.get(reverse("loans:queue")).content.decode()

    def test_a_librarian_sees_who_asked_whom_for_what(self):
        page = self.body(self.librarian)
        assert "DeWalt cordless drill" in page
        assert "Casey Jones" in page
        assert "April" in page

    def test_answered_rows_are_not_in_the_queue(self):
        page = self.body(self.librarian)
        for name in ("Bosch rotation laser", "Stanley staple gun", "Ryobi impact driver"):
            assert name not in page

    def test_the_oldest_window_comes_first(self):
        page = self.body(self.librarian)
        assert page.index("DeWalt cordless drill") < page.index("Milwaukee level")

    def test_a_signed_in_member_is_refused(self):
        self.client.force_login(self.member)
        assert self.client.get(reverse("loans:queue")).status_code == 403

    def test_a_stranger_is_sent_to_sign_in(self):
        response = self.client.get(reverse("loans:queue"))
        assert response.status_code == 302
        assert "/accounts/login/" in response.headers["Location"]


class LoanActiveTests(TestCase):
    """The librarian's list of what the library has out right now."""

    @classmethod
    def setUpTestData(cls):
        cls.lender = User.objects.create(first_name="April", last_name="O'Neil", email="april@example.com")
        cls.borrower = User.objects.create(first_name="Casey", last_name="Jones", email="casey@example.com")
        cls.member = User.objects.create(first_name="Miwa", last_name="Fujii", email="miwa@example.com")
        cls.librarian = User.objects.create(
            first_name="Splinter", last_name="Yoshi", email="splinter@example.com", role=User.Roles.LIBRARIAN
        )
        item_type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.items = {}
        for key, name in {
            "out": "Cordless drill",
            "soonest": "Digital level",
            "future": "Steam wand",
            "expired": "Extension cord",
            "asked": "Folding table",
            "done": "Pressure washer",
        }.items():
            cls.items[key] = Item.objects.create(name=name, item_type=item_type, current_holder=cls.lender)

        today = timezone.localdate()

        def hold(which, start, end, status=Loan.Statuses.ACCEPTED):
            return Loan.objects.create(
                item=cls.items[which],
                from_member=cls.lender,
                to_member=cls.borrower,
                start_date=start,
                end_date=end,
                status=status,
            )

        hold("out", today - timedelta(days=1), today + timedelta(days=2))
        hold("soonest", today - timedelta(days=1), today)
        hold("future", today + timedelta(days=1), today + timedelta(days=3))
        hold("expired", today - timedelta(days=4), today - timedelta(days=2))
        hold("asked", today - timedelta(days=1), today + timedelta(days=2), Loan.Statuses.REQUEST)
        hold("done", today - timedelta(days=1), today + timedelta(days=2), Loan.Statuses.COMPLETE)

    def body(self):
        self.client.force_login(self.librarian)
        return self.client.get(reverse("loans:active")).content.decode()

    def test_a_librarian_sees_what_is_out_and_when_it_comes_back(self):
        # Guards against: the page lists items without naming whose hold it is or when it ends.
        page = self.body()
        assert "Cordless drill" in page
        assert "Casey Jones" in page
        assert date_format(timezone.localdate() + timedelta(days=2)) in page

    def test_only_holds_whose_window_covers_today_are_listed(self):
        # Guards against: the page lists a window nobody has started, one that has passed, an ask
        # nobody answered, or a hold somebody has already closed.
        page = self.body()
        for name in ("Steam wand", "Extension cord", "Folding table", "Pressure washer"):
            assert name not in page

    def test_the_soonest_return_comes_first(self):
        # Guards against: the list keeps the model's ordering, so the meeting cannot see what is
        # due first.
        page = self.body()
        assert page.index("Digital level") < page.index("Cordless drill")

    def test_a_signed_in_member_is_refused(self):
        # Guards against: the collection's holds read as one member's own page.
        self.client.force_login(self.member)
        assert self.client.get(reverse("loans:active")).status_code == 403

    def test_a_stranger_is_sent_to_sign_in(self):
        # Guards against: the page reads to the world without an account.
        response = self.client.get(reverse("loans:active"))
        assert response.status_code == 302
        assert "/accounts/login/" in response.headers["Location"]


class AnswererMismatchTests(TestCase):
    """The answer pages say when the signed-in visitor is not the member the link is addressed to.

    The link authenticates by token, so a partner or family member may legitimately answer the
    holder's mail. Nothing here blocks that. What these tests pin is that the page and the
    message both name the member the answer is recorded for."""

    @classmethod
    def setUpTestData(cls):
        cls.holder = User.objects.create(first_name="Donatello", last_name="Hamato", email="don@example.com")
        cls.requester = User.objects.create(first_name="Casey", last_name="Jones", email="casey@example.com")
        cls.visitor = User.objects.create(first_name="Miwa", last_name="Fujii", email="miwa@example.com")
        cls.drill_type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.item = Item.objects.create(
            name="DeWalt cordless drill", item_type=cls.drill_type, current_holder=cls.holder
        )

    def ask(self):
        today = timezone.localdate()
        return Loan.objects.create(
            item=self.item,
            from_member=self.holder,
            to_member=self.requester,
            start_date=today - timedelta(days=1),
            end_date=today + timedelta(days=2),
        )

    def page(self, user, url):
        if user is not None:
            self.client.force_login(user)
        else:
            self.client.logout()
        return self.client.get(url).content.decode()

    def messages(self):
        response = self.client.get(reverse("items:detail", args=[self.item.pk]))
        return [str(m) for m in response.context["messages"]]

    def test_a_signed_in_stranger_is_told_who_the_answer_is_recorded_for(self):
        loan = self.ask()
        page = self.page(self.visitor, reverse("loans:accept", args=[loan.answer_token()]))
        assert "signed in as Miwa Fujii" in page
        assert "Donatello Hamato" in page

    def test_the_holder_is_never_told_they_are_not_the_holder(self):
        loan = self.ask()
        assert "signed in as" not in self.page(self.holder, reverse("loans:accept", args=[loan.answer_token()]))

    def test_an_answerer_with_no_account_sees_the_plain_page(self):
        loan = self.ask()
        assert "signed in as" not in self.page(None, reverse("loans:accept", args=[loan.answer_token()]))

    def test_the_decline_page_carries_the_same_line(self):
        loan = self.ask()
        page = self.page(self.visitor, reverse("loans:decline", args=[loan.answer_token()]))
        assert "signed in as Miwa Fujii" in page

    def test_a_stranger_s_yes_is_recorded_as_the_holder_s(self):
        loan = self.ask()
        self.client.force_login(self.visitor)
        self.client.post(reverse("loans:accept", args=[loan.answer_token()]), {})

        assert Loan.objects.get(pk=loan.pk).status == Loan.Statuses.ACCEPTED
        assert "Recorded Donatello Hamato's yes to lending DeWalt cordless drill." in self.messages()

    def test_the_holder_s_own_yes_still_says_you(self):
        loan = self.ask()
        self.client.force_login(self.holder)
        self.client.post(reverse("loans:accept", args=[loan.answer_token()]), {})

        assert Loan.objects.get(pk=loan.pk).status == Loan.Statuses.ACCEPTED
        assert "You said yes to lending DeWalt cordless drill." in self.messages()

    def test_a_stranger_s_no_is_recorded_as_the_holder_s(self):
        loan = self.ask()
        self.client.force_login(self.visitor)
        self.client.post(reverse("loans:decline", args=[loan.answer_token()]), {})

        assert Loan.objects.get(pk=loan.pk).status == Loan.Statuses.DECLINED
        assert "Recorded Donatello Hamato's no to lending DeWalt cordless drill." in self.messages()
