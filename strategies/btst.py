"""
TradeEdge Pro — BTST Scanner (Rewrite)
=======================================
Buy Today Sell Tomorrow — run at 3:00–3:30 PM.

Philosophy: forget RSI/MACD gating. A good BTST has three things:
  1. Strong close — price closed near the HIGH of the day (sellers didn't push back)
  2. Volume confirmation — above-average participation (institutional interest)
  3. Clean structure — stock is above key EMAs, not a broken stock

Five setups, each with a defined logic and confidence score.
No soft filters that silently kill setups.
Grade A/B from conviction score — trader decides.

Setups:
  1. Strong Trending Close   — closed top 20% of range, vol surge, above EMA21
  2. Breakout Hold            — broke resistance AND held it at close, vol surge
  3. EMA21 Bounce             — dipped to EMA21, recovered, closed above it
  4. Inside Day Expansion     — compressed inside bar yesterday, expanded today
  5. Volume Climax Reversal   — high-volume reversal day after a decline

Return dict is fully compatible with renderTC in app.js — no UI changes needed.
"""


# ─────────────────────────────────────────────────────────────
#  Helpers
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
    vols = [c.get("volume", 0) for c in candles[-(period+1):-1]]
    return sum(vols) / len(vols) if vols else 1


def _close_strength(candle):
    """Where did price close within today's range? 1.0 = top, 0.0 = bottom."""
    rng = candle["high"] - candle["low"]
    if rng <= 0:
        return 0.5
    return (candle["close"] - candle["low"]) / rng


def _body_pct(c):
    rng = c["high"] - c["low"]
    return abs(c["close"] - c["open"]) / rng if rng > 0 else 0


def _pivot_highs(candles, left=5, right=3):
    pts = []
    for i in range(left, len(candles) - right):
        h = candles[i]["high"]
        if (all(candles[i-j]["high"] <= h for j in range(1, left+1)) and
                all(candles[i+j]["high"] <= h for j in range(1, right+1))):
            pts.append(h)
    return pts


# ─────────────────────────────────────────────────────────────
#  Setup Detectors
# ─────────────────────────────────────────────────────────────

def _detect_strong_close(candles, ltp, avg_vol, atr_val, ema21, ema50):
    """
    Closed in top 20% of today's range.
    Volume above average.
    Close > EMA21 (uptrend, not a failing stock).
    Today was a positive day (close > yesterday's close).
    """
    curr  = candles[-1]
    prev  = candles[-2]
    cs    = _close_strength(curr)
    vol_r = curr.get("volume", 0) / avg_vol if avg_vol > 0 else 1.0

    if cs < 0.75:         return {}   # not in top 25% of range
    if vol_r < 1.2:       return {}   # no volume
    if curr["close"] <= prev["close"]: return {}  # not a positive day
    if not ema21 or ltp < ema21:       return {}   # below EMA21

    return {
        "setup_type":     "Strong Trending Close",
        "close_strength": round(cs, 2),
        "vol_ratio":      round(vol_r, 2),
        "base_conf":      58,
    }


def _detect_breakout_hold(candles, ltp, avg_vol, atr_val, ema21, ema50):
    """
    Stock broke above a prior pivot high today AND closed above it.
    Volume confirms the breakout.
    This is the cleanest BTST — gap-up next day on confirmed breakout.
    """
    curr  = candles[-1]
    vol_r = curr.get("volume", 0) / avg_vol if avg_vol > 0 else 1.0

    if vol_r < 1.4:
        return {}

    # Find pivot highs from the last 5-20 candles (exclude last 2)
    lookback = candles[-22:-2]
    if len(lookback) < 5:
        return {}

    pivot_highs = _pivot_highs(lookback, left=3, right=2)
    if not pivot_highs:
        return {}

    # Most recent pivot high that was broken today
    broken_level = None
    for ph in sorted(pivot_highs, reverse=True):
        if curr["low"] <= ph * 1.005 and curr["close"] > ph:
            # Price touched or slightly below the level, but closed above
            broken_level = ph
            break

    if not broken_level:
        return {}

    cs = _close_strength(curr)
    if cs < 0.50:   # must close at least mid-range after breakout
        return {}

    return {
        "setup_type":     "Breakout Hold",
        "key_level":      round(broken_level, 2),
        "close_strength": round(cs, 2),
        "vol_ratio":      round(vol_r, 2),
        "base_conf":      62,
    }


