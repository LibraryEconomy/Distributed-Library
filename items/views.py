"""Pages for browsing the catalog, and editing the catalog for librarians."""

from django.views.generic import CreateView, DetailView, ListView, TemplateView, UpdateView

from users.mixins import LibrarianRequiredMixin

from .forms import ItemForm
from .models import Item


class ItemIndexView(TemplateView):
    """The landing page."""

    template_name = "items/index.html"


class ItemListView(ListView):
    """What the collection still holds, narrowed by ?q= against the item name when one is given."""

    model = Item

    def get_queryset(self):
        """A retired item is not something a member can ask for, so it never reaches this page."""
        queryset = super().get_queryset().filter(retired=False)

        q = self.request.GET.get("q")
        if q:
            return queryset.filter(name__icontains=q)
        return queryset


class ItemDetailView(DetailView):
    """One item, and the dates it is already spoken for."""

    model = Item

    def get_context_data(self, **kwargs):
        """Adds the windows people have already asked for."""
        context = super().get_context_data(**kwargs)

        loans = self.object.loans.not_completed()
        loan_dates = []

        for loan in loans:
            loan_dates.append((loan.start_date, loan.end_date))

        context["loan_dates"] = loan_dates
        return context


class ItemLoansView(DetailView):
    """
    This will be to view all loans on a given item
    Maybe we'll need one for active vs inactive loans? Or that can just be in the request.
    """

    model = Item
    template_name = "items/item_loans.html"

    def get_context_data(self, **kwargs):
        """The holds on this item, newest request first."""
        context = super().get_context_data(**kwargs)

        loans = self.object.loans.not_completed()

        context["loans"] = loans
        return context


class ItemCreateView(LibrarianRequiredMixin, CreateView):
    """The page that puts a thing into the catalog. Custody is not asked for here, because a
    librarian naming a holder would record an exchange that never went through the app."""

    model = Item
    form_class = ItemForm


class ItemUpdateView(LibrarianRequiredMixin, UpdateView):
    """Corrects the catalog copy, with the same form as creating so custody stays out of reach here too."""

    model = Item
    form_class = ItemForm
