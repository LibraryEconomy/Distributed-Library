"""Tests for users.models.

Field defaults and class attributes are asked without a database. Anything that has to be true in
the schema is asked with rows.
"""

import json
from datetime import timedelta

from django.core import signing
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.forms import modelform_factory
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from users.models import Invite, Librarian, User


class UserDefaultTests(SimpleTestCase):
    """What a brand new member gets without anybody setting anything."""

    def test_new_members_are_members_not_librarians(self):
        assert User(email="michelangelo@example.com").role == User.Roles.MEMBER

    def test_new_members_start_on_trial(self):
        """Trial is the intended gate on what a newer member may borrow and nothing
        enforces the difference, so this pins the default rather than the policy."""
        assert User(email="michelangelo@example.com").current_standing == User.Standings.TRIAL

    def test_librarian_proxy_declares_its_base_role(self):
        """Each class declares the role its rows start with, which is the only reason the proxy
        produces librarians."""
        assert Librarian.base_role == User.Roles.LIBRARIAN
        assert User.base_role == User.Roles.MEMBER

    def test_a_member_may_leave_the_contact_fields_blank(self):
        """Nobody is turned away at the door over a missing street number."""
        required = {f.name for f in User._meta.get_fields() if getattr(f, "blank", True) is False}

        for field in ["phone_number", "home_address"]:
            with self.subTest(field=field):
                assert field not in required, f"{field} became required."

    def test_the_email_address_is_unique_and_cannot_be_left_blank(self):
        """A member is known by this alone, so it is unique and it is always asked for.

        ``blank`` is False because Postgres treats ``''`` as a value: admitting one member with no
        address means refusing the next one, which is a worse failure than asking for it.
        """
        email = User._meta.get_field("email")
        assert email.unique is True
        assert email.blank is False

    def test_members_are_named_not_numbered(self):
        """Both halves, because they close different doors: blank is what every form refuses on,
        and REQUIRED_FIELDS is what makes createsuperuser ask. Without the second the first
        librarian arrives with no name at all."""
        for name in ("first_name", "last_name"):
            assert User._meta.get_field(name).blank is False
        assert User.REQUIRED_FIELDS == ("first_name", "last_name")


class MemberNamingTests(SimpleTestCase):
    """What a member is called when a page names them."""

    def test_a_person_is_named_without_their_email_address(self):
        """Naming a person prints their name, so a screen that merely names somebody cannot print
        their email address."""
        member = User(first_name="Donatello", last_name="Hamato", email="donatello@example.com")
        assert str(member) == "Donatello Hamato"


class EmailUniquenessTests(TestCase):
    """Two members cannot share one address, and the two ways of creating a member
    meet that rule in different places."""

    @classmethod
    def setUpTestData(cls):
        User.objects.create(first_name="Michelangelo", last_name="Hamato", email="michelangelo@example.com")

    def test_a_second_member_cannot_claim_the_same_email(self):
        """Both doors: ``full_clean()`` is where a form refuses, and a raw ``IntegrityError`` is
        where a write that skips validation reaches. Asserting only the first would leave the
        constraint trusted in the schema rather than proved."""
        duplicate = User(first_name="Michelangelo", last_name="Hamato", email="michelangelo@example.com")
        with self.assertRaises(ValidationError) as caught:
            duplicate.full_clean()
        assert "email" in caught.exception.error_dict, "the duplicate should be blamed on email"

        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create(first_name="Michelangelo", last_name="Hamato", email="michelangelo@example.com")

    def test_a_member_can_be_created_from_a_name_and_an_email_alone(self):
        """What ``blank=True`` is for: nothing asks on a member's behalf, so the attribute alone
        would prove nothing. All five intake columns are in the form, so a ``phone_number`` that
        turned required is something this notices."""
        member_form = modelform_factory(
            User, fields=["first_name", "last_name", "email", "phone_number", "home_address"]
        )

        form = member_form({"first_name": "Mona", "last_name": "Lisa", "email": "monalisa@example.com"})
        assert form.is_valid(), form.errors
        assert form.save().phone_number == ""

        without_email = member_form({"first_name": "Mona", "last_name": "Lisa"})
        assert not without_email.is_valid(), "email is the one intake field a member cannot be created without"
        assert "email" in without_email.errors


