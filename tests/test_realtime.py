"""Phase 8: WebSocket authentication, authorization, after-commit broadcasts, snapshots and reconnection.
Real consumers run through ASGI with the in-memory channel layer; database work needs transaction=True so on_commit fires."""
import asyncio
from datetime import timedelta

import pytest
from channels.db import database_sync_to_async as db
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.utils import timezone

from accounts.models import Role
from attendance.services import mark_attendance
from events.services import change_status
from realtime.routing import websocket_urlpatterns
from registrations.services import cancel_signups, register_for_shift, withdraw_signup

from .factories import make_event, make_signup, make_user, make_zone, published_event
from .test_registration import shift_at

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.asyncio]
app = URLRouter(websocket_urlpatterns)


async def connect(user=None):
    comm = WebsocketCommunicator(app, "/ws/live/")
    if user is not None:
        comm.scope["user"] = user
    ok, code = await comm.connect()
    return comm, ok, code


async def subscribe(comm, topic, obj_id):
    await comm.send_json_to({"type": "subscribe", "topic": topic, "id": obj_id})
    return await comm.receive_json_from()


async def drain(comm, wait=0.3):
    """Everything queued for this client. receive_nothing() polls without cancelling the consumer on a timeout."""
    out = []
    while not await comm.receive_nothing(timeout=wait):
        out.append(await comm.receive_json_from())
    return out


def sync(fn, *a, **k):
    return db(fn)(*a, **k)


async def world():
    def build():
        org, lead, vol = make_user(Role.ORGANIZER, "org"), make_user(Role.ZONE_LEAD, "lead"), make_user(Role.VOLUNTEER, "vol")
        event = published_event(org)
        zone = make_zone(event, "Gate A", lead)
        shift = shift_at(event, 60, 120, capacity=2, zone=zone)
        return dict(org=org, lead=lead, vol=vol, event=event, zone=zone, shift=shift)
    return await sync(build)


# ---------- authentication ----------

async def test_anonymous_connections_are_refused():
    from django.contrib.auth.models import AnonymousUser
    comm, ok, code = await connect(AnonymousUser())
    assert ok is False and code == 4401


async def test_deactivated_users_are_refused():
    user = await sync(lambda: make_user(Role.VOLUNTEER, "gone", is_active=False))
    comm, ok, _ = await connect(user)
    assert ok is False


async def test_a_signed_in_user_connects_and_gets_their_unread_count():
    w = await world()
    comm, ok, _ = await connect(w["vol"])
    assert ok
    first = await comm.receive_json_from()
    assert first == {"type": "snapshot", "topic": "user", "unread": 0}
    await comm.disconnect()


# ---------- authorization ----------

async def test_subscription_rules_per_role():
    w = await world()
    draft = await sync(lambda: make_event(w["org"], title="Draft"))
    other_org = await sync(lambda: make_user(Role.ORGANIZER, "org2"))
    admin = await sync(lambda: make_user(Role.ADMIN, "boss"))
    lead2 = await sync(lambda: make_user(Role.ZONE_LEAD, "lead2"))
    cases = [
        (w["vol"], "watch", w["event"].pk, "snapshot"),        # published event: anyone signed in
        (w["vol"], "watch", draft.pk, "denied"),               # draft stays private
        (w["vol"], "event", w["event"].pk, "denied"),          # staff topic
        (w["vol"], "zone", w["zone"].pk, "denied"),
        (w["org"], "event", w["event"].pk, "snapshot"),
        (other_org, "event", w["event"].pk, "denied"),         # not their event
        (other_org, "watch", draft.pk, "denied"),
        (w["org"], "watch", draft.pk, "snapshot"),
        (w["lead"], "zone", w["zone"].pk, "snapshot"),
        (lead2, "zone", w["zone"].pk, "denied"),               # not their zone
        (w["lead"], "event", w["event"].pk, "denied"),
        (admin, "event", w["event"].pk, "snapshot"),
        (admin, "zone", w["zone"].pk, "snapshot"),
        (admin, "watch", draft.pk, "snapshot"),
        (w["vol"], "event", 999999, "denied"),                 # unknown object
    ]
    for user, topic, obj_id, expected in cases:
        comm, ok, _ = await connect(user)
        await comm.receive_json_from()
        reply = await subscribe(comm, topic, obj_id)
        assert reply["type"] == expected, (user.username, topic, obj_id, reply)
        await comm.disconnect()


