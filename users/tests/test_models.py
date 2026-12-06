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
        assert User(username="neighbor").role == User.Roles.MEMBER

    def test_new_members_start_on_trial(self):
        """Trial is the intended policy gate -- fewer items, shorter holds -- but
        nothing in the app enforces the difference yet, and whether the concept
        survives at all is a question for the membership."""
        assert User(username="neighbor").current_standing == User.Standings.TRIAL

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
        User.objects.create(username="neighbor", email="neighbor@example.com")

    def test_a_second_member_cannot_claim_the_same_email(self):
        """full_clean() is what a form or an admin edit hits; the raw IntegrityError is
        what the importer hits, because save() does not validate. Both are asserted so
        the constraint is pinned at the model and in the schema, not just in the
        migration that already ran."""
        duplicate = User(username="other-neighbor", email="neighbor@example.com")
        with self.assertRaises(ValidationError) as caught:
            duplicate.full_clean()
        assert "email" in caught.exception.error_dict, "the duplicate should be blamed on email"

        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create(username="second-neighbor", email="neighbor@example.com")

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
