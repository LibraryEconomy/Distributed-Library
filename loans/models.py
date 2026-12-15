"""Holds and requests: the record that somebody has, or asked for, an item."""

from django.conf import settings
from django.core import signing
from django.db import models
from django.utils import timezone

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

    # An optional field for the holder of an item to say why they are declining a borrow request.
    decline_reason = models.CharField(max_length=300, blank=True)

    # Add our custom manager for this class for convenient query methods.
    objects = LoansManager()

    # Namespaces the signature, so a token minted for some other feature cannot be read as an
    # answer to this request even though both are signed with the same key.
    SIGNING_SCOPE = "loans.Loan"

    class Meta:
        # Newest request first, id breaks ties.
        ordering = ("-start_date", "id")

    def __str__(self):
        return (
            f"{self.item.name}: from {self.from_member.first_name} "
            f"{self.from_member.last_name} to {self.to_member.first_name}"
            f" {self.to_member.last_name}"
        )

    def answer_token(self):
        """The string that goes into the link the holder answers. Carries this row's pk and nothing else."""
        return signing.dumps({"pk": self.pk}, salt=self.SIGNING_SCOPE)

    @classmethod
    def from_answer_token(cls, token):
        """The request a link refers to, or None when the link does not belong to a request.

        Forged, tampered, signed with a rotated SECRET_KEY, and pointing at a deleted row all look
        the same from here. The view turns that into one 404 rather than telling a stranger which
        of the four it was.
        """
        try:
            payload = signing.loads(token, salt=cls.SIGNING_SCOPE)
        except signing.BadSignature:
            return None
        return cls.objects.filter(pk=payload.get("pk")).first()

    def answer_refusal(self):
        """Why this request cannot be answered, or None when the holder can still answer it.

        Neither refusal looks at the item: a thing retired or broken since the ask is still something
        its holder may say yes to, and the catalog already reads those columns.
        """
        if self.status != self.Statuses.REQUEST:
            return f"{self.from_member.get_full_name()} already answered this request for {self.item.name}."
        if self.end_date < timezone.localdate():
            return f"The dates asked for on {self.item.name} have passed, so this request is closed."
        return None

    def can_be_answered(self):
        """Whether the holder's link still opens a decision that means something."""
        return self.answer_refusal() is None
