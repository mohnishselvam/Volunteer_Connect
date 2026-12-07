"""Phase 6 (FR-09): city discovery, All Events, cross-city registration, filter independence."""
import pytest
from django.urls import reverse

from accounts.models import Role
from events.models import EventStatus
from events.selectors import discoverable_cities, discoverable_events
from registrations.models import Signup, SignupStatus
from registrations.services import register_for_shift

from .factories import make_event, make_location, make_signup, make_user, published_event
from .test_registration import shift_at

pytestmark = pytest.mark.django_db

URL = "browse"


def browse(client, **params):
    return client.get(reverse("events:browse"), params)


def titles(response):
    return sorted(c["event"].title for c in response.context["cards"])


@pytest.fixture
def world():
    org = make_user(Role.ORGANIZER, "org")
    salem = make_location("Salem", "Central Park")
    chennai = make_location("Chennai", "Marina Beach")
    erode = make_location("Erode", "Government Hall")
    events = {
        "Tree": published_event(org, location=salem, title="Tree Plantation"),
        "Beach": published_event(org, location=chennai, title="Beach Cleanup"),
        "Blood": published_event(org, location=erode, title="Blood Donation"),
        "Tree2": published_event(org, location=make_location("Salem", "Town Hall"), title="Food Drive"),
    }
    for i, e in enumerate(events.values()):
        shift_at(e, 30 + i * 90, 60, capacity=3)      # different hours, so one volunteer can take several
    return events


@pytest.fixture
def vol(client):
    user = make_user(Role.VOLUNTEER, "viewer")
    client.force_login(user)
    return user


def test_a_selected_city_shows_only_that_citys_events(client, vol, world):
    r = browse(client, apply=1, city="Salem")
    assert titles(r) == ["Food Drive", "Tree Plantation"]
    assert r.context["selected_city"] == "Salem" and r.context["show_all"] is False


def test_city_match_ignores_case_and_spaces_in_the_database_query(client, vol, world):
    assert titles(browse(client, apply=1, city="  chennai ")) == ["Beach Cleanup"]
    assert titles(browse(client, apply=1, city="SALEM"))[0] == "Food Drive"


def test_all_events_shows_every_city_with_city_and_venue_visible(client, vol, world):
    r = browse(client, apply=1, all=1)
    assert titles(r) == ["Beach Cleanup", "Blood Donation", "Food Drive", "Tree Plantation"]
    html = r.content.decode()
    for text in ("Marina Beach, Chennai", "Government Hall, Erode", "Central Park, Salem"):
        assert text in html


def test_nothing_is_listed_until_a_city_or_all_events_is_chosen(client, vol, world):
    r = browse(client)
    assert r.context["cards"] == [] and r.context["needs_choice"] is True
    assert "Choose a city to start" in r.content.decode()


def test_the_choice_is_kept_in_the_session_and_not_on_the_profile(client, vol, world):
    browse(client, apply=1, city="Erode")
    r = browse(client)                                   # no parameters: the session is used
    assert titles(r) == ["Blood Donation"]
    assert client.session["discovery_city"] == "Erode"
    assert not hasattr(vol, "preferred_city") or not vol.preferred_city
    # a different browser (new session) starts with no choice
    from django.test import Client
    other = Client(); other.force_login(vol)
    assert other.get(reverse("events:browse")).context["needs_choice"] is True


def test_all_events_off_returns_to_the_remembered_city(client, vol, world):
    browse(client, apply=1, city="Chennai", all=1)
    assert len(browse(client).context["cards"]) == 4
    r = browse(client, apply=1, city="Chennai")          # toggle off
    assert titles(r) == ["Beach Cleanup"]


def test_unknown_city_gives_an_empty_state_not_an_error(client, vol, world):
    r = browse(client, apply=1, city="Atlantis")
    assert r.status_code == 200 and r.context["cards"] == []
    assert "No upcoming events in Atlantis" in r.content.decode()


def test_city_text_is_treated_as_data_not_as_a_query(client, vol, world):
    r = browse(client, apply=1, city="Salem' OR '1'='1")
    assert r.status_code == 200 and r.context["cards"] == []
    assert len(browse(client, apply=1, city="x" * 5000).context["cards"]) == 0


