"""
# Docstring here
"""

from django.contrib.auth.models import AbstractUser
from django.db import models

from .managers import LibrarianManager, MemberManager


class CanonicalEmailField(models.EmailField):
    """An email address is an identity here, so case is not part of it.

    Mail itself treats the local part as case-insensitive, so "June@" and "june@" are
    one member. save() lowercases so the object in Python and the row in Postgres agree.
    """

    def get_prep_value(self, value):
        if isinstance(value, str):
            value = value.lower()
        return super().get_prep_value(value)


class User(AbstractUser):
    """
    # Docstring here
    """

    # The importer dedupes on this and the invite flow will look members up by it.
    email = CanonicalEmailField("email address", blank=False, unique=True)

    # A member has no handle. Keeping the inherited column would mean storing a copy of
    # the email and trusting the two to agree.
    username = None
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ()

    phone_number = models.CharField(max_length=20, blank=True)
    home_address = models.TextField(blank=True)

    class Standings(models.TextChoices):
        """
        Eventually will contain more values based off of policy decisions.
        """

        TRIAL = "TRIAL", "Trial"
        UNRESTRICTED = "UNRESTRICTED", "Unrestricted"

    class Roles(models.TextChoices):
        """
        Eventually will contain more values as development progresses.
        """

        MEMBER = "MEMBER", "Member"
        LIBRARIAN = "LIBRARIAN", "Librarian"

    # Choice fields
    base_role = Roles.MEMBER
    role = models.CharField(max_length=50, choices=Roles.choices, default=Roles.MEMBER)
    current_standing = models.CharField(max_length=50, choices=Standings.choices, default=Standings.TRIAL)

    objects = MemberManager()

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.lower()

        # A new row takes its role from base_role, which is how the Librarian proxy
        # produces a librarian.
        if not self.pk and self.role == self._meta.get_field("role").get_default():
            self.role = self.base_role
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.first_name} {self.last_name}, {self.email}"


class Librarian(User):
    # This sets the user role to LIBRARIAN during record creation
    base_role = User.Roles.LIBRARIAN

    # Ensures queries on the Librarian model return only Librarians
    objects = LibrarianManager()

    class Meta:
        proxy = True