class EmailIdentityTests(TestCase):
    """A member is their email address.

    Creation goes through the manager, because that is the door every member comes through, and
    sign-in goes through the client rather than by reading attributes: ``USERNAME_FIELD`` is
    consulted by Django's own backend, so only a real sign-in proves it is wired up.
    """

    PASSWORD = "sunny-bicycle"

    def test_the_manager_creates_a_member_from_an_email_and_a_name(self):
        member = User.objects.create_user(
            "michelangelo@example.com", password=self.PASSWORD, first_name="Michelangelo", last_name="Hamato"
        )
        assert member.email == "michelangelo@example.com"
        assert member.has_usable_password()
        assert member.role == User.Roles.MEMBER, "the manager must not skip User.save()'s role assignment"

    def test_the_librarian_proxy_creates_a_librarian(self):
        """The insert assigns the declared role, and that mechanism is the only reason the proxy
        produces a librarian. Pinned through ``is_librarian``, because that is what a screen turns
        on."""
        assert Librarian.objects.create_user(
            "splinter@example.com", self.PASSWORD, first_name="Splinter", last_name="Yoshi"
        ).is_librarian

    def test_a_superuser_is_a_librarian(self):
        """Whoever can reach the admin runs the catalog, so the two identities cannot disagree.
        The insert hands every new row its declared role, which is the rule that would demote this
        one."""
        chief = User.objects.create_superuser(
            "shredder@example.com", self.PASSWORD, first_name="Oroku", last_name="Saki"
        )
        assert chief.is_librarian
        assert chief.role == User.Roles.LIBRARIAN
        assert chief.is_staff and chief.is_superuser

    def test_an_ordinary_member_is_not_a_librarian(self):
        """The refusal the invitation screen exists to make."""
        assert not User.objects.create_user(
            "karai@example.com", self.PASSWORD, first_name="Karai", last_name="Hamato"
        ).is_librarian

    def test_a_member_cannot_be_created_without_an_email(self):
        named = {"first_name": "Casey", "last_name": "Jones"}
        for empty in ("", None):
            with self.subTest(email=empty), self.assertRaises(ValueError):
                User.objects.create_user(empty, **named)

    def test_a_member_cannot_be_created_without_a_name(self):
        """The email is not the whole of a member. Absent and blank are both refused, and each
        half alone, so a guard that checked only one of them cannot pass."""
        incomplete = {
            "neither": {},
            "a first name alone": {"first_name": "Casey"},
            "a last name alone": {"last_name": "Jones"},
            "an empty first name": {"first_name": "", "last_name": "Jones"},
            "an empty last name": {"first_name": "Casey", "last_name": ""},
        }
        for label, names in incomplete.items():
            with self.subTest(name=label), self.assertRaises(ValueError):
                User.objects.create_user("casey@example.com", **names)

    def test_a_member_with_no_password_cannot_sign_in(self):
        """An unclaimed row has no password, and an unusable password means nobody can sign in
        to it."""
        assert (
            User.objects.create_user(
                "leatherhead@example.com", first_name="Leatherhead", last_name="Hamato"
            ).has_usable_password()
            is False
        )

    def test_a_member_has_no_username(self):
        """There is no second identifier to keep in agreement with the first.
        Django leaves the attribute present and set to None,
        so this checks the fields rather than hasattr()."""
        assert "username" not in {f.name for f in User._meta.get_fields()}

    def test_two_casings_of_one_email_address_are_one_member(self):
        """The failure prevented here is a person quietly becoming two members, each
        with its own borrowing history, because Postgres compares strings exactly."""
        member = User.objects.create_user(
            "Leonardo@Example.com", password=self.PASSWORD, first_name="Leonardo", last_name="Hamato"
        )
        assert member.email == "leonardo@example.com", "the object in Python must agree with the row"
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user(
                "leonardo@example.com", password=self.PASSWORD, first_name="Leonardo", last_name="Hamato"
            )

    def test_a_lookup_by_email_matches_either_casing(self):
        """A lookup filters before it inserts, so normalising writes alone would let a twin
        through."""
        User.objects.create_user(
            "leonardo@example.com", password=self.PASSWORD, first_name="Leonardo", last_name="Hamato"
        )
        member, created = User.objects.get_or_create(email="LEONARDO@EXAMPLE.COM")
        assert created is False
        assert member.email == "leonardo@example.com"
        assert User.objects.count() == 1

    def test_a_member_signs_in_with_their_email_in_any_casing(self):
        """Typing one's own address with a capital letter has to work: the email address is the
        only thing a member types to get in."""
        User.objects.create_user(
            "michelangelo@example.com", password=self.PASSWORD, first_name="Michelangelo", last_name="Hamato"
        )
        assert self.client.login(username="MICHELANGELO@example.com", password=self.PASSWORD)
        # The negative control: a login assertion that is always true would pass this too.
        assert not self.client.login(username="michelangelo@example.com", password="wrong-bicycle")


class LibrarianQueryTests(TestCase):
    """The proxy's manager filters, and no other test would notice if it stopped. The rest assert
    a role on a row, which holds whether or not the queryset restricts anything.
    """

    PASSWORD = "sunny-bicycle"

    def test_the_librarian_queryset_sees_only_librarians(self):
        librarian = Librarian.objects.create_user(
            "splinter@example.com", password=self.PASSWORD, first_name="Splinter", last_name="Yoshi"
        )
        member = User.objects.create_user(
            "michelangelo@example.com", password=self.PASSWORD, first_name="Michelangelo", last_name="Hamato"
        )
        assert list(Librarian.objects.all()) == [librarian]
        # The negative control: the member is in the table and not returned, so a setup that
        # failed to create them could not pass this either.
        assert member in User.objects.all()


