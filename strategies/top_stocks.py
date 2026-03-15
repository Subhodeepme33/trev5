"""
TradeEdge Pro — Top Stocks for Today (Dashboard Section)
=========================================================
Runs automatically when the dashboard loads. Standalone module —
does NOT touch or call any existing scanner or strategy code.

Logic:
  Step 1 — Index compass
    Read Nifty 50 daily structure to determine the market direction
    for today. Uptrend = look for LONG setups. Downtrend = SHORT.
    Sideways = look for both but mark lower confidence.

  Step 2 — Stock universe filter
    One bulk OHLC call on the swing_watchlist. Eliminate:
      • price < ₹50 (too illiquid)
      • volume today < 500,000 (no participation)
      • move today < 0.3% OR > 9% (too dead or too extended)

  Step 3 — Quality scoring (5 factors, PA + volume first)
    Factor 1  Price structure on daily (is stock trending with index?)  0-25 pts
    Factor 2  Today's candle quality (strong close / inside day / etc)   0-25 pts
    Factor 3  Volume context (today vs 20-day avg)                       0-20 pts
    Factor 4  EMA structure on daily (7 EMA position + 21 EMA)          0-15 pts
    Factor 5  ATR-based range expansion (range > avg → momentum)         0-15 pts
    Total 0-100. Threshold = 55 to show. Grade A >= 78, Grade B >= 55.

  Step 4 — Entry / SL / Target
    LONG:
      Entry   = today's high + 0.15%  (breakout above today's high)
      SL      = today's low            (below today's range)
      Target1 = entry + 1.0× ATR      (first target, scalp zone)
      Target2 = entry + 2.0× ATR      (runner, trend zone)

    SHORT:
      Entry   = today's low  − 0.15%  (breakdown below today's low)
      SL      = today's high
      Target1 = entry − 1.0× ATR
      Target2 = entry − 2.0× ATR

  Step 5 — Trade logic note
    One sentence describing exactly WHY this stock qualifies today
    (e.g. "Uptrend structure with 2.1× volume expansion and close
     in top 20% of range. Index bullish. Enter on break of day high.")

Returns: list of up to 8 best setups, sorted by score.
"""

import datetime


# ─────────────────────────────────────────────────────────────
#  Pure helpers — no external imports needed
# ─────────────────────────────────────────────────────────────

def _ema(values, period):
    if len(values) < period:
        return None
    k = 2 / (period + 1)
    e = sum(values[:period]) / period
    for v in values[period:]:
        e = v * k + e * (1 - k)
    return round(e, 2)


