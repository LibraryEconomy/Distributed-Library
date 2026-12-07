"""Tests for users.models.

Most of these are SimpleTestCase, asserting on field defaults and class attributes
with no database. EmailUniquenessTests is the exception: uniqueness is enforced by
the schema, so proving it needs rows.
"""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.forms import modelform_factory
from django.test import SimpleTestCase, TestCase

from users.models import Librarian, User


class UserDefaultTests(SimpleTestCase):
    def test_new_members_are_members_not_librarians(self):
        assert User(email="neighbor@example.com").role == User.Roles.MEMBER

    def test_new_members_start_on_trial(self):
        """Trial is the intended policy gate -- fewer items, shorter holds -- but
        nothing in the app enforces the difference yet, and whether the concept
        survives at all is a question for the membership."""
        assert User(email="neighbor@example.com").current_standing == User.Standings.TRIAL

    def test_librarian_proxy_declares_its_base_role(self):
        """User.save() copies base_role into role on insert, which is how a Librarian
        created through the proxy ends up with the LIBRARIAN role.

        Note this is the only place the role distinction currently does anything:
        no view, mixin or template consults `role`, so any logged-in member can
        currently edit any item.
        """
        assert Librarian.base_role == User.Roles.LIBRARIAN
        assert User.base_role == User.Roles.MEMBER

    def test_contact_fields_are_not_schema_required(self):
        """The other side of the characterization test this replaces.

        These were blank=False while CustomUserCreationForm never collected them, so
        signup wrote empty strings into columns the schema insisted on. Nothing
        collects them now, so the schema must not demand them -- a member who attends
        a meeting and gets approved should not be blocked over a missing street number.
        """
        required = {f.name for f in User._meta.get_fields() if getattr(f, "blank", True) is False}

        for field in ["phone_number", "home_address"]:
            with self.subTest(field=field):
                assert field not in required, f"{field} is required again while nothing collects it"

    def test_cross_streets_is_gone(self):
        """An NYC street-grid assumption that the members sheet never had a column for."""
        assert "cross_streets" not in {f.name for f in User._meta.get_fields()}

    def test_email_is_the_unique_key(self):
        """The importer dedupes on it and the invite flow will find members by it.

        blank is False because Postgres treats '' as a value, allowing one member
        without an address would mean rejecting the second one, which is a worse
        failure than asking for it.
        """
        email = User._meta.get_field("email")
        assert email.unique is True
        assert email.blank is False


class EmailUniquenessTests(TestCase):
    """Two members cannot share one address, and the two ways of creating a member
    meet that rule in different places."""

    @classmethod
    def setUpTestData(cls):
        User.objects.create(email="neighbor@example.com")

    def test_a_second_member_cannot_claim_the_same_email(self):
        """full_clean() is what a form or an admin edit hits; the raw IntegrityError is
        what the importer hits, because save() does not validate. Both are asserted so
        the constraint is pinned at the model and in the schema, not just in the
        migration that already ran."""
        duplicate = User(email="neighbor@example.com")
        with self.assertRaises(ValidationError) as caught:
            duplicate.full_clean()
        assert "email" in caught.exception.error_dict, "the duplicate should be blamed on email"

        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create(email="neighbor@example.com")

    def test_a_member_can_be_created_from_a_name_and_an_email_alone(self):
        """What blank=True is actually for. create() never asks, so asserting the
        attribute alone would prove nothing.

        All five intake columns are in the form so a required phone_number is
        something it can notice.
        """
        member_form = modelform_factory(
            User, fields=["first_name", "last_name", "email", "phone_number", "home_address"]
        )

        form = member_form({"first_name": "June", "last_name": "Neighbor", "email": "june@example.com"})
        assert form.is_valid(), form.errors
        assert form.save().phone_number == ""

        without_email = member_form({"first_name": "June", "last_name": "Neighbor"})
        assert not without_email.is_valid(), "email is the one intake field a member cannot be created without"
        assert "email" in without_email.errors


