"""The catalog: what the library owns, what kind of thing each one is, and whether
it can be borrowed today.
"""

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.formats import date_format

from .managers import ItemManager


class ItemType(models.Model):
    """The vocabulary of things the library names, like Drill or Wheelchair.

    Two identical routers in the collection are two Items sharing one ItemType.
    """

    class Categories(models.TextChoices):
        """Fixed categories, stored as four-character codes rather than spelled out."""

        TOOLS = "tool", "Building/Power tools"
        KITCHEN = "kchn", "Kitchen"
        SPORTS = "sprt", "Sports Gear"
        CAMPING = "camp", "Camping Gear"
        CRAFTS = "craf", "Arts & Crafts"
        MUSIC = "musc", "Music Gear"
        ELECTRONICS = "elec", "Electronics"
        GARDENING = "gard", "Home & Gardening"
        PERSONAL = "pers", "Personal & Beauty"
        MEDICAL = "medi", "Medical Equipment"
        ANIMAL = "anim", "Pet/Animal Care"

    name = models.CharField(max_length=200, blank=False)
    category = models.CharField(max_length=4, choices=Categories.choices, blank=False)

    class Meta:
        ordering = ("name", "category")
        # The collection may hold two drills with the same name; the vocabulary may not.
        unique_together = (("name", "category"),)

    def __str__(self):
        """How this reads to a person, in an admin dropdown, or a command's report."""
        return f"{self.name} ({self.get_category_display()})"


class Item(models.Model):
    """One physical thing somebody is holding for the library.

    Custody is two columns: current_holder is where it is now, bottomliner is where it
    lives when it has a fixed place. Either can be empty. Availability is computed from
    the loans and the condition, never stored.
    """

    class Availability(models.TextChoices):
        """Computed from loans and condition by get_availability_status(), never stored."""

        AVAILABLE = "available", "Available"
        UNAVAILABLE = "unavailable", "Unavailable"

    class DepositTiers(models.IntegerChoices):
        """Intended to gate what a member on trial may borrow. Nothing reads it yet."""

        TIER_0 = 0
        TIER_1 = 1
        TIER_2 = 2
        TIER_3 = 3
        TIER_4 = 4

    # Basic fields
    name = models.CharField(max_length=200, blank=False)
    description = models.TextField(blank=True)
    # Librarian-facing; description is the one members read.
    notes = models.TextField(blank=True)
    last_exchanged = models.DateTimeField(null=True, blank=True)
    needs_repair = models.BooleanField(default=False)
    in_circulation = models.BooleanField(default=True)
    retired = models.BooleanField(default=False)
    max_loan_duration = models.IntegerField(null=True, blank=True)

    # Relational fields
    item_type = models.ForeignKey(ItemType, related_name="items", on_delete=models.PROTECT)
    current_holder = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, related_name="held_items", on_delete=models.SET_NULL
    )
    bottomliner = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, related_name="bottomline_items", on_delete=models.SET_NULL
    )

    # Choice fields
    deposit_tier = models.IntegerField(choices=DepositTiers.choices, default=DepositTiers.TIER_0, blank=False)

    # The query the collection review runs, with the model rather than the command that uses it.
    objects = ItemManager()

    class Meta:
        ordering = ("name",)

    def __str__(self):
        """Says so out loud when an item has no bottomliner yet, rather than trailing a comma."""
        if self.bottomliner is None:
            return f"{self.name}, no bottomliner yet"
        return f"{self.name}, bottomliner: {self.bottomliner}"

    def get_absolute_url(self):
        return reverse("items:detail", args=[str(self.id)])

    def ask_refusal(self, asked_by=None):
        """Why an ask for this item would go nowhere, or None when it could be answered.

        The sentence form of ``can_be_requested()``, and the two read the same columns so they
        cannot disagree. The same pair ``get_availability_status()`` and
        ``get_unavailability_reason()`` are. ``asked_by`` makes the last check one about who is
        asking.
        """
        if self.retired:
            return f"The group voted {self.name} out of the collection, so it is not lent out."
        if self.needs_repair:
            return f"{self.name} needs repair, so nobody can borrow it yet."
        if not self.in_circulation:
            return f"{self.name} is not here to borrow, so there would be nothing to hand over."
        if self.current_holder is None:
            return f"{self.name} has no holder yet, so there's nobody to ask."
        if asked_by is not None and self.current_holder_id == asked_by.pk:
            return f"The catalog says {self.name} is with you, so there is nobody to ask for it."
        return None

    def can_be_requested(self, asked_by=None):
        """Whether an ask for this item could be answered at all, by this member if there is one."""
        return self.ask_refusal(asked_by) is None

    def get_unavailability_reason(self):
        """Why the item cannot be borrowed, or None if it can.

        The status stays a yes or a no and this is the sentence beside it, so that a member who could
        fix something can tell a broken steamer from one that is upstate with somebody. Ordered
        most-decisive first: an item the group has voted out is out whatever else is true of it.
        """
        if self.retired:
            return "no longer in the collection"
        if self.needs_repair:
            return "needs repair"
        if not self.in_circulation:
            return "out of circulation"

        latest = None
        # The holds the caller brought, when there are any. A row that never asked for them falls
        # back to asking.
        holds = getattr(self, "holds_today", None)
        if holds is None:
            holds = self.loans.holding_today()
        for loan in holds:
            # Two holds can cover today when the next member has already asked, so the
            # honest date is the later one.
            latest = loan.end_date if latest is None or loan.end_date > latest else latest

        if latest is not None:
            return f"on loan until {date_format(latest, 'j M')}"

        return None

    def get_availability_status(self):
        """
        Returns whether or not this item is available: it has to be in the collection,
        physically here, in working order, and not out on a loan today.

        Computed from the reason rather than alongside it, so the word and the sentence under
        it cannot disagree.
        """
        if self.get_unavailability_reason() is not None:
            return self.Availability.UNAVAILABLE

        return self.Availability.AVAILABLE
