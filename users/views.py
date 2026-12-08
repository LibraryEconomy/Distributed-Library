"""Views for the people who use the app.

InviteCompleteView is for somebody with no account yet, since completing it is how you get one.
InviteSendView is the other direction, and the only screen in the app that asks what role you
hold before it answers.
"""

from django.contrib import messages
from django.contrib.auth import login as auth_login
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.db import transaction
from django.http import Http404
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.generic.edit import FormView

from .forms import InviteCompletionForm, InviteForm
from .mail import send_invitation
from .models import Invite


class InviteSendView(LoginRequiredMixin, UserPassesTestMixin, FormView):
    """A librarian invites one email address and the library sends the mail.

    The library decides who joins, so this is the screen a member must not be able to use to hand
    out membership. It is also why the role exists.
    """

    template_name = "users/invite_send.html"
    form_class = InviteForm
    success_url = reverse_lazy("users:invite-send")

    def test_func(self):
        """Librarians only, and the two refusals are different on purpose.

        An anonymous visitor is redirected to sign in and a signed-in member gets a 403, both
        because handle_no_permission reads request.user.is_authenticated itself. Setting
        raise_exception here would give a stranger a 403 where they need a login page.
        """
        return self.request.user.is_librarian

    def form_valid(self, form):
        """Record the invitation, then send the mail to that email address.

        The row exists whether or not the mail does, so a relay that is down costs a retry from
        this screen rather than an invitation nobody can ever issue again.
        """
        invite = Invite.objects.create_for(form.cleaned_data["email"], created_by=self.request.user)
        send_invitation(invite)
        messages.success(self.request, f"Invited {invite.email}.")
        return super().form_valid(form)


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
        """The form gets the invitation, because the email address is not the visitor's to supply."""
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
