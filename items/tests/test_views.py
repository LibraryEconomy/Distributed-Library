"""Tests for the catalog pages members see.

Views tests say what a member reads, which is the only place a status code leaking into prose,
or a librarian's note reaching a stranger, would actually be noticed.
"""

from datetime import timedelta

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

from items.models import Item, ItemType
from loans.models import Loan
from users.models import User


class ItemDetailTests(TestCase):
    """The item page, and what a member is allowed to see on it."""

    @classmethod
    def setUpTestData(cls):
        holder = User.objects.create(first_name="Raphael", last_name="Hamato", email="raphael@example.com")
        cls.bottomliner = User.objects.create(first_name="Donatello", last_name="Hamato", email="donatello@example.com")
        cls.item = Item.objects.create(
            name="DeWalt cordless drill",
            item_type=ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS),
            current_holder=holder,
            bottomliner=cls.bottomliner,
            description="Cordless drill with two batteries and a charger.",
            notes="Often borrowed alongside the digital level.",
            last_exchanged=timezone.now() - timedelta(days=5),
        )

    def body(self, item=None):
        response = self.client.get((item or self.item).get_absolute_url())
        assert response.status_code == 200
        return response.content.decode()

    def member_body(self, item=None):
        """The same page as a member, since the three lines gated on signing in need the
        control that a stranger's page cannot give them."""
        self.client.force_login(
            User.objects.create_user("michelangelo@example.com", first_name="Michelangelo", last_name="Hamato")
        )
        return self.body(item)

    def librarian_body(self, item=None):
        """The same page as stewardship, the only audience ``notes`` is written for."""
        self.client.force_login(
            User.objects.create_user(
                "splinter@example.com", first_name="Splinter", last_name="Yoshi", role=User.Roles.LIBRARIAN
            )
        )
        return self.body(item)

    def ask(self, status, start, end):
        """A request on the page's own item, in the state a test needs."""
        return Loan.objects.create(
            item=self.item,
            from_member=self.item.current_holder,
            to_member=self.bottomliner,
            start_date=start,
            end_date=end,
            status=status,
        )

    def test_availability_is_a_word(self):
        """This ensures that the raw status code isn't shown."""
        assert "Availability:" in self.body()
        assert "Available" in self.body()

    def test_librarian_notes_are_a_librarian_line(self):
        """``notes`` is what a librarian would otherwise say out loud at a meeting: useful to the
        person who handles the thing next, useless or worse to a stranger. The librarian assertion
        is the control that makes the two absences a gate rather than a template that stopped
        printing the field."""
        note = "Often borrowed alongside"
        assert note not in self.body()
        assert note not in self.member_body()
        assert note in self.librarian_body()

    def test_an_empty_note_gives_a_librarian_nothing_to_read(self):
        """``notes`` is blank by default, and a bold label with nothing after it is the defect the
        custodian lines already pin."""
        bare = Item.objects.create(
            name="Unlabeled thing",
            item_type=ItemType.objects.create(name="Gadget", category=ItemType.Categories.ELECTRONICS),
        )
        assert "Librarian note:" not in self.librarian_body(bare)

    def test_the_holder_is_not_named_to_a_stranger(self):
        """Holding something for the library is not what the public page is for; the availability
        line beside it is."""
        body = self.body()
        assert "Raphael" not in body
        assert "raphael@example.com" not in body

    def test_a_member_sees_who_holds_it(self):
        """The control for the test above: a member does see the line, so a stranger not seeing it
        is the gate rather than a row that stopped rendering."""
        assert "Raphael" in self.member_body()

    def test_the_description_reaches_the_page(self):
        """What the thing is, in the librarian's own words: the field a member decides on, so it
        cannot be the one the page leaves out."""
        assert "two batteries and a charger" in self.body()

    def test_the_page_says_what_kind_of_item_it_is(self):
        """Both halves of the type arrive from ``ItemType.__str__``: what it is, and which category
        the library files it under. The item's own name is lowercase, so this string can only be
        the type rendering."""
        assert "Drill (Building/Power tools)" in self.body()

    def test_a_member_sees_whose_home_the_item_keeps(self):
        """Whom to bring it back to, and whom to ask about the thing itself: the bottomliner is
        the one most likely to know its quirks."""
        assert "Donatello" in self.member_body()

    def test_the_bottomliner_is_not_named_to_a_stranger(self):
        """A member-only line, like the holder's. The control above is what makes this a gate
        rather than an absence."""
        assert "Donatello" not in self.body()
        assert "donatello@example.com" not in self.body()

    def test_the_last_exchange_is_a_date_a_member_can_read(self):
        """Recent means popular, which is the reason to show it, so the relative form is the
        point rather than the timestamp."""
        # humanize separates the number from the unit with a non-breaking space, which str.split
        # treats as whitespace and collapses.
        body = " ".join(self.member_body().split())
        assert "5 days ago" in body

    def test_no_last_exchange_line_before_anything_was_exchanged(self):
        """Nothing writes the column yet, so an item nobody has taken must say nothing rather
        than render an empty label or an epoch date."""
        Item.objects.filter(pk=self.item.pk).update(last_exchanged=None)
        assert "Last exchanged" not in self.member_body()

    def test_an_item_with_neither_custodian_says_so_twice(self):
        """An item can legally have no holder and no bottomliner, which is where an imported thing
        sits until somebody claims it. A blank after a colon reads like a broken page."""
        item = Item.objects.create(
            name="Folding table", item_type=ItemType.objects.create(name="Table", category=ItemType.Categories.CAMPING)
        )
        self.client.force_login(User.objects.create_user("casey@example.com", first_name="Casey", last_name="Jones"))
        body = self.client.get(item.get_absolute_url()).content.decode()
        assert body.count("nobody yet") == 2, "one per custodian line, or a blank is passing for an answer"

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

    def test_only_the_agreed_windows_are_listed(self):
        """An accepted hold is a promise somebody made, so its dates belong on the page.
        But listing dates for unanswered requests would tell the next member to hold
        off unnecessarily."""
        today = timezone.localdate()
        agreed = (today + timedelta(days=6), today + timedelta(days=8))
        pending = (today + timedelta(days=10), today + timedelta(days=12))
        refused = (today + timedelta(days=14), today + timedelta(days=16))
        self.ask(Loan.Statuses.ACCEPTED, *agreed)
        self.ask(Loan.Statuses.REQUEST, *pending)
        self.ask(Loan.Statuses.DECLINED, *refused)
        body = self.body()
        assert f"{date_format(agreed[0])} til {date_format(agreed[1])}" in body
        assert f"{date_format(pending[0])} til {date_format(pending[1])}" not in body
        assert f"{date_format(refused[0])} til {date_format(refused[1])}" not in body

    def test_a_window_that_has_passed_stops_being_listed(self):
        """A date already in the past cannot answer the question this page is for, which is whether
        the item can be borrowed next. Nobody has to close a hold for its dates to leave the page."""
        today = timezone.localdate()
        passed = (today - timedelta(days=4), today - timedelta(days=2))
        until_today = (today - timedelta(days=3), today)
        self.ask(Loan.Statuses.ACCEPTED, *passed)
        self.ask(Loan.Statuses.ACCEPTED, *until_today)
        body = self.body()
        assert f"{date_format(passed[0])} til {date_format(passed[1])}" not in body
        # Ending today still counts: the item is out right now, which is the fact a member needs.
        assert f"{date_format(until_today[0])} til {date_format(until_today[1])}" in body

    def test_the_asking_link_appears_only_when_an_ask_could_be_answered(self):
        """The link is the page's only way in, so a thing nobody holds or the group voted out
        offers nothing rather than a form that would turn the member away."""
        assert "Ask to borrow this" in self.body()
        Item.objects.filter(pk=self.item.pk).update(retired=True)
        assert "Ask to borrow this" not in self.body(item=Item.objects.get(pk=self.item.pk))
        Item.objects.filter(pk=self.item.pk).update(retired=False, current_holder=None)
        assert "Ask to borrow this" not in self.body(item=Item.objects.get(pk=self.item.pk))

    def test_the_holder_is_offered_no_asking_link(self):
        """The link is where an ask begins, and an ask from the member the catalog names records a
        handoff to nobody. Every other pair of eyes gets the link, which is what makes this an
        exception rather than an absence."""
        self.client.force_login(self.item.current_holder)
        assert "Ask to borrow this" not in self.body()

    def test_an_item_that_cannot_be_borrowed_offers_no_link(self):
        """The page still offers a reason for why an item can't be borrowed, whether it is
        broken or carried off by someone who moved. The option to ask for it no longer exists."""
        Item.objects.filter(pk=self.item.pk).update(needs_repair=True)
        broken = self.body(item=Item.objects.get(pk=self.item.pk))
        assert "Ask to borrow this" not in broken
        assert "needs repair" in broken
        Item.objects.filter(pk=self.item.pk).update(needs_repair=False, in_circulation=False)
        absent = self.body(item=Item.objects.get(pk=self.item.pk))
        assert "Ask to borrow this" not in absent
        assert "out of circulation" in absent


