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

    def unanswered(self, **kwargs):
        """Asks that the holder has not answered yet, the oldest window first."""
        return self.filter(status=self.model.Statuses.REQUEST, **kwargs).order_by("start_date", "pk")

    def awaiting_handoff(self, **kwargs):
        """Holds that an item holder said yes to, whose handoff nobody has recorded yet.

        This list is where a librarian finds the row to fix for when a window has passed,
        but an exchange hasn't been recorded yet, so that an item isn't left without a correct holder.
        """
        return self.filter(status=self.model.Statuses.ACCEPTED, exchanged=False, **kwargs)

    def agreed(self, **kwargs):
        """Holds somebody said yes to whose window has not passed.

        A pending ask is not here because nobody agreed to those dates, and a window that has passed
        is not here because it cannot answer whether the item can be borrowed next.
        """
        return self.filter(status=self.model.Statuses.ACCEPTED, end_date__gte=timezone.localdate(), **kwargs)
