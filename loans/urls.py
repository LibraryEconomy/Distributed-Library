"""Loan routes."""

from django.urls import path

from . import views

app_name = "Loans"
urlpatterns = [
    path("<int:pk>/", views.LoanDetailView.as_view(), name="detail"),
    path("<int:item_id>/create/", views.LoanCreateView.as_view(), name="create"),
    path("<int:pk>/update/", views.LoanUpdateView.as_view(), name="update"),
]
