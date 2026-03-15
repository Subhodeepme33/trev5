"""
TradeEdge Pro — Swing Trade Scanner
Scans watchlist stocks for swing trade opportunities with precise
entry, stop loss, and target levels.
"""

from core.indicators import (
    closes, highs, lows, volumes,
    ema_value, rsi, macd, atr,
    bollinger_bands, volume_surge,
    find_swing_levels, trend_strength
)


# ════════════════════════════════════════════════════════════════
#  Pattern Detection
# ════════════════════════════════════════════════════════════════

def detect_breakout(candles: list, lookback: int = 20) -> dict:
    """
    Detects a breakout above recent resistance with volume confirmation.
    """
    if len(candles) < lookback + 2:
        return {}

    levels   = find_swing_levels(candles[:-1], lookback)
    resistance = levels.get("resistance", 0)
    ltp      = candles[-1]["close"]
    vol      = volume_surge(candles)

    if ltp > resistance and vol["surge"]:
        atr_val  = atr(candles) or (ltp * 0.01)
        return {
            "pattern":   "Breakout",
            "entry":     round(ltp, 2),
            "sl":        round(resistance - atr_val * 0.5, 2),
            "target1":   round(ltp + atr_val * 2, 2),
            "target2":   round(ltp + atr_val * 4, 2),
            "sl_pct":    round((ltp - (resistance - atr_val * 0.5)) / ltp * 100, 2),
            "vol_ratio": vol["ratio"],
            "confidence": min(90, 60 + int(vol["ratio"] * 10))
        }
    return {}


def detect_pullback_to_ema(candles: list) -> dict:
    """
    Detects a healthy pullback to EMA21 in an uptrend — classic buy-the-dip.
    """
    c    = closes(candles)
    h    = highs(candles)
    l    = lows(candles)
    ltp  = c[-1]

    e21  = ema_value(c, 21)
    e50  = ema_value(c, 50)
    e9   = ema_value(c, 9)
    r    = rsi(c)
    m    = macd(c)
    a    = atr(candles) or (ltp * 0.01)

    if not all([e21, e50, e9, r, m]):
        return {}

    # Conditions: uptrend + pullback to EMA21 + RSI not oversold
    in_uptrend       = e9 > e21 > e50
    near_ema21       = abs(ltp - e21) / e21 < 0.015   # within 1.5%
    rsi_healthy      = 35 < r < 60
    macd_ok          = m.get("trend") in ("bullish", "neutral")
    prev_high        = max(h[-20:])

    if in_uptrend and near_ema21 and rsi_healthy and macd_ok:
        return {
            "pattern":   "Pullback to EMA21",
            "entry":     round(ltp, 2),
            "sl":        round(e21 - a * 1.0, 2),
            "target1":   round(prev_high, 2),
            "target2":   round(prev_high + a * 2, 2),
            "sl_pct":    round((ltp - (e21 - a)) / ltp * 100, 2),
            "vol_ratio": 1.0,
            "confidence": 75
        }
    return {}


def detect_double_bottom(candles: list, tolerance: float = 0.02) -> dict:
    """
    Detects a double bottom reversal pattern.
    """
    if len(candles) < 30:
        return {}

    l    = lows(candles[-30:])
    c    = closes(candles)
    ltp  = c[-1]
    a    = atr(candles) or (ltp * 0.01)

    # Find two lows close to each other
    min1_idx = l.index(min(l))
    remaining = l[:min1_idx] + [999999] + l[min1_idx+1:]
    min2_idx  = remaining.index(min(remaining))

    min1 = l[min1_idx]
    min2 = l[min2_idx]

    if abs(min1 - min2) / min1 < tolerance and ltp > min(min1, min2) * 1.03:
        neckline = max(candles[-30:], key=lambda x: x["high"])["high"]
        if ltp > neckline * 0.98:
            return {
                "pattern":   "Double Bottom",
                "entry":     round(ltp, 2),
                "sl":        round(min(min1, min2) - a * 0.5, 2),
                "target1":   round(neckline + (neckline - min1) * 0.5, 2),
                "target2":   round(neckline + (neckline - min1), 2),
                "sl_pct":    round((ltp - (min(min1, min2) - a * 0.5)) / ltp * 100, 2),
                "vol_ratio": 1.0,
                "confidence": 70
            }
    return {}


