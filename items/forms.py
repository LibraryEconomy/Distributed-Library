"""The catalog fields a librarian fills in."""

from django import forms

from users.models import User

from .models import Item

# Each custodian column and the box that says it is empty, with the phrase that box speaks.
CUSTODY_PAIRS = (
    ("current_holder", "no_holder", "nobody holds it"),
    ("bottomliner", "no_bottomliner", "it has no fixed home"),
)
UNKNOWN_MEMBER = "No member has that email address. If they joined without an account, invite them."


class MemberByEmail(forms.ModelChoiceField):
    """A member chosen by typing their email address.

    The name rides beside the address because two addresses do not tell a librarian who they are.
    """

    def label_from_instance(self, member):
        return f"{member.get_full_name()} <{member.email}>"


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
    current_holder = MemberByEmail(
        queryset=User.objects.order_by("first_name", "last_name"),
        to_field_name="email",
        required=False,
        widget=forms.EmailInput(attrs={"list": "member-emails"}),
        help_text="Whoever has it now. Type an existing member's email address.",
        error_messages={"invalid_choice": UNKNOWN_MEMBER},
    )
    no_holder = forms.BooleanField(
        required=False,
        label="Nobody holds it",
        help_text="Tick to say so. It is not the same as leaving the address empty.",
    )
    bottomliner = MemberByEmail(
        queryset=User.objects.order_by("first_name", "last_name"),
        to_field_name="email",
        required=False,
        widget=forms.EmailInput(attrs={"list": "member-emails"}),
        help_text="Whose home the thing lives at: who to bring it back to, not necessarily who has it today.",
        error_messages={"invalid_choice": UNKNOWN_MEMBER},
    )
    no_bottomliner = forms.BooleanField(
        required=False,
        label="It has no fixed home",
        help_text="Tick to say so. It is not the same as leaving the address empty.",
    )
    retired = forms.BooleanField(
        required=False,
        help_text="Takes it out of the catalog without deleting it, so a printed link still works.",
    )

    class Meta:
        model = Item
        fields = (
            "name",
            "description",
            "notes",
            "item_type",
            "current_holder",
            "no_holder",
            "bottomliner",
            "no_bottomliner",
            "in_circulation",
            "needs_repair",
            "retired",
        )

    def clean(self):
        """What an empty custodian box means, which is the one thing the sheet cannot say.

        The export writes a blank address for "nobody holds it", so a blank cell on the sheet can
        only ever mean "leave it alone", and ``import_collection`` reads it that way.
        The two ways of editing the catalog cannot disagree about silence. Saying nobody is what
        the two boxes are for: an untouched column and an explicit nothing are different statements.
        """
        cleaned = super().clean()
        for column, box, phrase in CUSTODY_PAIRS:
            named = cleaned.pop(column, None)
            if not cleaned.pop(box, None):
                if named:
                    cleaned[column] = named
                continue
            if named:
                self.add_error(box, f"Name a member or say {phrase}, not both. Clear the address to say nobody.")
            else:
                cleaned[column] = None
        return cleaned