class EmailIdentityTests(TestCase):
    """A member IS their email address.

    The manager is exercised directly because the invite flow and the importer both go
    through it, and login is exercised through the client rather than by reading
    attributes -- USERNAME_FIELD is consulted by Django's own backend, so only a real
    sign-in proves it is wired up.
    """

    PASSWORD = "sunny-bicycle"

    def test_the_manager_creates_a_member_from_an_email(self):
        member = User.objects.create_user("neighbor@example.com", password=self.PASSWORD)
        assert member.email == "neighbor@example.com"
        assert member.has_usable_password()
        assert member.role == User.Roles.MEMBER, "the manager must not skip User.save()'s role assignment"

    def test_a_librarian_created_through_the_proxy_is_a_librarian(self):
        """save() assigns base_role on insert, and that mechanism is the only reason the
        proxy produces a librarian. Pinned here so refining it cannot quietly demote them."""
        assert Librarian.objects.create_user("chief@example.com", self.PASSWORD).role == User.Roles.LIBRARIAN

    def test_a_superuser_is_a_librarian(self):
        """Whoever can sign in to the admin runs the catalog, so the two identities
        should not disagree. save() hands every new row its base_role, which is exactly
        the rule that would demote this one back to member."""
        chief = User.objects.create_superuser("root@example.com", self.PASSWORD)
        assert chief.role == User.Roles.LIBRARIAN
        assert chief.is_staff and chief.is_superuser

    def test_a_member_cannot_be_created_without_an_email(self):
        for empty in ("", None):
            with self.subTest(email=empty), self.assertRaises(ValueError):
                User.objects.create_user(empty)

    def test_an_invited_member_can_await_a_password(self):
        """create_user(email) with no password is what an invitation will produce. An
        unusable password means nobody can sign in to a row nobody has claimed yet."""
        assert User.objects.create_user("invited@example.com").has_usable_password() is False

    def test_a_member_has_no_username(self):
        """There is no second identifier to keep in agreement with the first.
        Django leaves the attribute present and set to None,
        so this checks the fields rather than hasattr()."""
        assert "username" not in {f.name for f in User._meta.get_fields()}

    def test_two_casings_of_one_address_are_one_member(self):
        """The failure prevented here is a person quietly becoming two members, each
        with its own borrowing history, because Postgres compares strings exactly."""
        member = User.objects.create_user("Row16@Example.com", password=self.PASSWORD)
        assert member.email == "row16@example.com", "the object in Python must agree with the row"
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user("row16@example.com", password=self.PASSWORD)

    def test_the_importer_can_get_or_create_across_casings(self):
        """get_or_create is the importer's idiom and it filters before it inserts, so
        lookups need normalising too -- normalising writes alone would insert a twin."""
        User.objects.create_user("row16@example.com", password=self.PASSWORD)
        member, created = User.objects.get_or_create(email="ROW16@EXAMPLE.COM")
        assert created is False
        assert member.email == "row16@example.com"
        assert User.objects.count() == 1

    def test_a_member_signs_in_with_their_email_in_any_casing(self):
        """Typing one's own address with a capital letter has to work, because there is
        no other way in and no password reset yet to recover from it."""
        User.objects.create_user("neighbor@example.com", password=self.PASSWORD)
        assert self.client.login(username="NEIGHBOR@example.com", password=self.PASSWORD)
        # The negative control: a login assertion that is always true would pass this too.
        assert not self.client.login(username="neighbor@example.com", password="wrong-bicycle")


class LibrarianQueryTests(TestCase):
    """The proxy's manager filters.

    Deleting the filter leaves every other test green: the proxy tests assert base_role
    and create_user's role, both of which hold whether or not the queryset restricts
    anything.
    """

    PASSWORD = "sunny-bicycle"

    def test_the_librarian_queryset_sees_only_librarians(self):
        librarian = Librarian.objects.create_user("chief@example.com", password=self.PASSWORD)
        member = User.objects.create_user("neighbor@example.com", password=self.PASSWORD)
        assert list(Librarian.objects.all()) == [librarian]
        # The negative control: the member is in the table and simply not returned, so a
        # setup that failed to create them could not pass this either.
        assert member in User.objects.all()
