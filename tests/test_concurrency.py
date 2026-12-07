"""Concurrency: real threads, each with its own database connection, all released at the same instant.
These need PostgreSQL row locks (SQLite cannot lock rows), which is why the project uses PostgreSQL."""
import threading
from datetime import timedelta

import pytest
from django.db import connections

from accounts.models import Role
from registrations.models import Signup, SignupStatus
from registrations.services import RegistrationError, register_for_shift, withdraw_signup
from shifts.models import Shift

from .factories import make_user, published_event

pytestmark = pytest.mark.django_db(transaction=True)


def run_concurrently(jobs):
    """Run every job in its own thread, starting them together. Returns 'ok', a RegistrationError code, or 'error:...'."""
    barrier = threading.Barrier(len(jobs), timeout=30)
    results = [None] * len(jobs)

    def runner(index, job):
        try:
            barrier.wait()
            job()
            results[index] = "ok"
        except RegistrationError as exc:
            results[index] = exc.code
        except Exception as exc:  # a deadlock or integrity error would show up here
            results[index] = f"error:{type(exc).__name__}"
        finally:
            connections.close_all()

    threads = [threading.Thread(target=runner, args=(i, job)) for i, job in enumerate(jobs)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    return results


def make_shift(event, start_minutes, length_minutes, capacity):
    start = event.start_datetime + timedelta(minutes=start_minutes)
    return Shift.objects.create(event=event, title=f"S{start_minutes}", start_datetime=start,
                                end_datetime=start + timedelta(minutes=length_minutes), capacity=capacity)


def confirmed(**filters):
    return Signup.objects.filter(status=SignupStatus.CONFIRMED, **filters).count()


def test_ten_volunteers_race_for_the_last_seat_and_exactly_one_wins():
    shift = make_shift(published_event(), 60, 120, capacity=1)
    people = [make_user(Role.VOLUNTEER, f"racer{i}") for i in range(10)]
    results = run_concurrently([lambda u=u: register_for_shift(u, shift.pk) for u in people])
    assert results.count("ok") == 1, results
    assert results.count("full") == 9, results
    assert confirmed(shift=shift) == 1


def test_twelve_volunteers_race_for_three_seats_and_never_oversell():
    shift = make_shift(published_event(), 60, 120, capacity=3)
    people = [make_user(Role.VOLUNTEER, f"crowd{i}") for i in range(12)]
    results = run_concurrently([lambda u=u: register_for_shift(u, shift.pk) for u in people])
    assert results.count("ok") == 3, results
    assert results.count("full") == 9, results
    assert confirmed(shift=shift) == 3


def test_one_volunteer_double_clicking_creates_a_single_registration():
    shift = make_shift(published_event(), 60, 120, capacity=10)
    vol = make_user()
    results = run_concurrently([lambda: register_for_shift(vol, shift.pk) for _ in range(6)])
    assert results.count("ok") == 1, results
    assert results.count("already_registered") == 5, results
    assert Signup.objects.filter(volunteer=vol, shift=shift).count() == 1


def test_one_volunteer_cannot_win_two_overlapping_shifts_at_the_same_time():
    event = published_event()
    a, b = make_shift(event, 60, 120, capacity=10), make_shift(event, 120, 120, capacity=10)   # overlap 02:00 to 03:00
    vol = make_user()
    jobs = [lambda: register_for_shift(vol, a.pk), lambda: register_for_shift(vol, b.pk),
            lambda: register_for_shift(vol, a.pk), lambda: register_for_shift(vol, b.pk)]
    results = run_concurrently(jobs)
    assert results.count("ok") == 1, results
    assert not [r for r in results if r.startswith("error")], results
    assert confirmed(volunteer=vol) == 1


def test_withdrawals_and_registrations_at_the_same_time_keep_the_count_correct():
    shift = make_shift(published_event(), 60, 120, capacity=4)
    holders = [make_user(Role.VOLUNTEER, f"holder{i}") for i in range(4)]
    signups = [register_for_shift(u, shift.pk) for u in holders]
    newcomers = [make_user(Role.VOLUNTEER, f"new{i}") for i in range(4)]
    jobs = [lambda s=s, u=u: withdraw_signup(s.pk, u) for s, u in zip(signups[:2], holders[:2])]
    jobs += [lambda u=u: register_for_shift(u, shift.pk) for u in newcomers]
    results = run_concurrently(jobs)
    assert not [r for r in results if r.startswith("error")], results
    assert results[:2] == ["ok", "ok"]
    assert confirmed(shift=shift) <= 4                      # never more than the capacity
    assert confirmed(shift=shift) == 2 + results[2:].count("ok")
