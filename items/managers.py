"""Managers for the catalog."""

from django.db import models
from django.db.models import Count


class ItemManager(models.Manager):
    """Item queries the collection review needs, so the command doesn't carry its own SQL shape."""

    def for_review(self):
        """Every item as one row of the review sheet, in one query.

        The explicit ``order_by`` is not decoration: annotating with an aggregate drops the model's
        default ordering from the SQL, so without it the sheet comes out in whatever order the query
        plan returns and two identical drills can land at opposite ends of it.
        """
        return (
            self.select_related("item_type", "current_holder", "bottomliner")
            .annotate(loan_count=Count("loans"))
            .order_by(*self.model._meta.ordering)
        )
