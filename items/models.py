"""
Add docstring here.
"""

from datetime import date

from django.conf import settings
from django.db import models
from django.urls import reverse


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

    def __str__(self):
        return f"{self.name} ({self.category})"


class Item(models.Model):
    """
    Add docstring here.
    """

    class Statuses(models.TextChoices):
        AVAILABLE = "avlb", "Available for borrowing"
        ON_LOAN = "loan", "Currently on loan"
        RESERVED = "rsrv", "Currently reserved"
        UNAVAILABLE = "unav", "Currently unavailable"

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
    last_exchanged = models.DateTimeField(null=True, blank=True)
    needs_repair = models.BooleanField(default=False)
    max_loan_duration = models.IntegerField(null=True, blank=True)

    # Relational fields
    item_type = models.ForeignKey(ItemType, related_name="items", on_delete=models.PROTECT)
    current_holder = models.ForeignKey(
        settings.AUTH_USER_MODEL, default=1, related_name="held_items", on_delete=models.SET_DEFAULT
    )
    bottomliner = models.ForeignKey(
        settings.AUTH_USER_MODEL, default=1, related_name="bottomline_items", on_delete=models.SET_DEFAULT
    )

    # Choice fields
    status = models.CharField(max_length=4, default=Statuses.AVAILABLE, choices=Statuses.choices, blank=False)
    deposit_tier = models.IntegerField(choices=DepositTiers.choices, default=DepositTiers.TIER_0, blank=False)

    def __str__(self):
        return f"{self.name}, bottomliner: {self.bottomliner}"

    def get_absolute_url(self):
        return reverse("items:detail", args=[str(self.id)])

    def get_availability_status(self):
        """
        Returns whether or not this item is available,
        based on whether there are currently active loans pointing to it.
        """
        for loan in self.loans.not_completed():
            start_date = loan.start_date
            end_date = loan.end_date

            # TODO: use django.utils.timezone.localdate() rather than date.today().
            # The project runs USE_TZ=True with TIME_ZONE="UTC", so "today"
            # here rolls over at 7-8pm New York time, which makes availability
            # wrong every evening for a library that is in New York. The fix
            # should come with a test that pins behavior across the day boundary.
            if start_date <= date.today() <= end_date:  # noqa: DTZ011
                return self.Statuses.UNAVAILABLE

        return self.Statuses.AVAILABLE

    def get_loan_date_ranges(self):
        """
        Return an array of tuples of start and end dates for all non-completed
        loans on this item's calendar.
        """
        date_ranges = []

        for loan in self.loans.not_completed():
            date_ranges.append((loan.start_date, loan.end_date))

        return date_ranges
