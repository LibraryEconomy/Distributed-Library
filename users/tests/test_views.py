"""Tests for the users app's views."""

import re
from datetime import UTC, date, datetime, timedelta

from django.conf import settings
from django.contrib.auth import get_user
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from users.mail import send_invitation
from users.models import Invite, User

PASSWORD = "one-twenty-two-and-an-eighth"


class InviteCompletionTests(TestCase):
    """Tests for the page an invitation opens.

    What makes a token usable is the model's own question. These are about what a stranger can and
    cannot make the page do, since this is the only view an anonymous visitor is expected to POST
    to.
    """

    EMAIL = "michelangelo@example.com"

    def setUp(self):
        self.invite = Invite.objects.create_for(self.EMAIL, created_by=None)
        self.url = reverse("users:invite-complete", args=[self.invite.token()])

    def post(self, follow=False, **overrides):
        data = {
            "first_name": "Michelangelo",
            "last_name": "Hamato",
            "password1": PASSWORD,
            "password2": PASSWORD,
        }
        data.update(overrides)
        return self.client.post(self.url, data, follow=follow)

    def said(self):
        """What the page says out loud, which is where a write either lands or does not."""
        response = self.client.get(reverse("items:inventory"))
        assert response.status_code == 200
        return [str(message) for message in response.context["messages"]]

    def test_a_usable_invitation_shows_the_form(self):
        response = self.client.get(self.url)
        assert response.status_code == 200
        assert self.EMAIL in response.content.decode(), "the page should name the address it is for"

    def test_nonsense_in_the_url_is_a_404(self):
        assert self.client.get(reverse("users:invite-complete", args=["not-a-token"])).status_code == 404

    def test_an_expired_invitation_is_a_404_on_get_and_on_post(self):
        """A link can age between loading the form and submitting it."""
        self.invite.expires_at = timezone.now() - timedelta(seconds=1)
        self.invite.save()
        assert self.client.get(self.url).status_code == 404
        assert self.post().status_code == 404
        assert not User.objects.exists()

    def test_a_used_invitation_is_a_404(self):
        assert self.post().status_code == 302
        assert self.client.get(self.url).status_code == 404
        assert self.post().status_code == 404
        assert User.objects.count() == 1, "one link, one member"

    def test_completing_creates_the_invited_member(self):
        assert self.post().status_code == 302
        member = User.objects.get()
        assert member.email == self.EMAIL
        assert member.first_name == "Michelangelo"
        assert member.role == User.Roles.MEMBER
        assert member.current_standing == User.Standings.TRIAL, "a new member starts on trial"
        assert member.has_usable_password()

    def test_the_new_member_can_sign_in_with_the_password_they_chose(self):
        """Proves the manager hashed something real rather than leaving the row unusable."""
        self.post()
        assert self.client.login(username=self.EMAIL, password=PASSWORD)
        assert not self.client.login(username=self.EMAIL, password="pizza-dudes-got-thirty-seconds")

    def test_joining_lands_on_the_collection(self):
        """The page after joining is where the library hopes they go next, so it is the same page the
        domain opens on rather than wherever a redirect was last pointed."""
        assert self.post()["Location"] == reverse("items:inventory")

    def test_completing_the_link_signs_the_person_in(self):
        """They proved control of the mailbox a librarian chose, so asking them to type the
        password they just set again would be ceremony."""
        self.post()
        assert get_user(self.client) == User.objects.get()

    def test_joining_says_the_person_is_in(self):
        """A librarian deciding they belong is the moment worth marking, and the page they land on is
        the catalog, which says nothing about the account they just made."""
        response = self.post(follow=True)
        assert "Welcome to the Distributed Library, Michelangelo." in [str(m) for m in response.context["messages"]]

    def test_a_link_that_opened_nothing_greets_nobody(self):
        """The welcome is the library saying you belong, so a link that turned out to be used must
        not leave one sitting there for the next stranger to read."""
        self.post(follow=True)
        assert self.post().status_code == 404
        assert self.said() == []

    def test_the_email_address_comes_from_the_invitation_not_from_the_form(self):
        """The signature vouches for the address, so the form is not allowed to overrule
        it. This is what makes the missing email field a decision rather than an omission."""
        assert self.post(email="shredder@example.com").status_code == 302
        assert User.objects.get().email == self.EMAIL
        assert not User.objects.filter(email="shredder@example.com").exists()

    def test_the_page_asks_for_the_contact_fields(self):
        """The invitation is the only moment the person is here to type them, so the form has to
        offer them while it has the chance. Read for the inputs, not the labels: the help text
        mentions both fields in prose, so prose would pass without a field being present."""
        page = self.client.get(self.url).content.decode()
        assert 'name="phone_number"' in page
        assert 'name="home_address"' in page
        assert "phone number" in page
        assert "home address" in page

    def test_the_contact_fields_are_stored_when_the_person_offers_them(self):
        self.post(phone_number="212-555-0142", home_address="Ludlow Street, near Delancey")
        member = User.objects.get()
        assert member.phone_number == "212-555-0142"
        assert member.home_address == "Ludlow Street, near Delancey"

    def test_joining_without_the_contact_fields_is_allowed(self):
        """Whether either is required is the meeting's to decide, so a missing street number
        cannot be what turns somebody away at the door."""
        assert self.post().status_code == 302
        member = User.objects.get()
        assert member.phone_number == ""
        assert member.home_address == ""

    def test_a_phone_number_too_long_for_the_column_is_refused(self):
        """The form has to enforce the column's width, or a long paste reaches Postgres and the
        page faults instead of complaining."""
        assert self.post(phone_number="1" * 21).status_code == 200
        assert not User.objects.exists()

    def test_mismatched_passwords_create_nobody(self):
        assert self.post(password2="never-pay-full-price-for-late-pizza").status_code == 200
        assert not User.objects.exists()

    def test_a_common_password_is_refused(self):
        """AUTH_PASSWORD_VALIDATORS is configured, so the completion page has to run it.
        CommonPassword is what rejects this one."""
        assert self.post(password1="password", password2="password").status_code == 200
        assert not User.objects.exists()

    def test_a_password_similar_to_their_own_name_is_refused(self):
        """The similarity validator only compares against what it is handed, so the form
        has to pass an instance carrying the name being typed. Validate against None and a
        new member can choose their own first name as their password."""
        response = self.post(password1="michelangelo", password2="michelangelo")
        assert response.status_code == 200
        assert not User.objects.exists()

    def test_an_invitation_to_an_email_address_that_already_has_a_member_says_so(self):
        """Reachable because a member can arrive through the admin while their invitation sits
        unused. Without this check the POST would reach Postgres and die on the unique constraint
        instead of telling the person what happened."""
        User.objects.create_user(self.EMAIL, password=PASSWORD, first_name="Michelangelo", last_name="Hamato")
        response = self.post()
        assert response.status_code == 200
        assert "already belongs to a member" in response.content.decode()
        assert User.objects.count() == 1


