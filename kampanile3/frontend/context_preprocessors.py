import subprocess
from functools import cache
from importlib.metadata import PackageNotFoundError, version

from django.conf import settings


@cache
def _app_version():
    """Date and hash of the deployed commit, else the package version."""
    try:
        return subprocess.run(
            ["git", "show", "-s", "--format=%cs-%h"],
            cwd=settings.BASE_DIR,
            capture_output=True,
            check=True,
            text=True,
            timeout=5,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        return version("kampanile3")
    except PackageNotFoundError:
        return "unknown"


def app_version(request):
    return {"app_version": _app_version()}


def modules(request):
    return {
        "GPIO_ENABLED": bool(settings.GPIO),
    }


def resolver(request):
    return {
        "app_name": request.resolver_match.app_name,
        "url_name": request.resolver_match.url_name,
        "namespace": request.resolver_match.namespace,
    }
