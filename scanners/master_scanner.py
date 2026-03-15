"""
TradeEdge Pro v3 — Master Scanner (Parallel + Cached + Pre-filtered)
=====================================================================
Speed improvements over v1:
  1. Pre-filter: one bulk OHLC call eliminates dead stocks before any history fetch
  2. Parallel pre-fetch: daily + hourly data for all active stocks fetched
     concurrently (3 threads, shared rate-limiter → full 3 req/sec utilisation)
  3. Shared data: intraday / btst / swing all READ from the same pre-fetched
     dict — no redundant fetches across scan types
  4. TTL cache: rescan within 2-5 min reuses cached candles
  5. Incremental results: STATE updated per-symbol so UI shows results in real-time
  6. Parallel per-symbol: intraday scans up to 3 symbols concurrently
"""

import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

from core.kite_core import (
    get_historical, get_ohlc_batch, get_ltp_batch,
    get_atm_options, get_option_quote,
    prefetch_symbols, pre_filter_watchlist,
)
from core.indicators import closes, trend_strength
from scanners.swing_scanner import scan_swing_trade
from scanners.fno_scanner import scan_fno_opportunity
from strategies.intraday import orb_signal, vwap_signal, supertrend_ema_signal, gap_go_signal
from strategies.btst import btst_signal
from strategies.accuracy_engine import accuracy_score, get_vix_regime, mtf_confluence
from strategies.numerical_theory import scan_numerical_theory, get_market_overview


# ─────────────────────────────────────────────────────────────
#  Market context
# ─────────────────────────────────────────────────────────────

def get_nifty_direction(kite) -> str:
    try:
        c = get_historical(kite, "NIFTY 50", days=5, interval="day", exchange="NSE")
        if c and len(c) >= 3:
            d = trend_strength(c).get("direction", "sideways")
            if "up"   in d: return "up"
            if "down" in d: return "down"
    except:
        pass
    return "sideways"


def get_vix_value(kite) -> float:
    try:
        q = kite.ltp(["NSE:INDIA VIX"])
        return q.get("NSE:INDIA VIX", {}).get("last_price", 15.0)
    except:
        return 15.0


def run_market_overview(kite, watchlist, log_fn):
    try:
        return get_market_overview(kite, watchlist, log_fn)
    except Exception as e:
        log_fn(f"  ⚠️  Market overview error: {e}")
        return {}


# ─────────────────────────────────────────────────────────────
#  STAGE 1 — Bulk pre-fetch (shared across all scan types)
# ─────────────────────────────────────────────────────────────

def prefetch_all(kite, symbols: list, log_fn) -> dict:
    """
    Pre-fetch daily + hourly data for all active symbols in parallel.
    Returns {symbol: {day: [...], hr: [...], wk: [...]}}
    All subsequent scan functions read from this dict — zero redundant API calls.
    """
    log_fn(f"  📡 Pre-fetching daily candles for {len(symbols)} symbols...")
    daily   = prefetch_symbols(kite, symbols, "day",       60,  log_fn=log_fn)
    log_fn(f"  📡 Pre-fetching hourly candles...")
    hourly  = prefetch_symbols(kite, symbols, "60minute",  10,  log_fn=log_fn)
    log_fn(f"  📡 Pre-fetching weekly candles...")
    weekly  = prefetch_symbols(kite, symbols, "week",      365, log_fn=log_fn)
    log_fn(f"  ✅ Pre-fetch complete")

    return {sym: {
        "day": daily.get(sym,  []),
        "hr":  hourly.get(sym, []),
        "wk":  weekly.get(sym, []),
    } for sym in symbols}


# ─────────────────────────────────────────────────────────────
#  STAGE 2 — Accuracy pre-filter (uses only daily data)
# ─────────────────────────────────────────────────────────────

def filter_by_accuracy(prefetched: dict, vix: float, nifty_dir: str,
                        min_score: int = 55) -> list:
    """
    Score every symbol using daily data only (no extra API calls).
    Returns list of (symbol, acc_dict, mtf_dict) sorted by score.
    """
    scored = []
    for sym, data in prefetched.items():
        if not data["day"]:
            continue
        try:
            acc = accuracy_score(data["day"], data["hr"], vix, nifty_dir)
            if acc["score"] >= min_score:
                mtf = mtf_confluence(data["day"], data["hr"], data["wk"])
                scored.append((sym, acc, mtf))
        except Exception:
            pass
    scored.sort(key=lambda x: x[1]["score"], reverse=True)
    return scored


