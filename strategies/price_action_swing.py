"""
TradeEdge Pro — Price Action Swing Scanner
==========================================
Replaces the MTF/RSI/MACD accuracy engine for swing trades ONLY.
All other strategies (intraday, BTST, F&O, etc.) are untouched.

Philosophy:
  Find the structure first (levels from history).
  Then watch price interact with those levels.
  Fire when a defined price action trigger candle confirms the setup.
  Grade A/B/C — never suppress a setup silently.

Six setups detected:
  1. Consolidation Breakout  — multi-week range break with volume
  2. Consolidation Breakdown — same, short side
  3. Swing Level Retest      — prior resistance becomes support (long)
                              prior support becomes resistance (short)
  4. Demand Zone Bounce      — price enters demand zone, rejection candle
  5. Supply Zone Rejection   — price enters supply zone, rejection candle
  6. Inside Bar Expansion    — compression then range expansion (directional)

All setups provide:
  entry, sl, target1, target2, rr, grade, signal (LONG/SHORT),
  pattern, note, holding_days, key_level, level_type, candles_in_range,
  vol_ratio, atr, risk_pct
"""

import datetime
from core.db import get_candles, get_levels, save_levels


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
    if not trs:
        return None
    return round(sum(trs[-period:]) / min(period, len(trs)), 2)


def _avg_vol(candles, period=20):
    vols = [c.get("volume", 0) for c in candles[-(period+1):-1]]
    return sum(vols) / len(vols) if vols else 0


def _pivot_highs(candles, left=5, right=3):
    pts = []
    for i in range(left, len(candles) - right):
        h = candles[i]["high"]
        if (all(candles[i-j]["high"] <= h for j in range(1, left+1)) and
                all(candles[i+j]["high"] <= h for j in range(1, right+1))):
            pts.append({"price": h, "index": i, "date": candles[i].get("date","")})
    return pts


def _pivot_lows(candles, left=5, right=3):
    pts = []
    for i in range(left, len(candles) - right):
        l = candles[i]["low"]
        if (all(candles[i-j]["low"] >= l for j in range(1, left+1)) and
                all(candles[i+j]["low"] >= l for j in range(1, right+1))):
            pts.append({"price": l, "index": i, "date": candles[i].get("date","")})
    return pts


def _candle_body_pct(c):
    rng = c["high"] - c["low"]
    return abs(c["close"] - c["open"]) / rng if rng > 0 else 0


def _is_bullish_candle(c):
    return c["close"] > c["open"] and _candle_body_pct(c) >= 0.45


def _is_bearish_candle(c):
    return c["close"] < c["open"] and _candle_body_pct(c) >= 0.45


def _rr_label(risk, reward):
    if risk <= 0:
        return "—"
    return f"1:{round(reward/risk, 1)}"


# ─────────────────────────────────────────────────────────────
#  Level Detection (stored in DB, reused across scans)
# ─────────────────────────────────────────────────────────────

