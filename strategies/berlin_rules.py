"""
TradeEdge Pro — Berlin Rules Scanner
=====================================
"THE UNBEATEN RULES OF TRADING" — implemented strictly as written.
No additional filters, no external context, nothing added.

Rule 1: Price closed near day HIGH  → LONG  next day  (enter above day's high)
Rule 2: Price closed near day LOW   → SHORT next day  (enter below day's low)
Rule 3: Weekly HIGH achieved on Friday → LONG  next week (enter above weekly high)
Rule 4: Weekly LOW  achieved on Friday → SHORT next week (enter below weekly low)
Rule 5: Always use 7 EMA on 15min timeframe
         Price ABOVE 7 EMA = only LONG trades
         Price BELOW 7 EMA = only SHORT trades
         Pro Tip: when candle TOUCHES the 7 EMA = entry opportunity
Rule 6: Always follow Hourly timeframe — it shows the right BIAS
         (used as direction confirmation — shown on every card)
"""

import datetime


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


def _close_strength(c):
    """0.0 = closed at low, 1.0 = closed at high."""
    rng = c["high"] - c["low"]
    return (c["close"] - c["low"]) / rng if rng > 0 else 0.5


def _rr(risk, reward):
    if risk <= 0:
        return "—"
    return f"1:{round(reward / risk, 1)}"


def _get_weekly_candles(daily_candles):
    """
    Derive weekly OHLCV from daily candles.
    Returns list of weekly dicts sorted oldest-first.
    Each dict has: open, high, low, close, volume, year_week, weekday_closes
    """
    if not daily_candles:
        return []

    weeks = {}
    for c in daily_candles:
        date_str = str(c.get("date", ""))[:10]
        try:
            dt = datetime.date.fromisoformat(date_str)
        except Exception:
            continue
        yw = dt.isocalendar()[:2]   # (year, week_number)
        if yw not in weeks:
            weeks[yw] = {
                "open":            c["open"],
                "high":            c["high"],
                "low":             c["low"],
                "close":           c["close"],
                "volume":          c.get("volume", 0),
                "year_week":       yw,
                "weekday_closes":  {dt.weekday(): c},
            }
        else:
            w = weeks[yw]
            w["high"]   = max(w["high"],  c["high"])
            w["low"]    = min(w["low"],   c["low"])
            w["close"]  = c["close"]
            w["volume"] += c.get("volume", 0)
            w["weekday_closes"][dt.weekday()] = c

    return [weeks[yw] for yw in sorted(weeks.keys())]


# ─────────────────────────────────────────────────────────────
#  Rule 1 & 2 — Daily Close Bias
# ─────────────────────────────────────────────────────────────

def check_rule1_2(daily_candles):
    """
    Rule 1: Closed near day HIGH  → LONG  next day
    Rule 2: Closed near day LOW   → SHORT next day

    "Near high" = closed in top 25% of day's range  (close_strength >= 0.75)
    "Near low"  = closed in bottom 25% of day's range (close_strength <= 0.25)

    Entry : Rule 1 = just above today's high  |  Rule 2 = just below today's low
    SL    : Rule 1 = today's low              |  Rule 2 = today's high
    T1/T2 : measured move = 1× / 2× today's range
    """
    if not daily_candles or len(daily_candles) < 2:
        return None

    last = daily_candles[-1]   # last completed daily candle
    cs   = _close_strength(last)
    rng  = last["high"] - last["low"]

    if rng <= 0:
        return None

    # ── Rule 1 ─────────────────────────────────────────────────
    if cs >= 0.75:
        entry = round(last["high"] * 1.001, 2)   # just above day's high
        sl    = round(last["low"],  2)
        risk  = entry - sl
        if risk <= 0:
            return None
        t1 = round(entry + rng,       2)
        t2 = round(entry + rng * 2.0, 2)
        return {
            "rule":       "Rule 1",
            "rule_desc":  "Closed near Day High → Look for Higher prices",
            "signal":     "LONG",
            "timeframe":  "Daily",
            "entry":      entry,
            "sl":         sl,
            "target1":    t1,
            "target2":    t2,
            "rr_ratio":   _rr(risk, t1 - entry),
            "rr_num":     round((t1 - entry) / risk, 1),
            "close_str":  round(cs, 2),
            "day_high":   round(last["high"], 2),
            "day_low":    round(last["low"],  2),
            "day_range":  round(rng, 2),
        }

    # ── Rule 2 ─────────────────────────────────────────────────
    if cs <= 0.25:
        entry = round(last["low"]  * 0.999, 2)   # just below day's low
        sl    = round(last["high"], 2)
        risk  = sl - entry
        if risk <= 0:
            return None
        t1 = round(entry - rng,       2)
        t2 = round(entry - rng * 2.0, 2)
        return {
            "rule":       "Rule 2",
            "rule_desc":  "Closed near Day Low → Look for Lower prices",
            "signal":     "SHORT",
            "timeframe":  "Daily",
            "entry":      entry,
            "sl":         sl,
            "target1":    t1,
            "target2":    t2,
            "rr_ratio":   _rr(risk, entry - t1),
            "rr_num":     round((entry - t1) / risk, 1),
            "close_str":  round(cs, 2),
            "day_high":   round(last["high"], 2),
            "day_low":    round(last["low"],  2),
            "day_range":  round(rng, 2),
        }

    return None