def _detect_ema21_bounce(candles, ltp, avg_vol, atr_val, ema21, ema50):
    """
    Stock dipped to or below EMA21 during the day, then recovered and closed above.
    Volume confirms buying at EMA21.
    Stock must be above EMA50 (uptrend intact).
    Classic institutional buy-the-dip setup — often gaps up next morning.
    """
    curr  = candles[-1]
    vol_r = curr.get("volume", 0) / avg_vol if avg_vol > 0 else 1.0

    if not ema21 or not ema50:    return {}
    if ltp < ema50:               return {}   # not in uptrend
    if vol_r < 1.15:              return {}

    # Low must have touched near EMA21 (within 1%)
    ema_touch = curr["low"] <= ema21 * 1.010
    if not ema_touch:
        return {}

    # But close must be back above EMA21
    if curr["close"] <= ema21:
        return {}

    cs = _close_strength(curr)
    if cs < 0.45:   # at least mid-range close
        return {}

    return {
        "setup_type":     "EMA21 Bounce",
        "key_level":      round(ema21, 2),
        "close_strength": round(cs, 2),
        "vol_ratio":      round(vol_r, 2),
        "base_conf":      60,
    }


def _detect_inside_day_expansion(candles, ltp, avg_vol, atr_val, ema21, ema50):
    """
    Yesterday was an inside day (range within day-before's range).
    Today expanded and closed above both bars' highs.
    Compression → expansion is a reliable setup.
    """
    if len(candles) < 4:
        return {}

    curr    = candles[-1]
    inside  = candles[-2]   # yesterday
    mother  = candles[-3]   # day before

    # Is yesterday truly an inside bar?
    if not (inside["high"] <= mother["high"] and inside["low"] >= mother["low"]):
        return {}

    # Today must close above the mother bar high
    if curr["close"] <= mother["high"]:
        return {}

    vol_r = curr.get("volume", 0) / avg_vol if avg_vol > 0 else 1.0
    if vol_r < 1.3:
        return {}

    if not ema21 or ltp < ema21:   # must be in structure
        return {}

    cs = _close_strength(curr)

    return {
        "setup_type":     "Inside Day Expansion",
        "key_level":      round(mother["high"], 2),
        "close_strength": round(cs, 2),
        "vol_ratio":      round(vol_r, 2),
        "base_conf":      60,
    }


def _detect_volume_climax_reversal(candles, ltp, avg_vol, atr_val, ema21, ema50):
    """
    Stock declined 3-5 days straight.
    Today: highest volume in last 10 sessions + bullish candle with strong close.
    Signals capitulation — sellers exhausted. Gap-up next morning is common.
    """
    if len(candles) < 12:
        return {}

    curr = candles[-1]

    # Must be a bullish candle with real body
    if curr["close"] <= curr["open"]:
        return {}
    if _body_pct(curr) < 0.40:
        return {}

    cs = _close_strength(curr)
    if cs < 0.55:
        return {}

    # Prior 3-5 days must have been declining
    prior = candles[-6:-1]
    declining = sum(1 for i in range(1, len(prior))
                   if prior[i]["close"] < prior[i-1]["close"])
    if declining < 2:
        return {}

    # Today's volume must be highest in last 10 days
    vol_10 = [c.get("volume", 0) for c in candles[-11:-1]]
    today_vol = curr.get("volume", 0)
    if not vol_10 or today_vol <= max(vol_10):
        return {}

    vol_r = today_vol / avg_vol if avg_vol > 0 else 1.0
    if vol_r < 1.5:
        return {}

    # Price shouldn't be too far below EMA50 (not a broken stock)
    if ema50 and ltp < ema50 * 0.88:
        return {}

    return {
        "setup_type":     "Volume Climax Reversal",
        "close_strength": round(cs, 2),
        "vol_ratio":      round(vol_r, 2),
        "declining_days": declining,
        "base_conf":      58,
    }


# ─────────────────────────────────────────────────────────────
#  Conviction Scorer
# ─────────────────────────────────────────────────────────────

def _score(setup, candles, ltp, ema21, ema50, ema200, vol_r):
    """
    Build conviction score from 0-100.
    Every factor adds points — nothing removes them except failing a hard gate.
    """
    pts = setup["base_conf"]

    cs = setup.get("close_strength", 0.5)
    if cs >= 0.90:   pts += 15
    elif cs >= 0.80: pts += 10
    elif cs >= 0.70: pts += 6
    elif cs >= 0.60: pts += 3

    if vol_r >= 3.0:   pts += 15
    elif vol_r >= 2.0: pts += 10
    elif vol_r >= 1.5: pts += 7
    elif vol_r >= 1.3: pts += 4

    # EMA stack
    if ema21 and ema50 and ltp > ema21 > ema50:  pts += 8
    elif ema21 and ltp > ema21:                   pts += 4
    if ema200 and ltp > ema200:                   pts += 5

    # Setup-specific bonus
    stype = setup.get("setup_type", "")
    if stype == "Breakout Hold":           pts += 6
    elif stype == "EMA21 Bounce":          pts += 5
    elif stype == "Inside Day Expansion":  pts += 4
    elif stype == "Volume Climax Reversal": pts += 4

    # Today was a strong day overall (range expansion vs ATR)
    curr = candles[-1]
    candle_range = curr["high"] - curr["low"]
    atr_v = _atr(candles) or (ltp * 0.015)
    if candle_range > atr_v * 1.3:   pts += 4   # range expansion day

    # Accumulation: more up-volume than down-volume last 10 days
    recent = candles[-10:]
    up_vol   = sum(c.get("volume", 0) for c in recent if c["close"] > c["open"])
    down_vol = sum(c.get("volume", 0) for c in recent if c["close"] < c["open"])
    total    = up_vol + down_vol
    if total > 0 and up_vol / total >= 0.62:
        pts += 5

    return min(100, pts)