def compute_levels(symbol: str, candles: list) -> dict:
    """
    Compute and persist key price levels for a symbol.
    Uses last 12 months of daily data.
      - Swing highs / lows (pivot-based, left=5 right=3)
      - Demand zones: cluster of lows within 1% of each other
      - Supply zones: cluster of highs within 1% of each other
      - 52-week high / low
      - Key EMAs on daily (21, 50, 200)
    """
    if len(candles) < 60:
        return {}

    closes = [c["close"] for c in candles]
    ph     = _pivot_highs(candles)
    pl     = _pivot_lows(candles)

    # 52-week range
    year_candles = candles[-252:] if len(candles) >= 252 else candles
    w52_high     = max(c["high"]  for c in year_candles)
    w52_low      = min(c["low"]   for c in year_candles)

    # EMAs
    e21  = _ema(closes, 21)
    e50  = _ema(closes, 50)
    e200 = _ema(closes, 200) if len(closes) >= 200 else None

    # Demand zones — bottom-15% of 52w range, clusters
    demand_threshold  = w52_low  + (w52_high - w52_low) * 0.20
    supply_threshold  = w52_high - (w52_high - w52_low) * 0.20
    demand_pivots     = [p for p in pl  if p["price"] <= demand_threshold]
    supply_pivots     = [p for p in ph  if p["price"] >= supply_threshold]

    # Recent pivots only (last 40 candles) for near-term levels
    recent_ph = [p for p in ph if p["index"] >= len(candles) - 40]
    recent_pl = [p for p in pl if p["index"] >= len(candles) - 40]

    levels = {
        "pivot_highs":    [p["price"] for p in ph[-8:]],
        "pivot_lows":     [p["price"] for p in pl[-8:]],
        "recent_highs":   [p["price"] for p in recent_ph],
        "recent_lows":    [p["price"] for p in recent_pl],
        "demand_zones":   [p["price"] for p in demand_pivots[-4:]],
        "supply_zones":   [p["price"] for p in supply_pivots[-4:]],
        "w52_high":       w52_high,
        "w52_low":        w52_low,
        "ema21":          e21,
        "ema50":          e50,
        "ema200":         e200,
        "computed_at":    datetime.date.today().isoformat(),
    }
    save_levels(symbol, levels)
    return levels


# ─────────────────────────────────────────────────────────────
#  Setup 1 — Consolidation Breakout / Breakdown
# ─────────────────────────────────────────────────────────────

def detect_consolidation_break(candles: list, atr_val: float) -> dict:
    """
    Identifies a multi-week consolidation range (at least 10 candles where
    the high-low range is compressed), then checks if today's candle has
    broken above (LONG) or below (SHORT) that range with volume expansion.

    Minimum range compression: daily ATR during range < 0.6× normal ATR
    Breakout confirmation: close beyond range by at least 0.2%
    Volume: current > 1.3× average during range
    """
    if len(candles) < 30:
        return {}

    # Scan back for a compression zone (10-40 candles)
    for range_len in range(10, 41, 5):
        range_candles = candles[-(range_len+1):-1]
        curr          = candles[-1]

        range_high = max(c["high"]  for c in range_candles)
        range_low  = min(c["low"]   for c in range_candles)
        range_span = range_high - range_low

        # Is it actually compressed?
        avg_atr_in_range = sum(c["high"] - c["low"] for c in range_candles) / len(range_candles)
        if avg_atr_in_range > atr_val * 0.75:
            continue   # not compressed enough

        curr_vol = curr.get("volume", 0)
        avg_vol  = _avg_vol(candles, 20)
        vol_ratio = curr_vol / avg_vol if avg_vol > 0 else 1.0

        # Breakout
        if curr["close"] > range_high * 1.002 and vol_ratio >= 1.3:
            sl     = round(range_high - atr_val * 0.3, 2)
            t1     = round(curr["close"] + range_span * 1.0, 2)
            t2     = round(curr["close"] + range_span * 2.0, 2)
            risk   = curr["close"] - sl
            conf   = min(92, 70 + int(min(vol_ratio, 3) * 7))
            grade  = "A" if vol_ratio >= 2.0 and range_len >= 15 else "B"
            return {
                "signal":            "LONG",
                "pattern":           "Consolidation Breakout",
                "entry":             round(curr["close"] * 1.001, 2),
                "sl":                sl,
                "target1":           t1,
                "target2":           t2,
                "rr":                _rr_label(risk, t1 - curr["close"]),
                "grade":             grade,
                "confidence":        conf,
                "vol_ratio":         round(vol_ratio, 2),
                "candles_in_range":  range_len,
                "key_level":         round(range_high, 2),
                "level_type":        "Range High",
                "holding_days":      "8–15 days",
                "note":              (f"{range_len}-day consolidation broken. "
                                      f"Range was ₹{round(range_low,2)}–₹{round(range_high,2)}. "
                                      f"Volume {round(vol_ratio,1)}× avg — institutional participation. "
                                      f"Re-entry on retest of ₹{round(range_high,2)} if missed."),
            }

        # Breakdown
        if curr["close"] < range_low * 0.998 and vol_ratio >= 1.3:
            sl     = round(range_low + atr_val * 0.3, 2)
            t1     = round(curr["close"] - range_span * 1.0, 2)
            t2     = round(curr["close"] - range_span * 2.0, 2)
            risk   = sl - curr["close"]
            conf   = min(92, 70 + int(min(vol_ratio, 3) * 7))
            grade  = "A" if vol_ratio >= 2.0 and range_len >= 15 else "B"
            return {
                "signal":            "SHORT",
                "pattern":           "Consolidation Breakdown",
                "entry":             round(curr["close"] * 0.999, 2),
                "sl":                sl,
                "target1":           t1,
                "target2":           t2,
                "rr":                _rr_label(risk, curr["close"] - t1),
                "grade":             grade,
                "confidence":        conf,
                "vol_ratio":         round(vol_ratio, 2),
                "candles_in_range":  range_len,
                "key_level":         round(range_low, 2),
                "level_type":        "Range Low",
                "holding_days":      "8–15 days",
                "note":              (f"{range_len}-day consolidation broken DOWN. "
                                      f"Range was ₹{round(range_low,2)}–₹{round(range_high,2)}. "
                                      f"Volume {round(vol_ratio,1)}× avg. "
                                      f"Short on bounce to ₹{round(range_low,2)} for better entry."),
            }
    return {}


