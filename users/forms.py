"""Forms for the people who fill things in.

Anything a member, a librarian, or an invited stranger types goes here rather than onto a view.
"""

from django import forms
from django.contrib.auth.forms import BaseUserCreationForm, UserChangeForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from .models import User


class MemberCreationForm(BaseUserCreationForm):
    """The admin's form for adding a member, which is the fallback when nobody has an
    invitation to send."""

    class Meta:
        model = User
        # The screen is built from the fieldsets the admin declares, not from this tuple, so the two
        # have to agree: this one is the intent, that one is the screen.
        fields = ("email", "first_name", "last_name")


class MemberSettingsForm(forms.ModelForm):
    """The two contact columns a member owns: how to reach them, and where they live.

    The name and the email address belong to the library, not to the member: the name is what
    the catalog and the answer pages call them, and the email is how they sign in. Changing
    those is a conversation with a librarian."""

    class Meta:
        model = User
        fields = ("phone_number", "home_address")


class MemberChangeForm(UserChangeForm):
    """The admin's form for editing a member.

    ``password`` is Django's read-only hash field, so a hash shows and cannot be typed. Setting a
    password belongs to the invitation, and a forgotten one goes through Django's own flow at
    ``/accounts/password_reset/``.
    """

    class Meta:
        model = User
        fields = "__all__"


class InviteForm(forms.Form):
    """The one thing a librarian types to invite somebody: whose email address."""

    email = forms.EmailField(max_length=254, label="email address")

    def clean_email(self):
        """Refuse an email address that already belongs to a member.

        Case is neither compared nor corrected here on purpose. CanonicalEmailField lowercases the
        lookup as well as the row, so writing the rule again would just be a second place to get
        it wrong, and a member saved as "april@example.com" is refused as "APRIL@Example.com".
        """
        email = self.cleaned_data["email"]
        if User.objects.filter(email=email).exists():
            raise forms.ValidationError("That address already belongs to a member.", code="already-a-member")
        return email


class InviteCompletionForm(forms.Form):
    """The form somebody fills in after following an invitation.

    The email address is not a field. It comes from the invitation the signed link identified, so
    the link is what vouches for it.
    """

    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    phone_number = forms.CharField(
        max_length=20,
        required=False,
        label="phone number",
        help_text="Optional. A faster way for a librarian to reach you about a request than email is.",
    )
    home_address = forms.CharField(
        widget=forms.Textarea,
        required=False,
        label="home address",
        help_text="Optional. Not required for membership, but helps librarians have an idea of the item distribution.",
    )
    password1 = forms.CharField(label="Password", widget=forms.PasswordInput, strip=False)
    password2 = forms.CharField(
        label="Password confirmation",
        widget=forms.PasswordInput,
        strip=False,
        help_text="Enter the same password again, to catch a typo while it is still cheap.",
    )

    def __init__(self, *args, invite=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.invite = invite

    def clean(self):
        """Refuse an email address that already has a member, a mismatched pair of passwords, and a
        password Django would reject. The email address is the invitation's, never the visitor's to
        choose, so it is used here but never compared against what was typed.
        """
        cleaned = super().clean()

        if self.invite is not None and User.objects.filter(email=self.invite.email).exists():
            raise ValidationError("That address already belongs to a member.", code="already-a-member")

        password1 = cleaned.get("password1")
        password2 = cleaned.get("password2")
        if password1 and password2 and password1 != password2:
            self.add_error("password2", "The two passwords didn't match.")
            return cleaned

        if password1:
            # The similarity validator compares against the values below, so they have to be
            # on the instance handed to it. Validate against None and a member can pick their
            # own first name as their password.
            candidate = User(
                email=self.invite.email if self.invite else "",
                first_name=cleaned.get("first_name", ""),
                last_name=cleaned.get("last_name", ""),
            )
            try:
                validate_password(password1, candidate)
            except ValidationError as error:
                self.add_error("password1", error)

        return cleaned

    def save(self):
        """Create the member the invitation was for.

        Inside the transaction that locked the invitation row, so one link cannot produce two
        members.
        """
        return User.objects.create_user(
            self.invite.email,
            password=self.cleaned_data["password1"],
            first_name=self.cleaned_data["first_name"],
            last_name=self.cleaned_data["last_name"],
            phone_number=self.cleaned_data["phone_number"],
            home_address=self.cleaned_data["home_address"],
        )