class LandingPageTests(TestCase):
    """Where the app opens, from every way in.

    The catalog is the landing page until there is something on the domain to say instead, so what
    these pin is that the four doors agree rather than each landing wherever it was last pointed.
    """

    MEMBER = "michelangelo@example.com"
    PASSWORD = "pizza-dudes-got-thirty-seconds"

    @classmethod
    def setUpTestData(cls):
        cls.tool = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.item = Item.objects.create(name="Cordless drill", item_type=cls.tool)
        cls.member = User.objects.create_user(
            cls.MEMBER, first_name="Michelangelo", last_name="Hamato", password=cls.PASSWORD
        )

    def test_the_domain_opens_on_the_collection(self):
        """Somebody typing the site's URL, or visiting a link printed on a flyer, should not
        land on a 404, and should end up looking at the things the library has."""
        response = self.client.get("/")
        assert response.status_code == 302
        assert response["Location"] == "/items/", "the collection's own URL, not just its name"
        assert "Cordless drill" in self.client.get("/", follow=True).content.decode()

    def test_signing_in_lands_on_the_collection(self):
        """The first thing after a member proves who they are should be the thing they came for."""
        response = self.client.post(reverse("login"), {"username": self.MEMBER, "password": self.PASSWORD})
        assert response.status_code == 302
        assert response["Location"] == reverse("items:inventory")

    def test_signing_out_lands_on_the_collection(self):
        """Leaving is the other half, and the page behind it is public, so there is nowhere else
        for it to go that is not the collection."""
        self.client.force_login(self.member)
        response = self.client.post(reverse("logout"))
        assert response.status_code == 302
        assert response["Location"] == reverse("items:inventory")


