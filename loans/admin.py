"""Loans in the admin, which so far is the only way a status gets set."""

from django.contrib import admin

from .models import Loan

admin.site.register(Loan)
