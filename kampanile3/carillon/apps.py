import os

from django.apps import AppConfig
from django.conf import settings
from django.utils.translation import gettext_lazy as _


class CarillonConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "carillon"
    verbose_name = _("Carillon")

    def ready(self):
        # In production, this is done by `gunicorn.conf.py`. Any other process,
        # e.g. a shell, would strike the bells a second time.
        if settings.RUNNING_SERVER and os.environ.get("RUN_MAIN") == "true":
            from .lib import init_schedule

            init_schedule()
