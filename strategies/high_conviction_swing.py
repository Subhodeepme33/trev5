"""
TradeEdge Pro — High Conviction Swing Scanner
==============================================
Philosophy: Find stocks with their OWN story.
These move because institutions are buying them — not because Nifty went up.
They hold up or go up when Nifty is flat or falling.

No index-direction filter. Conviction comes from the stock's own price + volume behaviour.

Seven setups, ranked by conviction:

  1. VCP            — Volatility Contraction Pattern (Minervini)
  2. Stage 2        — Weinstein stage analysis pullback
  3. RS Breakout    — 52-week high with volume
  4. Pocket Pivot   — O'Neil / Kacher up-volume beats max down-day vol
  5. Tight Coil     — ATR compression + volume buildup + expansion
  6. EMA Pullback   — RS leader dips to EMA21, low-vol pullback
  7. Sector Rotation— stock rising while Nifty flat/falling

Conviction scoring (0-100) — not a filter, determines grade:
  RS vs Nifty:      0-25 pts
  Accumulation:     0-25 pts
  Price structure:  0-20 pts (EMA stack)
  Volume quality:   0-20 pts (setup candle)
  Stage proximity:  0-10 pts (% of 52W range)
"""

import datetime


# ─────────────────────────────────────────────────────────────
#  Utilities
# ─────────────────────────────────────────────────────────────

def _ema(values, period):
    if len(values) < period:
        return None
    k = 2 / (period + 1)
    e = sum(values[:period]) / period
    for v in values[period:]:
        e = v * k + e * (1 - k)
    return round(e, 2)


def _sma(values, period):
    if len(values) < period:
        return None
    return round(sum(values[-period:]) / period, 2)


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


def _body_pct(c):
    rng = c["high"] - c["low"]
    return abs(c["close"] - c["open"]) / rng if rng > 0 else 0


def _is_bull(c):
    return c["close"] > c["open"] and _body_pct(c) >= 0.35


def _is_bear(c):
    return c["close"] < c["open"] and _body_pct(c) >= 0.35


def _rr(risk, reward):
    if risk <= 0:
        return "—"
    return f"1:{round(reward / risk, 1)}"


def _pivot_highs(candles, left=5, right=3):
    pts = []
    for i in range(left, len(candles) - right):
        h = candles[i]["high"]
        if (all(candles[i-j]["high"] <= h for j in range(1, left+1)) and
                all(candles[i+j]["high"] <= h for j in range(1, right+1))):
            pts.append({"price": h, "index": i})
    return pts


def _pivot_lows(candles, left=5, right=3):
    pts = []
    for i in range(left, len(candles) - right):
        l = candles[i]["low"]
        if (all(candles[i-j]["low"] >= l for j in range(1, left+1)) and
                all(candles[i+j]["low"] >= l for j in range(1, right+1))):
            pts.append({"price": l, "index": i})
    return pts


# ─────────────────────────────────────────────────────────────
#  Core Metrics
# ─────────────────────────────────────────────────────────────

def _relative_strength(stock_candles, nifty_candles, period=20) -> dict:
    if len(stock_candles) < period + 1 or len(nifty_candles) < period + 1:
        return {"rs_pct": 0, "strong": False, "positive": False,
                "stock_ret": 0, "nifty_ret": 0, "nifty_bearish": False}

    stock_ret = (stock_candles[-1]["close"] - stock_candles[-period-1]["close"]) \
                / stock_candles[-period-1]["close"] * 100
    nifty_ret = (nifty_candles[-1]["close"] - nifty_candles[-period-1]["close"]) \
                / nifty_candles[-period-1]["close"] * 100
    rs_pct = round(stock_ret - nifty_ret, 2)

    return {
        "rs_pct":        rs_pct,
        "strong":        rs_pct >= 7.0,
        "positive":      rs_pct >= 2.0,
        "neutral":       -2.0 <= rs_pct < 2.0,
        "stock_ret":     round(stock_ret, 2),
        "nifty_ret":     round(nifty_ret, 2),
        "nifty_bearish": nifty_ret < -1.5,
    }


