"""Managers for loans."""

from django.db import models


class LoansManager(models.Manager):
    """Loan queries that need the status vocabulary.

    `not_completed` is what the catalog asks to decide whether an item is still out.
    """

    def not_completed(self, **kwargs):
        """Everything not marked complete, which is also everything nobody has answered."""
        return self.exclude(status=self.model.Statuses.COMPLETE, **kwargs)
