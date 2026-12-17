"""Forms related to members requesting to loan an item."""

from typing import ClassVar

from django import forms
from django.core.exceptions import ValidationError

from .models import Loan


class RequestForm(forms.ModelForm):
    """The two dates, and the checks that keep an unanswerable ask out of the table.

    The item and the member arrive as keywords because the page is about an item rather than a row,
    and one check is about the item alone while the other is about who is standing in front of it.
    """

    class Meta:
        model = Loan
        fields = ("start_date", "end_date")
        # The browser's own calendar, the same no-JS bargain as the item form's datalist. The
        # format is not decoration: a <input type="date"> shows nothing at all unless its value is
        # YYYY-MM-DD, and a chapter running another locale would otherwise render "20.12.2026".
        widgets: ClassVar[dict] = {
            "start_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "end_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }
        help_texts: ClassVar[dict] = {
            "start_date": "When you would like it in your hands.",
            "end_date": "When you would have it back. After this day the catalog shows it as available again.",
        }

    def __init__(self, *args, item=None, member=None, **kwargs):
        self.item = item
        self.member = member
        super().__init__(*args, **kwargs)

    def clean(self):
        """What the page cannot check by hiding a link, making it not susceptible to bookmarking.

        The item says why an ask goes nowhere, so the form keeps no copy of what makes an item
        unborrowable.
        """
        cleaned = super().clean()
        if self.item is not None:
            refusal = self.item.ask_refusal(self.member)
            if refusal:
                raise ValidationError(refusal)

        start, end = cleaned.get("start_date"), cleaned.get("end_date")
        if start and end and end < start:
            raise ValidationError("The window ends before it starts, so those two dates cannot both be right.")
        return cleaned


class DeclineForm(forms.ModelForm):
    """The one box a holder may fill in on the way to saying no.

    Optional by design: a neighbor who cannot lend a thing this week should be able to say so without
    justifying themselves, so nothing here is required and the box itself says so.
    """

    class Meta:
        model = Loan
        fields = ("decline_reason",)
        labels: ClassVar[dict] = {"decline_reason": "Want to say why?"}
        help_texts: ClassVar[dict] = {"decline_reason": "Optional. Nobody has to explain themselves here."}
        widgets: ClassVar[dict] = {"decline_reason": forms.Textarea(attrs={"rows": 3, "cols": 40})}
