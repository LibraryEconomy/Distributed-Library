"""The catalog fields a librarian fills in.

Custody, the exchange date, the deposit tier and retirement are absent on purpose because
each is a record of something that happened or a vote the group takes, not something to type.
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

    class Meta:
        model = Item
        fields = ("name", "description", "notes", "item_type", "in_circulation", "needs_repair")
