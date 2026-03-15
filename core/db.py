"""
TradeEdge Pro — SQLite Candle Store
====================================
Persists daily + hourly OHLCV for up to 200 stocks across server restarts.
Schema is append-only (upsert by symbol+date+interval).

Tables:
  candles   — OHLCV rows keyed by (symbol, interval, date)
  levels    — pre-computed price action levels per symbol
  sync_log  — when each symbol/interval was last fetched from Zerodha

Why SQLite (not Redis/Postgres):
  - Zero infrastructure, single file, standard library
  - 200 stocks × 2 years daily = ~150k rows → < 20MB, queries < 3ms
  - Zerodha daily data doesn't need real-time DB — EOD update is enough
"""

import sqlite3
import threading
import datetime
import json
from pathlib import Path

DB_PATH = Path("tradeedge_candles.db")
_local  = threading.local()   # one connection per thread


def _conn() -> sqlite3.Connection:
    if not hasattr(_local, "conn") or _local.conn is None:
        c = sqlite3.connect(str(DB_PATH), check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")   # concurrent reads during write
        c.execute("PRAGMA synchronous=NORMAL") # faster writes, safe enough
        _local.conn = c
    return _local.conn


def init_db():
    """Create tables if they don't exist. Call once at startup."""
    c = _conn()
    c.executescript("""
        CREATE TABLE IF NOT EXISTS candles (
            symbol   TEXT    NOT NULL,
            interval TEXT    NOT NULL,
            date     TEXT    NOT NULL,
            open     REAL    NOT NULL,
            high     REAL    NOT NULL,
            low      REAL    NOT NULL,
            close    REAL    NOT NULL,
            volume   INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (symbol, interval, date)
        );

        CREATE INDEX IF NOT EXISTS idx_candles_sym_iv
            ON candles (symbol, interval, date DESC);

        CREATE TABLE IF NOT EXISTS levels (
            symbol      TEXT PRIMARY KEY,
            data        TEXT NOT NULL,
            computed_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sync_log (
            symbol      TEXT    NOT NULL,
            interval    TEXT    NOT NULL,
            last_synced TEXT    NOT NULL,
            candle_count INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (symbol, interval)
        );
    """)
    c.commit()


# ─────────────────────────────────────────────────────────────
#  Write
# ─────────────────────────────────────────────────────────────

def upsert_candles(symbol: str, interval: str, candles: list):
    """
    Insert or replace candles for a symbol+interval.
    candles: list of dicts with keys: date/datetime, open, high, low, close, volume
    """
    if not candles:
        return
    c    = _conn()
    rows = []
    for cd in candles:
        dt = cd.get("date") or cd.get("datetime") or cd.get("timestamp")
        if hasattr(dt, "isoformat"):
            dt = dt.isoformat()[:10] if interval == "day" else dt.isoformat()[:16]
        rows.append((
            symbol, interval, str(dt),
            float(cd.get("open",  0)),
            float(cd.get("high",  0)),
            float(cd.get("low",   0)),
            float(cd.get("close", 0)),
            int(cd.get("volume", 0)),
        ))
    c.executemany("""
        INSERT OR REPLACE INTO candles
            (symbol, interval, date, open, high, low, close, volume)
        VALUES (?,?,?,?,?,?,?,?)
    """, rows)
    c.execute("""
        INSERT OR REPLACE INTO sync_log (symbol, interval, last_synced, candle_count)
        VALUES (?, ?, ?, ?)
    """, (symbol, interval, datetime.datetime.now().isoformat(), len(rows)))
    c.commit()


def save_levels(symbol: str, data: dict):
    c = _conn()
    c.execute("""
        INSERT OR REPLACE INTO levels (symbol, data, computed_at)
        VALUES (?, ?, ?)
    """, (symbol, json.dumps(data), datetime.datetime.now().isoformat()))
    c.commit()


# ─────────────────────────────────────────────────────────────
#  Read
# ─────────────────────────────────────────────────────────────

def get_candles(symbol: str, interval: str = "day",
                days: int = 365, limit: int = None) -> list:
    """
    Return candles as list of dicts, oldest-first (same as Zerodha).
    days: how many calendar days back to look
    limit: max number of rows (most recent)
    """
    c       = _conn()
    cutoff  = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    sql     = """
        SELECT date, open, high, low, close, volume
        FROM   candles
        WHERE  symbol=? AND interval=? AND date >= ?
        ORDER  BY date ASC
    """
    params  = [symbol, interval, cutoff]
    if limit:
        sql += " LIMIT ?"
        params.append(limit)
    rows = c.execute(sql, params).fetchall()
    return [{"date": r["date"], "open": r["open"], "high": r["high"],
             "low": r["low"], "close": r["close"], "volume": r["volume"]}
            for r in rows]


def get_latest_date(symbol: str, interval: str = "day") -> str | None:
    """Returns the most recent date stored for a symbol+interval."""
    c   = _conn()
    row = c.execute("""
        SELECT MAX(date) as d FROM candles
        WHERE symbol=? AND interval=?
    """, (symbol, interval)).fetchone()
    return row["d"] if row else None


def get_levels(symbol: str) -> dict:
    c   = _conn()
    row = c.execute("SELECT data FROM levels WHERE symbol=?", (symbol,)).fetchone()
    if row:
        return json.loads(row["data"])
    return {}


def get_sync_status() -> list:
    """Returns sync log sorted by last_synced desc."""
    c    = _conn()
    rows = c.execute("""
        SELECT symbol, interval, last_synced, candle_count
        FROM   sync_log
        ORDER  BY last_synced DESC
    """).fetchall()
    return [dict(r) for r in rows]


def candle_count(symbol: str = None, interval: str = "day") -> int:
    c = _conn()
    if symbol:
        row = c.execute("SELECT COUNT(*) as n FROM candles WHERE symbol=? AND interval=?",
                        (symbol, interval)).fetchone()
    else:
        row = c.execute("SELECT COUNT(*) as n FROM candles WHERE interval=?",
                        (interval,)).fetchone()
    return row["n"] if row else 0


def symbols_in_db(interval: str = "day") -> list:
    c    = _conn()
    rows = c.execute("SELECT DISTINCT symbol FROM candles WHERE interval=?",
                     (interval,)).fetchall()
    return [r["symbol"] for r in rows]


def db_stats() -> dict:
    c = _conn()
    daily   = c.execute("SELECT COUNT(*) as n FROM candles WHERE interval='day'").fetchone()["n"]
    hourly  = c.execute("SELECT COUNT(*) as n FROM candles WHERE interval='60minute'").fetchone()["n"]
    symbols = c.execute("SELECT COUNT(DISTINCT symbol) as n FROM candles WHERE interval='day'").fetchone()["n"]
    last    = c.execute("SELECT MAX(last_synced) as d FROM sync_log").fetchone()["d"]
    return {
        "daily_rows":    daily,
        "hourly_rows":   hourly,
        "symbols":       symbols,
        "last_sync":     last or "never",
        "db_path":       str(DB_PATH),
    }