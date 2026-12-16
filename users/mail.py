"""The mail that carries the signed link which makes an invited person a member.

Plain text only. An invitation is a sentence and a link, and a text part is what every client
renders; adding an HTML part would mean keeping two messages in agreement forever.
"""

from django.conf import settings
from django.core.mail import EmailMessage
from django.template.loader import render_to_string
from django.urls import reverse


def send_invitation(invite):
    """Send the signed link that completes an invitation to the email address it was issued for.

    Returns the message rather than nothing, so whoever asked can say what was sent.
    """
    link = f"{settings.SITE_URL.rstrip('/')}{reverse('users:invite-complete', args=[invite.token()])}"
    context = {"invite": invite, "link": link}
    message = EmailMessage(
        subject=render_to_string("users/emails/invite_subject.txt", context).strip(),
        body=render_to_string("users/emails/invite_body.txt", context),
        to=[invite.email],
        # Whoever was invited should be able to answer the person who invited them, since that
        # person is the one who can explain what the library is.
        reply_to=[invite.created_by.email] if invite.created_by else None,
    )
    message.send()
    return message
