"""Holds and requests: the record that somebody has, or asked for, an item."""

from django.conf import settings
from django.core import signing
from django.db import models, transaction
from django.utils import timezone

from .managers import LoansManager


class Loan(models.Model):
    """A request, and later a hold, on one item between two members.

    A request is not a loan. Nothing becomes real until the holder accepts, so a row in
    this table is only ever somebody's word that they asked.
    """

    class Statuses(models.TextChoices):
        """The states a row moves through, each named for the act that put it there."""

        REQUEST = "rqst", "Requested"
        ACCEPTED = "acpt", "Accepted"
        COMPLETE = "cmpl", "Completed"
        DECLINED = "dcln", "Declined"

    start_date = models.DateField()
    end_date = models.DateField()

    # True once a handoff is confirmed, not when the holder accepts.
    exchanged = models.BooleanField(default=False)

    # PROTECT, not CASCADE: keep the record of the exchange, whichever end gets deleted.
    item = models.ForeignKey("items.Item", related_name="loans", on_delete=models.PROTECT)

    from_member = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="loans_as_lender", on_delete=models.PROTECT)

    to_member = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="loans_as_borrower", on_delete=models.PROTECT)

    status = models.CharField(max_length=4, default=Statuses.REQUEST, choices=Statuses.choices, blank=False)

    # Why the holder says no. Optional.
    decline_reason = models.CharField(max_length=300, blank=True)

    objects = LoansManager()

    # A separate scope, so a token minted for another feature cannot read as an answer here even
    # though both are signed with the same key.
    SIGNING_SCOPE = "loans.Loan"

    class Meta:
        # The window that starts latest comes first, so an id is the only tie left to break.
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
        """The request a link refers to, or None when it refers to no row this library can answer."""
        try:
            payload = signing.loads(token, salt=cls.SIGNING_SCOPE)
        except signing.BadSignature:
            return None
        return cls.objects.filter(pk=payload.get("pk")).first()

    def answer_refusal(self):
        """Why this request cannot be answered, or None when the holder can still answer it.

        Neither refusal looks at the item: a thing retired or broken since the ask is still something
        its holder may say yes to.
        """
        if self.status != self.Statuses.REQUEST:
            return f"{self.from_member.get_full_name()} already answered this request for {self.item.name}."
        if self.end_date < timezone.localdate():
            return f"The dates asked for on {self.item.name} have passed, so this request is closed."
        return None

    def can_be_answered(self):
        """Whether the holder's link still opens a decision that means something."""
        return self.answer_refusal() is None

    def can_be_confirmed_by(self, user):
        """Whether this member may say the item changed hands.

        The member who received the item may say so while the window still covers today. A librarian
        may say so at any time.
        """
        if not user.is_authenticated or self.status != self.Statuses.ACCEPTED or self.exchanged:
            return False
        if user.is_librarian:
            return True
        return self.to_member_id == user.pk and self.start_date <= timezone.localdate() <= self.end_date

    def confirm_handoff(self):
        """Record that the item has changed hands.

        The holder's yes is two people agreeing. This is the object moving, so the item's holder
        moves with it.
        """
        with transaction.atomic():
            self.exchanged = True
            self.save(update_fields=["exchanged"])
            self.item.current_holder = self.to_member
            self.item.last_exchanged = timezone.now()
            self.item.save(update_fields=["current_holder", "last_exchanged"])

    def can_be_completed_by(self, user):
        """Whether this member may say the hold is over: whoever the item came to, or any librarian,
        and only while the agreed window still covers today.
        """
        if not user.is_authenticated or self.status != self.Statuses.ACCEPTED:
            return False
        if not self.start_date <= timezone.localdate() <= self.end_date:
            return False
        return user.is_librarian or self.to_member_id == user.pk

    def complete(self):
        """Record that the hold is over, which is what puts the item back in front of people.

        The agreed dates stay as they were, so a librarian can still tell an early handback from a
        window that ran out.
        """
        self.status = self.Statuses.COMPLETE
        self.save(update_fields=["status"])