class InviteTests(TestCase):
    """An invitation is a claim on an address with a clock on it.

    The token is exercised through its own API rather than through a URL, because what has to be
    true is that nobody can invent, reuse, or extend one.
    """

    @classmethod
    def setUpTestData(cls):
        cls.librarian = Librarian.objects.create_user(
            "splinter@example.com", password="sunny-bicycle", first_name="Splinter", last_name="Yoshi"
        )

    def invite(self, email="michelangelo@example.com"):
        return Invite.objects.create_for(email, created_by=self.librarian)

    def test_a_fresh_invitation_is_usable(self):
        assert self.invite().is_usable

    def test_the_length_of_the_window_is_a_setting(self):
        """The point of INVITE_VALID_DAYS: a chapter decides its own without anyone
        editing a manager."""
        with override_settings(INVITE_VALID_DAYS=3):
            invite = self.invite()
        assert abs(invite.expires_at - (timezone.now() + timedelta(days=3))) < timedelta(seconds=30)

    def test_an_expired_invitation_is_not_usable(self):
        invite = self.invite()
        invite.expires_at = timezone.now() - timedelta(seconds=1)
        invite.save()
        assert not invite.is_usable

    def test_a_used_invitation_is_not_usable(self):
        invite = self.invite()
        invite.used_at = timezone.now()
        invite.save()
        assert not invite.is_usable

    def test_a_token_leads_back_to_its_invitation(self):
        invite = self.invite()
        assert Invite.from_token(invite.token()) == invite

    def test_a_token_whose_payload_was_edited_is_rejected(self):
        """The realistic attack is somebody changing the number in their own link to point
        at someone else's invitation. The positive control in the same test is what makes
        this mean anything: a from_token that always returned None would pass without it."""
        invite = self.invite()
        assert Invite.from_token(invite.token()) == invite
        _, signature = invite.token().rsplit(":", 1)
        edited = signing.b64_encode(json.dumps({"pk": invite.pk + 1000}).encode()).decode()
        assert Invite.from_token(f"{edited}:{signature}") is None

    def test_a_token_minted_by_another_feature_is_rejected(self):
        """Anything else the app signs uses signing's default namespace. Without the scope
        on both ends, one of those tokens would open this flow, since the payload of both
        is just a pk."""
        invite = self.invite()
        borrowed = signing.dumps({"pk": invite.pk})
        assert Invite.from_token(borrowed) is None

    def test_a_token_signed_with_another_key_is_rejected(self):
        """The token has to be minted outside the override. Minting it inside signs and
        verifies with the same foreign key, which asserts nothing at all.
        """
        invite = self.invite()
        token = invite.token()
        assert Invite.from_token(token) == invite, "the same token is valid until the key changes"
        with override_settings(SECRET_KEY="a-key-nobody-published"):
            assert Invite.from_token(token) is None

    def test_a_token_for_a_deleted_invitation_is_rejected(self):
        invite = self.invite()
        token = invite.token()
        invite.delete()
        assert Invite.from_token(token) is None

    def test_nonsense_in_place_of_a_token_does_not_raise(self):
        assert Invite.from_token("not-even-a-token") is None

    def test_invitations_are_listed_newest_first(self):
        older = self.invite("donatello@example.com")
        newest = self.invite("raphael@example.com")
        # auto_now_add leaves the two differing only by microseconds, so the order would depend on
        # how fast the machine is. Pushing the later row forward with update() also moves its
        # version to the end of the heap, so a scan with no ORDER BY hands them back the wrong way
        # round rather than agreeing with storage order by luck.
        Invite.objects.filter(pk=newest.pk).update(created_at=timezone.now() + timedelta(days=1))
        assert list(Invite.objects.all()) == [newest, older]

    def test_an_invitation_survives_the_librarian_who_sent_it(self):
        """Nobody inherits a stranger's invitations, and the record of who was asked does
        not disappear when an account is deleted."""
        invite = self.invite()
        self.librarian.delete()
        invite.refresh_from_db()
        assert invite.created_by is None

    def test_an_invitation_remembers_its_email_address_in_one_casing(self):
        invite = self.invite("Michelangelo@Example.COM")
        assert invite.email == "michelangelo@example.com", "the object must agree with the row"
        invite.refresh_from_db()
        assert invite.email == "michelangelo@example.com"

    def test_the_queryset_agrees_with_the_invitation(self):
        """The queryset form of the same rule, and two spellings of one policy is the drift this
        pins: change one and a row sits on the wrong side of the filter while its own answer still
        says something else.
        """
        live = self.invite("michelangelo@example.com")
        used = self.invite("rafael@example.com")
        used.used_at = timezone.now()
        used.save()
        expired = self.invite("leonardo@example.com")
        expired.expires_at = timezone.now() - timedelta(seconds=1)
        expired.save()

        assert list(Invite.objects.live()) == [live]
        assert {invite.email for invite in Invite.objects.lapsed()} == {
            "rafael@example.com",
            "leonardo@example.com",
        }
        for invite in (live, used, expired):
            assert invite.is_usable == (invite in Invite.objects.live()), f"{invite.email} disagrees with itself"
