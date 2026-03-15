"""
TradeEdge Pro — Technical Indicators
Pure-Python implementations of RSI, EMA, MACD, ATR, Bollinger Bands, VWAP.
No TA-Lib dependency — works out of the box.
"""

import statistics
from typing import List, Optional


def closes(candles: list) -> list:
    return [c["close"] for c in candles]

def highs(candles: list) -> list:
    return [c["high"] for c in candles]

def lows(candles: list) -> list:
    return [c["low"] for c in candles]

def volumes(candles: list) -> list:
    return [c["volume"] for c in candles]


# ── EMA ──────────────────────────────────────────────────────────────────────

def ema(values: list, period: int) -> list:
    """Exponential Moving Average."""
    if len(values) < period:
        return []
    k = 2 / (period + 1)
    result = [sum(values[:period]) / period]
    for v in values[period:]:
        result.append(v * k + result[-1] * (1 - k))
    return result


def ema_value(values: list, period: int) -> Optional[float]:
    """Latest EMA value."""
    e = ema(values, period)
    return e[-1] if e else None


# ── RSI ──────────────────────────────────────────────────────────────────────

def rsi(values: list, period: int = 14) -> Optional[float]:
    """Relative Strength Index — returns latest value."""
    if len(values) < period + 1:
        return None
    deltas = [values[i] - values[i-1] for i in range(1, len(values))]
    gains = [max(d, 0) for d in deltas]
    losses = [abs(min(d, 0)) for d in deltas]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(deltas)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period

    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100 - 100 / (1 + rs), 2)


# ── MACD ─────────────────────────────────────────────────────────────────────

def macd(values: list, fast: int = 12, slow: int = 26, signal: int = 9) -> dict:
    """
    Returns dict with:
      macd_line, signal_line, histogram, trend ("bullish"/"bearish"/"neutral")
    """
    if len(values) < slow + signal:
        return {}

    fast_ema  = ema(values, fast)
    slow_ema  = ema(values, slow)

    # Align lengths
    diff = len(fast_ema) - len(slow_ema)
    fast_ema = fast_ema[diff:]

    macd_line = [f - s for f, s in zip(fast_ema, slow_ema)]
    signal_line = ema(macd_line, signal)

    diff2 = len(macd_line) - len(signal_line)
    macd_trimmed = macd_line[diff2:]

    histogram = [m - s for m, s in zip(macd_trimmed, signal_line)]

    m = macd_trimmed[-1]
    s = signal_line[-1]
    h = histogram[-1]
    prev_h = histogram[-2] if len(histogram) > 1 else 0

    if m > s and h > 0 and h > prev_h:
        trend = "strongly_bullish"
    elif m > s and h > 0:
        trend = "bullish"
    elif m < s and h < 0 and h < prev_h:
        trend = "strongly_bearish"
    elif m < s:
        trend = "bearish"
    else:
        trend = "neutral"

    return {
        "macd_line":   round(m, 4),
        "signal_line": round(s, 4),
        "histogram":   round(h, 4),
        "trend":       trend
    }


# ── ATR ──────────────────────────────────────────────────────────────────────

def atr(candles: list, period: int = 14) -> Optional[float]:
    """Average True Range — used for stop loss calculation."""
    if len(candles) < period + 1:
        return None
    trs = []
    for i in range(1, len(candles)):
        h = candles[i]["high"]
        l = candles[i]["low"]
        pc = candles[i-1]["close"]
        tr = max(h - l, abs(h - pc), abs(l - pc))
        trs.append(tr)

    avg = sum(trs[:period]) / period
    for tr in trs[period:]:
        avg = (avg * (period - 1) + tr) / period
    return round(avg, 2)


# ── Bollinger Bands ───────────────────────────────────────────────────────────

