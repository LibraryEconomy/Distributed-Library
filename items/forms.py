"""The catalog fields a librarian fills in.

Custody, the exchange date and the deposit tier are absent on purpose because each is a record of
something that happened, not something to type. Retirement is on the form because putting a
wrongly-retired thing back in front of members is librarian work.
"""

from django import forms

from .models import Item


class ItemForm(forms.ModelForm):
    """What the library writes down about a thing it holds."""

    description = forms.CharField(
        widget=forms.Textarea,
        required=False,
        help_text="What members read when deciding whether to ask for it.",
    )
    notes = forms.CharField(
        widget=forms.Textarea,
        required=False,
        help_text="Yours and the other librarians'. Members never see this.",
    )
    retired = forms.BooleanField(
        required=False,
        help_text="Takes it out of the catalog without deleting it, so a printed link still works.",
    )

    class Meta:
        model = Item
        fields = ("name", "description", "notes", "item_type", "in_circulation", "needs_repair", "retired")
