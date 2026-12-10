"""Members, their standing, and the invitation that turns a stranger into one."""

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core import signing
from django.db import models
from django.utils import timezone

from .managers import InviteManager, LibrarianManager, MemberManager


class CanonicalEmailField(models.EmailField):
    """An email address is an identity here, so case is not part of it.

    Mail itself treats the local part as case-insensitive, so "Leonardo@" and "leonardo@"
    are one member. get_prep_value covers lookups and the row; pre_save covers the object in
    Python, which is what lets an invitation's email address be compared to a member's.
    """

    def get_prep_value(self, value):
        """Lowercase lookups, so a filter matches whichever way the email address was typed."""
        if isinstance(value, str):
            value = value.lower()
        return super().get_prep_value(value)

    def pre_save(self, model_instance, add):
        """Lowercase the object as well, so it agrees with the row it is about to write."""
        value = super().pre_save(model_instance, add)
        if isinstance(value, str) and value != value.lower():
            value = value.lower()
            setattr(model_instance, self.attname, value)
        return value


class User(AbstractUser):
    """A person the library has let in, known by their email address.

    There is no username, the email address is the identity and it is unique. Standing is the
    gate on what a newer member may borrow and role says who has stewardship duties, but
    nothing enforces either yet.
    """

    # The importer dedupes on this and the invite flow will look members up by it.
    email = CanonicalEmailField("email address", blank=False, unique=True)

    # A member has no handle. Keeping the inherited column would mean storing a copy of
    # the email and trusting the two to agree.
    username = None
    USERNAME_FIELD = "email"
    # What createsuperuser asks for. Left empty, it makes the first librarian with no name.
    REQUIRED_FIELDS = ("first_name", "last_name")

    # AbstractUser leaves both blank, which is the only reason a member with no name could be made
    # at all. Set on the model so every form takes the rule from here, including any built later.
    first_name = models.CharField(max_length=150, blank=False)
    last_name = models.CharField(max_length=150, blank=False)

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

    # Alphabetical by email address, because that is what a member is known by and it is the only
    # answer anything listing people needs. The admin's changelist has no ordering of its own, so
    # this is what it uses.
    class Meta:
        ordering = ("email",)

    objects = MemberManager()

    def save(self, *args, **kwargs):
        """A new row takes its role from base_role, which is how the Librarian proxy produces
        a librarian. A role asked for explicitly, like a superuser's, is left alone.
        """
        if not self.pk and self.role == self._meta.get_field("role").get_default():
            self.role = self.base_role
        return super().save(*args, **kwargs)

    def __str__(self):
        """What a page calls a person. The email address stays out of it, because every template that
        names somebody reaches for this one line."""
        return f"{self.first_name} {self.last_name}"

    @property
    def is_librarian(self):
        """Whether stewardship duties fall to this person.

        A role a librarian grants rather than a value somebody chooses about themselves, which
        is what makes it safe to gate a screen on.
        """
        return self.role == self.Roles.LIBRARIAN


class Librarian(User):
    """A member with stewardship duties, as a proxy so there stays one table of people.

    Created through this, the row gets the LIBRARIAN role, and querying it returns only
    librarians.
    """

    # This sets the user role to LIBRARIAN during record creation
    base_role = User.Roles.LIBRARIAN

    # Ensures queries on the Librarian model return only Librarians
    objects = LibrarianManager()

    class Meta:
        proxy = True


class Invite(models.Model):
    """A librarian's offer to let one email address become a member, over a signed link.

    Membership is granted by a person rather than by a form, because the library decides
    who joins. The token is stateless and carries nothing but this row's pk. The row is
    what decides whether the link still works.
    """

    # The email address a member will be created from, canonicalized the same way a member's is
    # so the two can be compared. Not unique: a librarian may send another once one lapses.
    email = CanonicalEmailField("email address")

    # Null once the librarian who sent it is gone. An invitation should not vanish because
    # a person's account did.
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="invitations_sent"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    # The only clock the app uses for expiry. signing's own max_age is deliberately unused.
    expires_at = models.DateTimeField()
    # Stamped when somebody completes the page the link opens, so a link works once.
    used_at = models.DateTimeField(null=True, blank=True)

    objects = InviteManager()

    # Namespaces the signature, so a token minted for some other feature cannot be read as
    # an invitation even though both are signed with the same key.
    SIGNING_SCOPE = "users.Invite"

    class Meta:
        # Newest first, so the screen a librarian works from shows the live invitations
        # before the lapsed ones.
        ordering = ("-created_at", "id")

    def __str__(self):
        return f"invitation for {self.email}"

    def token(self):
        """The string that goes into the link. Carries this row's pk and nothing else."""
        return signing.dumps({"pk": self.pk}, salt=self.SIGNING_SCOPE)

    @classmethod
    def from_token(cls, token):
        """The invitation a link refers to, or None when the link is not usable.

        Forged, tampered, signed with a rotated SECRET_KEY, and pointing at a deleted row
        all look the same from here: there is no invitation behind the link. The view turns
        that into a single 404 rather than telling a stranger which of the four it was.
        """
        try:
            payload = signing.loads(token, salt=cls.SIGNING_SCOPE)
        except signing.BadSignature:
            return None
        return cls.objects.filter(pk=payload.get("pk")).first()

    @property
    def is_usable(self):
        """Whether the link still opens the completion page. The only place that asks."""
        return self.used_at is None and self.expires_at > timezone.now()