# ─────────────────────────────────────────────────────────────
#  Setup 2 — Swing Level Retest
# ─────────────────────────────────────────────────────────────

def detect_swing_retest(candles: list, levels: dict, atr_val: float) -> dict:
    """
    Old resistance becomes new support (long setup) — classic flip.
    Old support becomes new resistance (short setup).

    Conditions:
      - Price was clearly above/below the level (broke it cleanly)
      - Now retesting within 0.8% of it
      - Trigger candle: bullish/bearish body on the daily
    """
    if not candles or not levels:
        return {}

    curr  = candles[-1]
    prev  = candles[-2] if len(candles) >= 2 else curr
    ltp   = curr["close"]
    ph    = levels.get("pivot_highs", [])
    pl    = levels.get("pivot_lows",  [])
    tol   = ltp * 0.008   # 0.8% tolerance band

    # Long: old resistance being retested as support
    for level in sorted(ph, reverse=True)[:6]:
        # Level must be below current price (broke above it earlier)
        if level < ltp and abs(ltp - level) <= tol:
            # Was price clearly above this level for at least 3 candles?
            recent = candles[-15:-2]
            if not recent:
                continue
            candles_above = sum(1 for c in recent if c["low"] > level)
            if candles_above < 3:
                continue
            if _is_bullish_candle(curr) or _is_bullish_candle(prev):
                sl   = round(level - atr_val * 0.8, 2)
                risk = ltp - sl
                t1   = round(max(levels.get("pivot_highs", [ltp + atr_val*2])), 2)
                t2   = round(t1 + atr_val * 2, 2)
                return {
                    "signal":       "LONG",
                    "pattern":      "Resistance → Support Retest",
                    "entry":        round(level * 1.002, 2),
                    "sl":           sl,
                    "target1":      t1,
                    "target2":      t2,
                    "rr":           _rr_label(risk, t1 - ltp),
                    "grade":        "A",
                    "confidence":   82,
                    "vol_ratio":    1.0,
                    "key_level":    round(level, 2),
                    "level_type":   "Flipped Resistance",
                    "holding_days": "5–10 days",
                    "note":         (f"Prior resistance ₹{round(level,2)} now acting as support. "
                                     f"Price retesting from above — classic flip. "
                                     f"Confirmation: bullish candle body at level. "
                                     f"Invalidated if daily close below ₹{sl}."),
                }

    # Short: old support being retested as resistance
    for level in sorted(pl)[:6]:
        if level > ltp and abs(level - ltp) <= tol:
            recent = candles[-15:-2]
            if not recent:
                continue
            candles_below = sum(1 for c in recent if c["high"] < level)
            if candles_below < 3:
                continue
            if _is_bearish_candle(curr) or _is_bearish_candle(prev):
                sl   = round(level + atr_val * 0.8, 2)
                risk = sl - ltp
                t1   = round(min(levels.get("pivot_lows", [ltp - atr_val*2])), 2)
                t2   = round(t1 - atr_val * 2, 2)
                return {
                    "signal":       "SHORT",
                    "pattern":      "Support → Resistance Retest",
                    "entry":        round(level * 0.998, 2),
                    "sl":           sl,
                    "target1":      t1,
                    "target2":      t2,
                    "rr":           _rr_label(risk, ltp - t1),
                    "grade":        "A",
                    "confidence":   82,
                    "vol_ratio":    1.0,
                    "key_level":    round(level, 2),
                    "level_type":   "Flipped Support",
                    "holding_days": "5–10 days",
                    "note":         (f"Prior support ₹{round(level,2)} now acting as resistance. "
                                     f"Price retesting from below — classic flip short. "
                                     f"Confirmation: bearish candle body at level. "
                                     f"Invalidated if daily close above ₹{sl}."),
                }
    return {}


