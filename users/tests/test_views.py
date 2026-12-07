"""Tests for the users app's views."""

from datetime import timedelta

from django.contrib.auth import get_user
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from users.models import Invite, User

PASSWORD = "one-twenty-two-and-an-eighth"


class InviteCompletionTests(TestCase):
    """Tests for the page an invitation opens.

    What makes a token usable is tested in test_models.py. These are about what a stranger can
    and cannot make the page do, since this is the only view in the app an anonymous visitor
    is expected to POST to.
    """

    EMAIL = "michelangelo@example.com"

    def setUp(self):
        self.invite = Invite.objects.create_for(self.EMAIL, created_by=None)
        self.url = reverse("users:invite-complete", args=[self.invite.token()])

    def post(self, **overrides):
        data = {
            "first_name": "Michelangelo",
            "last_name": "Hamato",
            "password1": PASSWORD,
            "password2": PASSWORD,
        }
        data.update(overrides)
        return self.client.post(self.url, data)

    def test_a_usable_invitation_shows_the_form(self):
        response = self.client.get(self.url)
        assert response.status_code == 200
        assert self.EMAIL in response.content.decode(), "the page should name the address it is for"

    def test_nonsense_in_the_url_is_a_404(self):
        assert self.client.get(reverse("users:invite-complete", args=["not-a-token"])).status_code == 404

    def test_an_expired_invitation_is_a_404_on_get_and_on_post(self):
        """A link can age between loading the form and submitting it."""
        self.invite.expires_at = timezone.now() - timedelta(seconds=1)
        self.invite.save()
        assert self.client.get(self.url).status_code == 404
        assert self.post().status_code == 404
        assert not User.objects.exists()

    def test_a_used_invitation_is_a_404(self):
        assert self.post().status_code == 302
        assert self.client.get(self.url).status_code == 404
        assert self.post().status_code == 404
        assert User.objects.count() == 1, "one link, one member"

    def test_completing_creates_the_invited_member(self):
        assert self.post().status_code == 302
        member = User.objects.get()
        assert member.email == self.EMAIL
        assert member.first_name == "Michelangelo"
        assert member.role == User.Roles.MEMBER
        assert member.current_standing == User.Standings.TRIAL, "a new member starts on trial"
        assert member.has_usable_password()

    def test_the_new_member_can_sign_in_with_the_password_they_chose(self):
        """Proves the manager hashed something real rather than leaving the row unusable."""
        self.post()
        assert self.client.login(username=self.EMAIL, password=PASSWORD)
        assert not self.client.login(username=self.EMAIL, password="pizza-dudes-got-thirty-seconds")

    def test_completing_the_link_signs_the_person_in(self):
        """They proved control of the mailbox a librarian chose; asking them to type the
        password they just set again would be ceremony. Delete the auth_login call in the
        view and this fails."""
        self.post()
        assert get_user(self.client) == User.objects.get()

    def test_the_address_comes_from_the_invitation_not_from_the_form(self):
        """The signature vouches for the address, so the form is not allowed to overrule
        it. This is what makes the missing email field a decision rather than an omission."""
        assert self.post(email="shredder@example.com").status_code == 302
        assert User.objects.get().email == self.EMAIL
        assert not User.objects.filter(email="shredder@example.com").exists()

    def test_mismatched_passwords_create_nobody(self):
        assert self.post(password2="never-pay-full-price-for-late-pizza").status_code == 200
        assert not User.objects.exists()

    def test_a_common_password_is_refused(self):
        """AUTH_PASSWORD_VALIDATORS is configured, so the completion page has to run it.
        CommonPassword is what rejects this one."""
        assert self.post(password1="password", password2="password").status_code == 200
        assert not User.objects.exists()

    def test_a_password_similar_to_their_own_name_is_refused(self):
        """The similarity validator only compares against what it is handed, so the form
        has to pass an instance carrying the name being typed. Validate against None and a
        new member can choose their own first name as their password."""
        response = self.post(password1="michelangelo", password2="michelangelo")
        assert response.status_code == 200
        assert not User.objects.exists()

    def test_an_invitation_to_an_address_that_already_has_a_member_says_so(self):
        """Reachable because an admin can create a member directly, leaving the invitation
        unused. Without this check the POST would reach Postgres and die on the unique
        constraint instead of telling the person what happened."""
        User.objects.create_user(self.EMAIL, password=PASSWORD)
        response = self.post()
        assert response.status_code == 200
        assert "already belongs to a member" in response.content.decode()
        assert User.objects.count() == 1
