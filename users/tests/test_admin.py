"""Tests for the two admin screens in users/admin.py.

These exist because the admin was the one screen a librarian was told to use and could not: the
default ModelAdmin built its form from the model, so the password arrived as a plain text box and
date_joined, role and current_standing were demanded on every create. Tests named for a defect are
deliberate -- if one of them starts failing, the defect is back.

The admin is behind is_staff, so every test here signs in as the superuser that createsuperuser
would make.
"""

from datetime import timedelta

from django.contrib import admin
from django.contrib.auth.hashers import identify_hasher
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from users.admin import InviteAdmin
from users.models import Invite, User

PASSWORD = "one-twenty-two-and-an-eighth"


class MemberAdminTests(TestCase):
    """Adding and editing a member."""

    def setUp(self):
        self.superuser = User.objects.create_superuser(
            email="sam@example.com", password=PASSWORD, first_name="Sam", last_name="Agnew"
        )
        self.client.force_login(self.superuser)
        self.member = User.objects.create_user(
            "michelangelo@example.com", password=PASSWORD, first_name="Michelangelo", last_name="Hamato"
        )

    def add_page(self):
        response = self.client.get(reverse("admin:users_user_add"))
        assert response.status_code == 200, "signed in as staff, so this should not be a login redirect"
        return response

    def change_page(self, member):
        response = self.client.get(reverse("admin:users_user_change", args=[member.pk]))
        assert response.status_code == 200, "signed in as staff, so this should not be a login redirect"
        return response

    def changelist(self, **params):
        response = self.client.get(reverse("admin:users_user_changelist"), params)
        assert response.status_code == 200, "signed in as staff, so this should not be a login redirect"
        return response

    def post_add(self, **overrides):
        data = {
            "email": "donatello@example.com",
            "first_name": "Donatello",
            "last_name": "Hamato",
            "password1": PASSWORD,
            "password2": PASSWORD,
        }
        data.update(overrides)
        return self.client.post(reverse("admin:users_user_add"), data)

    def post_change(self, member, **overrides):
        data = {
            "email": member.email,
            "first_name": member.first_name,
            "last_name": member.last_name,
            "phone_number": member.phone_number,
            "home_address": member.home_address,
            "role": member.role,
            "current_standing": member.current_standing,
            "is_active": "on",
            "is_staff": "",
        }
        data.update(overrides)
        return self.client.post(reverse("admin:users_user_change", args=[member.pk]), data)

    def test_the_add_page_has_no_plaintext_password_box(self):
        """Asserted on the rendered page rather than on a form class, because what
        a librarian sees is the HTML. Passwords are typed into password1 and password2,
        and there is no box called password to paste one into.
        """
        html = self.add_page().content.decode()
        assert 'name="password1"' in html
        assert 'name="password2"' in html
        assert 'name="password"' not in html

    def test_the_add_form_asks_who_the_member_is_and_for_a_password(self):
        """A member is a person the library let in, so the screen that adds one asks who they are.
        Nothing else on the model is offered: no role, no standing, no dates."""
        form = self.add_page().context["adminform"].form
        assert set(form.fields) == {"email", "first_name", "last_name", "password1", "password2"}

    def test_a_member_cannot_be_added_without_a_name(self):
        """The hole this closes. Makes sure that a member cannot be created with only an email address."""
        response = self.post_add(first_name="", last_name="")
        assert response.status_code == 200, "the admin re-renders the form rather than saving"
        assert User.objects.filter(email="donatello@example.com").count() == 0

    def test_a_member_can_be_added_without_naming_a_role_or_a_date(self):
        """Ensures that new members have the correct role when created."""
        response = self.post_add()
        assert response.status_code == 302, response.content.decode()
        added = User.objects.get(email="donatello@example.com")
        assert added.role == User.Roles.MEMBER
        assert added.current_standing == User.Standings.TRIAL

    def test_the_password_a_librarian_types_is_stored_hashed(self):
        """Proving the form hashes is the point. A plaintext column would satisfy every other
        test in this class, since the member can still sign in.
        """
        self.post_add()
        stored = User.objects.get(email="donatello@example.com")
        assert stored.password != PASSWORD
        identify_hasher(stored.password)  # raises if it is not a real hash
        assert stored.check_password(PASSWORD)

    def test_a_mismatched_or_weak_password_is_refused_rather_than_stored(self):
        """Django's validators come along with BaseUserCreationForm for free. This pins that
        they are actually running, since a hand-rolled form could quietly skip them.
        """
        assert User.objects.filter(email="donatello@example.com").count() == 0
        self.post_add(password2="something-else-and-long-enough")
        assert not User.objects.filter(email="donatello@example.com").exists()

        self.post_add(password1="password", password2="password")
        assert not User.objects.filter(email="donatello@example.com").exists(), "a common password is refused"

    def test_the_change_page_shows_the_hash_and_offers_no_box_to_type_a_password(self):
        """Editing a member cannot set a password. The hash is displayed so a librarian can see
        the account has one; setting one is the invitation's job and resetting one is not built.
        """
        html = self.change_page(self.member).content.decode()
        assert "pbkdf2_" in html, "the stored hash is displayed"
        assert 'name="password"' not in html

    def test_typing_a_password_into_the_change_page_changes_nothing(self):
        """The edit-side twin of the plaintext-box defect. A crafted POST cannot put a password
        in through a field that is not in the form.
        """
        before = self.member.password
        self.post_change(self.member, password="not-the-members-password")
        assert User.objects.get(pk=self.member.pk).password == before

    def test_the_dates_are_displayed_and_never_written(self):
        """date_joined and last_login are Django's to write. Listed in the fieldsets so a
        librarian can see them, kept out of the form so a POST cannot invent a join date.
        """
        form = self.change_page(self.member).context["adminform"].form
        assert "date_joined" not in form.fields
        assert "last_login" not in form.fields

    def test_a_member_can_be_made_a_librarian_at_this_screen(self):
        """The role has to be settable somewhere, since public signup is gone and
        createsuperuser only ever makes the first one.
        """
        self.post_change(self.member, role=User.Roles.LIBRARIAN)
        assert User.objects.get(pk=self.member.pk).is_librarian

    def test_this_screen_cannot_grant_superuser(self):
        """is_superuser is what createsuperuser does, one person. Left out of the fieldsets so
        it cannot be ticked, which also means a crafted POST cannot set it.
        """
        form = self.change_page(self.member).context["adminform"].form
        assert "is_superuser" not in form.fields

        self.post_change(self.member, is_superuser="on")
        assert not User.objects.get(pk=self.member.pk).is_superuser

    def test_the_list_orders_members_by_email_address(self):
        """The reader User.Meta.ordering has been waiting for. MemberAdmin declares no ordering
        of its own, so if this order ever changes, it changed in the model where it belongs.
        """
        for first, last, email in (
            ("Zoe", "Vega", "zoe@example.com"),
            ("April", "O'Neil", "april@example.com"),
            ("Mike", "Jones", "mike@example.com"),
        ):
            User.objects.create_user(email, password=PASSWORD, first_name=first, last_name=last)
        listed = [member.email for member in self.changelist().context["cl"].queryset]
        # michelangelo before mike, which is the whole reason this list is spelled out rather
        # than left to sorted(): a changelist that ordered by first_name would still pass a test
        # that only compared against sorted().
        assert listed == [
            "april@example.com",
            "michelangelo@example.com",
            "mike@example.com",
            "sam@example.com",
            "zoe@example.com",
        ]

    def test_a_member_is_found_by_typing_part_of_their_email_address(self):
        """search_fields that is never exercised is search_fields that is broken."""
        response = self.changelist(q="michel")
        listed = [member.email for member in response.context["cl"].queryset]
        assert listed == ["michelangelo@example.com"]

    def test_only_librarians_appear_under_the_librarian_filter(self):
        User.objects.create_user(
            "casey@example.com", password=PASSWORD, first_name="Casey", last_name="Jones", role=User.Roles.LIBRARIAN
        )
        response = self.changelist(role=User.Roles.LIBRARIAN)
        listed = {member.email for member in response.context["cl"].queryset}
        assert listed == {"casey@example.com", "sam@example.com"}