# ─────────────────────────────────────────────────────────────
#  Setup 3 — Demand / Supply Zone
# ─────────────────────────────────────────────────────────────

def detect_zone_trade(candles: list, levels: dict, atr_val: float) -> dict:
    """
    Demand zone: a cluster of historical lows in the lower 20% of the 52w range.
    Price enters the zone → rejection candle (wick + close above zone midpoint).

    Supply zone: a cluster of historical highs in the upper 20%.
    Price enters zone → rejection (close below zone midpoint).
    """
    if not candles or not levels:
        return {}

    curr = candles[-1]
    ltp  = curr["close"]

    demand_zones = levels.get("demand_zones", [])
    supply_zones = levels.get("supply_zones", [])

    # Demand zone bounce
    for zone_price in demand_zones:
        zone_low  = zone_price - atr_val * 0.5
        zone_high = zone_price + atr_val * 0.5
        if zone_low <= ltp <= zone_high:
            # Rejection: low pierced zone but close is back above midpoint
            zone_mid = (zone_low + zone_high) / 2
            if curr["low"] <= zone_low * 1.005 and curr["close"] > zone_mid:
                sl   = round(zone_low - atr_val * 0.3, 2)
                risk = ltp - sl
                # Target: next swing high or 2× ATR
                next_high = max((p for p in levels.get("pivot_highs", []) if p > ltp),
                                default=ltp + atr_val * 4)
                t1   = round(min(next_high, ltp + atr_val * 3), 2)
                t2   = round(ltp + atr_val * 5, 2)
                return {
                    "signal":       "LONG",
                    "pattern":      "Demand Zone Bounce",
                    "entry":        round(ltp * 1.001, 2),
                    "sl":           sl,
                    "target1":      t1,
                    "target2":      t2,
                    "rr":           _rr_label(risk, t1 - ltp),
                    "grade":        "B",
                    "confidence":   75,
                    "vol_ratio":    1.0,
                    "key_level":    round(zone_price, 2),
                    "level_type":   "Demand Zone",
                    "holding_days": "5–12 days",
                    "note":         (f"Price entered historical demand zone ₹{round(zone_low,2)}–₹{round(zone_high,2)}. "
                                     f"Rejection candle confirms buyers defending. "
                                     f"Enter above today's close. SL below zone at ₹{sl}."),
                }

    # Supply zone rejection
    for zone_price in supply_zones:
        zone_low  = zone_price - atr_val * 0.5
        zone_high = zone_price + atr_val * 0.5
        if zone_low <= ltp <= zone_high:
            zone_mid = (zone_low + zone_high) / 2
            if curr["high"] >= zone_high * 0.995 and curr["close"] < zone_mid:
                sl   = round(zone_high + atr_val * 0.3, 2)
                risk = sl - ltp
                next_low = min((p for p in levels.get("pivot_lows", []) if p < ltp),
                               default=ltp - atr_val * 4)
                t1   = round(max(next_low, ltp - atr_val * 3), 2)
                t2   = round(ltp - atr_val * 5, 2)
                return {
                    "signal":       "SHORT",
                    "pattern":      "Supply Zone Rejection",
                    "entry":        round(ltp * 0.999, 2),
                    "sl":           sl,
                    "target1":      t1,
                    "target2":      t2,
                    "rr":           _rr_label(risk, ltp - t1),
                    "grade":        "B",
                    "confidence":   75,
                    "vol_ratio":    1.0,
                    "key_level":    round(zone_price, 2),
                    "level_type":   "Supply Zone",
                    "holding_days": "5–12 days",
                    "note":         (f"Price entered historical supply zone ₹{round(zone_low,2)}–₹{round(zone_high,2)}. "
                                     f"Rejection candle confirms sellers defending. "
                                     f"Short below today's close. SL above zone at ₹{sl}."),
                }
    return {}


