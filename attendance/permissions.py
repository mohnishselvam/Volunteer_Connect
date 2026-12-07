from accounts.models import Role


def can_mark_attendance(user, shift):
    """Administrators for any shift; a Zone Lead only for shifts in a zone assigned to them (never zone-less shifts)."""
    if not user.is_authenticated or not user.is_active:
        return False
    if user.role == Role.ADMIN:
        return True
    return user.role == Role.ZONE_LEAD and shift.zone_id is not None and shift.zone.assigned_zone_lead_id == user.id
