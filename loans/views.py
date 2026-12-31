"""Pages for asking to borrow something, for the holder answering, for confirming the item
arrived, and for saying a hold is over."""

import logging
from smtplib import SMTPException, SMTPRecipientsRefused

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from django.views.generic import CreateView, ListView

from items.models import Item
from users.mixins import LibrarianRequiredMixin

from .forms import DeclineForm, RequestForm
from .mail import send_ask
from .models import Loan

logger = logging.getLogger(__name__)


class MyHeldItemsView(LoginRequiredMixin, ListView):
    """The items the catalog names this member as holding.

    The answer to "do I still have the drill" without walking the catalog."""

    model = Item
    template_name = "loans/my_held_items.html"

    def get_queryset(self):
        return Item.objects.filter(current_holder=self.request.user).select_related("item_type")


class LoanQueueView(LibrarianRequiredMixin, ListView):
    """The asks nobody has answered, oldest window first, which is the list a meeting works down."""

    model = Loan
    template_name = "loans/loan_queue.html"

    def get_queryset(self):
        return Loan.objects.unanswered().select_related("item", "from_member", "to_member")


class LoanActiveView(LibrarianRequiredMixin, ListView):
    """The holds whose window covers today, due soonest first."""

    model = Loan
    template_name = "loans/loan_active.html"

    def get_queryset(self):
        return Loan.objects.holding_today().select_related("item", "to_member").order_by("end_date", "pk")


class LoanCreateView(LoginRequiredMixin, CreateView):
    """The page where a member asks whoever holds an item for it."""

    model = Loan
    form_class = RequestForm

    def dispatch(self, request, *args, **kwargs):
        self.item = get_object_or_404(Item, pk=kwargs["item_id"])
        self.user = request.user
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        """The form gets the item, because whether an ask can be answered is about the item.
        It gets the member, because one refusal is about who is asking."""
        kwargs = super().get_form_kwargs()
        kwargs["item"] = self.item
        kwargs["member"] = self.user
        return kwargs

    def form_valid(self, form):
        """Record the ask only if the message to the holder goes out."""
        form.instance.item = self.item
        form.instance.from_member = self.item.current_holder
        form.instance.to_member = self.user
        try:
            with transaction.atomic():
                # The save is inside the block, so a send that fails doesn't falsely record an ask.
                form.save()
                send_ask(form.instance)
        except (SMTPException, OSError) as failure:
            return self.ask_refused(form, failure)
        holder = form.instance.from_member.get_full_name()
        messages.success(self.request, f"Asked {holder} for {self.item.name}.")
        return redirect(self.get_success_url())

    def ask_refused(self, form, failure):
        """The page a member comes back to, with the dates they typed still in the boxes."""
        holder = form.instance.from_member
        if isinstance(failure, SMTPRecipientsRefused):
            logger.error(
                "%s's email address %s refused the message about %s",
                holder.get_full_name(),
                holder.email,
                self.item.name,
            )
            reason = f"{holder.get_full_name()}'s email address did not work. A librarian can address this issue."
        else:
            logger.exception("no message about %s reached %s", self.item.name, holder.get_full_name())
            reason = "the library could not reach its mail service. Try again in a little while."
        form.add_error(None, f"Nobody was asked, and nothing was recorded: {reason}")
        return self.render_to_response(self.get_context_data(form=form))

    def get_success_url(self):
        """Back to the item, where the request just made is visible."""
        return reverse("items:detail", kwargs={"pk": self.item.id})


