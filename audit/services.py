from datetime import date, datetime, timezone

from .models import AuditLog

# Field names that must never be written to the audit log.
_FORBIDDEN = {"password", "password1", "password2", "old_password", "new_password1", "new_password2",
              "session_key", "sessionid", "token", "csrfmiddlewaretoken", "secret", "authorization"}


def _clean(values):
    """Drop secrets at any depth, and match names case-insensitively."""
    if isinstance(values, dict):
        return {k: _clean(v) for k, v in values.items() if str(k).lower() not in _FORBIDDEN}
    if isinstance(values, (list, tuple)):
        return [_clean(v) for v in values]
    return values


def _plain(value):
    if isinstance(value, datetime):
        # Store instants in UTC so the same moment never looks like a change because of the timezone.
        if value.tzinfo is not None:
            value = value.astimezone(timezone.utc)
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return getattr(value, "pk", value)


def snapshot(obj, fields):
    """JSON-safe copy of selected fields. Use `<fk>_id` names for foreign keys."""
    return {f: _plain(getattr(obj, f)) for f in fields}


def changes(old, new):
    """Only the keys whose value changed, as (old_subset, new_subset)."""
    keys = [k for k in new if old.get(k) != new[k]]
    return {k: old.get(k) for k in keys}, {k: new[k] for k in keys}


def record(actor, action, object_type, object_id="", old=None, new=None, outcome="success"):
    """Write one audit entry. Call it inside the same transaction as the change it describes."""
    return AuditLog.objects.create(
        actor=actor if getattr(actor, "pk", None) else None,
        actor_label=getattr(actor, "username", "") or "",
        action=action,
        object_type=object_type,
        object_id=str(object_id),
        old_values=_clean(old),
        new_values=_clean(new),
        outcome=outcome,
    )
