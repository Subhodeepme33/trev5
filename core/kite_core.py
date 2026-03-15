"""
TradeEdge Pro v3 — Kite Connect Core (Rate-Limited + Cached + Parallel)
=======================================================================
Zerodha limits:
  Historical:  3 req/sec → HIST_DELAY = 0.42s between calls
  Quote/LTP:   10 req/sec → QUOTE_DELAY = 0.12s
  Bulk ohlc(): up to 500 symbols in ONE call (huge win)

Improvements over v1:
  - TTL cache for historical data (daily 5m, 15min 2m, 5min 1m)
  - prefetch_symbols() — parallel pre-fetch for a list of symbols
  - pre_filter_watchlist() — one bulk OHLC call to eliminate dead stocks
    before any expensive historical fetch
  - All cache operations are transparent (callers unaffected)
"""

import json, datetime, time, threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from core.cache import get as cache_get, put as cache_put, put_raw, get_raw

SESSION_FILE       = Path("session.json")
_instruments_cache = {}
_instruments_lock  = threading.Lock()
_last_call         = 0.0
_call_lock         = threading.Lock()

HIST_DELAY  = 0.42
QUOTE_DELAY = 0.12

# Max parallel workers for historical fetches.
# 3 threads at 0.42s each = exactly 3 req/sec — saturates the limit cleanly.
MAX_WORKERS = 3


# ─────────────────────────────────────────────────────────────
#  Rate limiter & retry
# ─────────────────────────────────────────────────────────────

def _pace(delay: float = HIST_DELAY):
    global _last_call
    with _call_lock:
        elapsed = time.monotonic() - _last_call
        if elapsed < delay:
            time.sleep(delay - elapsed)
        _last_call = time.monotonic()


def _retry(fn, *args, retries=3, base_wait=1.5, **kwargs):
    for attempt in range(retries):
        try:
            _pace()
            return fn(*args, **kwargs)
        except Exception as e:
            msg = str(e).lower()
            if any(x in msg for x in ("429", "too many", "rate limit", "throttl")):
                wait = base_wait * (attempt + 1) * 2
                print(f"    ⏳ Rate limited — sleeping {wait:.0f}s")
                time.sleep(wait)
            elif any(x in msg for x in ("token", "auth", "permission", "invalid")):
                raise
            elif attempt < retries - 1:
                time.sleep(0.5)
            else:
                raise
    return None


# ─────────────────────────────────────────────────────────────
#  Session
# ─────────────────────────────────────────────────────────────

def save_session(access_token: str):
    SESSION_FILE.write_text(json.dumps({
        "access_token": access_token,
        "date": datetime.date.today().isoformat()
    }))


def restore_session(kite) -> bool:
    try:
        if SESSION_FILE.exists():
            d = json.loads(SESSION_FILE.read_text())
            if d.get("date") == datetime.date.today().isoformat():
                kite.set_access_token(d["access_token"])
                return True
    except Exception:
        pass
    return False


# ─────────────────────────────────────────────────────────────
#  Instruments (cached per session)
# ─────────────────────────────────────────────────────────────

def get_instruments(kite, exchange: str = "NSE") -> dict:
    cache_key = f"instruments::{exchange}"
    cached = get_raw(cache_key)
    if cached:
        return cached
    with _instruments_lock:
        # Double-check after acquiring lock
        cached = get_raw(cache_key)
        if cached:
            return cached
        try:
            raw     = _retry(kite.instruments, exchange) or []
            mapping = {i["tradingsymbol"]: i["instrument_token"] for i in raw}
            put_raw(cache_key, mapping, ttl=3600)  # 1 hour
            return mapping
        except Exception as e:
            print(f"  ❌ Instruments error ({exchange}): {e}")
            return {}


def clear_cache():
    from core.cache import invalidate
    invalidate()
    with _instruments_lock:
        _instruments_cache.clear()


# ─────────────────────────────────────────────────────────────
#  Historical candles (cached + parallel capable)
# ─────────────────────────────────────────────────────────────