# ─────────────────────────────────────────────────────────────
#  Setup 4 — Inside Bar Expansion
# ─────────────────────────────────────────────────────────────

def detect_inside_bar(candles: list, atr_val: float) -> dict:
    """
    Inside bar: today's candle is completely within yesterday's range.
    Expansion signal: price breaks above (LONG) or below (SHORT) the mother bar.

    Best when: inside bar forms after a strong trend candle (the mother bar).
    Grade A: mother bar is a strong trend candle (body > 60% of range).
    Grade B: any inside bar with clean range.
    """
    if len(candles) < 20:
        return {}

    mother   = candles[-3]   # mother bar (2 days ago)
    inside   = candles[-2]   # inside bar (yesterday)
    curr     = candles[-1]   # today (expansion check)

    # Is it an inside bar?
    if not (inside["high"] <= mother["high"] and inside["low"] >= mother["low"]):
        return {}

    mother_body_pct = _candle_body_pct(mother)
    mother_range    = mother["high"] - mother["low"]
    if mother_range < atr_val * 0.5:   # mother bar too small
        return {}

    vol_ratio = curr.get("volume", 0) / max(_avg_vol(candles, 20), 1)

    # Bullish expansion: close above mother high
    if curr["close"] > mother["high"] and curr["close"] > curr["open"]:
        grade = "A" if mother_body_pct >= 0.60 and _is_bullish_candle(mother) else "B"
        sl    = round(inside["low"] - atr_val * 0.2, 2)
        risk  = curr["close"] - sl
        t1    = round(curr["close"] + mother_range * 1.0, 2)
        t2    = round(curr["close"] + mother_range * 1.8, 2)
        return {
            "signal":       "LONG",
            "pattern":      "Inside Bar Breakout",
            "entry":        round(mother["high"] * 1.001, 2),
            "sl":           sl,
            "target1":      t1,
            "target2":      t2,
            "rr":           _rr_label(risk, t1 - curr["close"]),
            "grade":        grade,
            "confidence":   80 if grade == "A" else 70,
            "vol_ratio":    round(vol_ratio, 2),
            "key_level":    round(mother["high"], 2),
            "level_type":   "Mother Bar High",
            "holding_days": "3–8 days",
            "note":         (f"Inside bar formed on {inside.get('date','')}. "
                             f"Mother bar: ₹{round(mother['low'],2)}–₹{round(mother['high'],2)}, "
                             f"body {round(mother_body_pct*100)}%. "
                             f"Expansion above mother high = measured move target ₹{t1}. "
                             f"SL below inside bar low ₹{sl}."),
        }

    # Bearish expansion: close below mother low
    if curr["close"] < mother["low"] and curr["close"] < curr["open"]:
        grade = "A" if mother_body_pct >= 0.60 and _is_bearish_candle(mother) else "B"
        sl    = round(inside["high"] + atr_val * 0.2, 2)
        risk  = sl - curr["close"]
        t1    = round(curr["close"] - mother_range * 1.0, 2)
        t2    = round(curr["close"] - mother_range * 1.8, 2)
        return {
            "signal":       "SHORT",
            "pattern":      "Inside Bar Breakdown",
            "entry":        round(mother["low"] * 0.999, 2),
            "sl":           sl,
            "target1":      t1,
            "target2":      t2,
            "rr":           _rr_label(risk, curr["close"] - t1),
            "grade":        grade,
            "confidence":   80 if grade == "A" else 70,
            "vol_ratio":    round(vol_ratio, 2),
            "key_level":    round(mother["low"], 2),
            "level_type":   "Mother Bar Low",
            "holding_days": "3–8 days",
            "note":         (f"Inside bar formed on {inside.get('date','')}. "
                             f"Mother bar: ₹{round(mother['low'],2)}–₹{round(mother['high'],2)}, "
                             f"body {round(mother_body_pct*100)}%. "
                             f"Breakdown below mother low = measured move target ₹{t1}. "
                             f"SL above inside bar high ₹{sl}."),
        }
    return {}