def _accumulation_score(candles, period=15) -> dict:
    recent   = candles[-period:]
    up_vol   = sum(c.get("volume", 0) for c in recent if _is_bull(c))
    down_vol = sum(c.get("volume", 0) for c in recent if _is_bear(c))
    total    = up_vol + down_vol
    ratio    = round(up_vol / total, 3) if total > 0 else 0.5

    if len(recent) >= 10:
        half     = len(recent) // 2
        first_avg = sum(c.get("volume", 0) for c in recent[:half]) / half
        last_avg  = sum(c.get("volume", 0) for c in recent[half:]) / max(len(recent) - half, 1)
        vol_contracting = last_avg < first_avg * 0.80
        vol_building    = last_avg > first_avg * 1.10
    else:
        vol_contracting = False
        vol_building    = False

    return {
        "ratio":           ratio,
        "strong":          ratio >= 0.60,
        "vol_contracting": vol_contracting,
        "vol_building":    vol_building,
    }


def _conviction_score(ltp, atr_val, rs_info, accum, vol_ratio, closes, w52_high) -> int:
    """
    Unified 0-100 conviction score. Scoring, not filtering.
    RS:        0-25 | Accum: 0-25 | Structure: 0-20 | Volume: 0-20 | Stage: 0-10
    """
    pts = 0

    rs = rs_info.get("rs_pct", 0)
    if rs >= 12:   pts += 25
    elif rs >= 7:  pts += 18
    elif rs >= 3:  pts += 12
    elif rs >= 0:  pts += 6
    elif rs >= -3: pts += 2

    ratio = accum.get("ratio", 0.5)
    if ratio >= 0.72:   pts += 25
    elif ratio >= 0.65: pts += 18
    elif ratio >= 0.58: pts += 12
    elif ratio >= 0.50: pts += 6

    ema50  = _ema(closes, 50)
    ema150 = _ema(closes, 150) if len(closes) >= 150 else None
    ema200 = _ema(closes, 200) if len(closes) >= 200 else None
    if ema50  and ltp > ema50:  pts += 8
    if ema150 and ltp > ema150: pts += 6
    if ema200 and ltp > ema200: pts += 6

    if vol_ratio >= 3.0:   pts += 20
    elif vol_ratio >= 2.0: pts += 15
    elif vol_ratio >= 1.5: pts += 10
    elif vol_ratio >= 1.2: pts += 5

    if w52_high:
        pct = ltp / w52_high
        if pct >= 0.97:   pts += 10
        elif pct >= 0.90: pts += 6
        elif pct >= 0.75: pts += 2

    return min(100, pts)


# ─────────────────────────────────────────────────────────────
#  Setup 1 — VCP (Volatility Contraction Pattern)
# ─────────────────────────────────────────────────────────────

