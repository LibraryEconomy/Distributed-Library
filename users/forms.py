"""Forms for members.

Anything a member or an invited stranger fills in goes here rather than onto a view.
"""

from django import forms
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from .models import User


class InviteCompletionForm(forms.Form):
    """The form somebody fills in after following an invitation.

    The email address is not a field. It comes from the invitation the signed link identified, so
    the link is what vouches for it.
    """

    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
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
        """Reject an address that already has a member, a mismatch, and a password Django
        would refuse. The address is never the visitor's to choose, so it is used here and
        never checked against what was typed.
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

        Called from inside the transaction that locked the invitation row, so one link
        cannot produce two members. The manager is what hashes the password; nothing here
        touches it directly.
        """
        return User.objects.create_user(
            self.invite.email,
            password=self.cleaned_data["password1"],
            first_name=self.cleaned_data["first_name"],
            last_name=self.cleaned_data["last_name"],
        )
