"""Publish live updates. Everything is queued with transaction.on_commit, so nothing is sent for a change that rolls back,
and the numbers are read from the database after the commit (the database stays the source of truth)."""
import logging
import uuid

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction
from django.db.models import Count, Q

from .groups import event_group, user_group, watch_group, zone_group

log = logging.getLogger(__name__)


def _send(groups, payload):
    layer = get_channel_layer()
    if layer is None:
        return
    message = {"type": "push", "payload": {"id": uuid.uuid4().hex, **payload}}
    try:
        for group in groups:
            async_to_sync(layer.group_send)(group, message)
    except Exception:  # a broken channel layer must never break the request that already committed
        log.exception("live update could not be sent")


def publish(groups, payload):
    transaction.on_commit(lambda: _send(list(groups), payload))


def shift_state(shift_id):
    from shifts.models import Shift
    row = (Shift.objects.filter(pk=shift_id)
           .annotate(registered=Count("signups", filter=Q(signups__status="CONFIRMED")))
           .values("pk", "event_id", "zone_id", "capacity", "status", "title", "registered").first())
    if row is None:
        return None
    return {"shift_id": row["pk"], "event_id": row["event_id"], "zone_id": row["zone_id"], "title": row["title"],
            "registered": row["registered"], "capacity": row["capacity"], "status": row["status"]}


def publish_shift(shift_id):
    """Seat count and status of one shift, to everyone watching the event and to its staff."""
    def go():
        state = shift_state(shift_id)
        if state is None:
            return
        groups = [watch_group(state["event_id"]), event_group(state["event_id"])]
        if state["zone_id"]:
            groups.append(zone_group(state["zone_id"]))
        _send(groups, {"type": "seats", **state})
    transaction.on_commit(go)


def publish_staff(event_id, zone_id, payload):
    groups = [event_group(event_id)] + ([zone_group(zone_id)] if zone_id else [])
    publish(groups, payload)


def publish_event_status(event_id, status):
    publish([watch_group(event_id), event_group(event_id)], {"type": "event_status", "event_id": event_id, "status": status})


def publish_notification(user_id, kind, title, message, link):
    def go():
        from notifications.services import unread_count
        from django.contrib.auth import get_user_model
        user = get_user_model().objects.filter(pk=user_id).first()
        _send([user_group(user_id)], {"type": "notification", "kind": kind, "title": title, "message": message,
                                      "link": link, "unread": unread_count(user) if user else 0})
    transaction.on_commit(go)


def force_close(user_id):
    """Ask every open connection of this user to close (logout, deactivation, role change)."""
    transaction.on_commit(lambda: _send_close(user_id))


def _send_close(user_id):
    layer = get_channel_layer()
    if layer is None:
        return
    try:
        async_to_sync(layer.group_send)(user_group(user_id), {"type": "force_close"})
    except Exception:
        log.exception("could not ask connections to close")