def detect_vcp(candles, atr_val, rs_info, accum) -> dict:
    """
    Minervini's VCP: series of contracting pullbacks after a base move.
    C1_depth > C2_depth (each correction gets shallower).
    Volume drying up in final coil. Price at pivot = breakout setup.
    """
    if len(candles) < 60:
        return {}

    ltp      = candles[-1]["close"]
    curr     = candles[-1]
    closes   = [c["close"] for c in candles]
    avg_vol  = _avg_vol(candles, 30)
    vol_ratio = curr.get("volume", 0) / avg_vol if avg_vol > 0 else 1.0

    pl = _pivot_lows(candles[-60:], left=4, right=2)
    ph = _pivot_highs(candles[-60:], left=4, right=2)

    if len(pl) < 3 or len(ph) < 2:
        return {}

    recent_lows = pl[-3:]
    low1 = recent_lows[0]["price"]
    low2 = recent_lows[1]["price"]
    low3 = recent_lows[2]["price"]

    if not (low3 > low2 > low1):
        return {}

    peak1_list = [p["price"] for p in ph
                  if recent_lows[0]["index"] < p["index"] < recent_lows[1]["index"]]
    peak2_list = [p["price"] for p in ph
                  if recent_lows[1]["index"] < p["index"] < recent_lows[2]["index"]]

    if not peak1_list or not peak2_list:
        return {}

    peak1 = max(peak1_list)
    peak2 = max(peak2_list)

    c1_depth = (peak1 - low2) / peak1 * 100
    c2_depth = (peak2 - low3) / peak2 * 100

    if c1_depth <= 0 or c2_depth <= 0:
        return {}
    if c2_depth >= c1_depth * 0.85:
        return {}

    # Price must be near the pivot (within 3%)
    pivot = peak2
    dist_to_pivot = (pivot - ltp) / pivot * 100
    if dist_to_pivot > 3.0 or dist_to_pivot < -0.5:
        return {}

    # Volume drying up in last coil (last 8 candles)
    coil_vols = [c.get("volume", 0) for c in candles[-9:-1]]
    if len(coil_vols) >= 6:
        first_avg = sum(coil_vols[:3]) / 3
        last_avg  = sum(coil_vols[-3:]) / 3
        vol_drying = last_avg < first_avg * 0.85
    else:
        vol_drying = accum.get("vol_contracting", False)

    # Must be in upper half of 52W range
    year_candles = candles[-252:] if len(candles) >= 252 else candles
    w52_high = max(c["high"] for c in year_candles)
    w52_low  = min(c["low"]  for c in year_candles)
    range_pos = (ltp - w52_low) / (w52_high - w52_low) if (w52_high - w52_low) > 0 else 0
    if range_pos < 0.45:
        return {}

    score = _conviction_score(ltp, atr_val, rs_info, accum, vol_ratio, closes, w52_high)
    if vol_drying:
        score = min(100, score + 12)
    if c2_depth < c1_depth * 0.50:
        score = min(100, score + 8)

    if score < 48:
        return {}

    grade = "A" if (score >= 72 and vol_drying and c2_depth < c1_depth * 0.70) else "B"

    entry = round(pivot * 1.002, 2)
    sl    = round(low3 - atr_val * 0.25, 2)
    risk  = entry - sl
    if risk <= 0:
        return {}

    base_h = pivot - low3
    t1 = round(entry + base_h * 1.0, 2)
    t2 = round(entry + base_h * 2.0, 2)

    nifty_note = ""
    if rs_info.get("nifty_bearish"):
        nifty_note = (f" Nifty down {abs(rs_info['nifty_ret']):.1f}% "
                      f"but stock {rs_info['stock_ret']:+.1f}% — own momentum.")

    return {
        "setup":        "VCP",
        "signal":       "LONG",
        "grade":        grade,
        "confidence":   score,
        "entry":        entry,
        "sl":           sl,
        "target1":      t1,
        "target2":      t2,
        "rr":           _rr(risk, t1 - entry),
        "rr_num":       round((t1 - entry) / risk, 1),
        "key_level":    round(pivot, 2),
        "level_type":   "VCP Pivot",
        "vol_ratio":    round(vol_ratio, 2),
        "rs_pct":       rs_info.get("rs_pct", 0),
        "holding_days": "10–25 days",
        "w52_high":     round(w52_high, 2),
        "note": (
            f"VCP: C1 depth {round(c1_depth,1)}% → C2 depth {round(c2_depth,1)}% "
            f"(contracting {round((1-c2_depth/c1_depth)*100,0):.0f}%). "
            f"{'Volume drying up ✓. ' if vol_drying else ''}"
            f"Pivot at ₹{round(pivot,2)}, SL below swing low ₹{sl}. "
            f"Accum {round(accum.get('ratio',0)*100,0):.0f}% up-vol. "
            f"RS {rs_info['rs_pct']:+.1f}%."
            + nifty_note
        ),
    }


# ─────────────────────────────────────────────────────────────
#  Setup 2 — Stage 2 Pullback (Weinstein)
# ─────────────────────────────────────────────────────────────