class CatalogListTests(TestCase):
    """The page a newcomer judges the whole library by."""

    @classmethod
    def setUpTestData(cls):
        cls.tool = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        mixer = ItemType.objects.create(name="Stand mixer", category=ItemType.Categories.KITCHEN)
        chair = ItemType.objects.create(name="Folding wheelchair", category=ItemType.Categories.MEDICAL)
        Item.objects.create(name="Cordless drill", item_type=cls.tool)
        Item.objects.create(name="Broken curling iron", item_type=cls.tool, retired=True)
        Item.objects.create(name="Stand mixer", item_type=mixer, needs_repair=True)
        Item.objects.create(name="Folding wheelchair", item_type=chair, in_circulation=False)
        cls.holder = User.objects.create_user("april@example.com", first_name="April", last_name="O'Neil")
        cls.borrower = User.objects.create_user("casey@example.com", first_name="Casey", last_name="Jones")

    def body(self, **query):
        response = self.client.get(reverse("items:inventory"), query)
        assert response.status_code == 200
        return response.content.decode()

    def test_an_item_that_is_out_says_when_it_is_back(self):
        """Make sure that members see when a loan is ending in plain English, rather than a datetime object."""
        end = timezone.localdate() + timedelta(days=3)
        Loan.objects.create(
            item=Item.objects.get(name="Cordless drill"),
            from_member=self.holder,
            to_member=self.borrower,
            start_date=timezone.localdate(),
            end_date=end,
            status=Loan.Statuses.ACCEPTED,
        )
        body = self.body()
        assert "datetime.date(" not in body
        assert "on loan until" in body
        assert date_format(end, "j M") in body

    def test_a_retired_item_is_not_offered_to_members(self):
        """It stays reachable by its own URL, because a link printed in a digest should not
        rot, but it stops appearing where somebody decides what to ask for."""
        assert "Cordless drill" in self.body()
        assert "Broken curling iron" not in self.body()

    def test_search_does_not_leak_retired_items(self):
        """The q= filter narrows the list; it must not become the way back in."""
        assert "Broken curling iron" not in self.body(q="curling")

    def test_searching_still_finds_what_the_library_kept(self):
        """A search has to leave something out as well as in. Presence alone is just as true when
        the filter is gone, which is how a ``q=`` that ignores ``q=`` passes every test here."""
        assert "Cordless drill" in self.body(q="drill")
        assert "Stand mixer" not in self.body(q="drill")

    def test_a_broken_item_stays_listed_and_says_what_is_wrong(self):
        """Hide the gone-for-good but keep the fixable findable and marked,
        because the member browsing who could repair it is the one the flag exists for.
        Unavailable on its own cannot make that distinction."""
        body = self.body()
        assert "Stand mixer" in body
        assert "needs repair" in body

    def test_an_item_held_elsewhere_stays_listed_and_says_so(self):
        """Only retirement hides a row. A thing upstate with somebody is still the library's, and
        a member has to be able to read that rather than wonder whether it was ever here"""
        body = self.body()
        assert "Folding wheelchair" in body
        assert "out of circulation" in body

    def test_the_annotation_travels_with_its_own_row(self):
        """Three items, one broken. An annotation printed on every row is decoration that teaches
        members to ignore it."""
        assert self.body().count("needs repair") == 1

    def test_search_finds_the_broken_one_too(self):
        assert "Stand mixer" in self.body(q="mixer")

    def test_a_hold_nobody_still_has_does_not_keep_an_item_off_the_page(self):
        """Only display holds whose window covers today and that somebody said yes to
        on the page that a member makes decisions from."""
        drill = Item.objects.get(name="Cordless drill")
        today = timezone.localdate()
        for status, start, end in (
            (Loan.Statuses.COMPLETE, today - timedelta(days=9), today - timedelta(days=7)),
            (Loan.Statuses.DECLINED, today, today + timedelta(days=2)),
        ):
            Loan.objects.create(
                item=drill,
                from_member=self.holder,
                to_member=self.borrower,
                start_date=start,
                end_date=end,
                status=status,
            )

        body = self.body()
        assert "Cordless drill" in body
        assert "on loan until" not in body
        assert "Available" in body

    def test_the_page_a_search_lands_on_is_a_page_that_can_search(self):
        """The box posts its query to this page, so it has to be on it. A search you can only start
        from somewhere else is one search per visit."""
        body = self.body()
        assert 'name="q"' in body
        assert 'action="/items/"' in body, "the box has to post to the page it sits on"

    def test_a_search_keeps_the_word_it_was_asked_for(self):
        """An empty box after a search makes a member retype the word they are still judging the
        results against."""
        assert 'value="drill"' in self.body(q="drill")

    def test_the_page_costs_the_same_whatever_the_library_holds(self):
        """One query per row is invisible at four items and ruinous at the three hundred a chapter
        with a good year will have, so what this pins is that the count does not move."""

        def count_queries():
            with CaptureQueriesContext(connection) as captured:
                self.body()
            return len(captured.captured_queries)

        alone = count_queries()
        Item.objects.bulk_create([Item(name=f"Curling iron {n}", item_type=self.tool) for n in range(12)])
        assert count_queries() == alone

    def test_a_row_built_without_the_holds_still_says_when_an_item_is_back(self):
        """The fallback is what the item page and the review sheet stand on: both build their own rows
        and never bring today's holds along, so the same method has to answer from a query."""
        loaned = Item.objects.get(name="Cordless drill")
        Loan.objects.create(
            item=loaned,
            from_member=self.holder,
            to_member=self.borrower,
            start_date=timezone.localdate(),
            end_date=timezone.localdate() + timedelta(days=2),
            status=Loan.Statuses.ACCEPTED,
        )

        plain = Item.objects.get(pk=loaned.pk)
        cataloged = Item.objects.for_catalog().get(pk=loaned.pk)
        assert not hasattr(plain, "holds_today")
        assert plain.get_unavailability_reason() == cataloged.get_unavailability_reason()
        assert "on loan until" in plain.get_unavailability_reason()


