from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import ListView, DetailView, CreateView, UpdateView, TemplateView

from .models import Item


class ItemIndexView(TemplateView):
    template_name = "items/index.html"


class ItemListView(ListView):
    model = Item

    def get_queryset(self):
        queryset = super().get_queryset()

        q = self.request.GET.get('q')
        if q:
            # Return a filtered Item queryset
            return queryset.filter(name__icontains=q)
        # Return the base Item queryset if there is no search
        return queryset


class ItemDetailView(DetailView):
    model = Item


class ItemCreateView(LoginRequiredMixin, CreateView):
    model = Item


class ItemUpdateView(LoginRequiredMixin, UpdateView):
    model = Item
