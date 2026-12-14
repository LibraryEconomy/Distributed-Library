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

    def test_a_prefilled_date_is_one_a_browser_can_read(self):
        """A ``<input type="date">`` shows an empty box when handed a value it cannot parse, and
        the locale a chapter runs decides what that value looks like: German would hand the box
        "20.12.2026" and a member would see two blank fields where their dates were."""
        for language in ("en-us", "de", "fr"):
            with translation.override(language):
                rendered = str(RequestForm(initial={"start_date": date(2026, 12, 20)})["start_date"])
            assert 'value="2026-12-20"' in rendered, (language, rendered)


class AskWindowTests(SimpleTestCase):
    """The window a member asks for, checked on the form rather than through a page."""

    def test_a_window_of_one_day_is_asked_for(self):
        """The FAQ asks for a number of days rather than a calendar date, so one afternoon is a
        legal answer and the shortest honest thing a member can say."""
        form = RequestForm(data={"start_date": date(2026, 12, 20), "end_date": date(2026, 12, 20)})

        assert form.is_valid(), form.errors
        assert form.cleaned_data["start_date"] == form.cleaned_data["end_date"] == date(2026, 12, 20)
