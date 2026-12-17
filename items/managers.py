"""Managers for the catalog."""

from django.db import models
from django.db.models import Count, Prefetch

from loans.models import Loan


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

    def for_catalog(self):
        """What the catalog page prints on every row, brought along instead of looked up per row.

        The holds arrive as ``holds_today``, the name ``Item.get_unavailability_reason()`` asks for.
        They cannot arrive as a plain ``prefetch_related("loans")``: the page reads holds through
        ``holding_today()``, and a filtered queryset builds its own SQL rather than settling for
        whatever the cache already holds.
        """
        return self.select_related("item_type").prefetch_related(
            Prefetch("loans", queryset=Loan.objects.holding_today(), to_attr="holds_today")
        )
