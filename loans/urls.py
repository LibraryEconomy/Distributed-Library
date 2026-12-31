"""Loan routes."""

from django.urls import path

from . import views

app_name = "Loans"
urlpatterns = [
    path("held/", views.MyHeldItemsView.as_view(), name="held"),
    path("queue/", views.LoanQueueView.as_view(), name="queue"),
    path("active/", views.LoanActiveView.as_view(), name="active"),
    path("<int:item_id>/create/", views.LoanCreateView.as_view(), name="create"),
    path("<str:token>/accept/", views.LoanAcceptView.as_view(), name="accept"),
    path("<str:token>/decline/", views.LoanDeclineView.as_view(), name="decline"),
    path("<int:pk>/handoff/", views.LoanConfirmView.as_view(), name="handoff"),
    path("<int:pk>/complete/", views.LoanCompleteView.as_view(), name="complete"),
]