# ─────────────────────────────────────────────────────────────
#  Main BTST Entry Point
# ─────────────────────────────────────────────────────────────

def btst_signal(symbol: str, candles_daily: list,
                candles_hourly: list = None) -> dict:
    """
    Run all 5 BTST detectors. Return best setup or {} if nothing found.

    Compatible return dict for renderTC:
      symbol, type, pattern, signal, ltp, entry, sl, target1, target2,
      sl_pct, rr_ratio, rr_num, holding, confidence, vol_surge, vol_ratio, note
    """
    if not candles_daily or len(candles_daily) < 30:
        return {}

    curr    = candles_daily[-1]
    ltp     = curr["close"]
    atr_val = _atr(candles_daily) or (ltp * 0.015)
    avg_vol = _avg_vol(candles_daily, 20)

    closes  = [c["close"] for c in candles_daily]
    ema21   = _ema(closes, 21)
    ema50   = _ema(closes, 50)
    ema200  = _ema(closes, 200) if len(closes) >= 200 else None

    vol_r   = curr.get("volume", 0) / avg_vol if avg_vol > 0 else 1.0

    # Hard gate: stock must have some price and volume
    if ltp < 50:
        return {}
    if vol_r < 0.5:   # volume collapsed — avoid
        return {}

    # Run all detectors
    setups = []
    for detector in [
        _detect_strong_close,
        _detect_breakout_hold,
        _detect_ema21_bounce,
        _detect_inside_day_expansion,
        _detect_volume_climax_reversal,
    ]:
        try:
            result = detector(candles_daily, ltp, avg_vol, atr_val, ema21, ema50)
            if result:
                result["confidence"] = _score(result, candles_daily, ltp,
                                               ema21, ema50, ema200, vol_r)
                setups.append(result)
        except Exception:
            pass

    if not setups:
        return {}

    # Pick highest conviction setup
    best = max(setups, key=lambda x: x["confidence"])

    if best["confidence"] < 58:   # floor — don't show low-quality setups
        return {}

    grade = "A" if best["confidence"] >= 76 else "B"

    # Levels
    sl      = round(curr["low"] - atr_val * 0.25, 2)
    risk    = ltp - sl
    target1 = round(ltp * 1.018, 2)   # 1.8% gap target
    target2 = round(ltp * 1.035, 2)   # 3.5% extended target
    rr_num  = round((target1 - ltp) / risk, 1) if risk > 0 else 0

    # Note
    cs_pct  = round(best.get("close_strength", 0.5) * 100, 0)
    kl      = best.get("key_level")
    kl_str  = f" Level: ₹{kl}." if kl else ""
    nifty_note = ""

    note = (f"{best['setup_type']}: closed in top {100-int(cs_pct)}% of day's range "
            f"({int(cs_pct)}th percentile). "
            f"Volume {round(vol_r,1)}× avg.{kl_str} "
            f"SL today's low ₹{sl}. Target gap-up open ₹{target1}.")

    return {
        "symbol":      symbol,
        "type":        "BTST",
        "pattern":     best["setup_type"],
        "signal":      "LONG",
        "ltp":         round(ltp, 2),
        "entry":       round(ltp, 2),
        "sl":          sl,
        "target1":     target1,
        "target2":     target2,
        "sl_pct":      round(risk / ltp * 100, 2) if ltp > 0 else 0,
        "rr_ratio":    f"1:{rr_num}",
        "rr_num":      rr_num,
        "holding":     "Overnight — sell at open or trail",
        "confidence":  best["confidence"],
        "grade":       grade,
        "vol_surge":   vol_r >= 1.5,
        "vol_ratio":   round(vol_r, 2),
        "close_strength": best.get("close_strength", 0.5),
        "ema21":       round(ema21, 2) if ema21 else None,
        "ema50":       round(ema50, 2) if ema50 else None,
        "all_setups":  [s["setup_type"] for s in setups],
        "note":        note,
    }