# ─────────────────────────────────────────────────────────────
#  Rule 3 & 4 — Weekly Friday Trigger
# ─────────────────────────────────────────────────────────────

def check_rule3_4(daily_candles):
    """
    Rule 3: Weekly HIGH achieved on Friday → LONG  next week
    Rule 4: Weekly LOW  achieved on Friday → SHORT next week

    "Achieved on Friday" = Friday's high == that week's high (Rule 3)
                          Friday's low  == that week's low  (Rule 4)

    Entry : Rule 3 = just above weekly high  |  Rule 4 = just below weekly low
    SL    : Rule 3 = weekly low              |  Rule 4 = weekly high
    T1/T2 : 1× / 2× weekly range
    """
    if not daily_candles or len(daily_candles) < 10:
        return None

    weekly = _get_weekly_candles(daily_candles)
    if len(weekly) < 1:
        return None

    # Check the last 2 completed weeks (handles both Friday and Mon-Thu running)
    for week in reversed(weekly[-2:]):
        friday = week["weekday_closes"].get(4)   # weekday 4 = Friday
        if not friday:
            continue

        week_high = week["high"]
        week_low  = week["low"]
        week_rng  = week_high - week_low
        if week_rng <= 0:
            continue

        tol = 0.0012   # 0.12% tolerance — Friday candle must be the week's extreme

        # ── Rule 3 ───────────────────────────────────────────
        if friday["high"] >= week_high * (1 - tol):
            entry = round(week_high * 1.001, 2)
            sl    = round(week_low,  2)
            risk  = entry - sl
            if risk <= 0:
                continue
            t1 = round(entry + week_rng,       2)
            t2 = round(entry + week_rng * 2.0, 2)
            return {
                "rule":        "Rule 3",
                "rule_desc":   "Weekly High on Friday → Higher prices next week",
                "signal":      "LONG",
                "timeframe":   "Weekly",
                "entry":       entry,
                "sl":          sl,
                "target1":     t1,
                "target2":     t2,
                "rr_ratio":    _rr(risk, t1 - entry),
                "rr_num":      round((t1 - entry) / risk, 1),
                "week_high":   round(week_high, 2),
                "week_low":    round(week_low,  2),
                "week_range":  round(week_rng,  2),
            }

        # ── Rule 4 ───────────────────────────────────────────
        if friday["low"] <= week_low * (1 + tol):
            entry = round(week_low  * 0.999, 2)
            sl    = round(week_high, 2)
            risk  = sl - entry
            if risk <= 0:
                continue
            t1 = round(entry - week_rng,       2)
            t2 = round(entry - week_rng * 2.0, 2)
            return {
                "rule":        "Rule 4",
                "rule_desc":   "Weekly Low on Friday → Lower prices next week",
                "signal":      "SHORT",
                "timeframe":   "Weekly",
                "entry":       entry,
                "sl":          sl,
                "target1":     t1,
                "target2":     t2,
                "rr_ratio":    _rr(risk, entry - t1),
                "rr_num":      round((entry - t1) / risk, 1),
                "week_high":   round(week_high, 2),
                "week_low":    round(week_low,  2),
                "week_range":  round(week_rng,  2),
            }

    return None


# ─────────────────────────────────────────────────────────────
#  Rule 5 — 7 EMA on 15min  /  Rule 6 — Hourly Bias
# ─────────────────────────────────────────────────────────────

