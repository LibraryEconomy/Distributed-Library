"""
# Docstring here
"""

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models


class CanonicalEmailField(models.EmailField):
    """An email address is an identity here, so case is not part of it.

    Mail itself treats the local part as case-insensitive, so "June@" and "june@" are
    one member. save() lowercases so the object in Python and the row in Postgres agree.
    """

    def get_prep_value(self, value):
        if isinstance(value, str):
            value = value.lower()
        return super().get_prep_value(value)


class MemberManager(BaseUserManager):
    """Members are created by email address, because that is what a member is known by."""

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("A member is identified by their email address.")
        user = self.model(email=self.normalize_email(email), **extra_fields)
        # password=None leaves the account unusable until one is set, which is what an
        # invitation completes.
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        # Whoever can sign in to the admin is a librarian.
        extra_fields.setdefault("role", User.Roles.LIBRARIAN)
        if extra_fields.get("is_staff") is not True or extra_fields.get("is_superuser") is not True:
            raise ValueError("A superuser must have is_staff and is_superuser set to True.")
        return self.create_user(email, password, **extra_fields)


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


class LibrarianManager(MemberManager):
    """Inherits the email-based creation so Librarian.objects.create_user() works too."""

    def get_queryset(self, *args, **kwargs):
        results = super().get_queryset(*args, **kwargs)
        return results.filter(role=User.Roles.LIBRARIAN)


class Librarian(User):
    # This sets the user role to LIBRARIAN during record creation
    base_role = User.Roles.LIBRARIAN

    # Ensures queries on the Librarian model return only Librarians
    objects = LibrarianManager()

    class Meta:
        proxy = True