def detect_bull_flag(candles: list) -> dict:
    """
    Detects a bull flag: strong move up, then tight consolidation.
    """
    if len(candles) < 25:
        return {}

    c   = closes(candles)
    ltp = c[-1]
    a   = atr(candles) or (ltp * 0.01)

    pole_start   = min(c[-20:-10])
    pole_end     = max(c[-20:-10])
    pole_gain    = (pole_end - pole_start) / pole_start

    flag_high    = max(c[-10:])
    flag_low     = min(c[-10:])
    flag_range   = (flag_high - flag_low) / flag_high

    if pole_gain > 0.05 and flag_range < 0.04 and ltp > flag_low * 1.005:
        target_move = pole_end - pole_start
        return {
            "pattern":   "Bull Flag",
            "entry":     round(flag_high * 1.001, 2),
            "sl":        round(flag_low - a * 0.3, 2),
            "target1":   round(flag_high + target_move * 0.6, 2),
            "target2":   round(flag_high + target_move, 2),
            "sl_pct":    round((flag_high - (flag_low - a * 0.3)) / flag_high * 100, 2),
            "vol_ratio": 1.0,
            "confidence": 78
        }
    return {}


# ════════════════════════════════════════════════════════════════
#  Main Scanner
# ════════════════════════════════════════════════════════════════

def scan_swing_trade(symbol: str, candles: list, config: dict) -> dict:
    """
    Run all pattern detectors on a stock.
    Returns best opportunity dict or empty dict if no setup found.
    """
    if len(candles) < 55:
        return {}

    trend = trend_strength(candles)

    # Skip stocks in downtrend
    if trend["direction"] == "downtrend":
        return {}

    ltp     = candles[-1]["close"]
    a       = atr(candles) or (ltp * 0.01)
    r       = trend.get("rsi", 50) or 50

    # Run pattern detectors
    setups = []
    for detector in [detect_breakout, detect_pullback_to_ema,
                     detect_double_bottom, detect_bull_flag]:
        result = detector(candles)
        if result:
            setups.append(result)

    if not setups:
        return {}

    # Pick the highest-confidence setup
    best = max(setups, key=lambda x: x["confidence"])

    entry   = best["entry"]
    sl      = best["sl"]
    t1      = best["target1"]
    t2      = best["target2"]
    risk    = entry - sl
    reward1 = t1 - entry
    rr      = round(reward1 / risk, 1) if risk > 0 else 0

    # Position sizing (risk 2% of capital)
    capital  = config.get("CAPITAL", 100000)
    max_risk = capital * config.get("MAX_RISK_PER_TRADE", 0.02)
    qty      = max(1, int(max_risk / risk)) if risk > 0 else 1

    return {
        "symbol":    symbol,
        "type":      "SWING",
        "pattern":   best["pattern"],
        "ltp":       round(ltp, 2),
        "entry":     entry,
        "sl":        sl,
        "target1":   t1,
        "target2":   t2,
        "rr_ratio":  f"{rr}:1",
        "rr_num":    rr,
        "sl_pct":    best["sl_pct"],
        "qty":       qty,
        "max_loss":  round(qty * risk, 0),
        "max_gain1": round(qty * reward1, 0),
        "holding":   "5–12 days",
        "confidence":best["confidence"],
        "trend":     trend["direction"],
        "rsi":       r,
        "macd":      trend.get("macd", ""),
        "ema9":      trend.get("ema9"),
        "ema21":     trend.get("ema21"),
        "vol_surge": best.get("vol_ratio", 1.0) >= 1.5,
    }


def run_swing_scanner(kite, watchlist: list, config: dict,
                      get_historical_fn) -> list:
    """
    Scans the full watchlist and returns all valid swing trade setups,
    sorted by confidence score.
    """
    results = []
    total   = len(watchlist)

    print(f"\n🔍 Scanning {total} stocks for swing trade setups...\n")

    for i, symbol in enumerate(watchlist, 1):
        print(f"  [{i:02d}/{total}] Scanning {symbol}...", end="  ")
        try:
            candles = get_historical_fn(kite, symbol, days=90, interval="day")
            if not candles:
                print("No data")
                continue
            result = scan_swing_trade(symbol, candles, config)
            if result:
                results.append(result)
                print(f"✅ {result['pattern']} — Entry ₹{result['entry']} | SL ₹{result['sl']} | T1 ₹{result['target1']}")
            else:
                print("No setup")
        except Exception as e:
            print(f"Error: {e}")

    results.sort(key=lambda x: x["confidence"], reverse=True)
    print(f"\n✅ Found {len(results)} swing trade setups.\n")
    return results