# ─────────────────────────────────────────────────────────────
#  INTRADAY — parallel, incremental
# ─────────────────────────────────────────────────────────────

def _scan_one_intraday(kite, sym, data, acc, vix_r, nifty_dir, log_fn):
    """Process one symbol for intraday — returns list of signals."""
    sigs = []
    try:
        day = data["day"]
        # 15m and 5m are NOT pre-fetched (too large/stale too fast) — fetch here
        # But they're cached so a rescan within 2min is instant
        d15 = get_historical(kite, sym, days=3,  interval="15minute")
        d5  = get_historical(kite, sym, days=2,  interval="5minute")
        hr  = data["hr"]

        if d15: s = orb_signal(d15, day, hr);         s and sigs.append(s)
        if d5:  s = vwap_signal(d5, hr, day);         s and sigs.append(s)
        if d5:  s = supertrend_ema_signal(d5, hr, day);s and sigs.append(s)
        if day: s = gap_go_signal(day, hr, d15);      s and sigs.append(s)

        for sig in sigs:
            sig.update({
                "symbol":         sym,
                "accuracy_score": acc["score"],
                "accuracy_grade": acc["grade"],
                "vix_regime":     vix_r["regime"],
                "confidence":     min(92, acc["score"] + 5),
            })
        if sigs:
            log_fn(f"  ✅ [{sym}] {len(sigs)} signal(s) — {sigs[0]['pattern']} {sigs[0]['signal']}")
        else:
            log_fn(f"  — [{sym}] no setup")
    except Exception as e:
        log_fn(f"  ❌ [{sym}] {e}")
    return sigs


def run_intraday_scan(kite, watchlist, config, log_fn, vix, nifty_dir,
                      prefetched=None, state=None):
    vix_r = get_vix_regime(vix)
    if not vix_r["ok_intraday"]:
        log_fn(f"⛔ VIX {vix:.1f} — Intraday options skipped. {vix_r['note']}")
        return []

    # Pre-filter + pre-fetch if caller hasn't already done it
    if prefetched is None:
        active, _ = pre_filter_watchlist(kite, watchlist, log_fn=log_fn)
        prefetched = prefetch_all(kite, active, log_fn)

    # Accuracy filter (no API calls — uses pre-fetched daily data)
    scored = filter_by_accuracy(prefetched, vix, nifty_dir)
    log_fn(f"\n⚡ Intraday: {len(scored)}/{len(watchlist)} passed accuracy filter")

    results = []

    # Parallel scan — 3 symbols concurrently
    # 15m/5m fetches inside each worker, paced by shared lock
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {
            pool.submit(_scan_one_intraday, kite, sym, prefetched[sym], acc, vix_r, nifty_dir, log_fn): sym
            for sym, acc, _ in scored
        }
        for future in as_completed(futures):
            sigs = future.result()
            results.extend(sigs)
            # Write incrementally to STATE so UI shows results live
            if state is not None:
                state["intraday_results"] = sorted(
                    results, key=lambda x: x["accuracy_score"], reverse=True
                )

    results.sort(key=lambda x: x["accuracy_score"], reverse=True)
    return results


# ─────────────────────────────────────────────────────────────
#  BTST — uses pre-fetched daily+hourly
# ─────────────────────────────────────────────────────────────