def test_drafts_cancelled_and_finished_events_stay_hidden_in_every_mode(client, vol, world):
    org, salem = make_user(Role.ORGANIZER, "org2"), make_location("Salem", "Central Park")
    make_event(org, location=salem, title="Draft")
    make_event(org, location=salem, status=EventStatus.CANCELLED, title="Cancelled")
    published_event(org, location=salem, days_ahead=-3, title="Over")
    for params in ({"apply": 1, "city": "Salem"}, {"apply": 1, "all": 1}):
        assert not {"Draft", "Cancelled", "Over"} & set(titles(browse(client, **params)))


def test_city_selector_lists_only_cities_with_discoverable_events(client, vol, world):
    org = make_user(Role.ORGANIZER, "org3")
    make_event(org, location=make_location("Madurai", "Hall"), title="Hidden draft")
    assert discoverable_cities() == ["Chennai", "Erode", "Salem"]
    assert set(browse(client).context["cities"]) == {"Chennai", "Erode", "Salem"}


def test_filtering_is_done_by_the_database_query(world):
    sql = str(discoverable_events("Salem").query)
    assert "UPPER" in sql and "city" in sql
    assert discoverable_events("Salem").count() == 2


# ---------- cross-city registration and filter independence ----------

def test_a_volunteer_can_register_for_an_event_outside_their_selected_city(client, vol, world):
    browse(client, apply=1, city="Salem")
    shift = world["Beach"].shifts.get()                  # Chennai event
    signup = register_for_shift(vol, shift.pk)
    assert signup.status == SignupStatus.CONFIRMED
    response = client.post(reverse("registrations:register", args=[world["Blood"].shifts.get().pk]), follow=True)
    assert Signup.objects.filter(volunteer=vol, status=SignupStatus.CONFIRMED).count() == 2


def test_cross_city_registration_still_obeys_capacity_duplicates_and_overlap(vol, world):
    from registrations.services import RegistrationError
    shift = world["Beach"].shifts.get()
    register_for_shift(vol, shift.pk)
    with pytest.raises(RegistrationError) as dup:
        register_for_shift(vol, shift.pk)
    assert dup.value.code == "already_registered"
    for i in range(2):
        register_for_shift(make_user(Role.VOLUNTEER, f"f{i}"), shift.pk)       # capacity 3 reached
    with pytest.raises(RegistrationError) as full:
        register_for_shift(make_user(Role.VOLUNTEER, "late"), shift.pk)
    assert full.value.code == "full"


def test_changing_the_city_or_toggle_never_changes_registrations(client, vol, world):
    s1, s2 = world["Tree"].shifts.get(), world["Beach"].shifts.get()
    a = register_for_shift(vol, s1.pk)
    before = list(Signup.objects.order_by("pk").values())
    for params in ({"apply": 1, "city": "Erode"}, {"apply": 1, "all": 1}, {"apply": 1, "city": "Chennai"}, {"apply": 1}):
        browse(client, **params)
    assert list(Signup.objects.order_by("pk").values()) == before
    assert Signup.objects.get(pk=a.pk).status == SignupStatus.CONFIRMED


def test_schedule_shows_registrations_from_every_city_whatever_the_filter(client, vol, world):
    register_for_shift(vol, world["Tree"].shifts.get().pk)
    register_for_shift(vol, world["Beach"].shifts.get().pk)
    browse(client, apply=1, city="Erode")                      # a city with neither registration
    html = client.get(reverse("registrations:schedule")).content.decode()
    assert "Tree Plantation" in html and "Beach Cleanup" in html
    assert "Salem" in html and "Chennai" in html


def test_an_existing_registration_can_still_be_opened_and_withdrawn_when_filtered_elsewhere(client, vol, world):
    shift = world["Beach"].shifts.get()
    signup = register_for_shift(vol, shift.pk)
    browse(client, apply=1, city="Salem")
    assert client.get(reverse("events:public_detail", args=[world["Beach"].pk])).status_code == 200
    client.post(reverse("registrations:withdraw", args=[signup.pk]))
    signup.refresh_from_db()
    assert signup.status == SignupStatus.WITHDRAWN


def test_browse_requires_login_and_a_volunteer_cannot_use_filters_to_reach_drafts(client, world):
    assert client.get(reverse("events:browse")).status_code == 302
    draft = make_event(make_user(Role.ORGANIZER, "o9"), location=make_location("Salem", "Central Park"), title="Secret")
    client.force_login(make_user(Role.VOLUNTEER, "nosy"))
    assert client.get(reverse("events:public_detail", args=[draft.pk])).status_code == 404
