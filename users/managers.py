"""Managers for members and invitations.

Nothing here imports users.models -- a manager reaches the class it is attached to
through self.model, which is also what keeps this out of a circular import.
"""

from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import BaseUserManager
from django.db import models
from django.utils import timezone


class MemberManager(BaseUserManager):
    """Members are created by email address, because that is what a member is known by."""

    def create_user(self, email, password=None, **extra_fields):
        """Create a member by email address. Without a password the row exists but nobody can
        sign in to it, which is what an unanswered invitation looks like.
        """
        if not email:
            raise ValueError("A member is identified by their email address.")
        user = self.model(email=self.normalize_email(email), **extra_fields)
        # password=None leaves the account unusable until one is set, which is what an
        # invitation completes.
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        """A sign-in for the admin, which makes that person a librarian too."""
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        # Whoever can sign in to the admin is a librarian.
        extra_fields.setdefault("role", self.model.Roles.LIBRARIAN)
        if extra_fields.get("is_staff") is not True or extra_fields.get("is_superuser") is not True:
            raise ValueError("A superuser must have is_staff and is_superuser set to True.")
        return self.create_user(email, password, **extra_fields)


class LibrarianManager(MemberManager):
    """Inherits the email-based creation so Librarian.objects.create_user() works too."""

    def get_queryset(self, *args, **kwargs):
        """Only the rows whose role is LIBRARIAN."""
        results = super().get_queryset(*args, **kwargs)
        return results.filter(role=self.model.Roles.LIBRARIAN)


class InviteManager(models.Manager):
    """Invitations are created here so the length of the window is one expression.

    The length is a setting rather than a number written here,
    so it can be configurable by librarians.
    """

    def create_for(self, email, created_by):
        return self.create(
            email=email,
            created_by=created_by,
            expires_at=timezone.now() + timedelta(days=settings.INVITE_VALID_DAYS),
        )