class ItemEditGateTests(TestCase):
    """Who may reach the two pages that write to the catalog.

    What is pinned here is the gate, which is the part deciding whether a member can edit the
    collection at all. It runs in ``dispatch``, so a refusal happens before the form is built.
    """

    @classmethod
    def setUpTestData(cls):
        cls.item = Item.objects.create(
            name="Cordless drill",
            item_type=ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS),
        )
        cls.librarian = User.objects.create_user(
            "splinter@example.com", first_name="Splinter", last_name="Yoshi", role=User.Roles.LIBRARIAN
        )
        cls.member = User.objects.create_user("karai@example.com", first_name="Karai", last_name="Hamato")

    def urls(self):
        return [reverse("items:create"), reverse("items:update", args=[self.item.pk])]

    def test_an_anonymous_visitor_is_sent_to_sign_in(self):
        """Not a 403. Somebody with no account needs the login page, not a refusal."""
        for url in self.urls():
            response = self.client.get(url)
            assert response.status_code == 302
            assert response.url == f"{reverse('login')}?next={url}"

    def test_a_signed_in_member_is_refused(self):
        self.client.force_login(self.member)
        for url in self.urls():
            assert self.client.get(url).status_code == 403

    def test_a_member_posting_is_refused_before_the_view_runs(self):
        """The pages are not linked from anywhere, and hiding a link is not the protection. That
        nothing is written is ItemCreateTests' claim."""
        self.client.force_login(self.member)
        for url in self.urls():
            assert self.client.post(url, {"name": "Renamed by a member"}).status_code == 403

    def test_a_librarian_reaches_both_pages(self):
        """Proves the gate admits rather than refusing everyone, which the refusals above cannot
        tell apart from a gate that refuses everybody."""
        self.client.force_login(self.librarian)
        for url in self.urls():
            assert self.client.get(url).status_code == 200