class InviteAdminTests(TestCase):
    """The invitation list a librarian checks before wondering whether they already invited her."""

    def setUp(self):
        self.librarian = User.objects.create_superuser(
            email="sam@example.com", password=PASSWORD, first_name="Sam", last_name="Agnew"
        )
        self.client.force_login(self.librarian)
        self.invite = Invite.objects.create_for("donatello@example.com", created_by=self.librarian)

    def changelist(self, **params):
        response = self.client.get(reverse("admin:users_invite_changelist"), params)
        assert response.status_code == 200, "signed in as staff, so this should not be a login redirect"
        return response

    def test_the_list_shows_who_was_invited_and_by_whom(self):
        """The sender is identified by name, so the assertion is on a name. An invitation list
        is no place for a member's email address."""
        html = self.changelist().content.decode()
        assert "donatello@example.com" in html
        assert "Sam Agnew" in html, "the sending librarian is named, not just their id"
        assert "sam@example.com" not in html
        assert "expires" in html.lower()

    def test_the_list_never_shows_a_token(self):
        """The token is a link that works as it is. Printing it on a screen puts a usable
        invitation in front of anybody allowed to look at the list.
        """
        assert self.invite.token() not in self.changelist().content.decode()

    def test_the_filter_divides_links_that_still_work_from_links_that_do_not(self):
        """The question at the table is "which are outstanding", and expiry and use are both
        reasons a link is not. Each row is also asked directly, so the filter and Invite.is_usable
        cannot drift apart without one of the two assertions failing.
        """
        used = Invite.objects.create_for("rafael@example.com", created_by=self.librarian)
        used.used_at = timezone.now()
        used.save()
        lapsed = Invite.objects.create_for("leonardo@example.com", created_by=self.librarian)
        lapsed.expires_at = timezone.now() - timedelta(days=1)
        lapsed.save()

        live = [invite.email for invite in self.changelist(live="yes").context["cl"].queryset]
        not_live = [invite.email for invite in self.changelist(live="no").context["cl"].queryset]

        assert live == ["donatello@example.com"]
        assert sorted(not_live) == ["leonardo@example.com", "rafael@example.com"]
        assert [invite.is_usable for invite in Invite.objects.order_by("email")] == [True, False, False]

    def test_nothing_can_be_typed_into_an_invitation(self):
        """Read-only means the detail page has no editable field at all, so there is nothing to
        submit and nothing for a forged POST to change.
        """
        form = self.client.get(reverse("admin:users_invite_change", args=[self.invite.pk])).context["adminform"].form
        assert form.fields == {}

        self.client.post(
            reverse("admin:users_invite_change", args=[self.invite.pk]),
            {"email": "shredder@example.com", "expires_at": "2099-01-01 00:00:00"},
        )
        self.invite.refresh_from_db()
        assert self.invite.email == "donatello@example.com"

    def test_invitations_cannot_be_added_or_deleted_from_the_admin(self):
        """Adding one here would bypass the mail that tells the person about it, and deleting one
        is not revoking one: expiry and use are what decide whether a link opens the page.
        """
        assert self.client.post(reverse("admin:users_invite_add"), {"email": "shredder@example.com"}).status_code == 403
        assert not Invite.objects.filter(email="shredder@example.com").exists()

        assert self.client.post(reverse("admin:users_invite_delete", args=[self.invite.pk])).status_code == 403
        assert Invite.objects.filter(pk=self.invite.pk).exists()

    def test_the_list_names_the_sender_without_a_query_per_row(self):
        """Every row shows a librarian's name, so the queryset has to join for it rather than ask
        once per invitation.
        """
        queryset = InviteAdmin(Invite, admin.site).get_queryset(RequestFactory().get("/"))
        assert "created_by" in queryset.query.select_related
