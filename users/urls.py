from django.urls import path

from . import views

app_name = "Users"
urlpatterns = [
    path("invite/", views.InviteSendView.as_view(), name="invite-send"),
    path("invite/<str:token>/", views.InviteCompleteView.as_view(), name="invite-complete"),
    path("settings/", views.MemberSettingsView.as_view(), name="settings"),
]
