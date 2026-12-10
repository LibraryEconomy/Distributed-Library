"""Access gates shared by the screens only stewardship may reach."""

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin


class LibrarianRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Restricts a screen to librarians, the members who may act for the library."""

    def test_func(self):
        """Librarians only, and the two refusals are different on purpose.

        An anonymous visitor is redirected to sign in and a signed-in member gets a 403, both
        because handle_no_permission reads request.user.is_authenticated itself. Setting
        raise_exception here would give a stranger a 403 where they need a login page.
        """
        return self.request.user.is_librarian