def detect_stage2_pullback(candles, atr_val, rs_info, accum) -> dict:
    """
    Stock confirmed in Stage 2: above 150 SMA, 150 > 200, near highs.
    Pulls back to EMA21 on low volume — clean dip, no distribution.
    Reversal candle today = entry.
    """
    if len(candles) < 200:
        return {}

    ltp    = candles[-1]["close"]
    curr   = candles[-1]
    prev   = candles[-2]
    closes = [c["close"] for c in candles]

    ema21  = _ema(closes, 21)
    ema50  = _ema(closes, 50)
    sma150 = _sma(closes, 150)
    sma200 = _sma(closes, 200)

    if not all([ema21, ema50, sma150, sma200]):
        return {}

    if ltp <= sma150:
        return {}
    if sma150 <= sma200 * 0.98:
        return {}

    year_candles = candles[-252:]
    w52_high = max(c["high"] for c in year_candles)
    if (w52_high - ltp) / w52_high > 0.25:
        return {}

    # Pullback: price declining toward EMA21
    pullback_candles = candles[-8:-1]
    declining_days   = sum(1 for i in range(1, len(pullback_candles))
                          if pullback_candles[i]["close"] < pullback_candles[i-1]["close"])
    if declining_days < 2:
        return {}

    if abs(ltp - ema21) / ltp > 0.015:
        return {}

    # Low-vol pullback
    pullback_vols  = [c.get("volume", 0) for c in pullback_candles]
    prior_avg      = _avg_vol(candles, 30)
    pullback_avg   = sum(pullback_vols) / len(pullback_vols) if pullback_vols else prior_avg
    low_vol        = pullback_avg < prior_avg * 0.82

    # Reversal candle today
    is_reversal = (_is_bull(curr) or
                   (curr["close"] > curr["open"]) or
                   (curr["high"] > prev["high"] and curr["close"] > prev["close"]))
    if not is_reversal:
        return {}

    avg_vol   = _avg_vol(candles, 20)
    vol_ratio = curr.get("volume", 0) / avg_vol if avg_vol > 0 else 1.0

    score = _conviction_score(ltp, atr_val, rs_info, accum, vol_ratio, closes, w52_high)
    if low_vol:
        score = min(100, score + 10)

    if score < 48:
        return {}

    grade = "A" if (score >= 70 and low_vol) else "B"

    pullback_low = min(c["low"] for c in pullback_candles)
    sl   = round(min(pullback_low, ema21) - atr_val * 0.3, 2)
    risk = ltp - sl
    if risk <= 0:
        return {}

    ph = _pivot_highs(candles[-60:])
    above_highs = [p["price"] for p in ph if p["price"] > ltp]
    t1 = round(min(above_highs) if above_highs else ltp + risk * 2.5, 2)
    t2 = round(t1 + risk * 1.5, 2)

    return {
        "setup":        "Stage 2 Pullback",
        "signal":       "LONG",
        "grade":        grade,
        "confidence":   score,
        "entry":        round(ltp * 1.001, 2),
        "sl":           sl,
        "target1":      t1,
        "target2":      t2,
        "rr":           _rr(risk, t1 - ltp),
        "rr_num":       round((t1 - ltp) / risk, 1),
        "key_level":    round(ema21, 2),
        "level_type":   "EMA 21 (Stage 2)",
        "vol_ratio":    round(vol_ratio, 2),
        "rs_pct":       rs_info.get("rs_pct", 0),
        "holding_days": "8–20 days",
        "w52_high":     round(w52_high, 2),
        "note": (
            f"Stage 2: above 150SMA ₹{round(sma150,2)} > 200SMA ₹{round(sma200,2)}. "
            f"Pulled back {declining_days}d to EMA21 ₹{round(ema21,2)} "
            f"{'on low volume — no distribution. ' if low_vol else ''}. "
            f"Reversal today. RS {rs_info['rs_pct']:+.1f}%, "
            f"within {round((w52_high-ltp)/w52_high*100,1)}% of 52W high."
        ),
    }


# ─────────────────────────────────────────────────────────────
#  Setup 3 — RS Breakout (52W High)
# ─────────────────────────────────────────────────────────────

def detect_rs_breakout(candles, atr_val, rs_info, accum) -> dict:
    if len(candles) < 60:
        return {}

    ltp      = candles[-1]["close"]
    curr     = candles[-1]
    closes   = [c["close"] for c in candles]
    avg_vol  = _avg_vol(candles, 20)
    vol_ratio = curr.get("volume", 0) / avg_vol if avg_vol > 0 else 1.0

    year_candles = candles[-252:] if len(candles) >= 252 else candles
    w52_high = max(c["high"] for c in year_candles[:-1])
    w52_low  = min(c["low"]  for c in year_candles)

    if ltp < w52_high * 0.99:
        return {}
    if vol_ratio < 1.25:
        return {}

    breaking  = ltp > w52_high * 1.001
    base_low  = min(c["low"] for c in candles[-20:-1])

    score = _conviction_score(ltp, atr_val, rs_info, accum, vol_ratio, closes, w52_high)
    if breaking:
        score = min(100, score + 8)

    if score < 48:
        return {}

    grade = "A" if (score >= 74 and breaking and vol_ratio >= 1.8) else "B"

    entry     = round(w52_high * 1.002, 2)
    sl        = round(base_low - atr_val * 0.3, 2)
    risk      = entry - sl
    if risk <= 0:
        return {}

    base_h = w52_high - base_low
    t1 = round(entry + base_h * 0.75, 2)
    t2 = round(entry + base_h * 1.50, 2)

    nifty_note = ""
    if rs_info.get("nifty_bearish"):
        nifty_note = (f" Nifty down {abs(rs_info['nifty_ret']):.1f}% — "
                      f"stock at 52W highs anyway. Pure institutional buying.")

    return {
        "setup":        "RS Breakout",
        "signal":       "LONG",
        "grade":        grade,
        "confidence":   score,
        "entry":        entry,
        "sl":           sl,
        "target1":      t1,
        "target2":      t2,
        "rr":           _rr(risk, t1 - entry),
        "rr_num":       round((t1 - entry) / risk, 1),
        "key_level":    round(w52_high, 2),
        "level_type":   "52-Week High",
        "vol_ratio":    round(vol_ratio, 2),
        "rs_pct":       rs_info.get("rs_pct", 0),
        "holding_days": "10–20 days",
        "w52_high":     round(w52_high, 2),
        "note": (
            f"{'Breaking above' if breaking else 'At'} 52W high ₹{round(w52_high,2)} "
            f"with {round(vol_ratio,1)}× avg volume. "
            f"Base low ₹{round(base_low,2)}, measured move to ₹{t1}. "
            f"RS {rs_info['rs_pct']:+.1f}%."
            + nifty_note
        ),
    }