def get_historical(kite, symbol: str, days: int = 60,
                   interval: str = "day", exchange: str = "NSE") -> list:
    """Single symbol historical fetch — checks cache first."""
    cached = cache_get(symbol, interval, days)
    if cached is not None:
        return cached

    instruments = get_instruments(kite, exchange)
    token = instruments.get(symbol)
    if not token:
        return []

    to_d   = datetime.date.today()
    from_d = to_d - datetime.timedelta(days=days)
    try:
        data = _retry(kite.historical_data, token, from_d, to_d, interval, continuous=False) or []
        cache_put(symbol, interval, data, days)
        return data
    except Exception:
        return []


def _fetch_one(kite, symbol, days, interval, exchange):
    """Worker function for parallel pre-fetch."""
    return symbol, get_historical(kite, symbol, days, interval, exchange)


def prefetch_symbols(kite, symbols: list, interval: str, days: int,
                     exchange: str = "NSE", log_fn=None) -> dict:
    """
    Parallel fetch of historical data for a list of symbols.
    Uses MAX_WORKERS threads. Each thread is still paced by the shared
    _call_lock, so we never exceed 3 req/sec — but processing happens
    in parallel, and I/O waits pipeline across threads.

    Returns {symbol: candles_list}
    """
    # First, collect which ones are already cached
    results  = {}
    to_fetch = []
    for sym in symbols:
        cached = cache_get(sym, interval, days)
        if cached is not None:
            results[sym] = cached
        else:
            to_fetch.append(sym)

    if log_fn and to_fetch:
        log_fn(f"  📡 Fetching {interval} for {len(to_fetch)} symbols ({len(results)} from cache)...")

    if not to_fetch:
        return results

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {
            pool.submit(_fetch_one, kite, sym, days, interval, exchange): sym
            for sym in to_fetch
        }
        for future in as_completed(futures):
            try:
                sym, data = future.result()
                results[sym] = data
            except Exception as e:
                sym = futures[future]
                results[sym] = []
                if log_fn:
                    log_fn(f"  ⚠️  {sym} fetch error: {e}")

    return results


# ─────────────────────────────────────────────────────────────
#  Pre-filter: bulk OHLC in ONE API call → filter dead stocks
# ─────────────────────────────────────────────────────────────

def pre_filter_watchlist(kite, symbols: list,
                          min_volume: int  = 200_000,
                          min_move_pct: float = 0.3,
                          log_fn = None) -> tuple:
    """
    Single bulk OHLC call (Zerodha supports 500 symbols).
    Returns (active_symbols, ohlc_data):
      active_symbols — stocks with meaningful volume OR price move today
      ohlc_data      — dict of {symbol: {open,high,low,close,volume,change_pct}}

    Eliminates dead/no-volume stocks before fetching any historical data.
    Typical hit-rate: filters out 40-60% of watchlist instantly.
    """
    cache_key = "ohlc_batch::prefilter"
    cached    = get_raw(cache_key)
    if cached:
        if log_fn: log_fn("  📦 Pre-filter from cache (90s TTL)")
        ohlc  = cached
    else:
        ohlc = get_ohlc_batch(kite, symbols)
        put_raw(cache_key, ohlc, ttl=90)

    active = []
    for sym in symbols:
        d = ohlc.get(sym)
        if not d:
            active.append(sym)   # unknown → include to be safe
            continue
        vol      = d.get("volume", 0)
        chg      = abs(d.get("change_pct", 0))
        # Include if: volume above threshold OR price has moved
        if vol >= min_volume or chg >= min_move_pct:
            active.append(sym)

    if log_fn:
        filtered = len(symbols) - len(active)
        log_fn(f"  🔍 Pre-filter: {len(active)}/{len(symbols)} active ({filtered} low-vol skipped)")

    return active, ohlc


# ─────────────────────────────────────────────────────────────
#  Batch OHLC
# ─────────────────────────────────────────────────────────────