def run_btst_scan(kite, watchlist, config, log_fn, vix,
                  prefetched=None, state=None):
    """
    Liquid-universe BTST scanner.

    Flow:
      1. Single bulk OHLC call across full btst_watchlist (500 symbols, <1 sec)
      2. Hard pre-filter: price > ₹100, volume ≥ 500k, today's move ≥ 0.8% UP
         → drops ~70% of list instantly, no candle fetch needed
      3. Fetch 60-day daily candles only for survivors (~80-150 stocks)
      4. Run 5 PA setups — no RSI/MACD gating
      5. Return grade A/B setups sorted by confidence
    """
    from strategies.btst import btst_signal
    from core.kite_core import get_ohlc_batch, get_historical

    # Use dedicated btst watchlist if configured, else fall back to swing list
    btst_wl = config.get("btst_watchlist") or watchlist
    log_fn(f"\n🌙 BTST liquid scan — {len(btst_wl)} stocks in universe")

    # ── Step 1: Bulk OHLC — one API call for everything ──────────
    ohlc = get_ohlc_batch(kite, btst_wl)

    # ── Step 2: Hard pre-filter on today's data only ─────────────
    # Conditions (all must pass):
    #   price    > ₹100        (liquidity floor)
    #   volume   ≥ 300,000     (real participation)
    #   today up ≥ 0.5%        (positive day — BTST is long only)
    #   close near high        (closed in top 40% of day's range)
    candidates = []
    for sym in btst_wl:
        d = ohlc.get(sym)
        if not d:
            continue
        price  = d.get("close", 0)
        volume = d.get("volume", 0)
        chg    = d.get("change_pct", 0)
        high   = d.get("high", price)
        low    = d.get("low", price)
        rng    = high - low

        if price < 100:         continue   # illiquid
        if volume < 300_000:    continue   # no participation
        if chg < 0.5:           continue   # not a positive day
        if rng > 0 and (price - low) / rng < 0.40:
            continue   # closed in lower half — weak close, skip

        candidates.append(sym)

    log_fn(f"  🔍 Pre-filter: {len(candidates)}/{len(btst_wl)} passed "
           f"(price/vol/close-strength gates)")

    if not candidates:
        log_fn("  ⚠️  No candidates after pre-filter — market may be weak today")
        return []

    # ── Step 3: Fetch candles for candidates only ─────────────────
    results = []
    for sym in candidates:
        try:
            # DB first (swing/hcswing scan may have already populated it)
            from core.db import get_candles
            candles = get_candles(sym, "day", days=250)

            # Fall back to prefetched dict (shared with other scan types)
            if not candles and prefetched and sym in prefetched:
                candles = prefetched[sym].get("day", [])

            # Fall back to live API
            if not candles:
                candles = get_historical(kite, sym, days=250, interval="day")

            if not candles or len(candles) < 30:
                continue

            r = btst_signal(sym, candles)
            if r:
                results.append(r)
                grade_icon = "🌟" if r.get("grade") == "A" else "✅"
                log_fn(f"  {grade_icon} [{sym}] {r['pattern']} | "
                       f"Grade {r.get('grade','B')} | "
                       f"Conf {r['confidence']}% | "
                       f"Vol {r['vol_ratio']}× | "
                       f"LONG ₹{r['entry']} SL ₹{r['sl']}")
                if state is not None:
                    state["btst_results"] = sorted(
                        results,
                        key=lambda x: ({"A":2,"B":1}.get(x.get("grade","B"),0),
                                       x["confidence"]),
                        reverse=True,
                    )
            else:
                log_fn(f"  — [{sym}] no BTST setup")

        except Exception as e:
            log_fn(f"  ❌ [{sym}] {e}")

    # Final sort: Grade A first, then confidence
    results.sort(
        key=lambda x: ({"A":2,"B":1}.get(x.get("grade","B"),0), x["confidence"]),
        reverse=True,
    )
    a_count = sum(1 for r in results if r.get("grade") == "A")
    log_fn(f"\n🌙 BTST done — {len(results)} setups ({a_count} Grade A) "
           f"from {len(candidates)} candidates")
    return results


# ─────────────────────────────────────────────────────────────
#  SWING — uses pre-fetched data
# ─────────────────────────────────────────────────────────────

# ─────────────────────────────────────────────────────────────
#  SWING — price action, reads from DB, no accuracy engine
# ─────────────────────────────────────────────────────────────

def _normalize_classic_swing(r):
    """
    Convert scan_swing_trade (classic swing_scanner.py) output to match
    the scan_pa_swing schema expected by renderSwingPA in the frontend.

    Differences handled:
      - signal:       old scanner has no signal key (only goes LONG)
      - grade:        old scanner has no grade — derive from confidence
      - rr_ratio:     old format "2.5:1" → new format "1:2.5"
      - holding_days: old key is "holding", new is "holding_days"
      - key_level:    old has none — use entry price as approximate
      - level_type:   old has none — use pattern name
      - vol_ratio:    old only has vol_surge bool — fill in numeric
      - note:         old has none — build from available fields
      - all_setups:   always 1 from classic scanner
      - w52_high/ema50: not available in classic scanner output
    """
    if not r:
        return None

    conf  = r.get("confidence", 70)
    grade = "A" if conf >= 80 else "B"

    # Flip rr_ratio from "X:1" to "1:X"
    rr_raw = r.get("rr_ratio", "")
    rr_str = rr_raw
    try:
        if rr_raw and ":1" in rr_raw:
            num = float(rr_raw.replace(":1", ""))
            rr_str = f"1:{round(1/num, 1)}" if num > 0 else rr_raw
    except Exception:
        pass

    # Build a short note from available fields
    note = (f"Classic pattern — {r.get('pattern','')}. "
            f"Trend: {r.get('trend','')}. RSI: {r.get('rsi','')}.")

    return {
        **r,
        "signal":       "LONG",          # classic scanner only trades longs
        "grade":        grade,
        "rr_ratio":     rr_str,
        "holding_days": r.get("holding", "5–12 days"),
        "key_level":    r.get("entry"),
        "level_type":   r.get("pattern", ""),
        "vol_ratio":    1.6 if r.get("vol_surge") else 1.0,
        "note":         note,
        "all_setups":   1,
        "w52_high":     None,
        "ema50":        r.get("ema21"),   # ema50 not in old output, omit gracefully
        "source":       "classic",        # tag so we can tell them apart in logs
    }