# ─────────────────────────────────────────────────────────────
#  Setup 4 — Pocket Pivot (O'Neil / Kacher)
# ─────────────────────────────────────────────────────────────

def detect_pocket_pivot(candles, atr_val, rs_info, accum) -> dict:
    if len(candles) < 30:
        return {}

    curr     = candles[-1]
    ltp      = curr["close"]
    curr_vol = curr.get("volume", 0)
    closes   = [c["close"] for c in candles]

    if not _is_bull(curr) or _body_pct(curr) < 0.25:
        return {}

    prior_10  = candles[-11:-1]
    down_vols = [c.get("volume", 0) for c in prior_10 if _is_bear(c)]
    if not down_vols:
        return {}

    max_down_vol = max(down_vols)
    if curr_vol <= max_down_vol:
        return {}

    ema50 = _ema(closes, 50)
    ema21 = _ema(closes, 21)
    if not ema50 or ltp < ema50:
        return {}

    year_candles = candles[-252:] if len(candles) >= 252 else candles
    w52_high = max(c["high"] for c in year_candles)
    if (w52_high - ltp) / w52_high > 0.18:
        return {}

    avg_vol   = _avg_vol(candles, 20)
    vol_ratio = curr_vol / max_down_vol

    score = _conviction_score(ltp, atr_val, rs_info, accum,
                               curr_vol / avg_vol if avg_vol > 0 else 1.0, closes, w52_high)

    if score < 48:
        return {}

    grade = "A" if (score >= 72 and vol_ratio >= 1.5) else "B"

    sl   = round(ltp * 0.93, 2)
    risk = ltp - sl
    t1   = round(ltp * 1.15, 2)
    t2   = round(ltp * 1.22, 2)

    return {
        "setup":        "Pocket Pivot",
        "signal":       "LONG",
        "grade":        grade,
        "confidence":   score,
        "entry":        round(ltp, 2),
        "sl":           sl,
        "target1":      t1,
        "target2":      t2,
        "rr":           _rr(risk, t1 - ltp),
        "rr_num":       round((t1 - ltp) / risk, 1),
        "key_level":    round(ema21 or ltp, 2),
        "level_type":   "Pocket Pivot",
        "vol_ratio":    round(vol_ratio, 2),
        "rs_pct":       rs_info.get("rs_pct", 0),
        "holding_days": "10–20 days",
        "w52_high":     round(w52_high, 2),
        "note": (
            f"Pocket Pivot: up-vol {int(curr_vol/1e5):.0f}L beats max down-day "
            f"vol {int(max_down_vol/1e5):.0f}L by {round(vol_ratio,1)}×. "
            f"Above EMA50 ₹{round(ema50,2)}, within "
            f"{round((w52_high-ltp)/w52_high*100,1)}% of 52W high. "
            f"7% SL at ₹{sl}. RS {rs_info['rs_pct']:+.1f}%."
        ),
    }


# ─────────────────────────────────────────────────────────────
#  Setup 5 — Tight Coil Breakout
# ─────────────────────────────────────────────────────────────

