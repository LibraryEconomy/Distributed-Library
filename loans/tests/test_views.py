"""Tests for asking to borrow something.

The request page is the one place that reads an item's holder, so every branch of the ask is
covered here: an item somebody is holding and could lend, and all of the reasons an ask
would go nowhere.
"""

from datetime import date

from django.test import TestCase
from django.urls import reverse
from django.utils import translation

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

    def test_any_member_may_ask_for_any_item(self):
        """Whose turn it is to hold a thing is not the ask page's question, so the only gate is
        signing in."""
        item = self.held_wheelchair()
        assert self.request(item).status_code == 302
        assert Loan.objects.get(item=item).to_member == self.member

    def test_the_form_offers_the_window_and_nothing_else(self):
        """``status``, ``exchanged`` and the dates a hold owns are not on this form. A field on a
        form implies it does something, and a member setting their own ``acpt`` would be the
        holder consenting for the holder."""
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
