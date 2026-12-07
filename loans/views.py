"""Pages for asking to borrow something."""

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from items.models import Item

from .models import Loan


class LoanDetailView(DetailView):
    """One loan on its own page."""

    model = Loan


class LoanCreateView(LoginRequiredMixin, CreateView):
    """
    This will almost certainly require some more complex logic.

    Will have to be modified to allow the item holder to approve or deny.
    Will also need to start an email conversation between the two.
    """

    model = Loan
    # TODO: move this to a form class in loans/forms.py; forms should not declare
    # fields= on the view. RUF012 is suppressed here rather than satisfied with a
    # ClassVar annotation, so that deleting this attribute shows up as lint going
    # quiet instead of a rule that quietly stopped applying.
    fields = ["start_date", "end_date"]  # noqa: RUF012

    def dispatch(self, request, *args, **kwargs):
        """
        Make sure the Item instance exists.
        """
        self.item = get_object_or_404(Item, pk=kwargs["item_id"])
        self.user = request.user
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        """
        Overridden to add the item relation to the Loan instance.
        """
        if not self.item.can_be_requested():
            form.add_error(None, f"{self.item.name} has no holder yet, so there's nobody to ask.")
            return self.form_invalid(form)

        form.instance.item = self.item
        form.instance.from_member = self.item.current_holder
        form.instance.to_member = self.user

        messages.success(self.request, f"Loan successfully requested for {self.item.name}.")

        # Send the emails here as well

        return super().form_valid(form)

    def get_success_url(self):
        """Back to the item, where the request just made is visible."""
        return reverse("items:detail", kwargs={"pk": self.item.id})


class LoanUpdateView(LoginRequiredMixin, UpdateView):
    """
    Not totally sure what this will do yet, but pretty sure we'll need to implement it.
    """

    model = Loan


class LoanToUserView(ListView):
    """
    This will be to view all loans to a given user?
    Maybe this should probably exist on the User model?
    """

    model = Loan


class LoanFromUserView(ListView):
    """
    This will be to view all loans from a given user?
    Maybe this should probably exist on the User model?
    """

    model = Loan