def detect_tight_coil(candles, atr_val, rs_info, accum) -> dict:
    if len(candles) < 35:
        return {}

    curr     = candles[-1]
    ltp      = curr["close"]
    closes   = [c["close"] for c in candles]
    avg_vol  = _avg_vol(candles, 30)
    vol_ratio = curr.get("volume", 0) / avg_vol if avg_vol > 0 else 1.0

    year_candles = candles[-252:] if len(candles) >= 252 else candles
    w52_high = max(c["high"] for c in year_candles)

    best_coil = {}
    for coil_len in range(8, 21, 2):
        coil_candles = candles[-(coil_len+1):-1]
        if len(coil_candles) < coil_len:
            continue

        coil_high = max(c["high"]  for c in coil_candles)
        coil_low  = min(c["low"]   for c in coil_candles)
        coil_span = coil_high - coil_low
        coil_mid  = (coil_high + coil_low) / 2

        if coil_span / coil_mid > 0.040:
            continue

        coil_avg_range = sum(c["high"] - c["low"] for c in coil_candles) / len(coil_candles)
        compression    = coil_avg_range / atr_val if atr_val > 0 else 1.0
        if compression > 0.65:
            continue

        coil_vols = [c.get("volume", 0) for c in coil_candles]
        fh_avg = sum(coil_vols[:len(coil_vols)//2]) / max(len(coil_vols)//2, 1)
        sh_avg = sum(coil_vols[len(coil_vols)//2:]) / max(len(coil_vols) - len(coil_vols)//2, 1)
        vol_building = sh_avg > fh_avg * 1.05

        if not vol_building and not accum.get("strong"):
            continue
        if ltp <= coil_high * 1.001:
            continue
        if vol_ratio < 1.35:
            continue

        if not best_coil or compression < best_coil.get("compression", 1):
            best_coil = {
                "coil_len":   coil_len,
                "coil_high":  coil_high,
                "coil_low":   coil_low,
                "coil_span":  coil_span,
                "coil_mid":   coil_mid,
                "compression": compression,
                "vol_building": vol_building,
            }

    if not best_coil:
        return {}

    score = _conviction_score(ltp, atr_val, rs_info, accum, vol_ratio, closes, w52_high)
    if best_coil["vol_building"]:
        score = min(100, score + 8)
    if best_coil["compression"] < 0.40:
        score = min(100, score + 7)

    if score < 48:
        return {}

    grade = "A" if (score >= 70 and vol_ratio >= 2.0 and best_coil["compression"] < 0.45) else "B"

    entry = round(best_coil["coil_high"] * 1.002, 2)
    sl    = round(best_coil["coil_low"] - atr_val * 0.2, 2)
    risk  = entry - sl
    if risk <= 0:
        return {}

    t1 = round(entry + best_coil["coil_span"] * 1.5, 2)
    t2 = round(entry + best_coil["coil_span"] * 2.5, 2)

    return {
        "setup":        "Tight Coil Breakout",
        "signal":       "LONG",
        "grade":        grade,
        "confidence":   score,
        "entry":        entry,
        "sl":           sl,
        "target1":      t1,
        "target2":      t2,
        "rr":           _rr(risk, t1 - entry),
        "rr_num":       round((t1 - entry) / risk, 1),
        "key_level":    round(best_coil["coil_high"], 2),
        "level_type":   f"{best_coil['coil_len']}-Day Coil",
        "vol_ratio":    round(vol_ratio, 2),
        "rs_pct":       rs_info.get("rs_pct", 0),
        "holding_days": "5–15 days",
        "w52_high":     round(w52_high, 2),
        "note": (
            f"{best_coil['coil_len']}-day coil "
            f"₹{round(best_coil['coil_low'],2)}–₹{round(best_coil['coil_high'],2)} "
            f"(span {round(best_coil['coil_span']/best_coil['coil_mid']*100,1)}%). "
            f"ATR compressed to {round(best_coil['compression']*100,0):.0f}% of normal. "
            f"{'Volume building inside — accumulation. ' if best_coil['vol_building'] else ''}"
            f"Breakout with {round(vol_ratio,1)}× vol. SL ₹{sl}."
        ),
    }


# ─────────────────────────────────────────────────────────────
#  Setup 6 — EMA21 Pullback (RS Leaders)
# ─────────────────────────────────────────────────────────────

def detect_ema_pullback_hc(candles, atr_val, rs_info, accum) -> dict:
    """
    RS leader dips to EMA21 on low volume. Reversal candle = entry.
    Only fires when RS is positive — this is the dip-buy on a genuine winner.
    """
    if len(candles) < 55:
        return {}
    if rs_info.get("rs_pct", 0) < 1.0:
        return {}

    ltp    = candles[-1]["close"]
    curr   = candles[-1]
    closes = [c["close"] for c in candles]

    ema21 = _ema(closes, 21)
    ema50 = _ema(closes, 50)
    if not ema21 or not ema50 or ltp < ema50:
        return {}

    if abs(ltp - ema21) / ltp > 0.012:
        return {}

    pullback_days = sum(1 for i in range(1, 5)
                       if len(candles) > i and
                       candles[-i]["close"] < candles[-i-1]["close"])
    if pullback_days < 2:
        return {}

    pullback_vols = [c.get("volume", 0) for c in candles[-5:-1]]
    avg_vol       = _avg_vol(candles, 20)
    pullback_avg  = sum(pullback_vols) / len(pullback_vols) if pullback_vols else avg_vol
    low_vol       = pullback_avg < avg_vol * 0.85

    if not (_is_bull(curr) or curr["close"] > curr["open"]):
        return {}

    vol_ratio    = curr.get("volume", 0) / avg_vol if avg_vol > 0 else 1.0
    year_candles = candles[-252:] if len(candles) >= 252 else candles
    w52_high     = max(c["high"] for c in year_candles)

    score = _conviction_score(ltp, atr_val, rs_info, accum, vol_ratio, closes, w52_high)
    if low_vol:
        score = min(100, score + 8)

    if score < 50:
        return {}

    grade = "A" if (score >= 70 and low_vol and rs_info.get("strong")) else "B"

    sl   = round(ema21 - atr_val * 0.5, 2)
    risk = ltp - sl
    if risk <= 0:
        return {}

    ph = _pivot_highs(candles[-60:])
    above_highs = [p["price"] for p in ph if p["price"] > ltp]
    t1 = round(min(above_highs) if above_highs else ltp + risk * 2.5, 2)
    t2 = round(t1 + risk * 1.5, 2)

    return {
        "setup":        "RS Leader Pullback",
        "signal":       "LONG",
        "grade":        grade,
        "confidence":   score,
        "entry":        round(ltp * 1.001, 2),
        "sl":           sl,
        "target1":      t1,
        "target2":      t2,
        "rr":           _rr(risk, t1 - ltp),
        "rr_num":       round((t1 - ltp) / risk, 1),
        "key_level":    round(ema21, 2),
        "level_type":   "EMA 21",
        "vol_ratio":    round(vol_ratio, 2),
        "rs_pct":       rs_info.get("rs_pct", 0),
        "holding_days": "5–15 days",
        "w52_high":     round(w52_high, 2),
        "note": (
            f"RS leader ({rs_info['rs_pct']:+.1f}% vs Nifty) at EMA21 ₹{round(ema21,2)}. "
            f"{'Low-vol pullback — no distribution. ' if low_vol else ''}"
            f"Above EMA50 ₹{round(ema50,2)}, trend intact. SL ₹{sl}."
        ),
    }


# ─────────────────────────────────────────────────────────────
#  Setup 7 — Sector Rotation
# ─────────────────────────────────────────────────────────────

def detect_sector_rotation(candles, atr_val, rs_info, accum) -> dict:
    """
    RS > +5%, making higher lows, strong accumulation.
    Capital rotating into this stock regardless of what Nifty does.
    """
    if len(candles) < 30:
        return {}
    if rs_info.get("rs_pct", 0) < 5.0:
        return {}
    if accum.get("ratio", 0) < 0.52:
        return {}

    ltp    = candles[-1]["close"]
    closes = [c["close"] for c in candles]

    recent_lows = [c["low"] for c in candles[-6:]]
    hl_count    = sum(1 for i in range(1, len(recent_lows))
                     if recent_lows[i] > recent_lows[i-1])
    if hl_count < 3:
        return {}

    year_candles = candles[-252:] if len(candles) >= 252 else candles
    w52_high  = max(c["high"] for c in year_candles)
    avg_vol   = _avg_vol(candles, 20)
    vol_ratio = candles[-1].get("volume", 0) / avg_vol if avg_vol > 0 else 1.0

    score = _conviction_score(ltp, atr_val, rs_info, accum, vol_ratio, closes, w52_high)
    if rs_info.get("nifty_bearish"):
        score = min(100, score + 12)

    if score < 50:
        return {}

    grade = "A" if (score >= 72 and rs_info.get("strong") and accum.get("strong")) else "B"

    sl   = round(min(c["low"] for c in candles[-10:]) - atr_val * 0.5, 2)
    risk = ltp - sl
    if risk <= 0:
        return {}

    t1 = round(ltp + risk * 2.0, 2)
    t2 = round(ltp + risk * 3.5, 2)

    nifty_note = (f"Nifty {rs_info['nifty_ret']:+.1f}% vs this stock "
                  f"{rs_info['stock_ret']:+.1f}% (RS {rs_info['rs_pct']:+.1f}%). ")

    return {
        "setup":        "Sector Rotation",
        "signal":       "LONG",
        "grade":        grade,
        "confidence":   score,
        "entry":        round(ltp, 2),
        "sl":           sl,
        "target1":      t1,
        "target2":      t2,
        "rr":           _rr(risk, t1 - ltp),
        "rr_num":       round((t1 - ltp) / risk, 1),
        "key_level":    round(min(c["low"] for c in candles[-10:]), 2),
        "level_type":   "10-Day Support",
        "vol_ratio":    round(vol_ratio, 2),
        "rs_pct":       rs_info.get("rs_pct", 0),
        "holding_days": "10–25 days",
        "w52_high":     round(w52_high, 2),
        "note": (
            f"{nifty_note}"
            f"Higher lows ({hl_count}/5 candles). "
            f"Accum {round(accum.get('ratio',0)*100,0):.0f}% up-vol. "
            f"Capital rotating in — follow the money. SL ₹{sl}."
        ),
    }


# ─────────────────────────────────────────────────────────────
#  Main Entry Point
# ─────────────────────────────────────────────────────────────

def scan_high_conviction(symbol: str, candles_daily: list,
                          nifty_candles: list, config: dict) -> dict | None:
    """
    Run all 7 high-conviction detectors.
    No Nifty direction gate. No sector filter. No knockout chains.
    Conviction comes from the stock's own price + volume behaviour.
    """
    if len(candles_daily) < 55:
        return None

    atr_val  = _atr(candles_daily) or (candles_daily[-1]["close"] * 0.015)
    rs_info  = _relative_strength(candles_daily, nifty_candles, period=20)
    accum    = _accumulation_score(candles_daily, period=15)
    capital  = config.get("CAPITAL", 100000)
    max_risk = config.get("MAX_RISK_PER_TRADE", 0.02)

    setups = []
    for detector in [
        detect_vcp,
        detect_stage2_pullback,
        detect_rs_breakout,
        detect_pocket_pivot,
        detect_tight_coil,
        detect_ema_pullback_hc,
        detect_sector_rotation,
    ]:
        try:
            result = detector(candles_daily, atr_val, rs_info, accum)
            if result:
                setups.append(result)
        except Exception:
            pass

    if not setups:
        return None

    grade_order = {"A": 2, "B": 1}
    best = max(setups, key=lambda x: (
        grade_order.get(x.get("grade", "B"), 0),
        x.get("confidence", 0),
    ))

    ltp    = candles_daily[-1]["close"]
    entry  = best["entry"]
    sl     = best["sl"]
    t1     = best["target1"]
    risk   = abs(entry - sl)
    reward = abs(t1 - entry)

    risk_amt = capital * max_risk
    qty      = max(1, int(risk_amt / risk)) if risk > 0 else 1

    return {
        "symbol":        symbol,
        "type":          "HIGH_CONVICTION_SWING",
        "signal":        best["signal"],
        "setup":         best["setup"],
        "grade":         best["grade"],
        "confidence":    best["confidence"],
        "ltp":           round(ltp, 2),
        "entry":         entry,
        "sl":            sl,
        "target1":       t1,
        "target2":       best["target2"],
        "rr_ratio":      best["rr"],
        "rr_num":        best.get("rr_num", 0),
        "sl_pct":        round(risk / entry * 100, 2),
        "key_level":     best.get("key_level"),
        "level_type":    best.get("level_type", ""),
        "vol_ratio":     best.get("vol_ratio", 1.0),
        "rs_pct":        best.get("rs_pct", 0),
        "holding_days":  best.get("holding_days", "5–15 days"),
        "w52_high":      best.get("w52_high"),
        "qty":           qty,
        "max_loss":      round(qty * risk, 0),
        "max_gain":      round(qty * reward, 0),
        "note":          best.get("note", ""),
        "all_setups":    [s["setup"] for s in setups],
        "accum_ratio":   accum.get("ratio", 0.5),
        "accum_strong":  accum.get("strong", False),
        "stock_ret_20d": rs_info.get("stock_ret", 0),
        "nifty_ret_20d": rs_info.get("nifty_ret", 0),
    }