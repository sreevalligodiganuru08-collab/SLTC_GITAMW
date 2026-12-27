from django.apps import AppConfig


class SltcPortalConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "sltc_portal"

    def ready(self):
        # Connects the pop-up (Web Push) delivery for new notifications.
        from . import push  # noqa: F401
        # Notifies students and leads about portal activity (courses, bootcamps, ...).
        from . import activity_notifications

        activity_notifications.connect()
