"""One WebSocket per browser tab. Authentication happens at connect, authorization on every subscribe,
and every (re)subscription is answered with a snapshot read from the database, so a reconnected client catches up."""
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from . import authorize
from .groups import event_group, user_group, watch_group, zone_group

GROUP_FOR = {"watch": watch_group, "event": event_group, "zone": zone_group}


@database_sync_to_async
def _check(user_id, topic, obj_id):
    return authorize.may_subscribe(authorize.fresh_user(user_id), topic, obj_id)


@database_sync_to_async
def _active(user_id):
    return authorize.fresh_user(user_id) is not None


@database_sync_to_async
def _snapshot(user_id, topic, obj_id):
    from django.db.models import Count, Q
    from events.models import Event
    from shifts.models import Shift
    if topic == "user":
        from notifications.models import Notification
        return {"type": "snapshot", "topic": "user", "unread": Notification.objects.filter(user_id=user_id, read_at__isnull=True).count()}
    shifts = Shift.objects.annotate(registered=Count("signups", filter=Q(signups__status="CONFIRMED")))
    shifts = shifts.filter(zone_id=obj_id) if topic == "zone" else shifts.filter(event_id=obj_id)
    data = {"type": "snapshot", "topic": topic, "id": obj_id, "shifts": [
        {"shift_id": s.pk, "event_id": s.event_id, "registered": s.registered, "capacity": s.capacity, "status": s.status}
        for s in shifts.order_by("pk")]}
    if topic != "zone":
        data["event_status"] = Event.objects.values_list("status", flat=True).get(pk=obj_id)
    return data


class LiveConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        user = self.scope.get("user")
        if user is None or not user.is_authenticated or not await _active(user.pk):
            await self.close(code=4401)        # refused before the handshake completes
            return
        self.user_id = user.pk
        self.topics = set()
        await self.channel_layer.group_add(user_group(self.user_id), self.channel_name)
        await self.accept()
        await self.send_json(await _snapshot(self.user_id, "user", None))

    async def disconnect(self, code):
        if hasattr(self, "user_id"):
            await self.channel_layer.group_discard(user_group(self.user_id), self.channel_name)
            for topic, obj_id in list(self.topics):
                await self.channel_layer.group_discard(GROUP_FOR[topic](obj_id), self.channel_name)

    async def receive_json(self, content, **kwargs):
        if not isinstance(content, dict):
            return
        kind, topic, obj_id = content.get("type"), content.get("topic"), content.get("id")
        if kind not in ("subscribe", "unsubscribe") or topic not in GROUP_FOR or not isinstance(obj_id, int) or isinstance(obj_id, bool):
            await self.send_json({"type": "error", "message": "Unknown request."})
            return
        key = (topic, obj_id)
        if kind == "unsubscribe":
            if key in self.topics:
                self.topics.discard(key)
                await self.channel_layer.group_discard(GROUP_FOR[topic](obj_id), self.channel_name)
            return
        if len(self.topics) >= 20 and key not in self.topics:
            await self.send_json({"type": "denied", "topic": topic, "id": obj_id})
            return
        if not await _check(self.user_id, topic, obj_id):
            await self.send_json({"type": "denied", "topic": topic, "id": obj_id})
            return
        if key not in self.topics:
            self.topics.add(key)
            await self.channel_layer.group_add(GROUP_FOR[topic](obj_id), self.channel_name)
        await self.send_json(await _snapshot(self.user_id, topic, obj_id))

    async def push(self, event):
        await self.send_json(event["payload"])

    async def force_close(self, event):
        await self.close(code=4401)
