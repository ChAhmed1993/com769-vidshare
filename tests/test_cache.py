from vidshare.cache import TTLCache


def test_ttl_cache_expires():
    now = [0.0]
    cache = TTLCache(10, clock=lambda: now[0])
    cache.set("k", 1)
    assert cache.get("k") == 1
    now[0] = 11
    assert cache.get("k") is None
    assert cache.hits == 1 and cache.misses == 1


def test_zero_ttl_disables_cache():
    cache = TTLCache(0)
    cache.set("k", 1)
    assert cache.get("k") is None
