import pytest


@pytest.fixture(autouse=True)
def fast_password_hasher(settings):
    """Password hashing is deliberately slow in production; tests use a fast hasher to stay quick.
    Tests about hashing still pass because they only check the stored value differs and verifies."""
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture(autouse=True)
def clear_cache():
    """Login lockout counters live in the cache; start every test clean."""
    from django.core.cache import cache
    cache.clear()
    yield
    cache.clear()
