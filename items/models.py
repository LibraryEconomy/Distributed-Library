"""The catalog: what the library owns, what kind of thing each one is, and whether
it can be borrowed today.
"""

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.formats import date_format

from .managers import ItemManager, ItemTypeManager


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

    objects = ItemTypeManager()

    class Meta:
        ordering = ("name", "category")
        # The collection may hold two drills with the same name. The vocabulary may not.
        unique_together = (("name", "category"),)

    def __str__(self):
        """Name and category together, which is what tells two types of the same thing apart."""
        return f"{self.name} ({self.get_category_display()})"


class Item(models.Model):
    """One physical thing somebody is holding for the library.

    Custody is two columns: current_holder is where it is now, bottomliner is where it
    lives when it has a fixed place. Either can be empty. Availability is computed from
    the loans and the condition, never stored.
    """

    class Availability(models.TextChoices):
        """Available or not, computed on every read and never stored."""

        AVAILABLE = "available", "Available"
        UNAVAILABLE = "unavailable", "Unavailable"

    class DepositTiers(models.IntegerChoices):
        """The expense tier that a member on trial is gated against."""

        TIER_0 = 0
        TIER_1 = 1
        TIER_2 = 2
        TIER_3 = 3
        TIER_4 = 4

    name = models.CharField(max_length=200, blank=False)
    description = models.TextField(blank=True)
    # For a librarian's own use.
    notes = models.TextField(blank=True)
    last_exchanged = models.DateTimeField(null=True, blank=True)
    needs_repair = models.BooleanField(default=False)
    in_circulation = models.BooleanField(default=True)
    retired = models.BooleanField(default=False)
    max_loan_duration = models.IntegerField(null=True, blank=True)

    item_type = models.ForeignKey(ItemType, related_name="items", on_delete=models.PROTECT)
    current_holder = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, related_name="held_items", on_delete=models.SET_NULL
    )
    bottomliner = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, related_name="bottomline_items", on_delete=models.SET_NULL
    )

    deposit_tier = models.IntegerField(choices=DepositTiers.choices, default=DepositTiers.TIER_0, blank=False)

    # The collection review's queries, kept with the model they run against.
    objects = ItemManager()

    class Meta:
        ordering = ("name",)

    def __str__(self):
        """Names the bottomliner, or says there is none yet."""
        if self.bottomliner is None:
            return f"{self.name}, no bottomliner yet"
        return f"{self.name}, bottomliner: {self.bottomliner}"

    def get_absolute_url(self):
        return reverse("items:detail", args=[str(self.id)])

    def ask_refusal(self, asked_by=None):
        """Why an ask for this item would go nowhere, or None when it could be answered.

        One judgment in two shapes: ``can_be_requested()`` asks this the yes-or-no question, so the
        link a member is offered and the refusal the form raises cannot disagree. ``asked_by`` makes
        the last check one about who is asking.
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

        A member who could fix something has to tell a broken steamer from one that is upstate with
        somebody. Ordered most-decisive first: an item the group voted out is out whatever else is
        true of it.
        """
        if self.retired:
            return "no longer in the collection"
        if self.needs_repair:
            return "needs repair"
        if not self.in_circulation:
            return "out of circulation"

        latest = None
        # Holds brought along by a prefetch when there are any. A row nobody prefetched asks
        # for them.
        holds = getattr(self, "holds_today", None)
        if holds is None:
            holds = self.loans.holding_today()
        for loan in holds:
            # Two agreed windows can cover today, because overlap is never refused, so the honest
            # date is the later one.
            latest = loan.end_date if latest is None or loan.end_date > latest else latest

        if latest is not None:
            return f"on loan until {date_format(latest, 'j M')}"

        return None

    def get_availability_status(self):
        """Whether the item can be borrowed today: in the collection, physically here, in working
        order, and not out on an agreed hold today.

        Computed from the reason rather than alongside it, so the word and the sentence under
        it cannot disagree.
        """
        if self.get_unavailability_reason() is not None:
            return self.Availability.UNAVAILABLE

        return self.Availability.AVAILABLE
