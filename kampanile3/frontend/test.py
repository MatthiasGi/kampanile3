from django.contrib.auth.models import User
from django.core.exceptions import ImproperlyConfigured
from django.test import TestCase, override_settings
from django.urls import reverse

PROXY = "10.0.0.2"


def authelia(name="anna", groups="kampanile-users", ip=PROXY):
    return {"Remote-User": name, "Remote-Groups": groups, "X-Real-IP": ip}


@override_settings(AUTHELIA_URL="https://auth.example", AUTHELIA_PROXY=PROXY)
class AutheliaTestCase(TestCase):
    def status(self, url_name, headers):
        return self.client.get(reverse(url_name), headers=headers).status_code

    def test_groups(self):
        """Changed groups take effect within the running session."""
        for groups, index, admin in (
            ("kampanile-users", 200, 302),
            ("other, kampanile-users, kampanile-admins", 200, 200),
            ("kampanile-users,not-kampanile-admins", 200, 302),
            ("kampanile-admins", 200, 200),
            ("other", 302, 302),
            ("", 302, 302),
        ):
            with self.subTest(groups=groups):
                headers = authelia(groups=groups)
                self.assertEqual(self.status("frontend:index", headers), index)
                self.assertEqual(self.status("admin:index", headers), admin)

    def test_only_the_proxy_is_trusted(self):
        for ip in ("10.0.0.3", f"{PROXY}, 10.0.0.3", ""):
            with self.subTest(ip=ip):
                headers = authelia(groups="kampanile-admins", ip=ip)
                self.assertEqual(self.status("frontend:index", headers), 302)
        headers = {"Remote-User": "anna", "Remote-Groups": "kampanile-admins"}
        self.assertEqual(self.status("frontend:index", headers), 302)
        self.assertFalse(User.objects.exists())

    def test_empty_user(self):
        self.assertEqual(self.status("frontend:index", authelia(name="")), 302)

    def test_session_ends_without_header(self):
        self.assertEqual(self.status("frontend:index", authelia()), 200)
        self.assertEqual(self.status("frontend:index", {}), 302)

    def test_other_user_replaces_session(self):
        for name in ("anna", "ben"):
            response = self.client.get("/", headers=authelia(name))
            self.assertEqual(response.wsgi_request.user.username, name)

    def test_password_login_remains(self):
        """Without the proxy, local accounts work and keep their rights."""
        User.objects.create_superuser("local", password="secret")
        self.assertTrue(self.client.login(username="local", password="secret"))
        self.assertEqual(self.status("admin:index", {}), 200)
        response = self.client.post(reverse("logout"))
        self.assertRedirects(response, "/", fetch_redirect_response=False)

    def test_logout_ends_authelia_session(self):
        self.client.get("/", headers=authelia())
        response = self.client.post(reverse("logout"), headers=authelia())
        self.assertRedirects(
            response, "https://auth.example/logout", fetch_redirect_response=False
        )

    @override_settings(AUTHELIA_PROXY=None)
    def test_proxy_is_required(self):
        with self.assertRaises(ImproperlyConfigured):
            self.client.get("/")

    @override_settings(AUTHELIA_URL=None)
    def test_disabled(self):
        headers = authelia(groups="kampanile-admins")
        self.assertEqual(self.status("frontend:index", headers), 302)
        self.assertFalse(User.objects.exists())
