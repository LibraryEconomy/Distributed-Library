"""Managers for loans."""

from django.db import models
from django.utils import timezone


class LoansManager(models.Manager):
    """Loan queries that need the status vocabulary."""

    def holding_today(self, **kwargs):
        """Holds that a holder said yes to whose window covers today."""
        today = timezone.localdate()
        return self.filter(
            status=self.model.Statuses.ACCEPTED,
            start_date__lte=today,
            end_date__gte=today,
            **kwargs,
        )

    def agreed(self, **kwargs):
        """Holds a holder said yes to whose window has not passed.

        What the item page lists, so a member sees the item's near future. A pending ask is not here
        because nobody has agreed to those dates, and a window that has passed is not here because it
        says nothing about whether the item can be borrowed next.
        """
        return self.filter(status=self.model.Statuses.ACCEPTED, end_date__gte=timezone.localdate(), **kwargs)
