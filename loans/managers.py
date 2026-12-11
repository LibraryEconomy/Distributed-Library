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

    def spoken_for(self, **kwargs):
        """The windows to warn a member away from: nobody refused these and nobody closed them."""
        return self.exclude(
            status__in=[self.model.Statuses.COMPLETE, self.model.Statuses.DECLINED],
            **kwargs,
        )
