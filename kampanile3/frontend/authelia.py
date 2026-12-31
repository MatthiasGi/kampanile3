"""Optional login via Authelia, enabled by `AUTHELIA_URL` in the settings.

The reverse proxy checks the login (forward auth) and reports the user in the
headers `Remote-User` and `Remote-Groups`.
"""

from django.conf import settings
from django.contrib.auth.middleware import RemoteUserMiddleware
from django.contrib.auth.views import LogoutView
from django.core.exceptions import ImproperlyConfigured, MiddlewareNotUsed

USER_GROUP = "kampanile-users"
ADMIN_GROUP = "kampanile-admins"


class AutheliaMiddleware(RemoteUserMiddleware):
    header = "HTTP_REMOTE_USER"

    def __init__(self, get_response):
        if not settings.AUTHELIA_URL:
            raise MiddlewareNotUsed
        if not settings.AUTHELIA_PROXY:
            raise ImproperlyConfigured("AUTHELIA_URL requires AUTHELIA_PROXY.")
        super().__init__(get_response)

    def process_request(self, request):
        groups = {
            group.strip()
            for group in request.META.get("HTTP_REMOTE_GROUPS", "").split(",")
        }
        # Nginx overwrites X-Real-IP, so clients cannot forge it
        trusted = request.META.get("HTTP_X_REAL_IP") == settings.AUTHELIA_PROXY
        if not trusted or groups.isdisjoint({USER_GROUP, ADMIN_GROUP}):
            # Without the header, Django ends sessions started by Authelia
            request.META.pop(self.header, None)
        super().process_request(request)

        user = request.user
        if not user.is_authenticated or user.get_username() != request.META.get(
            self.header
        ):
            return
        # On every request, as a revoked group has to take effect immediately
        is_admin = ADMIN_GROUP in groups
        if (user.is_staff, user.is_superuser) != (is_admin, is_admin):
            user.is_staff = user.is_superuser = is_admin
            user.save(update_fields=["is_staff", "is_superuser"])


class AutheliaLogoutView(LogoutView):
    def get_success_url(self):
        # The proxy would log the user in again right away
        if settings.AUTHELIA_URL and "HTTP_REMOTE_USER" in self.request.META:
            return f"{settings.AUTHELIA_URL.rstrip('/')}/logout"
        return super().get_success_url()
