"""Create demonstration data for the mentor demo and screenshots. Safe to run once: it refuses if the demo users exist.
Usage: python manage.py seed_demo [--password Demo-pass-123]"""
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import Role, User
from events.models import Event, EventStatus
from locations.models import Location
from registrations.models import Signup, SignupStatus
from registrations.services import register_for_shift
from shifts.models import Shift, Zone

PEOPLE = [("Arun", "Kumar"), ("Priya", "Raman"), ("Karthik", "S"), ("Divya", "Nair"), ("Vikram", "Rao"), ("Meena", "Iyer"),
          ("Suresh", "Babu"), ("Lakshmi", "P"), ("Rahul", "Dev"), ("Anitha", "M"), ("Gokul", "R"), ("Sneha", "K"),
          ("Naveen", "T"), ("Pooja", "V"), ("Harish", "G"), ("Kavya", "L"), ("Manoj", "C"), ("Deepa", "J"), ("Ravi", "N"), ("Swathi", "B")]


class Command(BaseCommand):
    help = "Create demo users, events, shifts and registrations."

    def add_arguments(self, parser):
        parser.add_argument("--password", default="Demo-pass-123")

    @transaction.atomic
    def handle(self, *args, password, **options):
        if User.objects.filter(username="admin_demo").exists():
            raise CommandError("Demo data already exists (user admin_demo found). Nothing changed.")
        now = timezone.now().replace(minute=0, second=0, microsecond=0)

        def user(name, role, first, last=""):
            return User.objects.create_user(name, f"{name}@example.com", password, role=role, first_name=first, last_name=last)

        admin = user("admin_demo", Role.ADMIN, "Asha", "Admin")
        org1, org2 = user("organizer1", Role.ORGANIZER, "Olivia", "Organizer"), user("organizer2", Role.ORGANIZER, "Omar", "Organizer")
        lead1, lead2 = user("zonelead1", Role.ZONE_LEAD, "Zara", "Lead"), user("zonelead2", Role.ZONE_LEAD, "Zane", "Lead")
        vols = [user(f"volunteer{i + 1}", Role.VOLUNTEER, f, l) for i, (f, l) in enumerate(PEOPLE)]

        loc = lambda city, state, venue: Location.objects.create(city=city, state=state, venue=venue, address=f"{venue}, {city}")
        salem, chennai = loc("Salem", "Tamil Nadu", "Central Park"), loc("Chennai", "Tamil Nadu", "Marina Beach")
        erode, cbe = loc("Erode", "Tamil Nadu", "Government Hall"), loc("Coimbatore", "Tamil Nadu", "Community Centre")

        def event(title, who, where, start, hours, status=EventStatus.PUBLISHED, desc=""):
            return Event.objects.create(title=title, organizer=who, location=where, start_datetime=start,
                                        end_datetime=start + timedelta(hours=hours), status=status, description=desc)

        def shift(ev, title, offset_h, length_h, cap, zone=None):
            start = ev.start_datetime + timedelta(hours=offset_h)
            return Shift.objects.create(event=ev, zone=zone, title=title, start_datetime=start,
                                        end_datetime=start + timedelta(hours=length_h), capacity=cap)

        tree = event("Tree Plantation", org1, salem, now + timedelta(days=3, hours=1), 8, desc="Plant 500 saplings along the park boundary. Tools and water are provided.")
        za, zb = Zone.objects.create(event=tree, name="Gate A", assigned_zone_lead=lead1), Zone.objects.create(event=tree, name="Gate B", assigned_zone_lead=lead2)
        t1, t2 = shift(tree, "Morning planting", 0, 3, 10, za), shift(tree, "Late morning planting", 3, 3, 8, zb)
        t3 = shift(tree, "Afternoon watering", 6, 2, 12, za)

        beach = event("Beach Cleanup", org1, chennai, now + timedelta(days=5, hours=2), 6, desc="Collect and sort plastic waste along the shoreline.")
        b1, b2 = shift(beach, "Sunrise sweep", 0, 3, 15), shift(beach, "Sorting and recycling", 3, 3, 6)

        blood = event("Blood Donation Camp", org2, erode, now + timedelta(days=7, hours=1), 8, desc="Help donors check in and stay comfortable.")
        d1 = shift(blood, "Registration desk", 0, 4, 20)
        shift(blood, "Refreshment corner", 4, 4, 8)

        food = event("Food Distribution", org2, cbe, now + timedelta(days=2, hours=1), 5, desc="Pack and serve meals at the community centre.")
        f1 = shift(food, "Meal packing", 0, 2, 3)
        f2 = shift(food, "Serving", 2, 3, 12)

        Event.objects.create(title="Winter Clothes Drive", organizer=org2, location=salem, start_datetime=now + timedelta(days=12),
                             end_datetime=now + timedelta(days=12, hours=6), status=EventStatus.DRAFT, description="Draft: not visible to volunteers yet.")

        # An event that is running now, so attendance can be marked straight away.
        live = event("River Cleanup Drive", org1, salem, now - timedelta(hours=2), 8, desc="Under way now.")
        zl = Zone.objects.create(event=live, name="Riverbank", assigned_zone_lead=lead1)
        running = shift(live, "Riverbank crew", -1, 4, 6, zl)

        for v in vols[:5]:
            Signup.objects.create(volunteer=v, shift=running, status=SignupStatus.CONFIRMED)    # registered earlier, shift already started

        # Registrations through the real service, so seat counts, audit and notifications are genuine.
        for v in vols[:4]: register_for_shift(v, t1.pk)
        for v in vols[4:7]: register_for_shift(v, t2.pk)
        for v in vols[:3]: register_for_shift(v, t3.pk)
        for v in vols[3:9]: register_for_shift(v, b1.pk)
        for v in vols[5:9]: register_for_shift(v, b2.pk)
        for v in vols[:3]: register_for_shift(v, f1.pk)                 # full: 3 of 3
        for v in vols[8:13]: register_for_shift(v, f2.pk)
        for v in vols[2:20]: register_for_shift(v, d1.pk)               # 18 of 20: ready for the capacity-reduction demo

        self.stdout.write(self.style.SUCCESS(f"Demo data created. Sign in with any of: admin_demo, organizer1, organizer2, zonelead1, zonelead2, volunteer1..volunteer20 (password: {password})."))
