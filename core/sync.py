"""
TradeEdge Pro — DB Sync for Swing Scanner
==========================================
Keeps daily + hourly candles fresh in SQLite.
Only syncs what is actually missing or stale — never re-fetches everything.

Sync modes:
  morning_sync  — run once at login: fills any missing days since last sync
  eod_sync      — run at 3:45 PM: finalises today's candle for all symbols
  force_sync    — wipe and re-fetch last N days (manual override)

API call budget:
  morning sync 200 stocks × 1 call daily (incremental) = ~28s at 3 req/sec
  Subsequent rescans read entirely from DB — 0 API calls for daily/hourly
"""

import datetime
import threading
import time
from core.db import (
    upsert_candles, get_latest_date, symbols_in_db,
    db_stats, candle_count
)
from core.kite_core import get_historical, _pace, HIST_DELAY
from concurrent.futures import ThreadPoolExecutor, as_completed

MAX_WORKERS   = 3
DAILY_DAYS    = 365   # 1 year of daily candles stored
HOURLY_DAYS   = 45    # 45 days of hourly

_sync_state = {
    "running":   False,
    "progress":  0,
    "status":    "idle",
    "log":       [],
    "last_sync": None,
}
_sync_lock = threading.Lock()


def sync_status() -> dict:
    return {**_sync_state, "db": db_stats()}


def _log(msg: str):
    _sync_state["log"].append(msg)
    if len(_sync_state["log"]) > 100:
        _sync_state["log"] = _sync_state["log"][-80:]
    print(msg)


def _needs_daily_update(symbol: str) -> bool:
    """True if DB has no data or last candle is not today/yesterday."""
    latest = get_latest_date(symbol, "day")
    if not latest:
        return True
    today     = datetime.date.today()
    latest_dt = datetime.date.fromisoformat(latest[:10])
    # Market days: if today is Mon-Fri and after 3:45 PM, expect today's candle
    # If it's a weekend or before 3:45, yesterday is fine
    cutoff = today if (today.weekday() < 5 and
                       datetime.datetime.now().hour >= 15 and
                       datetime.datetime.now().minute >= 45) else \
             today - datetime.timedelta(days=1)
    # Walk cutoff back past weekends
    while cutoff.weekday() >= 5:
        cutoff -= datetime.timedelta(days=1)
    return latest_dt < cutoff


def _needs_hourly_update(symbol: str) -> bool:
    latest = get_latest_date(symbol, "60minute")
    if not latest:
        return True
    latest_dt = datetime.datetime.fromisoformat(latest[:16])
    return (datetime.datetime.now() - latest_dt).total_seconds() > 3600


def _sync_one(kite, symbol: str, force: bool = False) -> str:
    """Sync daily + hourly for a single symbol. Returns status string."""
    msgs = []
    try:
        # ── Daily ──────────────────────────────────────────────
        if force or _needs_daily_update(symbol):
            latest = get_latest_date(symbol, "day")
            if latest and not force:
                # Incremental: only fetch since last stored date
                days_missing = (datetime.date.today() -
                                datetime.date.fromisoformat(latest[:10])).days + 2
                days_to_fetch = min(days_missing + 5, DAILY_DAYS)
            else:
                days_to_fetch = DAILY_DAYS
            candles = get_historical(kite, symbol, days=days_to_fetch, interval="day")
            if candles:
                upsert_candles(symbol, "day", candles)
                msgs.append(f"daily({len(candles)})")
        else:
            msgs.append("daily(cached)")

        # ── Hourly ─────────────────────────────────────────────
        if force or _needs_hourly_update(symbol):
            candles = get_historical(kite, symbol, days=HOURLY_DAYS, interval="60minute")
            if candles:
                upsert_candles(symbol, "60minute", candles)
                msgs.append(f"hourly({len(candles)})")
        else:
            msgs.append("hourly(cached)")

        return f"✅ {symbol}: {', '.join(msgs)}"
    except Exception as e:
        return f"❌ {symbol}: {e}"


def run_sync(kite, symbols: list, force: bool = False, log_fn=None):
    """
    Sync all symbols. Runs in the calling thread (call via threading.Thread
    from app.py so it doesn't block the request).
    """
    with _sync_lock:
        if _sync_state["running"]:
            return
        _sync_state["running"]  = True
        _sync_state["progress"] = 0
        _sync_state["status"]   = "Syncing..."
        _sync_state["log"]      = []

    def lg(msg):
        _log(msg)
        if log_fn:
            log_fn(msg)

    try:
        total = len(symbols)
        lg(f"🔄 DB Sync — {total} symbols {'(FORCE)' if force else '(incremental)'}")

        done = 0
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            futures = {
                pool.submit(_sync_one, kite, sym, force): sym
                for sym in symbols
            }
            for future in as_completed(futures):
                msg = future.result()
                lg(f"  {msg}")
                done += 1
                _sync_state["progress"] = int(done / total * 100)

        _sync_state["status"]   = f"✅ Synced {total} symbols"
        _sync_state["last_sync"] = datetime.datetime.now().strftime("%d %b %Y %H:%M")
        lg(f"\n✅ Sync complete. DB: {db_stats()['daily_rows']} daily rows, "
           f"{db_stats()['hourly_rows']} hourly rows.")

    except Exception as e:
        _sync_state["status"] = f"❌ Sync error: {e}"
        lg(f"❌ Sync fatal: {e}")
    finally:
        _sync_state["running"] = False


def maybe_morning_sync(kite, symbols: list):
    """
    Called at login. Only syncs if last sync was not today.
    Non-blocking — spawns a background thread.
    """
    last = _sync_state.get("last_sync")
    today_str = datetime.date.today().strftime("%d %b %Y")
    if last and today_str in last:
        return  # already synced today
    t = threading.Thread(
        target=run_sync,
        args=(kite, symbols),
        kwargs={"force": False},
        daemon=True,
        name="morning_sync",
    )
    t.start()