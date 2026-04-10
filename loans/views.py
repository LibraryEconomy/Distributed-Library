from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.generic import ListView, DetailView, CreateView, UpdateView, TemplateView

from .models import Loan
from items.models import Item


class LoanDetailView(DetailView):
    model = Loan


class LoanCreateView(LoginRequiredMixin, CreateView):
    """
    This will almost certainly require some more complex logic.

    Will have to be modified to allow the item holder to approve or deny.
    Will also need to start an email conversation between the two.
    """
    model = Loan
    fields = ['start_date', 'end_date']

    def dispatch(self, request, *args, **kwargs):
        """
        Make sure the Item instance exists.
        """
        self.item = get_object_or_404(Item, pk=kwargs['item_id'])
        self.user = request.user
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        """
        Overridden to add the item relation to the Loan instance.
        """

        form.instance.item = self.item
        form.instance.from_member = self.item.current_holder
        form.instance.to_member = self.user

        messages.success(self.request, f'Loan successfully requested for {self.item.name}.')

        # Send the emails here as well

        return super().form_valid(form)

    def get_success_url(self):
        return reverse('items:detail', kwargs={'pk': self.item.id})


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
