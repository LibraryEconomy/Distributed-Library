"""Loans in the admin, where a status can be set by hand."""

from django.contrib import admin

from .models import Loan

admin.site.register(Loan)
