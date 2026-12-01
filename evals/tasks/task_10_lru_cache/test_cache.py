from cache import SmallLRUCache


def test_lru_eviction_order():
    cache = SmallLRUCache(2)
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.get("a") == 1  # "a" is now most recently used; "b" is oldest
    cache.put("c", 3)           # should evict "b"
    assert cache.get("b") is None
    assert cache.get("a") == 1
    assert cache.get("c") == 3


def test_overwrite_updates_recency():
    cache = SmallLRUCache(2)
    cache.put("x", 10)
    cache.put("y", 20)
    cache.put("x", 15)  # "x" becomes most recent
    cache.put("z", 30)  # should evict "y"
    assert cache.get("y") is None
    assert cache.get("x") == 15
    assert cache.get("z") == 30
