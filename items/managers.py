"""Managers for the catalog."""

from django.db import models
from django.db.models import Count, Prefetch

from loans.models import Loan


class ItemManager(models.Manager):
    """Catalog queries that need a join, an annotation or a prefetched set."""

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
        """What the catalog prints on every row, brought along rather than looked up per row.

        The holds arrive as ``holds_today``. They cannot arrive as a plain
        ``prefetch_related("loans")``: ``holding_today()`` filters, and a filtered queryset builds its
        own SQL rather than settling for whatever the cache already holds.
        """
        return self.select_related("item_type").prefetch_related(
            Prefetch("loans", queryset=Loan.objects.holding_today(), to_attr="holds_today")
        )