class LoanAnswerView(View):
    """The page the holder answers: one mounting says yes, one says no.

    Which state a POST writes is decided by the URL rather than by anything the request carries, so a
    forged field cannot make the yes page record a no. No account is needed: the signed token is the
    whole of the holder's proof."""

    # Set by each mounting: the state a POST writes, the box it offers when there is one, and the
    # answer it records, yes or no.
    status = None
    form_class = None
    answer = None

    def get(self, request, *args, **kwargs):
        loan = loan_or_404(self.kwargs["token"])
        form = self.form_class() if self.form_class is not None else None
        return render(request, self.template_name, self.answer_context(loan, form, loan.answer_refusal()))

    def answer_context(self, loan, form, refusal):
        """The box the page is drawn from. The link is addressed to one member by token, not by
        session, so the page has to say when the signed-in visitor is not that member."""
        user = self.request.user
        return {
            "loan": loan,
            "form": form,
            "refusal": refusal,
            "visitor": user if user.is_authenticated else None,
            "visitor_is_not_holder": user.is_authenticated and user.pk != loan.from_member_id,
        }

    def post(self, request, *args, **kwargs):
        loan = loan_or_404(self.kwargs["token"])
        visitor_is_not_holder = request.user.is_authenticated and request.user.pk != loan.from_member_id
        form = self.form_class(request.POST) if self.form_class is not None else None
        if form is not None and not form.is_valid():
            # A rejection hands back the words the member typed.
            return render(request, self.template_name, self.answer_context(loan, form, None))

        with transaction.atomic():
            # Lock the row before deciding, so two tabs on one link cannot both record an answer.
            # Re-checked under the lock, because a librarian may have closed the hold while the page
            # sat open.
            locked = Loan.objects.select_for_update().get(pk=loan.pk)
            refusal = locked.answer_refusal()
            if refusal is None:
                self.record_answer(locked, form)

        if refusal is None:
            messages.success(self.request, self.confirmation(loan, visitor_is_not_holder))
        else:
            messages.info(self.request, f"Nothing changed. {refusal}")
        return redirect(loan.item.get_absolute_url())

    def record_answer(self, locked, form):
        """Write this mounting's answer. The row is locked and answerable by the time this is called."""
        raise NotImplementedError

    def confirmation(self, loan, visitor_is_not_holder):
        """What the clicker is told after the click. When the visitor is not the holder, the message
        names the member the answer is recorded for."""
        if visitor_is_not_holder:
            return f"Recorded {loan.from_member.get_full_name()}'s {self.answer} to lending {loan.item.name}."
        return f"You said {self.answer} to lending {loan.item.name}."


class LoanAcceptView(LoanAnswerView):
    """The holder's yes. ``acpt`` exists only as the result of this click."""

    template_name = "loans/loan_accept.html"
    status = Loan.Statuses.ACCEPTED
    answer = "yes"

    def record_answer(self, locked, form):
        locked.status = self.status
        locked.save(update_fields=["status"])


class LoanDeclineView(LoanAnswerView):
    """The holder's no. ``dcln`` exists only as the result of this click."""

    template_name = "loans/loan_decline.html"
    status = Loan.Statuses.DECLINED
    form_class = DeclineForm
    answer = "no"

    def record_answer(self, locked, form):
        locked.status = self.status
        locked.decline_reason = form.cleaned_data["decline_reason"]
        locked.save(update_fields=["status", "decline_reason"])


class LoanConfirmView(LoginRequiredMixin, View):
    """Say the handoff happened.

    No confirmation page: the member lands back where they came from with a message that says what
    moved and to whom.
    """

    def post(self, request, pk):
        hold = get_object_or_404(Loan, pk=pk)
        if not hold.can_be_confirmed_by(request.user):
            raise PermissionDenied
        hold.confirm_handoff()
        if hold.to_member_id == request.user.pk:
            messages.success(
                request, f"You said {hold.item.name} reached you, and the catalog names you as holding it."
            )
        else:
            messages.success(request, f"Recorded that {hold.item.name} reached {hold.to_member.get_full_name()}.")
        return redirect(hold.item.get_absolute_url())


class LoanCompleteView(LoginRequiredMixin, View):
    """Say a hold is over.

    The member lands back where they came from with a message that says what
    happened.
    """

    def post(self, request, pk):
        hold = get_object_or_404(Loan, pk=pk)
        if not hold.can_be_completed_by(request.user):
            raise PermissionDenied
        hold.complete()
        if hold.to_member_id == request.user.pk:
            messages.success(request, f"You said you were done with {hold.item.name}, and it is available again.")
        else:
            messages.success(request, f"Closed the hold on {hold.item.name}, and it is available again.")
        return redirect(hold.item.get_absolute_url())


def loan_or_404(token):
    """The request this link is for, or a 404 when it opens nothing.

    A forged link, a tampered one, one signed with a rotated SECRET_KEY, and one that points at a
    deleted row all look the same from here, so nobody learns which of them they just tried.
    """
    loan = Loan.from_answer_token(token)
    if loan is None:
        raise Http404("This link does not open a request.")
    return loan