def bollinger_bands(values: list, period: int = 20, std_dev: float = 2.0) -> dict:
    """Returns upper, middle, lower bands and %B."""
    if len(values) < period:
        return {}
    window = values[-period:]
    mid = sum(window) / period
    std = statistics.stdev(window)
    upper = mid + std_dev * std
    lower = mid - std_dev * std
    pct_b = (values[-1] - lower) / (upper - lower) if upper != lower else 0.5
    return {
        "upper":  round(upper, 2),
        "middle": round(mid, 2),
        "lower":  round(lower, 2),
        "pct_b":  round(pct_b, 3),
        "squeeze": (upper - lower) / mid < 0.04  # Volatility squeeze
    }


# ── Volume Analysis ───────────────────────────────────────────────────────────

def volume_surge(candles: list, period: int = 20, factor: float = 1.5) -> dict:
    """Detect above-average volume."""
    vols = volumes(candles)
    if len(vols) < period + 1:
        return {"surge": False, "ratio": 1.0}
    avg_vol  = sum(vols[-period-1:-1]) / period
    curr_vol = vols[-1]
    ratio    = curr_vol / avg_vol if avg_vol > 0 else 1.0
    return {
        "surge":   ratio >= factor,
        "ratio":   round(ratio, 2),
        "avg_vol": int(avg_vol),
        "curr_vol": int(curr_vol)
    }


# ── Support / Resistance ──────────────────────────────────────────────────────

def find_swing_levels(candles: list, lookback: int = 20) -> dict:
    """Find recent support and resistance from swing highs/lows."""
    if len(candles) < lookback:
        return {}
    recent = candles[-lookback:]
    h_vals = [c["high"] for c in recent]
    l_vals = [c["low"]  for c in recent]
    resistance = max(h_vals)
    support    = min(l_vals)
    return {
        "resistance": round(resistance, 2),
        "support":    round(support, 2),
        "range_pct":  round((resistance - support) / support * 100, 2)
    }


# ── Trend Detection ───────────────────────────────────────────────────────────

def trend_strength(candles: list) -> dict:
    """
    Detects trend using EMA crossover and price structure.
    Returns: direction, strength (0-100), description
    """
    c = closes(candles)
    if len(c) < 50:
        return {"direction": "unknown", "strength": 0}

    ema9  = ema_value(c, 9)
    ema21 = ema_value(c, 21)
    ema50 = ema_value(c, 50)
    r     = rsi(c)
    m     = macd(c)
    ltp   = c[-1]

    score = 0
    notes = []

    # Price vs EMAs
    if ltp > ema9:  score += 15; notes.append("Price above EMA9")
    if ltp > ema21: score += 15; notes.append("Price above EMA21")
    if ltp > ema50: score += 20; notes.append("Price above EMA50")

    # EMA alignment
    if ema9 and ema21 and ema50:
        if ema9 > ema21 > ema50: score += 20; notes.append("EMA bullish alignment")
        elif ema9 < ema21 < ema50: score -= 20; notes.append("EMA bearish alignment")

    # MACD
    if m.get("trend") in ("bullish", "strongly_bullish"):
        score += 15; notes.append(f"MACD {m['trend']}")

    # RSI
    if r and 50 < r < 70:
        score += 15; notes.append(f"RSI healthy ({r})")
    elif r and r >= 70:
        score += 5; notes.append(f"RSI overbought ({r}) — caution")
    elif r and r < 40:
        score -= 10

    score = max(0, min(100, score))

    if score >= 70:   direction = "strong_uptrend"
    elif score >= 50: direction = "uptrend"
    elif score >= 35: direction = "sideways"
    else:             direction = "downtrend"

    return {
        "direction": direction,
        "strength":  score,
        "ema9":      round(ema9, 2) if ema9 else None,
        "ema21":     round(ema21, 2) if ema21 else None,
        "ema50":     round(ema50, 2) if ema50 else None,
        "rsi":       r,
        "macd":      m.get("trend"),
        "notes":     notes
    }
