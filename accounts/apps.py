from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'accounts'

    def ready(self):
        from django.contrib.auth.signals import user_logged_in
        from django.db.models.signals import post_migrate

        from . import signals
        post_migrate.connect(signals.ensure_roles, sender=self)
        user_logged_in.connect(signals.close_staff_session_with_browser)
