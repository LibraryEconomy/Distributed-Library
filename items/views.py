from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import ListView, DetailView, CreateView, UpdateView

from .models import Item


class ItemListView(ListView):
    model = Item


class ItemDetailView(DetailView):
    model = Item


class ItemCreateView(LoginRequiredMixin, CreateView):
    model = Item


class ItemUpdateView(LoginRequiredMixin, UpdateView):
    model = Item
