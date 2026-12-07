"""Members in the admin.

The default ModelAdmin cannot create one: Django builds the form from the model, so the
password arrives as a plain text field and date_joined, role and standing are demanded on
every create.
"""

from django.contrib import admin

from .models import User

admin.site.register(User)
