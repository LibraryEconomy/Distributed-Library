"""Pages for asking to borrow something."""

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.generic import CreateView

from items.models import Item

from .forms import RequestForm
from .models import Loan


class LoanCreateView(LoginRequiredMixin, CreateView):
    """The page where a member asks whoever holds a thing for it.

    The row says somebody asked, and the holder's click is what turns it into a hold.
    Any signed-in member may ask for any item the catalog offers, so the only gate
    here is signing in.
    """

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