def run_swing_scan(kite, watchlist, config, log_fn, vix, nifty_dir,
                   prefetched=None, state=None, ohlc=None):
    """
    Runs BOTH swing scanners and merges results:
      1. scan_pa_swing       (price_action_swing.py) — PA + levels, LONG & SHORT
      2. scan_swing_trade    (swing_scanner.py)       — EMA/RSI/breakout, LONG only

    PA swing takes priority — if both fire on the same symbol, only the
    PA result is kept. Classic scanner fills in stocks the PA scanner missed.
    Both use the same candle data fetch (DB → prefetch → API).

    ohlc: live OHLC dict from pre_filter_watchlist — used to patch LTP with
          today's live price instead of the stale DB candle close.
    """
    from strategies.price_action_swing import scan_pa_swing
    from scanners.swing_scanner import scan_swing_trade
    from core.db import get_candles, symbols_in_db

    results    = []
    pa_symbols = set()    # track which symbols PA scanner already found
    db_symbols = set(symbols_in_db("day"))
    log_fn(f"\n📈 Swing scan (PA + Classic) — {len(watchlist)} stocks "
           f"({len(db_symbols & set(watchlist))} from DB)")

    cfg = {
        "CAPITAL":            config.get("CAPITAL", 100000),
        "MAX_RISK_PER_TRADE": config.get("MAX_RISK_PER_TRADE", 0.02),
    }

    # ── Pass 1: Price-Action Swing (primary) ─────────────────
    log_fn("  [Pass 1] PA swing scanner...")
    candles_cache = {}   # reuse for Pass 2

    for sym in watchlist:
        try:
            candles = get_candles(sym, "day", days=400)
            if not candles and prefetched and sym in prefetched:
                candles = prefetched[sym].get("day", [])
            if not candles:
                log_fn(f"  [{sym}] fetching from API...")
                candles = get_historical(kite, sym, days=400, interval="day")
            if not candles:
                log_fn(f"  — [{sym}] no data"); continue

            candles_cache[sym] = candles   # save for pass 2

            result = scan_pa_swing(sym, candles, cfg)
            if result:
                # ── Patch LTP with live price (ohlc has today's last_price) ──
                if ohlc and sym in ohlc and ohlc[sym].get("close", 0) > 0:
                    result["ltp"] = round(ohlc[sym]["close"], 2)

                results.append(result)
                pa_symbols.add(sym)
                log_fn(f"  ✅ [PA] [{sym}] {result['pattern']} | "
                       f"Grade {result['grade']} | "
                       f"{result['signal']} ₹{result['entry']} → "
                       f"₹{result['target1']} | SL ₹{result['sl']}")
                if state is not None:
                    state["swing_results"] = sorted(
                        results,
                        key=lambda x: ({"A":3,"B":2,"C":1}.get(x.get("grade","C"),0),
                                       x.get("confidence", 0)),
                        reverse=True,
                    )
        except Exception as e:
            log_fn(f"  ❌ [PA] [{sym}] {e}")

    # ── Pass 2: Classic Swing Scanner (fills gaps) ────────────
    log_fn(f"  [Pass 2] Classic scanner on "
           f"{len(watchlist) - len(pa_symbols)} remaining stocks...")

    for sym in watchlist:
        if sym in pa_symbols:
            continue   # PA already found a setup here — skip

        try:
            candles = candles_cache.get(sym)
            if not candles:
                continue   # no data fetched in pass 1

            raw = scan_swing_trade(sym, candles, cfg)
            if raw:
                result = _normalize_classic_swing(raw)
                if result:
                    # Patch LTP with live price for classic results too
                    if ohlc and sym in ohlc and ohlc[sym].get("close", 0) > 0:
                        result["ltp"] = round(ohlc[sym]["close"], 2)
                    results.append(result)
                    log_fn(f"  ✅ [CL] [{sym}] {result['pattern']} | "
                           f"Grade {result['grade']} | "
                           f"LONG ₹{result['entry']} → "
                           f"₹{result['target1']} | SL ₹{result['sl']}")
                    if state is not None:
                        state["swing_results"] = sorted(
                            results,
                            key=lambda x: ({"A":3,"B":2,"C":1}.get(x.get("grade","C"),0),
                                           x.get("confidence", 0)),
                            reverse=True,
                        )
        except Exception as e:
            log_fn(f"  ❌ [CL] [{sym}] {e}")

    results.sort(
        key=lambda x: ({"A":3,"B":2,"C":1}.get(x.get("grade","C"),0),
                       x.get("confidence", 0)),
        reverse=True,
    )
    pa_count = sum(1 for r in results if r.get("source") != "classic")
    cl_count = sum(1 for r in results if r.get("source") == "classic")
    log_fn(f"\n📈 Swing done — {len(results)} total "
           f"({pa_count} PA + {cl_count} classic) across {len(watchlist)} stocks")
    return results


