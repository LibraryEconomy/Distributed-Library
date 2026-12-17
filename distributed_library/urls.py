"""distributed_library URL Configuration

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/3.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    # A 302, not a 301: a permanent redirect gets cached by browsers and by mail scanners, and where the
    # domain opens is a decision for now rather than forever.
    path("", RedirectView.as_view(pattern_name="items:inventory")),
    path("items/", include("items.urls", namespace="items")),
    path("loans/", include("loans.urls", namespace="loans")),
    path("accounts/", include("users.urls", namespace="users")),
    path("accounts/", include("django.contrib.auth.urls")),
    path("admin/", admin.site.urls),
]
