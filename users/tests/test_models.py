"""Tests for users.models.

SimpleTestCase only: these assert on field defaults and class attributes, which
need no database.
"""

from django.test import SimpleTestCase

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

    def test_contact_fields_are_required_at_the_schema_level(self):
        """CHARACTERIZATION TEST -- documents half of a bug, one field at a time.

        Each of these is blank=False, so the schema demands a value. The other half
        of the bug -- that CustomUserCreationForm inherits UserCreationForm.Meta
        fields and never collects them, so signup writes empty strings -- was
        confirmed by hand but is not exercised here, because saving needs a
        database. It gets a form-level test once signup is replaced by
        librarian-created invites.

        Asserted one field at a time rather than as a set, so that removing a field
        fails only its own line.
        """
        required = {f.name for f in User._meta.get_fields() if getattr(f, "blank", True) is False}

        for field in ["phone_number", "home_address", "cross_streets"]:
            with self.subTest(field=field):
                assert field in required, (
                    f"{field} is no longer required. If it was removed deliberately, delete its entry "
                    "from this test; the other fields still need guarding."
                )
