"""The email that gets sent to an item holder when a member requests to borrow it."""

from django.conf import settings
from django.core.mail import EmailMessage
from django.template.loader import render_to_string
from django.urls import reverse


def send_ask(loan):
    """Send whoever holds the item the two links that answer this ask."""
    base = settings.SITE_URL.rstrip("/")
    token = loan.answer_token()
    context = {
        "loan": loan,
        "accept_link": f"{base}{reverse('loans:accept', args=[token])}",
        "decline_link": f"{base}{reverse('loans:decline', args=[token])}",
    }
    message = EmailMessage(
        subject=render_to_string("loans/emails/ask_subject.txt", context).strip(),
        body=render_to_string("loans/emails/ask_body.txt", context),
        to=[loan.from_member.email],
        # A holder hitting Reply should reach the neighbor who asked.
        reply_to=[loan.to_member.email],
    )
    message.send()
