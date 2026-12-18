"""The admin screens a librarian has.

Members are added by invitation rather than here, so adding one is the fallback for the first
librarian. Editing is where standing and role get recorded. The invitation list is read-only,
because its job is to answer "did I already invite her, and is that link still good" without
anybody having to remember.
"""

from django.contrib import admin

from .forms import MemberChangeForm, MemberCreationForm
from .models import Invite, User


@admin.register(User)
class MemberAdmin(admin.ModelAdmin):
    """Members as a list a librarian can find somebody in.

    The order comes from ``User.Meta.ordering``, so the one alphabetical answer about people lives
    in the model.
    """

    form = MemberChangeForm
    add_form = MemberCreationForm
    # Who the member is and how to email them. That is all that is needed here, since date_joined, role and
    # current_standing have model defaults. This screen shows the fields it names and no others, so a field
    # the add form collects has to be named here too.
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("email", "first_name", "last_name", "password1", "password2")}),
    )
    fieldsets = (
        (None, {"fields": ("email", "first_name", "last_name", "password")}),
        ("Contact", {"fields": ("phone_number", "home_address")}),
        (
            "Standing and role",
            {
                "fields": ("role", "current_standing"),
                "description": "Recorded by a librarian. Nothing in the app enforces either yet.",
            },
        ),
        (
            "Access",
            {
                "fields": ("is_active", "is_staff"),
                # is_superuser is left out on purpose, so this screen cannot hand out root. is_staff
                # is what lets somebody reach this site at all, while role is what the app consults.
                # A superuser is given both, so ticking only one here splits a pair the rest of the
                # app assumes travel together.
                "description": "is_staff is what lets somebody reach this site.",
            },
        ),
        ("Dates", {"fields": ("last_login", "date_joined")}),
    )
    # Dates are written by Django, never typed.
    readonly_fields = ("last_login", "date_joined")
    list_display = ("email", "first_name", "last_name", "role", "current_standing", "is_staff", "date_joined")
    list_filter = ("role",)
    search_fields = ("email", "first_name", "last_name")

    def get_fieldsets(self, request, obj=None):
        """The add screen asks for less than the edit screen.

        ``ModelAdmin`` ignores ``add_fieldsets`` unless this is overridden, so without it a new
        member would be added through the fieldsets above and get no password field at all.
        Django's own ``UserAdmin`` overrides it for the same reason.
        """
        if obj is None:
            return self.add_fieldsets
        return super().get_fieldsets(request, obj)

    def get_form(self, request, obj=None, **kwargs):
        """Adding uses ``add_form``, editing uses ``form``.

        The other half of the same trap: ``ModelAdmin.get_form`` builds from ``self.form`` and
        never looks at ``add_form``, so without this the add screen would be built from the edit
        form, whose password field is a read-only hash -- and the two password fields it is asked
        to render would not exist. Django's ``UserAdmin`` overrides this method for the same
        reason, and both overrides are needed together.
        """
        if obj is None:
            kwargs["form"] = self.add_form
        return super().get_form(request, obj, **kwargs)


class LiveInvitations(admin.SimpleListFilter):
    """Split the list into links that still work and links that do not."""

    title = "whether the link still works"
    parameter_name = "live"

    def lookups(self, request, model_admin):
        return (("yes", "Still open"), ("no", "Used or lapsed"))

    def queryset(self, request, queryset):
        """Ask the queryset, so "still open" means one thing in the whole app."""
        if self.value() == "yes":
            return queryset.live()
        if self.value() == "no":
            return queryset.lapsed()
        return queryset


@admin.register(Invite)
class InviteAdmin(admin.ModelAdmin):
    """Read-only on purpose.

    The row records that a librarian offered membership, so this screen changes nothing: fields
    are not editable, rows cannot be added or deleted, and the token is never displayed. It is a
    link that works as-is, so displaying it would hand a usable invitation to anyone allowed to
    look. Deleting a row would not revoke a link either, since expiry and use are what decide
    whether it opens the completion page.
    """

    list_display = ("email", "created_by", "created_at", "expires_at", "link_works")
    list_filter = (LiveInvitations,)
    search_fields = ("email",)
    fields = ("email", "created_by", "created_at", "expires_at", "used_at")
    readonly_fields = ("email", "created_by", "created_at", "expires_at", "used_at")

    def get_queryset(self, request):
        """One query for the list, since every row names the librarian who sent it."""
        return super().get_queryset(request).select_related("created_by")

    @admin.display(description="link still works", boolean=True)
    def link_works(self, invite):
        return invite.is_usable

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