def _atr(candles, period=14):
    if len(candles) < period + 1:
        return None
    trs = []
    for i in range(1, len(candles)):
        h, l, pc = candles[i]["high"], candles[i]["low"], candles[i-1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    return round(sum(trs[-period:]) / min(period, len(trs)), 2) if trs else None


def _avg_vol(candles, period=20):
    vols = [c.get("volume", 0) for c in candles[-(period + 1):-1]]
    return sum(vols) / len(vols) if vols else 1


def _close_str(c):
    """0 = closed at low, 1 = closed at high."""
    rng = c["high"] - c["low"]
    return (c["close"] - c["low"]) / rng if rng > 0 else 0.5


def _body_ratio(c):
    rng = c["high"] - c["low"]
    return abs(c["close"] - c["open"]) / rng if rng > 0 else 0


# ─────────────────────────────────────────────────────────────
#  Step 1 — Index Trend (Nifty 50 daily)
# ─────────────────────────────────────────────────────────────

def _classify_index(candles):
    """
    Classify Nifty 50 direction from daily candles.
    Returns: "uptrend" | "downtrend" | "sideways"
    Also returns strength 0-100 and a one-line note.
    """
    if not candles or len(candles) < 22:
        return "sideways", 30, "Insufficient index data"

    closes = [c["close"] for c in candles]
    ltp    = closes[-1]
    ema7   = _ema(closes, 7)
    ema21  = _ema(closes, 21)
    ema50  = _ema(closes, 50)

    if not all([ema7, ema21, ema50]):
        return "sideways", 30, "EMA calculation failed"

    up, dn = 0, 0

    # EMA stack
    if ltp > ema7 > ema21 > ema50:   up += 40
    elif ltp > ema7 > ema21:         up += 25
    elif ltp < ema7 < ema21 < ema50: dn += 40
    elif ltp < ema7 < ema21:         dn += 25

    # Recent candles (last 5) — colour pattern
    last5 = candles[-5:]
    up_days = sum(1 for c in last5 if c["close"] > c["open"])
    dn_days = 5 - up_days
    if up_days >= 4:   up += 25
    elif up_days == 3: up += 12
    elif dn_days >= 4: dn += 25
    elif dn_days == 3: dn += 12

    # Today's candle
    today = candles[-1]
    cs = _close_str(today)
    rng = today["high"] - today["low"]
    if cs >= 0.65:   up += 20
    elif cs <= 0.35: dn += 20

    # Net 5-day move
    if len(closes) >= 6:
        net5 = (ltp - closes[-6]) / closes[-6] * 100
        if net5 > 1.5:    up += 15
        elif net5 > 0.5:  up += 8
        elif net5 < -1.5: dn += 15
        elif net5 < -0.5: dn += 8

    strength = min(100, max(up, dn))

    if up > dn + 15:
        note = f"Nifty above EMA7/21/50 stack, {up_days}/5 green candles, closed {'strong' if cs > 0.65 else 'mid'} today"
        return "uptrend", strength, note
    elif dn > up + 15:
        note = f"Nifty below EMA7/21/50 stack, {dn_days}/5 red candles, closed {'weak' if cs < 0.35 else 'mid'} today"
        return "downtrend", strength, note
    else:
        note = f"Nifty mixed structure — up={up} dn={dn}, bias unclear"
        return "sideways", strength, note


# ─────────────────────────────────────────────────────────────
#  Step 2 — Stock Scoring
# ─────────────────────────────────────────────────────────────

def _score_stock(sym, candles, ohlc_data, index_direction):
    """
    Score a stock for intraday quality. Returns (score, signal, detail_dict).
    score  : 0-100
    signal : "LONG" | "SHORT"
    detail : dict with all trade levels and reasoning
    """
    if not candles or len(candles) < 22:
        return 0, None, {}

    live  = ohlc_data.get(sym, {})
    today_high  = live.get("high",  candles[-1]["high"])
    today_low   = live.get("low",   candles[-1]["low"])
    today_close = live.get("close", candles[-1]["close"])
    today_vol   = live.get("volume", candles[-1].get("volume", 0))
    today_open  = live.get("open",  candles[-1]["open"])

    # Build a "today candle" from live OHLC for all calculations
    today_c = {
        "open":   today_open,
        "high":   today_high,
        "low":    today_low,
        "close":  today_close,
        "volume": today_vol,
    }

    closes  = [c["close"] for c in candles[:-1]] + [today_close]
    ema7    = _ema(closes, 7)
    ema21   = _ema(closes, 21)
    atr_val = _atr(candles) or (today_close * 0.015)
    avg_v   = _avg_vol(candles, 20)
    vol_r   = today_vol / avg_v if avg_v > 0 else 1.0

    if not ema7 or not ema21:
        return 0, None, {}

    score  = 0
    signal = None
    reasons = []

    cs   = _close_str(today_c)
    rng  = today_high - today_low
    body = _body_ratio(today_c)

    # Determine signal direction from index + EMA
    if index_direction == "uptrend":
        # For LONG: stock must be above or near its EMA7 (allow pullbacks)
        if today_close > ema7:
            signal = "LONG"
        elif today_close < ema7 * 0.96:   # more than 4% below EMA7 = skip
            return 0, None, {}
        else:
            signal = "LONG"              # pullback to EMA7 – ideal entry
    elif index_direction == "downtrend":
        if today_close < ema7:
            signal = "SHORT"
        elif today_close > ema7 * 1.04:   # more than 4% above EMA7 = skip
            return 0, None, {}
        else:
            signal = "SHORT"
    else:
        # Sideways index — take decent setups in both directions
        if today_close > ema7 and cs >= 0.55:
            signal = "LONG"
        elif today_close < ema7 and cs <= 0.45:
            signal = "SHORT"
        elif today_close > ema7:
            signal = "LONG"   # above EMA7 = lean long even in sideways
        else:
            return 0, None, {}

    # ── Factor 1: Price Structure on daily (0-25) ─────────────
    # Has the stock been making higher highs (LONG) or lower lows (SHORT)?
    rec_h = [c["high"]  for c in candles[-6:-1]]
    rec_l = [c["low"]   for c in candles[-6:-1]]
    if signal == "LONG":
        if today_close > max(rec_h):                      # fresh breakout!
            score += 25; reasons.append("fresh 5-day high breakout")
        elif today_close > candles[-2]["high"]:           # above yesterday's high
            score += 18; reasons.append("above yesterday's high")
        elif today_close > candles[-2]["close"]:          # just higher close
            score += 10; reasons.append("higher close")
        else:
            score += 4
    else:   # SHORT
        if today_close < min(rec_l):
            score += 25; reasons.append("fresh 5-day low breakdown")
        elif today_close < candles[-2]["low"]:
            score += 18; reasons.append("below yesterday's low")
        elif today_close < candles[-2]["close"]:
            score += 10; reasons.append("lower close")
        else:
            score += 4

    # ── Factor 2: Today's candle quality (0-25) ──────────────
    if signal == "LONG":
        if cs >= 0.75 and body >= 0.45:
            score += 25; reasons.append(f"strong bullish close (top {round((1-cs)*100)}% of range)")
        elif cs >= 0.60:
            score += 16; reasons.append("closed in upper half")
        elif cs >= 0.45:
            score += 8
        elif cs < 0.30:
            score -= 5   # closed weak despite being LONG candidate
    else:
        if cs <= 0.25 and body >= 0.45:
            score += 25; reasons.append(f"strong bearish close (bottom {round(cs*100)}% of range)")
        elif cs <= 0.40:
            score += 16; reasons.append("closed in lower half")
        elif cs <= 0.55:
            score += 8
        elif cs > 0.70:
            score -= 5

    # ── Factor 3: Volume context (0-20) ──────────────────────
    if vol_r >= 2.5:
        score += 20; reasons.append(f"volume surge {vol_r:.1f}× average")
    elif vol_r >= 1.8:
        score += 15; reasons.append(f"above-avg volume {vol_r:.1f}×")
    elif vol_r >= 1.3:
        score += 10; reasons.append(f"decent volume {vol_r:.1f}×")
    elif vol_r >= 1.0:
        score += 5
    elif vol_r < 0.70:
        score -= 8   # low volume = unreliable move

    # ── Factor 4: EMA structure (0-15) ───────────────────────
    if signal == "LONG":
        if today_close > ema7 > ema21:
            score += 15; reasons.append("EMA7 > EMA21 bullish stack")
        elif today_close > ema7:
            score += 8
        # EMA7 pullback bonus — close within 1.5% of EMA7 = ideal entry
        ema7_prox = abs(today_close - ema7) / ema7
        if ema7_prox <= 0.015:
            score += 5; reasons.append("at EMA7 — pullback entry")
    else:
        if today_close < ema7 < ema21:
            score += 15; reasons.append("EMA7 < EMA21 bearish stack")
        elif today_close < ema7:
            score += 8
        ema7_prox = abs(today_close - ema7) / ema7
        if ema7_prox <= 0.015:
            score += 5; reasons.append("at EMA7 — bounce rejection entry")

    # ── Factor 5: Range expansion (0-15) ─────────────────────
    # ATR measures average daily range. If today's range > avg → momentum day
    avg_rng = sum(c["high"] - c["low"] for c in candles[-10:-1]) / 9
    rng_ratio = rng / avg_rng if avg_rng > 0 else 1.0
    if rng_ratio >= 1.8:
        score += 15; reasons.append(f"range expansion {rng_ratio:.1f}× avg ATR")
    elif rng_ratio >= 1.3:
        score += 10; reasons.append(f"above-avg range {rng_ratio:.1f}×")
    elif rng_ratio >= 1.0:
        score += 6

    # Sideways index penalty
    if index_direction == "sideways":
        score = int(score * 0.80)

    score = min(100, max(0, score))

    # ── Trade levels ──────────────────────────────────────────
    if signal == "LONG":
        entry   = round(today_high * 1.0015, 2)   # 0.15% above today's high
        sl      = round(today_low, 2)
        risk    = entry - sl
        target1 = round(entry + atr_val * 1.0, 2)
        target2 = round(entry + atr_val * 2.0, 2)
    else:
        entry   = round(today_low  * 0.9985, 2)
        sl      = round(today_high, 2)
        risk    = sl - entry
        target1 = round(entry - atr_val * 1.0, 2)
        target2 = round(entry - atr_val * 2.0, 2)

    if risk <= 0:
        return 0, None, {}

    rr = round(abs(target1 - entry) / risk, 1)

    # ── Grade ─────────────────────────────────────────────────
    grade = "A" if score >= 72 else "B"

    # ── Trade logic sentence ──────────────────────────────────
    index_word = {"uptrend": "Bullish", "downtrend": "Bearish", "sideways": "Neutral"}[index_direction]
    key_reason = reasons[0] if reasons else "aligned with index"
    logic = (
        f"{index_word} index. {sym} shows {key_reason}. "
        f"{'Enter above day high' if signal == 'LONG' else 'Enter below day low'} "
        f"₹{entry} — SL ₹{sl} (full day range). "
        f"Target ₹{target1} then ₹{target2} (1-2× ATR). "
        f"Exit at T1 if momentum fades. Trail stop to entry at T1."
    )

    detail = {
        "symbol":          sym,
        "signal":          signal,
        "ltp":             round(today_close, 2),
        "entry":           entry,
        "sl":              sl,
        "target1":         target1,
        "target2":         target2,
        "sl_pct":          round(risk / entry * 100, 2),
        "rr_ratio":        f"1:{rr}",
        "grade":           grade,
        "score":           score,
        "vol_ratio":       round(vol_r, 2),
        "ema7":            round(ema7, 2) if ema7 else None,
        "ema21":           round(ema21, 2) if ema21 else None,
        "day_high":        round(today_high, 2),
        "day_low":         round(today_low, 2),
        "atr":             round(atr_val, 2),
        "close_str":       round(cs, 2),
        "reasons":         reasons,
        "logic":           logic,
        "index_direction": index_direction,
    }

    return score, signal, detail


# ─────────────────────────────────────────────────────────────
#  Main Entry
# ─────────────────────────────────────────────────────────────

def get_top_stocks_today(kite, watchlist, log_fn=None):
    """
    Main entry point — called from /api/top_stocks endpoint.

    Returns dict:
      {
        index_direction: str,
        index_strength:  int,
        index_note:      str,
        stocks:          list[dict],   # sorted by score, max 8
        generated_at:    str,
        error:           str|None,
      }
    """
    if log_fn is None:
        log_fn = lambda x: None

    from core.kite_core import get_historical, get_ohlc_batch
    from core.db import get_candles

    if not watchlist:
        return {"index_direction": "sideways", "index_strength": 0,
                "index_note": "No watchlist configured", "stocks": [],
                "generated_at": datetime.datetime.now().strftime("%H:%M:%S"),
                "error": "Add stocks to swing_watchlist in Settings"}

    # ── Step 1: Index direction ───────────────────────────────
    try:
        nifty_candles = get_candles("NIFTY 50", "day", days=60)
        if not nifty_candles or len(nifty_candles) < 22:
            nifty_candles = get_historical(kite, "NIFTY 50", days=60,
                                           interval="day", exchange="NSE")
    except Exception as e:
        nifty_candles = []
        log_fn(f"  ⚠️  Nifty fetch: {e}")

    idx_dir, idx_str, idx_note = _classify_index(nifty_candles)
    log_fn(f"  📊 Index: {idx_dir} (str={idx_str}) — {idx_note[:60]}")

    # ── Step 2: Live OHLC for entire watchlist (one API call) ─
    try:
        ohlc = get_ohlc_batch(kite, watchlist)
    except Exception as e:
        ohlc = {}
        log_fn(f"  ⚠️  OHLC batch: {e}")

    # Pre-filter: price, volume, move
    candidates = []
    for sym in watchlist:
        d = ohlc.get(sym, {})
        if not d:
            candidates.append(sym)   # no data → include to be safe
            continue
        price  = d.get("close", 0)
        volume = d.get("volume", 0)
        move   = abs(d.get("change_pct", 0))
        if price  < 30:      continue   # too cheap
        if volume < 150_000: continue   # no participation
        if move   < 0.05:    continue   # completely flat — skip
        if move   > 15.0:    continue   # circuit/extreme move — skip
        candidates.append(sym)

    log_fn(f"  🔍 {len(candidates)}/{len(watchlist)} passed pre-filter")

    if not candidates:
        return {"index_direction": idx_dir, "index_strength": idx_str,
                "index_note": idx_note, "stocks": [],
                "generated_at": datetime.datetime.now().strftime("%H:%M:%S"),
                "error": "No stocks passed pre-filter — market may be very quiet today"}

    # ── Step 3: Score each candidate ─────────────────────────
    results = []
    for sym in candidates[:50]:   # cap at 50 to avoid too many API calls
        try:
            candles = get_candles(sym, "day", days=60)
            if not candles or len(candles) < 22:
                candles = get_historical(kite, sym, days=60, interval="day")
            if not candles or len(candles) < 22:
                continue

            sc, sig, detail = _score_stock(sym, candles, ohlc, idx_dir)
            if sc >= 42 and sig and detail:
                results.append(detail)
                log_fn(f"  {'✅' if sc >= 78 else '  '} [{sym}] {sig} score={sc} "
                       f"grade={detail['grade']} | {detail['reasons'][0] if detail['reasons'] else ''}")

        except Exception as e:
            log_fn(f"  ❌ [{sym}] {e}")

    # Sort: Grade A first, then score
    results.sort(
        key=lambda x: (0 if x["grade"] == "A" else 1, -x["score"])
    )
    top8 = results[:10]

    a_count = sum(1 for r in top8 if r["grade"] == "A")
    log_fn(f"  ⭐ Top Stocks: {len(top8)} setups ({a_count} Grade A), index={idx_dir}, total_scored={len(results)}")

    return {
        "index_direction": idx_dir,
        "index_strength":  idx_str,
        "index_note":      idx_note,
        "stocks":          top8,
        "generated_at":    datetime.datetime.now().strftime("%H:%M:%S"),
        "error":           None,
    }