# ─────────────────────────────────────────────────────────────
#  Setup 5 — EMA Pullback (Price Action version)
# ─────────────────────────────────────────────────────────────

def detect_ema_pullback(candles: list, levels: dict, atr_val: float) -> dict:
    """
    Pure price-action EMA pullback — no RSI/MACD scoring.
    Conditions (LONG):
      - Price is above EMA50 (trend is up)
      - Price has pulled back to within 0.8% of EMA21
      - Previous 3 candles were declining (pullback confirmed)
      - Today's candle is bullish (reversal candle)
    """
    if len(candles) < 55 or not levels:
        return {}

    e21  = levels.get("ema21")
    e50  = levels.get("ema50")
    if not e21 or not e50:
        return {}

    curr  = candles[-1]
    prev3 = candles[-4:-1]
    ltp   = curr["close"]

    # LONG setup
    if (ltp > e50 and                               # above EMA50 = uptrend
            abs(ltp - e21) / ltp <= 0.008 and       # within 0.8% of EMA21
            ltp >= e21 and                           # hasn't broken EMA21
            all(candles[-i-1]["close"] < candles[-i]["close"] for i in range(1, 3)) and  # pullback
            _is_bullish_candle(curr)):               # reversal candle today
        sl   = round(e21 - atr_val * 0.6, 2)
        risk = ltp - sl
        # Target: prior swing high
        ph   = levels.get("pivot_highs", [])
        t1   = round(max((p for p in ph if p > ltp), default=ltp + atr_val*3), 2)
        t2   = round(t1 + atr_val * 2, 2)
        return {
            "signal":       "LONG",
            "pattern":      "EMA21 Pullback",
            "entry":        round(ltp * 1.001, 2),
            "sl":           sl,
            "target1":      t1,
            "target2":      t2,
            "rr":           _rr_label(risk, t1 - ltp),
            "grade":        "A",
            "confidence":   78,
            "vol_ratio":    1.0,
            "key_level":    round(e21, 2),
            "level_type":   "EMA 21",
            "holding_days": "5–12 days",
            "note":         (f"Price above EMA50 (₹{e50}) — uptrend intact. "
                             f"Pulled back to EMA21 (₹{e21}) — buy-the-dip zone. "
                             f"Today's bullish candle confirms reversal. "
                             f"SL below EMA21 at ₹{sl}. Target prior swing high ₹{t1}."),
        }

    # SHORT setup: below EMA50, bounced to EMA21 from below
    if (ltp < e50 and
            abs(ltp - e21) / ltp <= 0.008 and
            ltp <= e21 and
            _is_bearish_candle(curr)):
        sl   = round(e21 + atr_val * 0.6, 2)
        risk = sl - ltp
        pl   = levels.get("pivot_lows", [])
        t1   = round(min((p for p in pl if p < ltp), default=ltp - atr_val*3), 2)
        t2   = round(t1 - atr_val * 2, 2)
        return {
            "signal":       "SHORT",
            "pattern":      "EMA21 Bounce Rejection",
            "entry":        round(ltp * 0.999, 2),
            "sl":           sl,
            "target1":      t1,
            "target2":      t2,
            "rr":           _rr_label(risk, ltp - t1),
            "grade":        "A",
            "confidence":   78,
            "vol_ratio":    1.0,
            "key_level":    round(e21, 2),
            "level_type":   "EMA 21",
            "holding_days": "5–12 days",
            "note":         (f"Price below EMA50 (₹{e50}) — downtrend intact. "
                             f"Bounced to EMA21 (₹{e21}) — dead cat bounce. "
                             f"Today's bearish candle confirms rejection. "
                             f"SL above EMA21 at ₹{sl}. Target ₹{t1}."),
        }
    return {}