# ─────────────────────────────────────────────────────────────
#  F&O — unchanged structure, but instruments cached
# ─────────────────────────────────────────────────────────────

def run_hc_swing_scan(kite, watchlist, config, log_fn, prefetched=None, state=None):
    """High-conviction swing scanner — RS leaders, 52W highs, accumulation."""
    from strategies.high_conviction_swing import scan_high_conviction
    from core.db import get_candles, symbols_in_db
    from core.kite_core import get_historical

    results  = []
    log_fn(f"\n🔥 High Conviction Swing scan — {len(watchlist)} stocks")

    # Get Nifty candles once — needed for RS calculation
    nifty = get_candles("NIFTY 50", "day", days=60)
    if not nifty or len(nifty) < 25:
        try:
            nifty = get_historical(kite, "NIFTY 50", days=60, interval="day", exchange="NSE")
        except Exception:
            nifty = []

    cfg = {
        "CAPITAL":            config.get("CAPITAL", 100000),
        "MAX_RISK_PER_TRADE": config.get("MAX_RISK_PER_TRADE", 0.02),
    }

    for sym in watchlist:
        try:
            candles = get_candles(sym, "day", days=400)
            if not candles and prefetched and sym in prefetched:
                candles = prefetched[sym].get("day", [])
            if not candles:
                candles = get_historical(kite, sym, days=400, interval="day")
            if not candles:
                continue

            result = scan_high_conviction(sym, candles, nifty, cfg)
            if result:
                results.append(result)
                log_fn(f"  🔥 [{sym}] {result['setup']} | "
                       f"Grade {result['grade']} | RS {result['rs_pct']:+.1f}% | "
                       f"LONG ₹{result['entry']} SL ₹{result['sl']}")
                if state is not None:
                    state["hc_swing_results"] = sorted(
                        results,
                        key=lambda x: ({"A":2,"B":1}.get(x["grade"],0), x["confidence"]),
                        reverse=True,
                    )
        except Exception as e:
            log_fn(f"  ❌ [{sym}] {e}")

    results.sort(key=lambda x: ({"A":2,"B":1}.get(x["grade"],0), x["confidence"]), reverse=True)
    return results


def run_fno_scan(kite, watchlist, config, log_fn, vix, state=None):
    """
    Stock Options PA scanner.
    Reads daily candles from DB first (fast), falls back to API.
    Direction from price action levels — not from RSI/MACD.
    Sector index alignment (actual NSE indices) checked per stock.
    Grade A/B/C with full reasoning on every card.
    SL = 2.5% of capital deployed in option position (Option B).
    """
    from strategies.price_action_fno import scan_pa_fno, _sector_cache
    _sector_cache.clear()   # fresh sector cache per scan run
    from core.db import get_candles, symbols_in_db

    results  = []
    active   = []
    watching = []
    db_syms  = set(symbols_in_db("day"))

    cfg = {
        "CAPITAL":            config.get("CAPITAL", 100000),
        "MAX_RISK_PER_TRADE": config.get("MAX_RISK_PER_TRADE", 0.02),
    }

    log_fn(f"\n🎯 Stock Options PA scan — {len(watchlist)} stocks "
           f"({len(db_syms & set(watchlist))} from DB)")

    for sym in watchlist:
        try:
            # DB first → API fallback
            candles = get_candles(sym, "day", days=400)
            if not candles:
                log_fn(f"  [{sym}] fetching from API...")
                candles = get_historical(kite, sym, days=400, interval="day")
            if not candles:
                log_fn(f"  — [{sym}] no data"); continue

            bp_data = (state.get("bigplayer_results") or {}) if state else {}
            result = scan_pa_fno(sym, kite, candles, cfg, bigplayer_data=bp_data)
            if result:
                results.append(result)
                status_icon = "✅" if result["status"] == "ACTIVE" else "👁️"
                log_fn(f"  {status_icon} [{sym}] {result['setup_type']} | "
                       f"Grade {result['grade']} | {result['signal']} "
                       f"Strike ₹{result['strike']} | "
                       f"Conf {result['confidence']}%")
            else:
                log_fn(f"  — [{sym}] no PA setup")

        except Exception as e:
            log_fn(f"  ❌ [{sym}] {e}")

    # Sort: ACTIVE before WATCH, then grade, then confidence
    grade_order = {"A": 3, "B": 2, "C": 1}
    results.sort(key=lambda x: (
        1 if x.get("status") == "ACTIVE" else 0,
        grade_order.get(x.get("grade", "C"), 0),
        x.get("confidence", 0),
    ), reverse=True)

    active_n  = sum(1 for r in results if r.get("status") == "ACTIVE")
    watch_n   = sum(1 for r in results if r.get("status") == "WATCH")
    log_fn(f"\n🎯 Stock Options done — {active_n} ACTIVE, {watch_n} WATCH")
    return results


