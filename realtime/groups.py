"""Group names. Each group has its own audience, and the consumer authorizes every subscription."""

def user_group(user_id): return f"user_{user_id}"          # one person: notifications
def watch_group(event_id): return f"watch_{event_id}"      # anyone allowed to see a published event: seats, status
def event_group(event_id): return f"event_{event_id}"      # staff of the event (owner organizer, admin): registrations, attendance
def zone_group(zone_id): return f"zone_{zone_id}"          # the zone lead of that zone (and admins)
