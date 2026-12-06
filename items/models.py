"""
Add docstring here.
"""

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone


class ItemType(models.Model):
    """
    Add docstring here.
    """

    class Categories(models.TextChoices):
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
        return f"{self.name} ({self.category})"


class Item(models.Model):
    """
    Add docstring here.
    """

    # Computed from loans and condition, never stored.
    class Availability(models.TextChoices):
        AVAILABLE = "available", "Available"
        UNAVAILABLE = "unavailable", "Unavailable"

    # Unclear if this will be used so far.
    class DepositTiers(models.IntegerChoices):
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

    class Meta:
        ordering = ("name",)

    def __str__(self):
        if self.bottomliner is None:
            return f"{self.name}, no bottomliner yet"
        return f"{self.name}, bottomliner: {self.bottomliner}"

    def get_absolute_url(self):
        return reverse("items:detail", args=[str(self.id)])

    def can_be_requested(self):
        """Whether a request for this item has anybody to ask.

        The holder is the one who accepts a request, so an item whose custody is
        unknown cannot be requested until somebody is named for it.
        """
        return self.current_holder is not None

    def get_availability_status(self):
        """
        Returns whether or not this item is available: it has to be physically here,
        in working order, and not out on a loan today.
        """
        if not self.in_circulation or self.needs_repair:
            return self.Availability.UNAVAILABLE

        for loan in self.loans.not_completed():
            start_date = loan.start_date
            end_date = loan.end_date

            # localdate() rather than date.today(): "today" has to mean today in
            # the library's own zone, and date.today() only tracks that as a side
            # effect of django.setup() rewriting the process time zone.
            if start_date <= timezone.localdate() <= end_date:
                return self.Availability.UNAVAILABLE

        return self.Availability.AVAILABLE

    def get_loan_date_ranges(self):
        """
        Return an array of tuples of start and end dates for all non-completed
        loans on this item's calendar.
        """
        date_ranges = []

        for loan in self.loans.not_completed():
            date_ranges.append((loan.start_date, loan.end_date))

        return date_ranges
