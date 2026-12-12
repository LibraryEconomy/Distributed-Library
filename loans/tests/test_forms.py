"""The ask form rendered on its own, where no view is involved.

The view cannot show what these tests check: it never pre-fills a date, and an empty box reveals
nothing about how a date would be written if one were there to write.
"""

from datetime import date

from django.test import SimpleTestCase
from django.utils import translation

from loans.forms import RequestForm


class AskFormRenderingTests(SimpleTestCase):
    """What the two date boxes are made of."""

    def test_both_dates_are_the_browsers_own_date_control(self):
        """Typing a date by hand is the worst way to answer this question."""
        form = RequestForm()
        assert str(form["start_date"]).startswith('<input type="date"')
        assert str(form["end_date"]).startswith('<input type="date"')

    def test_a_prefilled_date_is_one_a_browser_can_read(self):
        """A ``<input type="date">`` shows an empty box when handed a value it cannot parse, and
        the locale a chapter runs decides what that value looks like: German would hand the box
        "20.12.2026" and a member would see two blank fields where their dates were."""
        for language in ("en-us", "de", "fr"):
            with translation.override(language):
                rendered = str(RequestForm(initial={"start_date": date(2026, 12, 20)})["start_date"])
            assert 'value="2026-12-20"' in rendered, (language, rendered)
