"""Who may subscribe to what. Called by the consumer on every subscribe, with fresh database state."""
from django.contrib.auth import get_user_model

from accounts.models import Role
from events.models import Event, EventStatus
from events.permissions import can_manage_event
from registrations.models import Signup
from shifts.models import Zone

TOPICS = ("watch", "event", "zone")


def fresh_user(user_id):
    """Reload the user so a deactivated account or changed role takes effect immediately."""
    user = get_user_model().objects.filter(pk=user_id, is_active=True).first()
    return user


def may_subscribe(user, topic, obj_id):
    if user is None or topic not in TOPICS:
        return False
    if topic == "zone":
        zone = Zone.objects.filter(pk=obj_id).first()
        return bool(zone) and (user.role == Role.ADMIN or (user.role == Role.ZONE_LEAD and zone.assigned_zone_lead_id == user.pk))
    event = Event.objects.filter(pk=obj_id).first()
    if event is None:
        return False
    if topic == "event":
        return can_manage_event(user, event)
    # watch: published events are visible to every signed-in user; otherwise only staff or people with a registration.
    if event.status == EventStatus.PUBLISHED or can_manage_event(user, event):
        return True
    return Signup.objects.filter(volunteer=user, shift__event=event).exists()
