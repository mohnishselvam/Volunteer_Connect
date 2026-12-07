"""Brute-force protection for the login form: after MAX_FAILURES wrong passwords for one username from one address,
further attempts are refused for LOCK_SECONDS. Counters live in Django's cache (per process unless a shared cache is configured)."""
from django.core.cache import cache

MAX_FAILURES = 5
LOCK_SECONDS = 15 * 60


def _key(username, ip):
    return f"login-fail:{(username or '').strip().lower()[:150]}:{ip or '?'}"


def client_ip(request):
    return request.META.get("REMOTE_ADDR", "")


def is_locked(username, ip):
    return cache.get(_key(username, ip), 0) >= MAX_FAILURES


def register_failure(username, ip):
    key = _key(username, ip)
    cache.add(key, 0, LOCK_SECONDS)
    try:
        return cache.incr(key)
    except ValueError:
        cache.set(key, 1, LOCK_SECONDS)
        return 1


def reset(username, ip):
    cache.delete(_key(username, ip))
