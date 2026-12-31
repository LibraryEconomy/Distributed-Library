"""The catalog fields a librarian fills in."""

from django import forms

from users.models import User

from .models import Item, ItemType

# Each custody column, the flag that says nobody is named in it, and the phrase that flag states.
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
    type_name = forms.CharField(
        label="Type",
        max_length=200,
        widget=forms.TextInput(attrs={"list": "type-names"}),
        help_text="What the thing is, like Drill. A name the library has not typed before becomes a new type.",
    )
    type_category = forms.ChoiceField(
        label="Category",
        choices=ItemType.Categories.choices,
        help_text="Together with the name this picks the type: a Drill under tools and a Drill under kitchen "
        "are two kinds of thing.",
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
            "type_name",
            "type_category",
            "current_holder",
            "no_holder",
            "bottomliner",
            "no_bottomliner",
            "in_circulation",
            "needs_repair",
            "retired",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk is not None:
            self.fields["type_name"].initial = self.instance.item_type.name
            self.fields["type_category"].initial = self.instance.item_type.category

    def clean(self):
        """What an empty custodian box means, which is the one thing the sheet cannot say.

        The export writes a blank address for "nobody holds it", so a blank cell can only ever mean
        leave it alone. An untouched column and an explicit nothing are different statements, and the
        two editors cannot disagree about silence.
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

    def save(self, commit=True):
        """The named pair becomes the item's type, made when the library has not named it before."""
        item = super().save(commit=False)
        item.item_type = ItemType.objects.find_or_create(
            self.cleaned_data["type_name"], self.cleaned_data["type_category"]
        )[0]
        if commit:
            item.save()
        return item