class InviteSendTests(TestCase):
    """Tests for the screen a librarian invites somebody from.

    Who may hand out membership, and that the two halves agree about the link: what the link does
    once it is opened is the question the class above asks.
    """

    LIBRARIAN = "splinter@example.com"
    ADDRESS = "donatello@example.com"

    def setUp(self):
        self.url = reverse("users:invite-send")
        self.librarian = User.objects.create_user(
            self.LIBRARIAN,
            password=PASSWORD,
            first_name="Splinter",
            last_name="Yoshi",
            role=User.Roles.LIBRARIAN,
        )
        self.member = User.objects.create_user(
            "karai@example.com", password=PASSWORD, first_name="Karai", last_name="Hamato"
        )

    def post(self, **overrides):
        data = {"email": self.ADDRESS}
        data.update(overrides)
        return self.client.post(self.url, data)

    def test_an_anonymous_visitor_is_sent_to_sign_in(self):
        """Not a 403. Somebody with no account needs the login page, not a refusal."""
        response = self.client.get(self.url)
        assert response.status_code == 302
        assert response.url == f"{reverse('login')}?next={self.url}"

    def test_a_signed_in_member_is_refused(self):
        self.client.force_login(self.member)
        assert self.client.get(self.url).status_code == 403

    def test_a_member_posting_anyway_sends_no_invitation(self):
        """The page being hidden is not the protection. This is."""
        self.client.force_login(self.member)
        assert self.post().status_code == 403
        assert Invite.objects.count() == 0
        assert mail.outbox == []

    def test_a_librarian_sees_the_form(self):
        self.client.force_login(self.librarian)
        response = self.client.get(self.url)
        assert response.status_code == 200
        # The href, not the words: this page's own heading says "Invite someone" too, so
        # asserting the label would pass with the navigation link deleted.
        assert f'href="{self.url}"' in response.content.decode()

    def test_sending_records_the_invitation_and_sends_the_email(self):
        self.client.force_login(self.librarian)
        response = self.client.post(self.url, {"email": self.ADDRESS})
        assert response.status_code == 302
        assert response.url == self.url, "back to the form, ready for the next name"
        invite = Invite.objects.get()
        assert invite.email == self.ADDRESS
        assert invite.created_by == self.librarian, "somebody has to have asked for this"
        message = mail.outbox[0]
        assert message.to == [self.ADDRESS]
        assert message.from_email == settings.DEFAULT_FROM_EMAIL
        assert message.subject == message.subject.strip(), "the subject template's newline is stripped"

    def test_the_page_says_the_invitation_went_out(self):
        """Nothing else on this screen tells a librarian whether mail left, and a relay that
        is down would otherwise look exactly like one that is not."""
        self.client.force_login(self.librarian)
        response = self.client.post(self.url, {"email": self.ADDRESS}, follow=True)
        assert "Invited donatello@example.com" in response.content.decode()

    def test_the_link_in_the_email_finishes_the_membership(self):
        """The sender and the page have to agree about the link or nobody ever joins. Whatever
        the email actually says is what a stranger gets, so the token is read out of it."""
        self.client.force_login(self.librarian)
        self.post()
        token = re.search(r"/accounts/invite/(\S+)/", mail.outbox[0].body).group(1)
        response = self.client.post(
            reverse("users:invite-complete", args=[token]),
            {"first_name": "Donatello", "last_name": "Hamato", "password1": PASSWORD, "password2": PASSWORD},
        )
        assert response.status_code == 302
        member = User.objects.get(email=self.ADDRESS)
        assert member.has_usable_password()

    def test_the_link_points_at_the_configured_site(self):
        """Built from SITE_URL rather than the request, so reaching the site over a network
        address cannot mail a link only that network can open. The trailing slash here is the
        point as much as the host is."""
        self.client.force_login(self.librarian)
        with self.settings(SITE_URL="https://libraryeconomy.nyc/"):
            self.post()
        assert "https://libraryeconomy.nyc/accounts/invite/" in mail.outbox[0].body

    def test_the_email_tells_them_when_the_link_lapses_in_the_library_s_zone(self):
        """A date means nothing to the reader unless it is in their own calendar.

        00:30 UTC on the 22nd is still the 21st in New York, so an email naming the 22nd lies about
        when the link dies. The instant is crafted rather than left to now() because a
        request-driven version is green for nineteen hours a day and red for five: the template's
        date filter localizes and ``date_format`` does not, so the two agree only part of the time.
        """
        lapses = datetime(2026, 12, 22, 0, 30, tzinfo=UTC)
        assert timezone.localtime(lapses).date() == date(2026, 12, 21), "this test needs the zones to disagree"
        invite = Invite(email="donatello@example.com", expires_at=lapses)
        with self.settings(TIME_ZONE="America/New_York"):
            message = send_invitation(invite)
        assert "December 21, 2026" in message.body
        assert "December 22, 2026" not in message.body

    def test_the_answer_goes_back_to_the_person_who_invited_them(self):
        self.client.force_login(self.librarian)
        self.post()
        assert mail.outbox[0].reply_to == [self.librarian.email]
        assert "Splinter" in mail.outbox[0].body

    def test_an_existing_member_is_not_invited_again(self):
        """Refused case-insensitively, because the email address is an identity: an account saved
        in lowercase is still refused in capitals. The column lowercases on the way in, so the form
        does not lowercase anything itself."""
        self.client.force_login(self.librarian)
        response = self.client.post(self.url, {"email": "KARAI@Example.com"})
        assert response.status_code == 200
        assert Invite.objects.count() == 0
        assert mail.outbox == []

    def test_a_blank_email_sends_nothing(self):
        self.client.force_login(self.librarian)
        assert self.post(email="").status_code == 200
        assert Invite.objects.count() == 0
        assert mail.outbox == []

    def test_an_invitation_with_no_sender_still_arrives_and_names_nobody(self):
        """The screen always records who sent it, so a row with no sender only comes from the
        shell. The two things a senderless invitation must get right are a greeting that names no
        person and no Reply-To header."""
        invite = Invite(email="donatello@example.com", expires_at=timezone.now() + timedelta(days=1))
        message = send_invitation(invite)
        # EmailMessage normalizes a missing Reply-To to [], never None, so the assertion that
        # matters is the one about the header a recipient's client will actually see.
        assert not message.reply_to
        assert "Reply-To" not in message.message()
        assert "You are invited to join" in message.body
        assert "invited you to join" not in message.body

    def test_a_name_with_an_apostrophe_arrives_as_written(self):
        """A message declared plain text is still escaped by the template engine, so a name with an
        apostrophe reaches the reader as the markup a browser would need."""
        inviter = User.objects.create_user(
            "april@example.com", password=PASSWORD, first_name="April", last_name="O'Neil"
        )
        invite = Invite.objects.create_for(self.ADDRESS, created_by=inviter)
        message = send_invitation(invite)
        assert "April O'Neil invited you to join" in message.body


