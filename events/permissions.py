"""Object-level authorization for events. Organizers may VIEW every event (decision D3) but
only MANAGE the ones they created; administrators manage all."""
from accounts.models import Role


def can_manage_event(user, event):
    if not user.is_authenticated or not user.is_active:
        return False
    if user.role == Role.ADMIN:
        return True
    return user.role == Role.ORGANIZER and event.organizer_id == user.id