async def test_malformed_requests_get_an_error_and_do_not_subscribe():
    w = await world()
    comm, _, _ = await connect(w["vol"])
    await comm.receive_json_from()
    for bad in ({"type": "subscribe", "topic": "user", "id": 1}, {"type": "subscribe", "topic": "watch", "id": "1"},
                {"type": "subscribe", "topic": "watch", "id": True}, {"type": "nope"}, [1, 2]):
        await comm.send_json_to(bad)
        if isinstance(bad, dict):
            assert (await comm.receive_json_from())["type"] == "error"
    await comm.disconnect()


async def test_volunteers_never_receive_staff_messages():
    w = await world()
    vcomm, _, _ = await connect(w["vol"]); await vcomm.receive_json_from()
    await subscribe(vcomm, "watch", w["event"].pk)
    other = await sync(lambda: make_user(Role.VOLUNTEER, "other"))
    await sync(register_for_shift, other, w["shift"].pk)
    kinds = {m["type"] for m in await drain(vcomm)}
    assert "seats" in kinds and "registration" not in kinds     # seat counts yes, who registered no
    await vcomm.disconnect()


# ---------- live updates ----------

async def test_registration_updates_seats_and_notifies_staff_after_commit():
    w = await world()
    watcher, _, _ = await connect(w["vol"]); await watcher.receive_json_from()
    snap = await subscribe(watcher, "watch", w["event"].pk)
    assert snap["shifts"][0]["registered"] == 0 and snap["event_status"] == "PUBLISHED"
    staff, _, _ = await connect(w["org"]); await staff.receive_json_from()
    await subscribe(staff, "event", w["event"].pk)
    lead, _, _ = await connect(w["lead"]); await lead.receive_json_from()
    await subscribe(lead, "zone", w["zone"].pk)

    newcomer = await sync(lambda: make_user(Role.VOLUNTEER, "newbie"))
    await sync(register_for_shift, newcomer, w["shift"].pk)

    seats = [m for m in await drain(watcher) if m["type"] == "seats"]
    assert seats and seats[-1]["registered"] == 1 and seats[-1]["capacity"] == 2
    staff_msgs = await drain(staff)
    assert any(m["type"] == "registration" and m["action"] == "registered" for m in staff_msgs)
    assert any(m["type"] == "registration" for m in await drain(lead))
    assert all("id" in m for m in staff_msgs)                    # every push carries an id for client-side de-duplication
    for c in (watcher, staff, lead):
        await c.disconnect()


async def test_withdrawal_and_capacity_change_are_pushed():
    w = await world()
    signup = await sync(register_for_shift, w["vol"], w["shift"].pk)
    watcher, _, _ = await connect(w["vol"]); await watcher.receive_json_from()
    await subscribe(watcher, "watch", w["event"].pk)
    await sync(withdraw_signup, signup.pk, w["vol"])
    assert [m["registered"] for m in await drain(watcher) if m["type"] == "seats"][-1] == 0
    def shrink():
        s = type(w["shift"]).objects.get(pk=w["shift"].pk); s.capacity = 9; s.save()
    await sync(shrink)
    assert [m["capacity"] for m in await drain(watcher) if m["type"] == "seats"][-1] == 9
    await watcher.disconnect()


async def test_nothing_is_sent_when_the_transaction_rolls_back():
    from django.db import transaction
    w = await world()
    watcher, _, _ = await connect(w["vol"]); await watcher.receive_json_from()
    await subscribe(watcher, "watch", w["event"].pk)
    def failing():
        try:
            with transaction.atomic():
                other = make_user(Role.VOLUNTEER, "ghost")
                make_signup(other, w["shift"])
                raise RuntimeError("boom")
        except RuntimeError:
            pass
    await sync(failing)
    assert await drain(watcher) == []
    await watcher.disconnect()


