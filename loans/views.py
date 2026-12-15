"""Pages for asking to borrow something, and for the holder answering."""

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from django.views.generic import CreateView

from items.models import Item

from .forms import RequestForm
from .models import Loan


class LoanCreateView(LoginRequiredMixin, CreateView):
    """The page where a member asks whoever holds an item for it."""

    model = Loan
    form_class = RequestForm

    def dispatch(self, request, *args, **kwargs):
        """Make sure the Item instance exists."""
        self.item = get_object_or_404(Item, pk=kwargs["item_id"])
        self.user = request.user
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        """The form gets the item, because whether an ask can be answered is about the item."""
        kwargs = super().get_form_kwargs()
        kwargs["item"] = self.item
        return kwargs

    def form_valid(self, form):
        """Record who asked and who was asked. The dates come from the form."""
        form.instance.item = self.item
        form.instance.from_member = self.item.current_holder
        form.instance.to_member = self.user

        messages.success(self.request, f"Asked {self.item.current_holder.get_full_name()} for {self.item.name}.")
        return super().form_valid(form)

    def get_success_url(self):
        """Back to the item, where the request just made is visible."""
        return reverse("items:detail", kwargs={"pk": self.item.id})


class LoanAcceptView(View):
    """The page the holder opens to say yes, and the only thing that writes ``acpt``.

    No account is needed, because an item holder reaches this page via a signed token
    sent to their email."""

    template_name = "loans/loan_accept.html"

    def get(self, request, *args, **kwargs):
        loan = self.loan_or_404()
        return render(request, self.template_name, {"loan": loan, "refusal": loan.answer_refusal()})

    def post(self, request, *args, **kwargs):
        loan = self.loan_or_404()
        with transaction.atomic():
            # Lock the row before deciding, so two tabs on one link cannot both record a yes.
            # Re-checked under the lock, because a librarian may have closed the hold while the
            # page sat open, and a late click must not reopen it.
            locked = Loan.objects.select_for_update().get(pk=loan.pk)
            refusal = locked.answer_refusal()
            if refusal is None:
                locked.status = Loan.Statuses.ACCEPTED
                locked.save(update_fields=["status"])

        if refusal is None:
            messages.success(self.request, f"You said yes to lending {loan.item.name}.")
        else:
            messages.info(self.request, f"Nothing changed. {refusal}")
        return redirect(loan.item.get_absolute_url())

    def loan_or_404(self):
        """The request this link is for, or a 404 when it opens nothing.

        Forged, tampered, signed with a rotated SECRET_KEY, and pointing at a deleted row all look
        the same from here, so the page never tells a stranger which of them they just tried.
        """
        loan = Loan.from_answer_token(self.kwargs["token"])
        if loan is None:
            raise Http404("This link does not open a request.")
        return loan
