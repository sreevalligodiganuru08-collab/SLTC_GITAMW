from django.apps import AppConfig


class SltcPortalConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "sltc_portal"

    def ready(self):
        # Connects the pop-up (Web Push) delivery for new notifications.
        from . import push  # noqa: F401
