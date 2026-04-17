from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import ListView, DetailView, CreateView, UpdateView, TemplateView

from .models import Item


class ItemIndexView(TemplateView):
    template_name = 'items/index.html'


class ItemListView(ListView):
    model = Item

    def get_queryset(self):
        queryset = super().get_queryset()

        q = self.request.GET.get('q')
        if q:
            return queryset.filter(name__icontains=q)
        return queryset


class ItemDetailView(DetailView):
    model = Item

    def get_context_data(self, **kwargs):
        context = super(ItemDetailView, self).get_context_data(**kwargs)

        loans = self.object.loans.not_completed()
        loan_dates = []

        for loan in loans:
            loan_dates.append((loan.start_date, loan.end_date))

        context['loan_dates'] = loan_dates
        return context


class ItemLoansView(DetailView):
    """
    This will be to view all loans on a given item
    Maybe we'll need one for active vs inactive loans? Or that can just be in the request.
    """
    model = Item
    template_name = 'items/item_loans.html'

    def get_context_data(self, **kwargs):
        context = super(ItemLoansView, self).get_context_data(**kwargs)

        loans = self.object.loans.not_completed()

        context['loans'] = loans
        return context


class ItemCreateView(LoginRequiredMixin, CreateView):
    model = Item


class ItemUpdateView(LoginRequiredMixin, UpdateView):
    model = Item