def get_ohlc_batch(kite, symbols: list, exchange: str = "NSE",
                   batch_size: int = 200) -> dict:
    INDEX_SYMBOLS = {"NIFTY","BANKNIFTY","FINNIFTY","MIDCPNIFTY","SENSEX"}
    stock_symbols = [s for s in symbols if s not in INDEX_SYMBOLS]
    result  = {}
    batches = [stock_symbols[i:i+batch_size] for i in range(0, len(stock_symbols), batch_size)]
    for batch in batches:
        keys = [f"{exchange}:{s}" for s in batch]
        try:
            _pace(QUOTE_DELAY)
            ohlc_data  = _retry(kite.ohlc,  keys, base_wait=0.5) or {}
            quote_data = _retry(kite.quote, keys, base_wait=0.5) or {}
            for s in batch:
                key = f"{exchange}:{s}"
                if key in ohlc_data:
                    q   = ohlc_data[key]
                    qq  = quote_data.get(key, {})
                    ltp = q.get("last_price", 0)
                    pre = q.get("ohlc", {}).get("close", 0)
                    chg = round((ltp - pre) / pre * 100, 2) if pre else 0.0
                    vol = qq.get("volume_traded", qq.get("volume", 0))
                    result[s] = {
                        "open":   q["ohlc"]["open"],
                        "high":   q["ohlc"]["high"],
                        "low":    q["ohlc"]["low"],
                        "close":  ltp,
                        "prev":   pre,
                        "volume": vol,
                        "avg_vol": qq.get("average_price", 0),
                        "change_pct": chg,
                        "oi":     qq.get("oi", 0),
                    }
        except Exception as e:
            print(f"  ⚠️  OHLC batch error: {e}")
        time.sleep(0.25)
    return result


def get_ltp_batch(kite, symbols: list, exchange: str = "NSE") -> dict:
    keys = [f"{exchange}:{s}" for s in symbols]
    try:
        _pace(QUOTE_DELAY)
        data = _retry(kite.ltp, keys, base_wait=0.5) or {}
        return {s: data.get(f"{exchange}:{s}", {}).get("last_price", 0) for s in symbols}
    except Exception:
        return {}


def get_quote(kite, symbol: str, exchange: str = "NSE") -> dict:
    try:
        _pace(QUOTE_DELAY)
        return _retry(kite.quote, f"{exchange}:{symbol}", base_wait=0.5) \
                   .get(f"{exchange}:{symbol}", {})
    except Exception:
        return {}


# ─────────────────────────────────────────────────────────────
#  F&O
# ─────────────────────────────────────────────────────────────

def get_fno_instruments(kite) -> list:
    cached = get_raw("instruments::NFO")
    if cached is not None:
        return cached
    try:
        data = _retry(kite.instruments, "NFO") or []
        put_raw("instruments::NFO", data, ttl=3600)
        return data
    except Exception:
        return []


def get_options_chain(kite, underlying: str, expiry_date=None) -> list:
    insts = get_fno_instruments(kite)
    opts  = [i for i in insts
             if i["name"] == underlying
             and i["instrument_type"] in ("CE", "PE")
             and i["segment"] == "NFO-OPT"]
    if not opts:
        return []
    exp  = sorted(set(i["expiry"] for i in opts))
    tgt  = expiry_date or exp[0]
    return [i for i in opts if i["expiry"] == tgt]


def get_atm_options(kite, underlying: str, ltp: float) -> dict:
    chain = get_options_chain(kite, underlying)
    if not chain:
        return {}
    strikes    = sorted(set(i["strike"] for i in chain))
    atm_strike = min(strikes, key=lambda x: abs(x - ltp))
    ce = next((i for i in chain if i["strike"] == atm_strike and i["instrument_type"] == "CE"), None)
    pe = next((i for i in chain if i["strike"] == atm_strike and i["instrument_type"] == "PE"), None)
    return {"strike": atm_strike, "CE": ce, "PE": pe}


def get_option_quote(kite, instrument: dict) -> dict:
    if not instrument:
        return {}
    sym = instrument["tradingsymbol"]
    try:
        _pace(QUOTE_DELAY)
        q = _retry(kite.quote, f"NFO:{sym}", base_wait=0.5) or {}
        q = q.get(f"NFO:{sym}", {})
        return {
            "symbol": sym,
            "ltp":    q.get("last_price", 0),
            "oi":     q.get("oi", 0),
            "volume": q.get("volume_traded", q.get("volume", 0)),
            "high":   q.get("ohlc", {}).get("high", 0),
            "low":    q.get("ohlc", {}).get("low", 0),
            "bid":    (q.get("depth", {}).get("buy",  [{}])[0] or {}).get("price", 0),
            "ask":    (q.get("depth", {}).get("sell", [{}])[0] or {}).get("price", 0),
        }
    except Exception:
        return {}