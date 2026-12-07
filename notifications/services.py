from django.utils import timezone

from realtime import broadcast

from .models import Notification


def notify(users, kind, title, message="", link=""):
    """Store one notification per user. Call inside the transaction that caused it, so a rolled-back change leaves none."""
    ids = sorted({getattr(u, "pk", u) for u in users})
    rows = [Notification(user_id=i, kind=kind, title=title[:200], message=message[:1000], link=link[:300]) for i in ids]
    created = Notification.objects.bulk_create(rows)
    for i in ids:
        broadcast.publish_notification(i, kind, title[:200], message[:1000], link[:300])   # sent only after the transaction commits
    return created


def unread_count(user):
    return Notification.objects.filter(user=user, read_at__isnull=True).count() if user.is_authenticated else 0


def mark_read(user, notification_id=None):
    qs = Notification.objects.filter(user=user, read_at__isnull=True)
    if notification_id is not None:
        qs = qs.filter(pk=notification_id)
    return qs.update(read_at=timezone.now())
