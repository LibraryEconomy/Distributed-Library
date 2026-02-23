from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import ListView, DetailView, CreateView, UpdateView, TemplateView

from .models import Loan


class LoanDetailView(DetailView):
    model = Loan


class LoanCreateView(LoginRequiredMixin, CreateView):
    """
    This will almost certainly require some more complex logic.
    """
    model = Loan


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
