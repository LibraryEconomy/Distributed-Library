"""Pages for browsing the catalog, and editing the catalog for librarians."""

from django.views.generic import CreateView, DetailView, ListView, UpdateView

from users.mixins import LibrarianRequiredMixin

from .forms import ItemForm
from .models import Item, ItemType


class ItemListView(ListView):
    """What the collection still holds, narrowed by ?q= against the item name when one is given."""

    model = Item

    def get_queryset(self):
        """A retired item is not something a member can ask for, so it never reaches this page."""
        queryset = Item.objects.for_catalog().filter(retired=False)

        q = self.request.GET.get("q")
        if q:
            return queryset.filter(name__icontains=q)
        return queryset


class ItemDetailView(DetailView):
    """One item, and the dates people have agreed to for borrowing it."""

    model = Item

    def get_context_data(self, **kwargs):
        """Adds the windows a holder has said yes to, the ones this member can confirm arrived, the
        ones they can say are over, and whether this member can ask at all."""
        context = super().get_context_data(**kwargs)

        loans = self.object.loans.agreed()
        loan_dates = []

        for loan in loans:
            loan_dates.append((loan.start_date, loan.end_date))

        context["loan_dates"] = loan_dates
        context["can_ask"] = self.object.can_be_requested(self.request.user)
        holds = list(self.object.loans.holding_today())
        context["confirmable_holds"] = [
            loan for loan in self.object.loans.awaiting_handoff() if loan.can_be_confirmed_by(self.request.user)
        ]
        context["closable_holds"] = [loan for loan in holds if loan.can_be_completed_by(self.request.user)]
        return context


class TypeNamesMixin:
    """Puts the whole vocabulary on the page so the type box can suggest a name that already exists."""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["item_types"] = ItemType.objects.all()
        return context


class ItemCreateView(TypeNamesMixin, LibrarianRequiredMixin, CreateView):
    """The page that puts a thing into the catalog, including who it arrived with.

    Naming a holder seeds a value rather than recording an exchange."""

    model = Item
    form_class = ItemForm
    heading = "Add an item"


class ItemUpdateView(TypeNamesMixin, LibrarianRequiredMixin, UpdateView):
    """Corrects the catalog copy, with the same form as creating so both pages mean the same thing
    by an empty box."""

    model = Item
    form_class = ItemForm
    heading = "Edit an item"
