"""Managers for members and invitations.

A manager reaches the class it is attached to through ``self.model``, so there is no import of
``users.models`` here and no circular import to work around.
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
        if not (extra_fields.get("first_name") and extra_fields.get("last_name")):
            raise ValueError("A member is a person, so they have a first name and a last name.")
        user = self.model(email=self.normalize_email(email), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        """A sign-in for the admin, which makes that person a librarian too."""
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        # A superuser is made a librarian too, so whoever can change everything approves members.
        extra_fields.setdefault("role", self.model.Roles.LIBRARIAN)
        if extra_fields.get("is_staff") is not True or extra_fields.get("is_superuser") is not True:
            raise ValueError("A superuser must have is_staff and is_superuser set to True.")
        return self.create_user(email, password, **extra_fields)


class LibrarianManager(MemberManager):
    """Creation stays email-based, so ``Librarian.objects.create_user()`` works."""

    def get_queryset(self, *args, **kwargs):
        """Only the rows whose role is LIBRARIAN."""
        results = super().get_queryset(*args, **kwargs)
        return results.filter(role=self.model.Roles.LIBRARIAN)


class InviteQuerySet(models.QuerySet):
    """Whether an invitation still works, answered in both directions."""

    def live(self):
        """Invitations whose link still opens the completion page.

        The queryset form of ``Invite.is_usable``. The row's answer and this one have to agree,
        because a rule with two homes drifts.
        """
        return self.filter(used_at__isnull=True, expires_at__gt=timezone.now())

    def lapsed(self):
        """The complement: somebody finished it, or the window closed."""
        return self.exclude(used_at__isnull=True, expires_at__gt=timezone.now())


class InviteManager(models.Manager.from_queryset(InviteQuerySet)):
    """Invitations are created here so the length of the window is one expression.

    The length comes from ``settings.INVITE_VALID_DAYS``, a value a chapter changes.
    """

    def create_for(self, email, created_by):
        return self.create(
            email=email,
            created_by=created_by,
            expires_at=timezone.now() + timedelta(days=settings.INVITE_VALID_DAYS),
        )
