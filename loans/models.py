from django.conf import settings
from django.db import models

# from items.models import Item
from users.models import User


class LoansManager(models.Manager):
    """
    Move this to its own managers.py file for this app.
    """

    def not_completed(self, **kwargs):
        return self.exclude(status=Loan.Statuses.COMPLETE, **kwargs)


class Loan(models.Model):
    """
    Add docstring here.
    """

    class Statuses(models.TextChoices):
        """
        Add docstring here.
        """
        REQUEST = 'rqst', 'Requested'
        ACTIVE = 'actv', 'Active'
        COMPLETE = 'cmpl', 'Completed'

    # Basic fields
    start_date = models.DateField()
    end_date = models.DateField()

    # Change to True once it is confirmed that the item has changed hands.
    exchanged = models.BooleanField(default=False)

    # Relational fields
    item = models.ForeignKey(
        'items.Item',
        related_name='loans',
        on_delete=models.CASCADE
    )

    from_member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name='loans_as_lender',
        on_delete=models.CASCADE
    )

    to_member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name='loans_as_borrower',
        on_delete=models.CASCADE
    )

    # Choice fields
    status = models.CharField(
        max_length=4,
        default=Statuses.REQUEST,
        choices=Statuses.choices,
        blank=False
    )

    # Add our custom manager for this class for convenient query methods.
    objects = LoansManager()

    def __str__(self):
        return f'{self.item.name}: from {self.from_member.first_name} ' \
               f'{self.from_member.last_name} to {self.to_member.first_name}' \
               f' {self.to_member.last_name}'
