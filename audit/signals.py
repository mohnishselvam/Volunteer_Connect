from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from .services import record


@receiver(user_logged_in)
def signed_in(sender, request, user, **kwargs):
    record(user, "auth.login", "User", user.pk)


@receiver(user_logged_out)
def signed_out(sender, request, user, **kwargs):
    if user is not None and getattr(user, "pk", None):
        record(user, "auth.logout", "User", user.pk)


@receiver(user_login_failed)
def failed(sender, credentials, request=None, **kwargs):
    # Only the username that was typed; the password in `credentials` is deliberately ignored.
    record(None, "auth.login_failed", "User", "", new={"username": str(credentials.get("username", ""))[:150]}, outcome="failure")
