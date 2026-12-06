"""
# Docstring here
"""

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models


class User(AbstractUser):
    """
    # Docstring here
    """

    # The importer dedupes on this and the invite flow will look members up by it.
    email = models.EmailField("email address", blank=False, unique=True)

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

    def save(self, *args, **kwargs):
        # If a new user, set the user's role based off the
        # base_role property

        if not self.pk:
            self.role = self.base_role
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.first_name} {self.last_name}, {self.email}"


class LibrarianManager(BaseUserManager):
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