class ItemCreateTests(TestCase):
    """The page a librarian adds a thing to the collection from."""

    @classmethod
    def setUpTestData(cls):
        cls.type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.member = User.objects.create_user("raphael@example.com", first_name="Raphael", last_name="Hamato")
        cls.librarian = User.objects.create_user(
            "splinter@example.com", first_name="Splinter", last_name="Yoshi", role=User.Roles.LIBRARIAN
        )

    def post(self, **overrides):
        data = {
            "name": "Cordless drill",
            "description": "Two batteries and a charger.",
            "notes": "Travels with the digital level.",
            "type_name": "Drill",
            "type_category": "tool",
            "in_circulation": "on",
        }
        data.update(overrides)
        return self.client.post(reverse("items:create"), data)

    def test_a_librarian_adds_an_item(self):
        """What was typed is what is stored, and the columns the form does not ask for stay at
        their defaults rather than being guessed at."""
        self.client.force_login(self.librarian)
        response = self.post()
        item = Item.objects.get(name="Cordless drill")
        assert response.status_code == 302
        assert response.url == item.get_absolute_url()
        assert item.description == "Two batteries and a charger."
        assert item.notes == "Travels with the digital level."
        assert item.item_type_id == self.type.pk
        assert item.in_circulation is True
        assert item.needs_repair is False
        assert item.current_holder is None
        assert item.retired is False

    def test_the_form_offers_the_catalog_fields_and_nothing_else(self):
        """The exchange date and the deposit tier are not on this form. A field on a form implies it
        does something. Each "nobody" box sits under the address it empties."""
        self.client.force_login(self.librarian)
        form = self.client.get(reverse("items:create")).context["form"]
        order = list(form.fields)
        assert set(order) == {
            "name",
            "description",
            "notes",
            "type_name",
            "type_category",
            "current_holder",
            "no_holder",
            "bottomliner",
            "no_bottomliner",
            "in_circulation",
            "needs_repair",
            "retired",
        }
        assert order.index("no_holder") == order.index("current_holder") + 1
        assert order.index("no_bottomliner") == order.index("bottomliner") + 1

    def test_naming_a_new_kind_of_item_adds_it_to_the_vocabulary(self):
        # Guards against: the add page still takes only types the admin or the sheet made.
        self.client.force_login(self.librarian)
        self.post(type_name="Wheelchair", type_category="medi")
        item = Item.objects.get(name="Cordless drill")
        assert item.item_type.name == "Wheelchair"
        assert item.item_type.category == ItemType.Categories.MEDICAL

    def test_a_name_in_another_case_reuses_the_type(self):
        # Guards against: the match became exact, so a lowercase typing adds a second type for one tool.
        self.client.force_login(self.librarian)
        self.post(type_name="drill", type_category="tool")
        assert Item.objects.get(name="Cordless drill").item_type_id == self.type.pk
        assert ItemType.objects.count() == 1

    def test_the_same_name_under_another_category_is_another_type(self):
        # Guards against: the match ignores category, so a kitchen Drill borrows the tool row.
        self.client.force_login(self.librarian)
        self.post(type_name="Drill", type_category="kchn")
        item = Item.objects.get(name="Cordless drill")
        assert item.item_type.category == ItemType.Categories.KITCHEN
        assert ItemType.objects.count() == 2

    def test_an_item_without_a_type_is_refused(self):
        # Guards against: the pair became optional and a type-less item enters the catalog.
        self.client.force_login(self.librarian)
        response = self.post(type_name="", type_category="")
        assert response.status_code == 200
        assert Item.objects.count() == 0
        assert ItemType.objects.count() == 1
        assert response.context["form"]["type_name"].errors
        assert response.context["form"]["type_category"].errors

    def test_the_type_box_offers_the_vocabulary(self):
        # Guards against: the box stopped suggesting and near-miss spellings mint new types.
        ItemType.objects.create(name="Stand mixer", category=ItemType.Categories.KITCHEN)
        self.client.force_login(self.librarian)
        body = self.client.get(reverse("items:create")).content.decode()
        assert 'list="type-names"' in body
        assert "Stand mixer" in body

    def test_a_librarian_names_who_arrived_with_it(self):
        """A thing entering the collection usually already has somebody holding it.
        The typed email is the lookup and the column ends up pointing at the member."""
        self.client.force_login(self.librarian)
        assert self.post(current_holder="raphael@example.com", bottomliner="raphael@example.com").status_code == 302
        item = Item.objects.get(name="Cordless drill")
        assert item.current_holder == self.member
        assert item.bottomliner == self.member

    def test_naming_a_holder_claims_no_handoff(self):
        """Seeding custody is naming a person. The exchange date means a handoff was confirmed, and
        nothing was confirmed here."""
        self.client.force_login(self.librarian)
        self.post(current_holder="raphael@example.com")
        assert Item.objects.get(name="Cordless drill").last_exchanged is None

    def test_an_address_that_is_not_a_member_is_refused(self):
        """The people the page offers are the people the library has, so a typo saves no row and the
        librarian is told which box is wrong."""
        self.client.force_login(self.librarian)
        response = self.post(current_holder="river@example.com")
        assert response.status_code == 200
        assert Item.objects.count() == 0
        assert any("No member has that email address" in e for e in response.context["form"]["current_holder"].errors)

    def test_the_address_is_matched_whichever_way_it_is_typed(self):
        """Case is not part of an identity, and this is ``CanonicalEmailField`` lowercasing the lookup
        rather than the form lowercasing the answer."""
        self.client.force_login(self.librarian)
        self.post(current_holder="RAPHAEL@Example.com")
        assert Item.objects.get(name="Cordless drill").current_holder == self.member

    def test_the_page_lists_who_can_be_typed(self):
        """Typing is only kind if the page shows who is there to be typed, address and name both, in
        the order a librarian would look for a person rather than an address."""
        User.objects.create_user("zoe@example.com", first_name="April", last_name="O'Neil")
        User.objects.create_user("jerry@example.com", first_name="Casey", last_name="Jones")
        self.client.force_login(self.librarian)
        response = self.client.get(reverse("items:create"))
        body = response.content.decode()
        assert 'list="member-emails"' in body
        assert "raphael@example.com" in body
        # April's address sorts last by email and first by name, so the two orders are distinguishable.
        assert body.index("zoe@example.com") < body.index("jerry@example.com")
        labels = [label for _, label in response.context["form"]["current_holder"].field.choices]
        assert "Raphael Hamato <raphael@example.com>" in labels

    def test_a_member_posting_creates_no_item(self):
        """The page is not linked for a member, and hiding a link is not the protection."""
        self.client.force_login(User.objects.create_user("karai@example.com", first_name="Karai", last_name="Hamato"))
        assert self.post().status_code == 403
        assert Item.objects.count() == 0

    def test_an_item_without_a_name_is_refused(self):
        """A thing nobody can name cannot be found in the catalog, so the row is not worth having."""
        self.client.force_login(self.librarian)
        assert self.post(name="").status_code == 200
        assert Item.objects.count() == 0

    def test_the_add_page_says_it_is_adding(self):
        """One template serves both pages, so the heading is what tells a librarian which job they
        are on. The nav offers 'Add an item' either way."""
        self.client.force_login(self.librarian)
        assert "<h1>Add an item</h1>" in self.client.get(reverse("items:create")).content.decode()