async def test_attendance_event_status_and_announcement_updates():
    from announcements.services import create_announcement
    w = await world()
    signup = await sync(lambda: make_signup(w["vol"], w["shift"]))
    staff, _, _ = await connect(w["org"]); await staff.receive_json_from()
    await subscribe(staff, "event", w["event"].pk)
    lead, _, _ = await connect(w["lead"]); await lead.receive_json_from()
    await subscribe(lead, "zone", w["zone"].pk)
    started = w["shift"].start_datetime + timedelta(minutes=5)
    await sync(mark_attendance, signup.pk, w["lead"], "PRESENT", started)
    assert any(m["type"] == "attendance" and m["status"] == "PRESENT" for m in await drain(lead))
    assert any(m["type"] == "attendance" for m in await drain(staff))
    await sync(create_announcement, w["org"], w["event"].pk, "Hello", "Bring water", w["zone"])
    assert any(m["type"] == "announcement" for m in await drain(lead) + await drain(staff))
    await sync(change_status, w["event"], "cancel", w["org"])
    msgs = await drain(staff)
    assert any(m["type"] == "event_status" and m["status"] == "CANCELLED" for m in msgs)
    assert any(m["type"] == "seats" and m["status"] == "CANCELLED" for m in msgs)
    for c in (staff, lead):
        await c.disconnect()


async def test_a_notification_is_pushed_to_its_owner_only():
    w = await world()
    mine, _, _ = await connect(w["vol"]); await mine.receive_json_from()
    other_user = await sync(lambda: make_user(Role.VOLUNTEER, "other"))
    theirs, _, _ = await connect(other_user); await theirs.receive_json_from()
    await sync(register_for_shift, w["vol"], w["shift"].pk)
    got = [m for m in await drain(mine) if m["type"] == "notification"]
    assert got and got[0]["kind"] == "REGISTRATION" and got[0]["unread"] == 1
    assert not [m for m in await drain(theirs) if m["type"] == "notification"]
    for c in (mine, theirs):
        await c.disconnect()


# ---------- reconnection and session changes ----------

async def test_reconnecting_client_gets_the_current_state_from_the_database():
    w = await world()
    first, _, _ = await connect(w["vol"]); await first.receive_json_from()
    await subscribe(first, "watch", w["event"].pk)
    await first.disconnect()                                    # connection drops
    a, b = await sync(lambda: (make_user(Role.VOLUNTEER, "a"), make_user(Role.VOLUNTEER, "b")))
    await sync(register_for_shift, a, w["shift"].pk)            # changes while offline
    await sync(register_for_shift, b, w["shift"].pk)
    second, ok, _ = await connect(w["vol"])                     # reconnect, then re-subscribe
    assert ok
    await second.receive_json_from()
    snap = await subscribe(second, "watch", w["event"].pk)
    assert snap["shifts"][0]["registered"] == 2                 # caught up without replaying missed messages
    await second.disconnect()


async def test_deactivating_or_changing_the_role_closes_open_connections():
    w = await world()
    comm, _, _ = await connect(w["vol"]); await comm.receive_json_from()
    def deactivate():
        u = get_user_model().objects.get(pk=w["vol"].pk); u.is_active = False; u.save()
    await sync(deactivate)
    out = await comm.receive_output(timeout=2)
    assert out["type"] == "websocket.close" and out["code"] == 4401


async def test_a_user_deactivated_after_connecting_cannot_subscribe():
    w = await world()
    comm, _, _ = await connect(w["vol"]); await comm.receive_json_from()
    await sync(lambda: get_user_model().objects.filter(pk=w["vol"].pk).update(is_active=False))   # no signal: bulk update
    reply = await subscribe(comm, "watch", w["event"].pk)
    assert reply["type"] == "denied"
    await comm.disconnect()


async def test_logout_closes_the_users_sockets():
    from django.contrib.auth.signals import user_logged_out
    w = await world()
    comm, _, _ = await connect(w["vol"]); await comm.receive_json_from()
    await sync(lambda: user_logged_out.send(sender=type(w["vol"]), request=None, user=w["vol"]))
    out = await comm.receive_output(timeout=2)
    assert out["type"] == "websocket.close"