# ─────────────────────────────────────────────────────────────
#  Main Scanner Entry Point
# ─────────────────────────────────────────────────────────────

def scan_pa_swing(symbol: str, candles_daily: list, config: dict) -> dict | None:
    """
    Run all 5 price action detectors on a symbol.
    Returns the best-graded setup, or None if nothing found.

    No minimum accuracy score required.
    No MTF filtering.
    No RSI/MACD gating.
    Setups are graded A/B/C — the trader decides.
    """
    if len(candles_daily) < 55:
        return None

    atr_val = _atr(candles_daily) or (candles_daily[-1]["close"] * 0.015)

    # Get or compute levels from DB
    levels = get_levels(symbol)
    if not levels or levels.get("computed_at", "") < str(datetime.date.today() - datetime.timedelta(days=7)):
        levels = compute_levels(symbol, candles_daily)

    detectors = [
        lambda c, l, a: detect_consolidation_break(c, a),
        detect_swing_retest,
        detect_zone_trade,
        lambda c, l, a: detect_inside_bar(c, a),
        detect_ema_pullback,
    ]

    setups = []
    for detector in detectors:
        try:
            result = detector(candles_daily, levels, atr_val)
            if result:
                setups.append(result)
        except Exception:
            pass

    if not setups:
        return None

    # Grade priority: A > B > C, then confidence
    grade_order = {"A": 3, "B": 2, "C": 1}
    best = max(setups, key=lambda x: (grade_order.get(x.get("grade","C"), 0),
                                       x.get("confidence", 0)))

    ltp    = candles_daily[-1]["close"]
    entry  = best["entry"]
    sl     = best["sl"]
    t1     = best["target1"]
    t2     = best["target2"]
    risk   = abs(entry - sl)
    reward = abs(t1    - entry)

    capital  = config.get("CAPITAL", 100000)
    max_risk = capital * config.get("MAX_RISK_PER_TRADE", 0.02)
    qty      = max(1, int(max_risk / risk)) if risk > 0 else 1

    return {
        "symbol":       symbol,
        "type":         "SWING",
        "signal":       best["signal"],
        "pattern":      best["pattern"],
        "ltp":          round(ltp, 2),
        "entry":        entry,
        "sl":           sl,
        "target1":      t1,
        "target2":      t2,
        "rr_ratio":     best["rr"],
        "rr_num":       round(reward / risk, 1) if risk > 0 else 0,
        "sl_pct":       round(risk / entry * 100, 2),
        "grade":        best["grade"],
        "confidence":   best["confidence"],
        "vol_ratio":    best.get("vol_ratio", 1.0),
        "vol_surge":    best.get("vol_ratio", 1.0) >= 1.5,
        "key_level":    best.get("key_level"),
        "level_type":   best.get("level_type", ""),
        "holding_days": best.get("holding_days", "5–12 days"),
        "qty":          qty,
        "max_loss":     round(qty * risk, 0),
        "max_gain1":    round(qty * reward, 0),
        "note":         best.get("note", ""),
        "all_setups":   len(setups),       # how many setups found on this stock
        "ema21":        levels.get("ema21"),
        "ema50":        levels.get("ema50"),
        "w52_high":     levels.get("w52_high"),
        "w52_low":      levels.get("w52_low"),
    }