class ItemUpdateTests(TestCase):
    """Correcting an entry, and the two links that lead to the librarian's pages."""

    @classmethod
    def setUpTestData(cls):
        cls.type = ItemType.objects.create(name="Drill", category=ItemType.Categories.TOOLS)
        cls.holder = User.objects.create_user("raphael@example.com", first_name="Raphael", last_name="Hamato")
        cls.item = Item.objects.create(
            name="Cordless drill",
            item_type=cls.type,
            current_holder=cls.holder,
            description="Two batteries and a charger.",
        )
        cls.librarian = User.objects.create_user(
            "splinter@example.com", first_name="Splinter", last_name="Yoshi", role=User.Roles.LIBRARIAN
        )
        cls.member = User.objects.create_user("karai@example.com", first_name="Karai", last_name="Hamato")

    def post(self, **overrides):
        data = {
            "name": "Cordless drill",
            "description": "Two batteries and a charger.",
            "notes": "Travels with the digital level.",
            "type_name": "Drill",
            "type_category": "tool",
            "in_circulation": "on",
        }
        data.update(overrides)
        return self.client.post(reverse("items:update", args=[self.item.pk]), data)

    def test_a_librarian_corrects_an_entry(self):
        """Only what the form shows moves. The two custodian boxes are blank on this submit, so the
        holder the item already had is the holder it keeps."""
        self.client.force_login(self.librarian)
        response = self.post(name="DeWalt cordless drill")
        self.item.refresh_from_db()
        assert response.status_code == 302
        assert response.url == self.item.get_absolute_url()
        assert self.item.name == "DeWalt cordless drill"
        assert self.item.notes == "Travels with the digital level."
        assert self.item.current_holder_id == self.holder.pk

    def test_the_page_opens_with_the_item_own_type(self):
        # Guards against: the boxes open empty, so a save demands the type be named again.
        self.client.force_login(self.librarian)
        form = self.client.get(reverse("items:update", args=[self.item.pk])).context["form"]
        assert form["type_name"].value() == "Drill"
        assert form["type_category"].value() == "tool"

    def test_renaming_moves_the_item_to_a_type_the_library_lacks(self):
        # Guards against: the edit page edits everything except the kind of thing the item is.
        self.client.force_login(self.librarian)
        self.post(type_name="Steamer", type_category="kchn")
        self.item.refresh_from_db()
        assert self.item.item_type.name == "Steamer"
        assert self.item.item_type.category == ItemType.Categories.KITCHEN
        assert ItemType.objects.count() == 2

    def test_an_untouched_type_is_not_made_twice(self):
        # Guards against: the resolution creates instead of selects, so re-saving forks the vocabulary.
        self.client.force_login(self.librarian)
        self.post(name="DeWalt cordless drill")
        self.item.refresh_from_db()
        assert self.item.item_type_id == self.type.pk
        assert ItemType.objects.count() == 1

    def test_an_empty_box_clears_nobody(self):
        """The realistic submit is a browser posting an empty field, and an empty address is exactly
        what the export writes for "nobody holds it", so it cannot also mean "take the holder off
        it". The review sheet resolves the same ambiguity by leaving the column alone, and the form
        has to answer it the same way or the two ways of editing the catalog disagree."""
        self.client.force_login(self.librarian)
        assert self.post(current_holder="", bottomliner="").status_code == 302
        self.item.refresh_from_db()
        assert self.item.current_holder == self.holder

    def test_a_librarian_moves_custody_by_typing(self):
        """Naming somebody else seeds a value, so the exchange date stays empty. The column means a
        handoff was confirmed, and this one was typed by a third party."""
        self.client.force_login(self.librarian)
        assert self.post(current_holder="karai@example.com").status_code == 302
        self.item.refresh_from_db()
        assert self.item.current_holder == self.member
        assert self.item.last_exchanged is None

    def test_saying_nobody_holds_it_clears_both_custodians(self):
        """The one thing a blank address cannot say. An untouched column keeps its person and a ticked
        box means a librarian looked and found nobody, which is why the box has to exist."""
        Item.objects.filter(pk=self.item.pk).update(bottomliner=self.holder)
        self.client.force_login(self.librarian)
        assert self.post(no_holder="on", no_bottomliner="on").status_code == 302
        self.item.refresh_from_db()
        assert self.item.current_holder is None
        assert self.item.bottomliner is None

    def test_naming_a_member_and_saying_nobody_is_refused(self):
        """The two cannot both be a statement, and the librarian is told which box to change rather
        than having one of their answers quietly dropped."""
        self.client.force_login(self.librarian)
        response = self.post(current_holder="karai@example.com", no_holder="on")
        assert response.status_code == 200
        self.item.refresh_from_db()
        assert self.item.current_holder == self.holder
        assert any("not both" in e for e in response.context["form"]["no_holder"].errors)

    def test_the_edit_page_says_it_is_editing(self):
        """The heading is the only thing distinguishing the two jobs, since the nav offers Add an item
        to a librarian on every page."""
        self.client.force_login(self.librarian)
        body = self.client.get(reverse("items:update", args=[self.item.pk])).content.decode()
        assert "<h1>Edit an item</h1>" in body
        assert "<h1>Add an item</h1>" not in body

    def test_a_librarian_retires_an_item_the_group_voted_out(self):
        """The meeting decides and the sheet records, but the page has to be able to say what the
        sheet already knows."""
        self.client.force_login(self.librarian)
        assert self.post(retired="on").status_code == 302
        self.item.refresh_from_db()
        assert self.item.retired is True
        assert "Cordless drill" not in self.client.get(reverse("items:inventory")).content.decode()
        # Hiding it from the catalog is the whole effect. A member holding a printed link still
        # opens the page, which is why retiring is a flag and never a delete.
        response = self.client.get(self.item.get_absolute_url())
        assert response.status_code == 200
        assert "Cordless drill" in response.content.decode()

    def test_a_librarian_brings_a_wrongly_retired_item_back(self):
        """Undoing a wrong retirement should not need admin access, which not every librarian has."""
        Item.objects.filter(pk=self.item.pk).update(retired=True)
        self.client.force_login(self.librarian)
        assert self.post().status_code == 302
        self.item.refresh_from_db()
        assert self.item.retired is False
        assert "Cordless drill" in self.client.get(reverse("items:inventory")).content.decode()

    def test_a_librarian_is_offered_the_way_in(self):
        """A gated page nobody can find is a spreadsheet again."""
        self.client.force_login(self.librarian)
        body = self.client.get(self.item.get_absolute_url()).content.decode()
        assert "Add an item" in body
        assert "Edit this item" in body

    def test_a_member_is_not_offered_the_way_in(self):
        """The gate refuses either way, so this is about distinguishing for a member
        through a 403 that this page is for librarians."""
        self.client.force_login(self.member)
        body = self.client.get(self.item.get_absolute_url()).content.decode()
        assert "Add an item" not in body
        assert "Edit this item" not in body