class MemberSettingsTests(TestCase):
    """A member editing their own phone number and home address, and nothing else."""

    @classmethod
    def setUpTestData(cls):
        cls.member = User.objects.create(
            first_name="Casey",
            last_name="Jones",
            email="casey@example.com",
            phone_number="212-555-0100",
            home_address="42 East 7th Street",
        )
        cls.other = User.objects.create(first_name="Miwa", last_name="Fujii", email="miwa@example.com")

    def row(self):
        return User.objects.get(pk=self.member.pk)

    def test_the_page_writes_both_contact_columns(self):
        self.client.force_login(self.member)
        self.client.post(reverse("users:settings"), {"phone_number": "917-555-0142", "home_address": "9 Broom Street"})

        row = self.row()
        assert row.phone_number == "917-555-0142"
        assert row.home_address == "9 Broom Street"

    def test_the_page_refuses_to_change_the_email_address(self):
        self.client.force_login(self.member)
        self.client.post(reverse("users:settings"), {"phone_number": "917-555-0142", "email": "miwa@example.com"})

        assert self.row().email == "casey@example.com"

    def test_the_page_refuses_to_change_the_names(self):
        self.client.force_login(self.member)
        self.client.post(reverse("users:settings"), {"first_name": "Donatello", "last_name": "Hamato"})

        row = self.row()
        assert row.first_name == "Casey"
        assert row.last_name == "Jones"

    def test_the_form_offers_the_two_contact_fields_and_nothing_else(self):
        self.client.force_login(self.member)
        body = self.client.get(reverse("users:settings")).content.decode()

        assert 'name="phone_number"' in body
        assert 'name="home_address"' in body
        for hidden in ('name="email"', 'name="first_name"', 'name="last_name"'):
            assert hidden not in body

    def test_a_stranger_is_sent_to_sign_in(self):
        response = self.client.get(reverse("users:settings"))

        assert response.status_code == 302
        assert "/accounts/login/" in response.headers["Location"]

    def test_saving_says_so(self):
        self.client.force_login(self.member)
        self.client.post(reverse("users:settings"), {"phone_number": "917-555-0142"})
        response = self.client.get(reverse("users:settings"))

        assert "Saved your contact details." in [str(m) for m in response.context["messages"]]
