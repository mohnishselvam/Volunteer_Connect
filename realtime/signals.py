"""Hook every write path in one place, so no code path can change a seat count without telling watchers."""
from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_out
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from registrations.models import Signup
from shifts.models import Shift

from . import broadcast

User = get_user_model()


@receiver(post_save, sender=Shift)
def shift_saved(sender, instance, **kwargs):
    broadcast.publish_shift(instance.pk)


@receiver(post_save, sender=Signup)
def signup_saved(sender, instance, created, **kwargs):
    broadcast.publish_shift(instance.shift_id)
    action = "registered" if created else instance.status.lower()          # confirmed / withdrawn / cancelled
    shift_id, event_id, zone_id, volunteer_id, signup_id = instance.shift_id, instance.shift.event_id, instance.shift.zone_id, instance.volunteer_id, instance.pk

    def payload_for_staff():
        return {"type": "registration", "action": action, "signup_id": signup_id, "shift_id": shift_id,
                "volunteer": str(instance.volunteer)}
    broadcast.publish_staff(event_id, zone_id, payload_for_staff())


@receiver(pre_save, sender=User)
def remember_access(sender, instance, **kwargs):
    old = User.objects.filter(pk=instance.pk).values("role", "is_active").first() if instance.pk else None
    instance._access_changed = bool(old) and (old["role"] != instance.role or old["is_active"] != instance.is_active)


@receiver(post_save, sender=User)
def access_changed(sender, instance, **kwargs):
    if getattr(instance, "_access_changed", False):
        broadcast.force_close(instance.pk)


@receiver(user_logged_out)
def logged_out(sender, user, **kwargs):
    if user is not None and getattr(user, "pk", None):
        broadcast.force_close(user.pk)