# ─────────────────────────────────────────────────────────────
#  INDEX TREND OPTIONS
# ─────────────────────────────────────────────────────────────

def run_indextrend_scan(kite, vix, log_fn, state=None):
    """
    Index Trend Options scanner.
    One trade per qualifying index (max 5).
    VIX gate + premium check built into the strategy.
    """
    from strategies.index_trend_options import scan_index_trend_options
    log_fn(f"\n🎯 Index Trend Options — scanning 5 indices (VIX {vix:.1f})...")
    try:
        results = scan_index_trend_options(kite, vix, log_fn)
        if state is not None:
            state["indextrend_results"] = results
        return results
    except Exception as e:
        log_fn(f"  ❌ Index Trend scan error: {e}")
        return []


# ─────────────────────────────────────────────────────────────
#  BERLIN RULES
# ─────────────────────────────────────────────────────────────

def run_berlin_scan(kite, watchlist, config, log_fn, ohlc=None, state=None):
    """
    Berlin Rules scanner — strictly implements The Unbeaten Rules of Trading.
    Scans all instruments in the fno_watchlist (stocks + indices).
    Fetches daily, 15min, and hourly candles per instrument.
    ohlc: live price dict from pre_filter — patches stale DB LTP.
    """
    from strategies.berlin_rules import scan_berlin_rules
    from core.db import get_candles
    from core.kite_core import get_historical, get_ohlc_batch

    # Correct Kite symbols for indices
    INDEX_MAP = {
        "NIFTY":     ("NIFTY 50",           "NSE"),
        "BANKNIFTY": ("NIFTY BANK",          "NSE"),
        "FINNIFTY":  ("NIFTY FIN SERVICE",   "NSE"),
        "MIDCPNIFTY":("NIFTY MID SELECT",    "NSE"),
        "SENSEX":    ("SENSEX",              "BSE"),
    }

    log_fn(f"\n📐 Berlin Rules scan — {len(watchlist)} instruments")
    results = []

    # If no live ohlc passed, fetch it fresh (standalone scan)
    live_ohlc = ohlc or {}
    if not live_ohlc:
        try:
            stocks = [s for s in watchlist if s not in INDEX_MAP]
            if stocks:
                live_ohlc = get_ohlc_batch(kite, stocks)
        except Exception as _e:
            log_fn(f"  ⚠️  Berlin OHLC fetch: {_e}")

    for sym in watchlist:
        try:
            kite_sym, exchange = INDEX_MAP.get(sym, (sym, "NSE"))

            # ── Daily candles ─────────────────────────────────
            candles_daily = get_candles(kite_sym, "day", days=90)
            if not candles_daily or len(candles_daily) < 5:
                candles_daily = get_historical(kite, kite_sym, days=90,
                                               interval="day", exchange=exchange)
            if not candles_daily or len(candles_daily) < 5:
                log_fn(f"  — [{sym}] no daily data"); continue

            # ── 15min candles (Rule 5) ────────────────────────
            candles_15m = get_candles(kite_sym, "15minute", days=3)
            if not candles_15m or len(candles_15m) < 8:
                try:
                    candles_15m = get_historical(kite, kite_sym, days=3,
                                                  interval="15minute", exchange=exchange)
                except Exception:
                    candles_15m = []

            # ── Hourly candles (Rule 6) ───────────────────────
            candles_hr = get_candles(kite_sym, "60minute", days=10)
            if not candles_hr or len(candles_hr) < 7:
                try:
                    candles_hr = get_historical(kite, kite_sym, days=10,
                                                 interval="60minute", exchange=exchange)
                except Exception:
                    candles_hr = []

            # ── Live LTP patch ────────────────────────────────
            live_ltp = 0
            if live_ohlc and sym in live_ohlc:
                live_ltp = live_ohlc[sym].get("close", 0)

            signals = scan_berlin_rules(sym, candles_daily, candles_15m,
                                        candles_hr, live_ltp)

            for s in signals:
                results.append(s)
                log_fn(f"  📐 [{sym}] {s['rule']} | {s['signal']} | "
                       f"Grade {s['grade']} | Conf {s['confidence']}% | "
                       f"Entry ₹{s['entry']}  SL ₹{s['sl']}  T1 ₹{s['target1']}")

            if not signals:
                log_fn(f"  — [{sym}] no Berlin Rule triggered")

            if state is not None:
                state["berlin_results"] = sorted(
                    results,
                    key=lambda x: ({"A": 2, "B": 1}.get(x.get("grade", "B"), 0),
                                   x.get("confidence", 0)),
                    reverse=True,
                )

        except Exception as e:
            log_fn(f"  ❌ [{sym}] {e}")

    results.sort(
        key=lambda x: ({"A": 2, "B": 1}.get(x.get("grade", "B"), 0),
                       x.get("confidence", 0)),
        reverse=True,
    )
    a_count = sum(1 for r in results if r.get("grade") == "A")
    log_fn(f"\n📐 Berlin Rules done — {len(results)} signals "
           f"({a_count} Grade A) across {len(watchlist)} instruments")
    return results