def check_rule5_rule6(candles_15m, candles_hourly):
    """
    Rule 5: 7 EMA on 15min
      - Direction: price above 7 EMA = LONG only | price below 7 EMA = SHORT only
      - Entry:     when candle TOUCHES the 7 EMA (low <= ema7 <= high)
      - SL:        1 ATR below/above EMA
      - Target:    prior swing high/low from 15min

    Rule 6: Hourly 7 EMA gives the bias
      - close > hourly 7 EMA = bullish bias
      - close < hourly 7 EMA = bearish bias

    Returns: dict {rule5: {...}|None, rule6_bias: str, ema7_hourly: float|None}
    """
    out = {"rule5": None, "rule6_bias": "neutral", "ema7_hourly": None}

    # ── Rule 6 — hourly bias ─────────────────────────────────
    if candles_hourly and len(candles_hourly) >= 7:
        hr_closes   = [c["close"] for c in candles_hourly]
        ema7_hr     = _ema(hr_closes, 7)
        out["ema7_hourly"] = ema7_hr
        if ema7_hr:
            ltp_hr = hr_closes[-1]
            if ltp_hr > ema7_hr:
                out["rule6_bias"] = "bullish"
            elif ltp_hr < ema7_hr:
                out["rule6_bias"] = "bearish"

    # ── Rule 5 — 7 EMA on 15min ──────────────────────────────
    if not candles_15m or len(candles_15m) < 8:
        return out

    closes_15m = [c["close"] for c in candles_15m]
    ema7       = _ema(closes_15m, 7)
    if not ema7:
        return out

    ltp  = closes_15m[-1]
    curr = candles_15m[-1]
    atr  = _atr(candles_15m, 14) or (ltp * 0.005)

    # Direction: price vs 7 EMA
    if ltp > ema7:
        direction = "LONG"
    elif ltp < ema7:
        direction = "SHORT"
    else:
        return out

    # EMA touch: current candle's range covers the EMA
    touch_now  = (curr["low"] <= ema7 <= curr["high"])
    touch_prev = False
    if not touch_now and len(candles_15m) >= 2:
        prev = candles_15m[-2]
        touch_prev = (prev["low"] <= ema7 <= prev["high"])

    if not (touch_now or touch_prev):
        return out   # no touch = no entry signal

    # Build trade levels
    if direction == "LONG":
        entry = round(ema7, 2)
        sl    = round(ema7 - atr, 2)
        risk  = entry - sl
        if risk <= 0:
            return out
        highs_recent = [c["high"] for c in candles_15m[-20:]]
        t1 = round(max(highs_recent), 2)
        if t1 <= entry:
            t1 = round(entry + atr * 2, 2)
        t2 = round(entry + (t1 - entry) * 1.6, 2)
    else:   # SHORT
        entry = round(ema7, 2)
        sl    = round(ema7 + atr, 2)
        risk  = sl - entry
        if risk <= 0:
            return out
        lows_recent = [c["low"] for c in candles_15m[-20:]]
        t1 = round(min(lows_recent), 2)
        if t1 >= entry:
            t1 = round(entry - atr * 2, 2)
        t2 = round(entry - (entry - t1) * 1.6, 2)

    out["rule5"] = {
        "rule":        "Rule 5",
        "rule_desc":   f"7 EMA touch on 15min — {'Bullish' if direction == 'LONG' else 'Bearish'}",
        "signal":      direction,
        "timeframe":   "15min",
        "entry":       entry,
        "sl":          sl,
        "target1":     t1,
        "target2":     t2,
        "rr_ratio":    _rr(risk, abs(t1 - entry)),
        "rr_num":      round(abs(t1 - entry) / risk, 1),
        "ema7_15m":    round(ema7, 2),
        "ema_touched": touch_now,
    }
    return out


# ─────────────────────────────────────────────────────────────
#  Main Entry — scan_berlin_rules
# ─────────────────────────────────────────────────────────────

