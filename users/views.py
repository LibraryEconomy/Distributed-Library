"""Views for people who are not signed in yet.

Today that is the invitation completion page. A settings page for a signed-in member would
come here as well, with its form beside it.
"""

from django.contrib.auth import login as auth_login
from django.db import transaction
from django.http import Http404
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.generic.edit import FormView

from .forms import InviteCompletionForm
from .models import Invite


class InviteCompleteView(FormView):
    """Where an invited stranger becomes a member.

    No account is needed to reach it, because completing it is how you get one. Forged,
    tampered, expired, already used, and pointing at a deleted invitation are all the same
    404, so the page never tells a stranger which of them they just tried.
    """

    template_name = "users/invite_complete.html"
    form_class = InviteCompletionForm
    success_url = reverse_lazy("items:index")

    def get_invite(self):
        """The invitation this link is for, or a 404 when it opens nothing any more."""
        invite = Invite.from_token(self.kwargs["token"])
        if invite is None or not invite.is_usable:
            raise Http404("This invitation is not valid.")
        return invite

    def get_form_kwargs(self):
        """The form gets the invitation, because the address is not the visitor's to supply."""
        kwargs = super().get_form_kwargs()
        kwargs["invite"] = self.get_invite()
        return kwargs

    def form_valid(self, form):
        """Create the member and close the link, in one transaction."""
        with transaction.atomic():
            # Lock the row, so two tabs on one link cannot both complete it. Re-checked
            # under the lock because the clock and the other tab do not wait for us.
            locked = Invite.objects.select_for_update().get(pk=form.invite.pk)
            if not locked.is_usable:
                raise Http404("This invitation has already been used.")
            member = form.save()
            locked.used_at = timezone.now()
            locked.save(update_fields=["used_at"])

        # Completing the link proves control of the mailbox a librarian chose, so the
        # person is signed in rather than asked to type the password they just set.
        auth_login(self.request, member, backend="django.contrib.auth.backends.ModelBackend")
        return super().form_valid(form)
