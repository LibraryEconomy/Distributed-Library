"""Holds and requests: the record that somebody has, or asked for, an item."""

from django.conf import settings
from django.db import models

from .managers import LoansManager


class Loan(models.Model):
    """A request, and later a hold, on one item between two members.

    A request is not a loan. Nothing becomes real until the holder accepts, so a row in
    this table is only ever somebody's word that they asked.
    """

    class Statuses(models.TextChoices):
        """The states a row moves through, each named for the act that put it there.
        Accepted or Declined can be set in the admin interface."""

        REQUEST = "rqst", "Requested"
        ACCEPTED = "acpt", "Accepted"
        COMPLETE = "cmpl", "Completed"
        DECLINED = "dcln", "Declined"

    # Basic fields
    start_date = models.DateField()
    end_date = models.DateField()

    # Change to True once it is confirmed that the item has changed hands.
    exchanged = models.BooleanField(default=False)

    # Relational fields
    # PROTECT, not CASCADE: keep the record of the exchange, whichever end gets deleted.
    item = models.ForeignKey("items.Item", related_name="loans", on_delete=models.PROTECT)

    from_member = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="loans_as_lender", on_delete=models.PROTECT)

    to_member = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="loans_as_borrower", on_delete=models.PROTECT)

    # Choice fields
    status = models.CharField(max_length=4, default=Statuses.REQUEST, choices=Statuses.choices, blank=False)

    # Add our custom manager for this class for convenient query methods.
    objects = LoansManager()

    class Meta:
        # Newest request first, id breaks ties.
        ordering = ("-start_date", "id")

    def __str__(self):
        return (
            f"{self.item.name}: from {self.from_member.first_name} "
            f"{self.from_member.last_name} to {self.to_member.first_name}"
            f" {self.to_member.last_name}"
        )