# ─────────────────────────────────────────────────────────────
#  FULL SCAN ORCHESTRATOR
# ─────────────────────────────────────────────────────────────

def run_full_scan(kite, scan_type, config, state):
    state["scan_running"]  = True
    state["scan_progress"] = 0
    state["scan_status"]   = "Starting..."
    state["scan_log"]      = []

    def log(msg):
        state["scan_log"].append(msg)
        # Keep log bounded
        if len(state["scan_log"]) > 200:
            state["scan_log"] = state["scan_log"][-150:]

    def cancelled():
        if state.get("scan_cancel"):
            log("⛔ Scan cancelled by user.")
            return True
        return False

    try:
        sw  = config.get("swing_watchlist", [])
        fn  = config.get("fno_watchlist", [])
        btst_wl = config.get("btst_watchlist") or sw   # liquid universe, falls back to swing
        cfg = {
            "CAPITAL":            config.get("capital", 100000),
            "MAX_RISK_PER_TRADE": config.get("max_risk", 0.02),
            "btst_watchlist":     btst_wl,
        }

        log("🚀 Starting optimised scan...")
        state["scan_progress"] = 2

        # ── Market context (fast) ─────────────────────────────
        vix       = get_vix_value(kite)
        nifty_dir = get_nifty_direction(kite)
        vix_r     = get_vix_regime(vix)
        state.update({"vix": vix, "nifty_dir": nifty_dir, "vix_regime": vix_r})
        log(f"📊 VIX {vix:.1f} ({vix_r['regime'].upper()}) | Nifty: {nifty_dir.upper()}")

        steps = {
            "both":        ["prefetch", "overview", "intraday", "btst", "swing", "hcswing", "fno", "numerical", "indextrend", "berlin"],
            "intraday":    ["prefetch_intraday", "intraday"],
            "btst":        ["prefetch_btst",     "btst"],
            "swing":       ["prefetch_swing",    "swing"],
            "hcswing":     ["prefetch_hcswing",  "hcswing"],
            "fno":         ["fno"],
            "numerical":   ["numerical"],
            "bigplayer":   ["bigplayer"],
            "overview":    ["overview"],
            "indextrend":  ["indextrend"],
            "berlin":      ["berlin"],
        }.get(scan_type, ["prefetch", "overview", "intraday", "btst", "swing", "hcswing", "fno", "numerical", "indextrend", "berlin"])

        total_steps = len(steps)
        prefetched  = None   # shared across scan types

        ohlc = {}   # live OHLC from pre_filter — shared across steps for LTP patching

        for idx, step in enumerate(steps):
            if cancelled():
                break
            state["scan_progress"] = int(5 + (idx / total_steps) * 88)

            # ── Shared pre-fetch (done once for all scan types) ──
            if step in ("prefetch", "prefetch_intraday", "prefetch_btst", "prefetch_swing", "prefetch_hcswing"):
                state["scan_status"] = "🔍 Pre-filtering + fetching data..."
                # BTST uses its own liquid universe; everything else uses swing list
                base_list = btst_wl if step == "prefetch_btst" else sw
                _active, _ohlc = pre_filter_watchlist(kite, base_list, log_fn=log)
                ohlc.update(_ohlc)   # merge into shared ohlc (persists for swing/btst LTP patch)
                active = _active
                if not active:
                    log("⚠️  No active stocks found — check watchlist")
                    continue
                prefetched = prefetch_all(kite, active, log)

            elif step == "overview":
                state["scan_status"] = "📊 Market overview..."
                state["market_overview"] = run_market_overview(kite, sw + fn, log)

            elif step == "intraday":
                if cancelled(): break
                state["scan_status"] = "⚡ Intraday (parallel)..."
                state["intraday_results"] = run_intraday_scan(
                    kite, sw, cfg, log, vix, nifty_dir,
                    prefetched=prefetched, state=state,
                )

            elif step == "btst":
                if cancelled(): break
                state["scan_status"] = "🌙 BTST liquid scan..."
                state["btst_results"] = run_btst_scan(
                    kite, btst_wl, cfg, log, vix,
                    prefetched=prefetched, state=state,
                )

            elif step == "swing":
                if cancelled(): break
                state["scan_status"] = "📈 Swing PA..."
                state["swing_results"] = run_swing_scan(
                    kite, sw, cfg, log, vix, nifty_dir,
                    prefetched=prefetched, state=state, ohlc=ohlc,
                )

            elif step == "hcswing":
                if cancelled(): break
                state["scan_status"] = "🔥 Swing Lite (VCP · Stage2 · RS)..."
                state["hc_swing_results"] = run_hc_swing_scan(
                    kite, sw, cfg, log, prefetched=prefetched, state=state,
                )

            elif step == "fno":
                if cancelled(): break
                state["scan_status"] = "🎯 F&O..."
                state["fno_results"] = run_fno_scan(kite, fn, cfg, log, vix, state=state)

            elif step == "numerical":
                if cancelled(): break
                state["scan_status"] = "🔢 Numerical Theory..."
                state["numerical_results"] = scan_numerical_theory(kite, fn, log)

            elif step == "bigplayer":
                if cancelled(): break
                state["scan_status"] = "🏦 Big Player OI..."
                try:
                    from scanners.bigplayer_scanner import scan_bigplayer_positions
                    state["bigplayer_results"] = scan_bigplayer_positions(kite, fn, log)
                except Exception as e:
                    log(f"  ❌ Big Player scanner: {e}")

            elif step == "indextrend":
                if cancelled(): break
                state["scan_status"] = "🎯 Index Trend Options..."
                state["indextrend_results"] = run_indextrend_scan(
                    kite, vix, log, state=state,
                )

            elif step == "berlin":
                if cancelled(): break
                state["scan_status"] = "📐 Berlin Rules..."
                state["berlin_results"] = run_berlin_scan(
                    kite, fn, cfg, log, ohlc=ohlc, state=state,
                )

        if not state.get("scan_cancel"):
            import datetime as dt
            state["last_scan"]     = dt.datetime.now().strftime("%d %b %Y %H:%M")
            state["scan_progress"] = 100
            state["scan_status"]   = "✅ Complete!"
            total = sum(len(state.get(k, [])) for k in
                        ["intraday_results","btst_results","swing_results",
                         "hc_swing_results","fno_results","numerical_results",
                         "indextrend_results","berlin_results"])

            from core.cache import stats as cache_stats
            cs = cache_stats()
            log(f"\n✅ Done! {total} setups. Cache: {cs['live']} live entries.")

            # ── Log trades to daily Excel workbook ───────────
            try:
                from core.trade_logger import log_scan_results
                log_scan_results(scan_type, state, log_fn=log)
            except Exception as _le:
                log(f"  ⚠️  Logger: {_le}")
        else:
            state["scan_status"]   = "⛔ Cancelled"
            state["scan_progress"] = 0

    except Exception as e:
        log(f"\n❌ Fatal: {e}")
        import traceback
        log(traceback.format_exc()[-300:])
        state["scan_status"] = f"Error: {e}"
    finally:
        state["scan_running"] = False
        state["scan_cancel"]  = False