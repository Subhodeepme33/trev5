"""
TradeEdge Pro — TTL Cache for historical candle data
=====================================================
Avoids re-fetching the same symbol/interval within the TTL window.
Thread-safe. All scan types share the same cache instance.

TTLs (tuned for intraday trading):
  daily    → 5 min  (OHLC doesn't change fast, but don't stale too long)
  60minute → 5 min
  15minute → 2 min  (intraday moves fast)
  5minute  → 1 min  (near-live for intraday)
  instruments → 60 min (almost never changes mid-day)
"""

import time
import threading

_cache = {}          # key → (value, expires_at)
_lock  = threading.Lock()

TTL = {
    "day":       300,   # 5 min
    "60minute":  300,   # 5 min
    "15minute":  120,   # 2 min
    "5minute":    60,   # 1 min
    "3minute":    45,
    "ohlc_batch": 90,   # bulk OHLC used for pre-filter
    "instruments":3600, # 60 min
}

_DEFAULT_TTL = 120


def _key(symbol, interval, days=None):
    return f"{symbol}::{interval}::{days}"


def get(symbol, interval, days=None):
    k = _key(symbol, interval, days)
    with _lock:
        entry = _cache.get(k)
        if entry and time.monotonic() < entry[1]:
            return entry[0]
        return None


def put(symbol, interval, value, days=None):
    ttl = TTL.get(interval, _DEFAULT_TTL)
    k   = _key(symbol, interval, days)
    with _lock:
        _cache[k] = (value, time.monotonic() + ttl)


def get_raw(key):
    with _lock:
        entry = _cache.get(key)
        if entry and time.monotonic() < entry[1]:
            return entry[0]
        return None


def put_raw(key, value, ttl=120):
    with _lock:
        _cache[key] = (value, time.monotonic() + ttl)


def invalidate(symbol=None, interval=None):
    """Clear cache for a symbol (or all if None)."""
    with _lock:
        if symbol is None:
            _cache.clear()
            return
        keys_to_del = [k for k in _cache if k.startswith(symbol + "::")]
        if interval:
            keys_to_del = [k for k in keys_to_del if "::" + interval + "::" in k]
        for k in keys_to_del:
            del _cache[k]


def stats():
    with _lock:
        now   = time.monotonic()
        live  = sum(1 for v in _cache.values() if now < v[1])
        stale = len(_cache) - live
        return {"total": len(_cache), "live": live, "stale": stale}