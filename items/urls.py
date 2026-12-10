"""Catalog routes."""

from django.urls import path

from . import views

app_name = "Items"
urlpatterns = [
    path("", views.ItemIndexView.as_view(), name="index"),
    path("inventory/", views.ItemListView.as_view(), name="inventory"),
    path("<int:pk>/", views.ItemDetailView.as_view(), name="detail"),
    path("create/", views.ItemCreateView.as_view(), name="create"),
    path("<int:pk>/update/", views.ItemUpdateView.as_view(), name="update"),
]