def scan_berlin_rules(symbol, candles_daily, candles_15m, candles_hourly,
                      ltp_live=None):
    """
    Run all 6 Berlin Rules on one symbol.

    Returns: list of triggered signals, each a complete trade dict.
             Empty list = no rule triggered.

    Rules 1-4 fire from daily/weekly candles.
    Rule 5 fires when 7 EMA touch detected on 15min.
    Rule 6 (hourly bias) is evaluated and shown on every result card.

    Grade:
      A — hourly bias (Rule 6) confirms the trade direction
      B — hourly bias is neutral or contradicts
    """
    if not candles_daily or len(candles_daily) < 5:
        return []

    live_ltp = (ltp_live if ltp_live and ltp_live > 0
                else candles_daily[-1]["close"])

    # ── Evaluate all rules ────────────────────────────────────
    r12  = check_rule1_2(candles_daily)
    r34  = check_rule3_4(candles_daily)
    r56  = check_rule5_rule6(candles_15m, candles_hourly)

    hourly_bias = r56["rule6_bias"]
    ema7_hourly = r56["ema7_hourly"]
    rule5       = r56["rule5"]

    def _grade(signal):
        if hourly_bias == "bullish" and signal == "LONG":   return "A", 82
        if hourly_bias == "bearish" and signal == "SHORT":  return "A", 82
        if hourly_bias == "neutral":                         return "B", 65
        return "B", 52   # bias contradicts direction

    def _note(rd):
        bias_line = f"Rule 6 — Hourly bias: {hourly_bias}."
        if rd["rule"] == "Rule 1":
            pct_from_high = round((1 - rd["close_str"]) * rd["day_range"] /
                                   rd["day_high"] * 100, 2) if rd["day_high"] else 0
            return (f"Closed {pct_from_high}% below day high of ₹{rd['day_high']}. "
                    f"Day range ₹{rd['day_low']} – ₹{rd['day_high']}. "
                    f"Enter on break above ₹{rd['entry']}. {bias_line}")
        if rd["rule"] == "Rule 2":
            pct_from_low  = round(rd["close_str"] * rd["day_range"] /
                                   rd["day_low"]  * 100, 2) if rd["day_low"] else 0
            return (f"Closed {pct_from_low}% above day low of ₹{rd['day_low']}. "
                    f"Day range ₹{rd['day_low']} – ₹{rd['day_high']}. "
                    f"Enter on break below ₹{rd['entry']}. {bias_line}")
        if rd["rule"] == "Rule 3":
            return (f"Weekly High ₹{rd['week_high']} made on Friday. "
                    f"Weekly range ₹{rd['week_low']} – ₹{rd['week_high']} "
                    f"(span ₹{rd['week_range']}). "
                    f"Enter above ₹{rd['entry']} next week. {bias_line}")
        if rd["rule"] == "Rule 4":
            return (f"Weekly Low ₹{rd['week_low']} made on Friday. "
                    f"Weekly range ₹{rd['week_low']} – ₹{rd['week_high']} "
                    f"(span ₹{rd['week_range']}). "
                    f"Enter below ₹{rd['entry']} next week. {bias_line}")
        if rd["rule"] == "Rule 5":
            touch_str = "Current candle touching" if rd.get("ema_touched") else "Recent candle touched"
            dir_word  = "above" if rd["signal"] == "LONG" else "below"
            return (f"{touch_str} 7 EMA (₹{rd['ema7_15m']}) on 15min. "
                    f"Price is {dir_word} EMA — "
                    f"{'Bullish' if rd['signal'] == 'LONG' else 'Bearish'} trade. "
                    f"Enter at ₹{rd['entry']}. SL ₹{rd['sl']}. {bias_line}")
        return bias_line

    results = []
    for rd in [r12, r34, rule5]:
        if not rd:
            continue
        grade, conf = _grade(rd["signal"])
        results.append({
            **rd,
            "symbol":       symbol,
            "ltp":          round(live_ltp, 2),
            "grade":        grade,
            "confidence":   conf,
            "hourly_bias":  hourly_bias,
            "ema7_hourly":  ema7_hourly,
            "sl_pct":       round(
                                abs(rd["entry"] - rd["sl"]) / rd["entry"] * 100, 2
                            ) if rd["entry"] else 0,
            "note":         _note(rd),
        })

    # Grade A first, then Rule 5 > Rule 3/4 > Rule 1/2
    priority = {"Rule 5": 3, "Rule 3": 2, "Rule 4": 2, "Rule 1": 1, "Rule 2": 1}
    results.sort(key=lambda x: (
        0 if x["grade"] == "A" else 1,
        -priority.get(x["rule"], 0),
    ))
    return results