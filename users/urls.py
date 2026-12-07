from django.urls import path

from . import views

app_name = "Users"
urlpatterns = [
    path("invite/<str:token>/", views.InviteCompleteView.as_view(), name="invite-complete"),
]
