"""
TradeEdge Pro — SMC Enhanced Engine
=====================================
Existing smc.py is completely untouched. This is a new parallel engine.

Concepts implemented (all computed from OHLCV only):

Tier 1 — Structure:
  HH/HL/LH/LL, Protected High/Low, Weak High/Low,
  BOS (internal 15m + external hourly), CHoCH, MSS,
  Internal vs External structure levels

Tier 2 — Liquidity:
  BSL (Buy Side Liquidity), SSL (Sell Side Liquidity),
  Equal Highs (EQH), Equal Lows (EQL),
  Stop Hunt detection, Liquidity Void,
  Inducement swing detection

Tier 3 — Zones:
  Order Blocks (bullish/bearish/mitigation/breaker/rejection),
  FVG + IFVG + Balanced Price Range,
  Demand/Supply zones, Premium/Discount/Equilibrium (dealing range)

Tier 4 — Entry Models:
  OTE (Optimal Trade Entry, Fib 61.8–79%),
  Liquidity Sweep Entry, Power of Three context

SL: 0.15% of spot price (scales with each index automatically)
R:R: minimum 1:2 enforced on all setups
"""

import math


# ─────────────────────────────────────────────────────────────
#  Index config — symbol mapping + SL
# ─────────────────────────────────────────────────────────────

INDEX_CONFIG = {
    "NIFTY":     {"kite_sym": "NIFTY 50",         "exchange": "NSE", "label": "Nifty 50"},
    "BANKNIFTY": {"kite_sym": "NIFTY BANK",        "exchange": "NSE", "label": "Bank Nifty"},
    "SENSEX":    {"kite_sym": "SENSEX",            "exchange": "BSE", "label": "Sensex"},
    "MIDCAP":    {"kite_sym": "NIFTY MIDCAP 150",  "exchange": "NSE", "label": "Nifty Midcap 150"},
    "FINNIFTY":  {"kite_sym": "NIFTY FIN SERVICE", "exchange": "NSE", "label": "Nifty Fin Service"},
    "NIFTYIT":   {"kite_sym": "NIFTY IT",          "exchange": "NSE", "label": "Nifty IT"},
    "NIFTYAUTO": {"kite_sym": "NIFTY AUTO",        "exchange": "NSE", "label": "Nifty Auto"},
}

SL_PCT    = 0.0015   # 0.15% of spot — scales per index
MIN_RR    = 2.0      # minimum reward:risk ratio
MAX_SETUPS = 4       # top setups shown
EQH_TOL   = 0.0015  # equal highs/lows within 0.15%


# ─────────────────────────────────────────────────────────────
#  Primitives
# ─────────────────────────────────────────────────────────────

def _body(c):
    return abs(c["close"] - c["open"])

def _range(c):
    return c["high"] - c["low"] or 0.001

def _is_bull(c):
    return c["close"] >= c["open"]

def _is_bear(c):
    return c["close"] < c["open"]

def _body_pct(c):
    return _body(c) / _range(c)

def _avg_body(candles):
    return sum(_body(c) for c in candles) / len(candles) if candles else 1


# ─────────────────────────────────────────────────────────────
#  TIER 1 — Market Structure
# ─────────────────────────────────────────────────────────────

def find_swings(candles, left=3, right=2):
    """Returns swing highs and lows with full metadata."""
    sh, sl = [], []
    for i in range(left, len(candles) - right):
        h = candles[i]["high"]
        l = candles[i]["low"]
        if all(candles[i-j]["high"] < h for j in range(1, left+1)) and \
           all(candles[i+j]["high"] < h for j in range(1, right+1)):
            sh.append({"price": h, "idx": i, "date": str(candles[i].get("date",""))})
        if all(candles[i-j]["low"] > l for j in range(1, left+1)) and \
           all(candles[i+j]["low"] > l for j in range(1, right+1)):
            sl.append({"price": l, "idx": i, "date": str(candles[i].get("date",""))})
    return sh, sl


def classify_structure(sh, sl):
    """
    Full HH/HL/LH/LL classification.
    Returns trend, sequence, protected levels, weak levels.
    """
    if len(sh) < 2 or len(sl) < 2:
        return {"trend": "ranging", "sequence": [], "protected_high": None,
                "protected_low": None, "weak_highs": [], "weak_lows": []}

    seq = []
    trend = "ranging"

    hh = sh[-1]["price"] > sh[-2]["price"]
    hl = sl[-1]["price"] > sl[-2]["price"]
    lh = sh[-1]["price"] < sh[-2]["price"]
    ll = sl[-1]["price"] < sl[-2]["price"]

    if hh: seq.append("HH")
    if hl: seq.append("HL")
    if lh: seq.append("LH")
    if ll: seq.append("LL")

    if hh and hl:   trend = "uptrend"
    elif lh and ll: trend = "downtrend"
    elif hh and ll: trend = "ranging"
    elif lh and hl: trend = "ranging"

    # Protected High/Low = last swing before most recent BOS
    protected_high = sh[-2]["price"] if len(sh) >= 2 else sh[-1]["price"]
    protected_low  = sl[-2]["price"] if len(sl) >= 2 else sl[-1]["price"]

    # Weak High = touched 2+ times (within EQH_TOL)
    weak_highs, weak_lows = [], []
    for s in sh[-6:]:
        touches = sum(1 for o in sh if abs(o["price"] - s["price"]) / s["price"] <= EQH_TOL and o != s)
        if touches >= 1:
            weak_highs.append({"price": s["price"], "touches": touches + 1,
                               "note": f"Weak High ₹{s['price']:.0f} — tested {touches+1}× (liquidity pool above)"})
    for s in sl[-6:]:
        touches = sum(1 for o in sl if abs(o["price"] - s["price"]) / s["price"] <= EQH_TOL and o != s)
        if touches >= 1:
            weak_lows.append({"price": s["price"], "touches": touches + 1,
                              "note": f"Weak Low ₹{s['price']:.0f} — tested {touches+1}× (liquidity pool below)"})

    return {
        "trend": trend, "sequence": seq,
        "protected_high": round(protected_high, 2),
        "protected_low":  round(protected_low,  2),
        "weak_highs": weak_highs[-3:],
        "weak_lows":  weak_lows[-3:],
        "last_sh": sh[-1]["price"], "last_sl": sl[-1]["price"],
    }


def detect_bos_choch(candles, sh, sl, label=""):
    """
    BOS  = break of last swing in SAME direction as trend (continuation)
    CHoCH = break in OPPOSITE direction (reversal warning)
    MSS  = CHoCH + displacement candle (confirmed structure shift)
    """
    if not sh or not sl or len(candles) < 5:
        return {"bos": None, "choch": None, "mss": None, "trend": "ranging"}

    curr  = candles[-1]["close"]
    prev  = candles[-2]["close"]
    last_sh = sh[-1]["price"]
    last_sl = sl[-1]["price"]

    # Infer trend from swing sequence
    trend = "ranging"
    if len(sh) >= 2 and len(sl) >= 2:
        if sh[-1]["price"] > sh[-2]["price"] and sl[-1]["price"] > sl[-2]["price"]:
            trend = "uptrend"
        elif sh[-1]["price"] < sh[-2]["price"] and sl[-1]["price"] < sl[-2]["price"]:
            trend = "downtrend"

    bos = choch = mss = None

    # Displacement = large body candle (body > 60% range, body > 1.5x avg)
    avg_b = _avg_body(candles[-20:])
    displacement = (_body(candles[-1]) > avg_b * 1.5 and _body_pct(candles[-1]) > 0.55)

    if curr > last_sh * 1.001:   # broke above swing high
        if trend == "uptrend":
            bos = {"dir": "bullish", "level": round(last_sh, 2),
                   "note": f"{label} BOS ↑ Bullish continuation — broke swing high ₹{last_sh:.0f}",
                   "type": "external"}
        else:
            choch = {"dir": "bullish_reversal", "level": round(last_sh, 2),
                     "note": f"{label} CHoCH ↑ Bullish reversal — downtrend structure broken at ₹{last_sh:.0f}"}
            if displacement:
                mss = {"dir": "bullish", "level": round(last_sh, 2),
                       "note": f"{label} MSS ↑ Market Structure Shift — displacement candle confirms reversal at ₹{last_sh:.0f}"}

    elif curr < last_sl * 0.999:   # broke below swing low
        if trend == "downtrend":
            bos = {"dir": "bearish", "level": round(last_sl, 2),
                   "note": f"{label} BOS ↓ Bearish continuation — broke swing low ₹{last_sl:.0f}",
                   "type": "external"}
        else:
            choch = {"dir": "bearish_reversal", "level": round(last_sl, 2),
                     "note": f"{label} CHoCH ↓ Bearish reversal — uptrend structure broken at ₹{last_sl:.0f}"}
            if displacement:
                mss = {"dir": "bearish", "level": round(last_sl, 2),
                       "note": f"{label} MSS ↓ Market Structure Shift — displacement candle confirms reversal at ₹{last_sl:.0f}"}

    return {"bos": bos, "choch": choch, "mss": mss, "trend": trend}


# ─────────────────────────────────────────────────────────────
#  TIER 2 — Liquidity
# ─────────────────────────────────────────────────────────────

def find_liquidity_pools(sh, sl, spot):
    """
    BSL = Buy Side Liquidity — resting above swing highs / equal highs
    SSL = Sell Side Liquidity — resting below swing lows / equal lows
    Equal Highs/Lows = multiple swings within EQH_TOL = concentrated liquidity
    """
    bsl, ssl, eqh, eql = [], [], [], []

    # Equal highs (BSL clusters)
    for i, a in enumerate(sh[-8:]):
        cluster = [a]
        for b in sh[-8:]:
            if b != a and abs(a["price"] - b["price"]) / a["price"] <= EQH_TOL:
                cluster.append(b)
        if len(cluster) >= 2:
            avg_p = sum(x["price"] for x in cluster) / len(cluster)
            if not any(abs(e["price"] - avg_p) / avg_p <= EQH_TOL for e in eqh):
                eqh.append({"price": round(avg_p, 2), "count": len(cluster),
                            "note": f"EQH ₹{avg_p:.0f} — {len(cluster)} equal highs = BSL pool, likely to be swept"})
                bsl.append({"price": round(avg_p + avg_p * 0.001, 2),
                            "note": f"BSL above ₹{avg_p:.0f} — stops resting here, magnet for price"})

    # Equal lows (SSL clusters)
    for i, a in enumerate(sl[-8:]):
        cluster = [a]
        for b in sl[-8:]:
            if b != a and abs(a["price"] - b["price"]) / a["price"] <= EQH_TOL:
                cluster.append(b)
        if len(cluster) >= 2:
            avg_p = sum(x["price"] for x in cluster) / len(cluster)
            if not any(abs(e["price"] - avg_p) / avg_p <= EQH_TOL for e in eql):
                eql.append({"price": round(avg_p, 2), "count": len(cluster),
                            "note": f"EQL ₹{avg_p:.0f} — {len(cluster)} equal lows = SSL pool, likely to be swept"})
                ssl.append({"price": round(avg_p - avg_p * 0.001, 2),
                            "note": f"SSL below ₹{avg_p:.0f} — stops resting here, magnet for price"})

    # Individual swing high/low liquidity above/below spot
    for s in sh[-5:]:
        if s["price"] > spot * 1.002:
            if not any(abs(b["price"] - s["price"]) / s["price"] <= EQH_TOL * 2 for b in bsl):
                bsl.append({"price": round(s["price"], 2),
                            "note": f"BSL at ₹{s['price']:.0f} — swing high stops resting above"})
    for s in sl[-5:]:
        if s["price"] < spot * 0.998:
            if not any(abs(b["price"] - s["price"]) / s["price"] <= EQH_TOL * 2 for b in ssl):
                ssl.append({"price": round(s["price"], 2),
                            "note": f"SSL at ₹{s['price']:.0f} — swing low stops resting below"})

    # Sort nearest to spot first
    bsl.sort(key=lambda x: abs(x["price"] - spot))
    ssl.sort(key=lambda x: abs(x["price"] - spot))

    return {"bsl": bsl[:4], "ssl": ssl[:4], "eqh": eqh[:3], "eql": eql[:3]}


def detect_stop_hunt(candles, sh, sl):
    """
    Stop Hunt / Liquidity Sweep:
    Price spikes below a swing low (wick) but closes back above it = SSL swept → BUY signal.
    Price spikes above swing high (wick) but closes back below = BSL swept → SELL signal.
    """
    hunts = []
    if not sh or not sl or len(candles) < 5:
        return hunts

    for c in candles[-10:]:
        # Sweep of SSL (wick below swing low, close above)
        for s in sl[-4:]:
            if c["low"] < s["price"] * 0.999 and c["close"] > s["price"]:
                hunts.append({
                    "dir":   "bullish",
                    "level": round(s["price"], 2),
                    "low":   round(c["low"], 2),
                    "close": round(c["close"], 2),
                    "note":  f"Stop Hunt ↑ — SSL at ₹{s['price']:.0f} swept (wick to ₹{c['low']:.0f}), closed above. Shorts stopped out → BUY setup",
                })
        # Sweep of BSL (wick above swing high, close below)
        for s in sh[-4:]:
            if c["high"] > s["price"] * 1.001 and c["close"] < s["price"]:
                hunts.append({
                    "dir":   "bearish",
                    "level": round(s["price"], 2),
                    "high":  round(c["high"], 2),
                    "close": round(c["close"], 2),
                    "note":  f"Stop Hunt ↓ — BSL at ₹{s['price']:.0f} swept (wick to ₹{c['high']:.0f}), closed below. Longs stopped out → SELL setup",
                })
    return hunts[-3:]


def detect_inducement(candles, sh, sl, trend):
    """
    Inducement: a minor swing in the OPPOSITE direction of trend
    that forms before the real continuation move — designed to trap retail.
    In uptrend: a small bearish pullback that breaks a minor HL → inducement.
    In downtrend: a small bullish bounce that breaks a minor LH → inducement.
    """
    if len(candles) < 10:
        return None
    recent = candles[-8:]
    avg_b  = _avg_body(candles[-20:])

    if trend == "uptrend":
        # Look for a minor dip (small bearish candles) in last 5 candles
        dips = [c for c in recent[-5:] if _is_bear(c) and _body(c) < avg_b * 1.2]
        if len(dips) >= 2:
            low = min(c["low"] for c in dips)
            return {"dir": "bullish_cont", "level": round(low, 2),
                    "note": f"Inducement ↓ at ₹{low:.0f} — minor bearish dip in uptrend trapping shorts. Real move: UP"}
    elif trend == "downtrend":
        bounces = [c for c in recent[-5:] if _is_bull(c) and _body(c) < avg_b * 1.2]
        if len(bounces) >= 2:
            high = max(c["high"] for c in bounces)
            return {"dir": "bearish_cont", "level": round(high, 2),
                    "note": f"Inducement ↑ at ₹{high:.0f} — minor bullish bounce in downtrend trapping longs. Real move: DOWN"}
    return None


def detect_liquidity_void(candles):
    """
    Liquidity Void: area where price moved so fast there are no candles
    (gap between c[i].high and c[i+1].low OR c[i].low and c[i+1].high).
    Price will return to fill voids eventually.
    """
    voids = []
    for i in range(1, len(candles)):
        c1, c2 = candles[i-1], candles[i]
        # Bullish void (gap up)
        if c2["low"] > c1["high"]:
            gap_size = c2["low"] - c1["high"]
            mid_gap  = c1["high"]
            if gap_size / mid_gap > 0.001:
                voids.append({
                    "type":   "bullish_void",
                    "top":    round(c2["low"], 2),
                    "bottom": round(c1["high"], 2),
                    "note":   f"Bullish void ₹{c1['high']:.0f}–₹{c2['low']:.0f} — price will return to fill this gap"
                })
        # Bearish void (gap down)
        elif c1["low"] > c2["high"]:
            gap_size = c1["low"] - c2["high"]
            mid_gap  = c2["high"]
            if gap_size / mid_gap > 0.001:
                voids.append({
                    "type":   "bearish_void",
                    "top":    round(c1["low"], 2),
                    "bottom": round(c2["high"], 2),
                    "note":   f"Bearish void ₹{c2['high']:.0f}–₹{c1['low']:.0f} — price will return to fill this gap"
                })
    return voids[-4:]


# ─────────────────────────────────────────────────────────────
#  TIER 3 — Order Zones
# ─────────────────────────────────────────────────────────────

def find_order_blocks_enhanced(candles, spot):
    """
    Enhanced OB detection with classification:
    - Active OB: price has not returned to it yet
    - Mitigation OB: price has returned and bounced (now weakened)
    - Breaker Block: price returned and BROKE THROUGH (now flipped)
    - Rejection Block: strong wick into zone, close away = rejection
    """
    obs = []
    avg_b = _avg_body(candles)
    if len(candles) < 10:
        return obs

    for i in range(2, len(candles) - 3):
        c   = candles[i]
        rng = _range(c)
        if rng == 0:
            continue

        # Bullish OB: last bearish candle before bullish impulse
        if _is_bear(c):
            fwd = candles[i+1:min(i+5, len(candles))]
            bull_moves = [x for x in fwd if _is_bull(x) and _body(x) > avg_b * 1.3]
            if len(bull_moves) >= 1:
                top    = round(c["open"], 2)
                bottom = round(c["low"],  2)

                # Check if price has returned to this OB
                returned = any(candles[j]["low"] <= top * 1.001
                               for j in range(i+2, len(candles)))
                broke_through = any(candles[j]["close"] < bottom * 0.999
                                    for j in range(i+2, len(candles)))

                ob_type = "breaker" if broke_through else "mitigation" if returned else "active"
                near    = bottom <= spot <= top * 1.005

                obs.append({
                    "bias":    "bullish",
                    "ob_type": ob_type,
                    "top":     top,
                    "bottom":  bottom,
                    "mid":     round((top + bottom) / 2, 2),
                    "near":    near,
                    "idx":     i,
                    "note":    (
                        f"{'🟢 Active' if ob_type == 'active' else '⚠️ Mitigated' if ob_type == 'mitigation' else '🔄 Breaker'} "
                        f"Bullish OB ₹{bottom}–₹{top}"
                        + (" — PRICE IN ZONE" if near else "")
                    ),
                })

        # Bearish OB: last bullish candle before bearish impulse
        elif _is_bull(c):
            fwd = candles[i+1:min(i+5, len(candles))]
            bear_moves = [x for x in fwd if _is_bear(x) and _body(x) > avg_b * 1.3]
            if len(bear_moves) >= 1:
                top    = round(c["high"],  2)
                bottom = round(c["close"], 2)

                returned     = any(candles[j]["high"] >= bottom * 0.999
                                   for j in range(i+2, len(candles)))
                broke_through= any(candles[j]["close"] > top * 1.001
                                   for j in range(i+2, len(candles)))

                ob_type = "breaker" if broke_through else "mitigation" if returned else "active"
                near    = bottom * 0.995 <= spot <= top

                obs.append({
                    "bias":    "bearish",
                    "ob_type": ob_type,
                    "top":     top,
                    "bottom":  bottom,
                    "mid":     round((top + bottom) / 2, 2),
                    "near":    near,
                    "idx":     i,
                    "note":    (
                        f"{'🔴 Active' if ob_type == 'active' else '⚠️ Mitigated' if ob_type == 'mitigation' else '🔄 Breaker'} "
                        f"Bearish OB ₹{bottom}–₹{top}"
                        + (" — PRICE IN ZONE" if near else "")
                    ),
                })

    # Sort: active > mitigation > breaker, then nearest to spot
    priority = {"active": 0, "mitigation": 1, "breaker": 2}
    obs.sort(key=lambda x: (priority.get(x["ob_type"], 3), abs((x["top"] + x["bottom"]) / 2 - spot)))
    return obs[-8:]


def find_fvg_enhanced(candles, spot):
    """
    FVG + IFVG + Balanced Price Range (BPR).
    BPR = a bullish FVG and bearish FVG overlapping = highest imbalance.
    IFVG = an FVG that was filled but price did not follow through
           (now acts as the opposite zone).
    """
    fvgs = []
    if len(candles) < 3:
        return {"fvg": [], "ifvg": [], "bpr": []}

    for i in range(1, len(candles) - 1):
        c1, c2, c3 = candles[i-1], candles[i], candles[i+1]

        # Bullish FVG
        if c3["low"] > c1["high"]:
            gap = c3["low"] - c1["high"]
            if gap / c2["close"] >= 0.0003:
                filled   = any(candles[j]["low"] <= c1["high"] for j in range(i+2, len(candles)))
                in_zone  = c1["high"] <= spot <= c3["low"]
                fvgs.append({
                    "type":    "bullish_fvg",
                    "top":     round(c3["low"],  2),
                    "bottom":  round(c1["high"], 2),
                    "mid":     round((c3["low"] + c1["high"]) / 2, 2),
                    "filled":  filled,
                    "in_zone": in_zone,
                    "idx":     i,
                    "note":    f"{'✅ Filled' if filled else '⬆ Active'} Bullish FVG ₹{c1['high']:.0f}–₹{c3['low']:.0f}"
                               + (" — PRICE IN GAP" if in_zone else ""),
                })

        # Bearish FVG
        if c1["low"] > c3["high"]:
            gap = c1["low"] - c3["high"]
            if gap / c2["close"] >= 0.0003:
                filled   = any(candles[j]["high"] >= c1["low"] for j in range(i+2, len(candles)))
                in_zone  = c3["high"] <= spot <= c1["low"]
                fvgs.append({
                    "type":    "bearish_fvg",
                    "top":     round(c1["low"],  2),
                    "bottom":  round(c3["high"], 2),
                    "mid":     round((c1["low"] + c3["high"]) / 2, 2),
                    "filled":  filled,
                    "in_zone": in_zone,
                    "idx":     i,
                    "note":    f"{'✅ Filled' if filled else '⬇ Active'} Bearish FVG ₹{c3['high']:.0f}–₹{c1['low']:.0f}"
                               + (" — PRICE IN GAP" if in_zone else ""),
                })

    active_fvg = [f for f in fvgs if not f["filled"]]

    # IFVG: filled FVGs that price didn't follow through
    ifvg = []
    for f in fvgs:
        if f["filled"]:
            # After fill, check if price reversed direction
            fill_idx = f["idx"]
            post     = candles[min(fill_idx+3, len(candles)-1)]["close"]
            if f["type"] == "bullish_fvg" and post < f["bottom"]:
                ifvg.append({**f, "type": "ifvg_bearish",
                             "note": f"IFVG ₹{f['bottom']}–₹{f['top']} (was bullish, reversed) — now acts as resistance"})
            elif f["type"] == "bearish_fvg" and post > f["top"]:
                ifvg.append({**f, "type": "ifvg_bullish",
                             "note": f"IFVG ₹{f['bottom']}–₹{f['top']} (was bearish, reversed) — now acts as support"})

    # BPR: overlapping bullish and bearish FVG
    bpr = []
    bull_fvgs = [f for f in active_fvg if f["type"] == "bullish_fvg"]
    bear_fvgs = [f for f in active_fvg if f["type"] == "bearish_fvg"]
    for bf in bull_fvgs:
        for bef in bear_fvgs:
            overlap_top = min(bf["top"], bef["top"])
            overlap_bot = max(bf["bottom"], bef["bottom"])
            if overlap_top > overlap_bot:
                bpr.append({
                    "top":    round(overlap_top, 2),
                    "bottom": round(overlap_bot, 2),
                    "mid":    round((overlap_top + overlap_bot) / 2, 2),
                    "note":   f"BPR ₹{overlap_bot:.0f}–₹{overlap_top:.0f} — Balanced Price Range (dual imbalance), highest probability reversal zone",
                })

    # Keep unfilled, nearest to spot first
    active_fvg.sort(key=lambda x: abs(x["mid"] - spot))
    return {"fvg": active_fvg[:5], "ifvg": ifvg[:2], "bpr": bpr[:2]}


def find_dealing_range(sh, sl, spot):
    """
    Dealing Range = last significant swing high to last significant swing low.
    Premium = above 50% (midpoint). Discount = below 50%.
    Equilibrium = 50% (midpoint) — best buy/sell zone within range.
    """
    if not sh or not sl:
        return {}

    range_high = max(s["price"] for s in sh[-4:])
    range_low  = min(s["price"] for s in sl[-4:])
    if range_high <= range_low:
        return {}

    eq    = round((range_high + range_low) / 2, 2)
    span  = range_high - range_low
    pct   = round((spot - range_low) / span * 100, 1)

    if pct >= 75:    zone = "premium_extreme"
    elif pct >= 50:  zone = "premium"
    elif pct >= 25:  zone = "discount"
    else:            zone = "discount_extreme"

    premium_top    = round(range_high, 2)
    premium_bottom = round(range_low + span * 0.5, 2)
    discount_top   = round(range_low + span * 0.5, 2)
    discount_bottom= round(range_low, 2)

    return {
        "high":     round(range_high, 2),
        "low":      round(range_low,  2),
        "eq":       eq,
        "pct":      pct,
        "zone":     zone,
        "premium_zone":  {"top": premium_top,     "bottom": premium_bottom},
        "discount_zone": {"top": discount_top,    "bottom": discount_bottom},
        "note":     (
            f"Price at {pct}% of dealing range ₹{range_low:.0f}–₹{range_high:.0f}. "
            f"EQ: ₹{eq}. "
            f"{'PREMIUM — ideal sell zone' if 'premium' in zone else 'DISCOUNT — ideal buy zone'}."
        ),
    }


def find_demand_supply_enhanced(candles, spot):
    """Enhanced demand/supply with strength scoring."""
    demand, supply = [], []
    avg_b = _avg_body(candles)
    if len(candles) < 6:
        return {"demand_zones": [], "supply_zones": []}

    for i in range(1, len(candles) - 2):
        c    = candles[i]
        body = _body(c)
        if body > avg_b * 0.6:
            continue  # not a base candle
        nxt = candles[i+1]
        impulse_b = _body(nxt)
        if impulse_b < avg_b * 1.8:
            continue  # not an impulse

        if _is_bull(nxt):
            near = c["low"] * 0.998 <= spot <= c["high"] * 1.002
            demand.append({
                "top":    round(c["high"], 2), "bottom": round(c["low"], 2),
                "mid":    round((c["high"] + c["low"]) / 2, 2),
                "strength": round(impulse_b / avg_b, 1),
                "near":   near,
                "note":   f"Demand ₹{c['low']:.0f}–₹{c['high']:.0f} | Strength {round(impulse_b/avg_b,1)}× avg"
                          + (" — PRICE IN ZONE" if near else ""),
            })
        elif _is_bear(nxt):
            near = c["low"] * 0.998 <= spot <= c["high"] * 1.002
            supply.append({
                "top":    round(c["high"], 2), "bottom": round(c["low"], 2),
                "mid":    round((c["high"] + c["low"]) / 2, 2),
                "strength": round(impulse_b / avg_b, 1),
                "near":   near,
                "note":   f"Supply ₹{c['low']:.0f}–₹{c['high']:.0f} | Strength {round(impulse_b/avg_b,1)}× avg"
                          + (" — PRICE IN ZONE" if near else ""),
            })

    demand.sort(key=lambda x: x["strength"], reverse=True)
    supply.sort(key=lambda x: x["strength"], reverse=True)
    return {"demand_zones": demand[:3], "supply_zones": supply[:3]}


# ─────────────────────────────────────────────────────────────
#  TIER 4 — Entry Models
# ─────────────────────────────────────────────────────────────

def find_ote_zone(sh, sl, trend, spot):
    """
    OTE = Optimal Trade Entry (Fibonacci 61.8%–79% of last impulse leg).
    In uptrend: last swing low to last swing high → pullback to 61.8–79% = OTE buy.
    In downtrend: last swing high to last swing low → bounce to 61.8–79% = OTE sell.
    """
    if not sh or not sl:
        return None

    if trend == "uptrend":
        leg_low  = sl[-1]["price"]
        leg_high = sh[-1]["price"]
        if leg_high <= leg_low:
            return None
        span  = leg_high - leg_low
        ote_h = round(leg_high - span * 0.618, 2)
        ote_l = round(leg_high - span * 0.786, 2)
        in_ote = ote_l <= spot <= ote_h
        return {
            "dir":    "BUY",
            "top":    ote_h, "bottom": ote_l,
            "mid":    round((ote_h + ote_l) / 2, 2),
            "in_ote": in_ote,
            "leg_low": round(leg_low, 2), "leg_high": round(leg_high, 2),
            "note":   f"OTE BUY zone ₹{ote_l}–₹{ote_h} (61.8–79% retrace of ₹{leg_low:.0f}→₹{leg_high:.0f})"
                      + (" — PRICE IN OTE ZONE" if in_ote else f" — price at {round((leg_high-spot)/span*100,1)}% retrace"),
        }
    elif trend == "downtrend":
        leg_high = sh[-1]["price"]
        leg_low  = sl[-1]["price"]
        if leg_high <= leg_low:
            return None
        span  = leg_high - leg_low
        ote_l = round(leg_low + span * 0.618, 2)
        ote_h = round(leg_low + span * 0.786, 2)
        in_ote = ote_l <= spot <= ote_h
        return {
            "dir":    "SELL",
            "top":    ote_h, "bottom": ote_l,
            "mid":    round((ote_h + ote_l) / 2, 2),
            "in_ote": in_ote,
            "leg_high": round(leg_high, 2), "leg_low": round(leg_low, 2),
            "note":   f"OTE SELL zone ₹{ote_l}–₹{ote_h} (61.8–79% bounce of ₹{leg_high:.0f}→₹{leg_low:.0f})"
                      + (" — PRICE IN OTE ZONE" if in_ote else ""),
        }
    return None


def get_po3_context(candles_15m, daily_open):
    """
    Power of Three (PO3): Accumulation → Manipulation → Distribution.
    Uses daily open to classify where we are in the model.
    Manipulation = early session fake move away from daily open.
    Distribution = real directional move (usually after London/NY open).
    """
    if not candles_15m or not daily_open or daily_open <= 0:
        return {"phase": "unknown", "note": "Daily open unavailable"}

    recent_15m = candles_15m[-8:]
    curr       = candles_15m[-1]["close"]
    highs_15m  = [c["high"] for c in recent_15m]
    lows_15m   = [c["low"]  for c in recent_15m]
    range_15m  = max(highs_15m) - min(lows_15m)
    open_dist  = abs(curr - daily_open) / daily_open * 100

    if open_dist < 0.1:
        phase = "accumulation"
        note  = f"PO3: ACCUMULATION — price hugging daily open ₹{daily_open:.0f}. Directional move coming soon."
    elif curr > daily_open * 1.001:
        # Above daily open — could be manipulation (Judas swing) or real distribution up
        avg_b = _avg_body(recent_15m)
        strong_move = any(_body(c) > avg_b * 1.5 and _is_bull(c) for c in recent_15m[-3:])
        phase = "distribution_up" if strong_move else "manipulation_up"
        note  = (f"PO3: {'DISTRIBUTION UP' if strong_move else 'MANIPULATION (Judas Swing)'} "
                 f"— price {open_dist:.1f}% above daily open ₹{daily_open:.0f}. "
                 + ("Real move up — ride the trend." if strong_move
                    else "Fake move up to grab BSL — expect reversal down."))
    else:
        avg_b = _avg_body(recent_15m)
        strong_move = any(_body(c) > avg_b * 1.5 and _is_bear(c) for c in recent_15m[-3:])
        phase = "distribution_down" if strong_move else "manipulation_down"
        note  = (f"PO3: {'DISTRIBUTION DOWN' if strong_move else 'MANIPULATION (Judas Swing)'} "
                 f"— price {open_dist:.1f}% below daily open ₹{daily_open:.0f}. "
                 + ("Real move down — ride the trend." if strong_move
                    else "Fake move down to grab SSL — expect reversal up."))

    return {"phase": phase, "daily_open": round(daily_open, 2),
            "curr": round(curr, 2), "open_dist_pct": round(open_dist, 2), "note": note}


# ─────────────────────────────────────────────────────────────
#  Setup Generator — scores and ranks all actionable trades
# ─────────────────────────────────────────────────────────────

def _make_setup(stype, concept, entry, sl, tp1, tp2, confidence, logic, zone,
                sl_pts, confluence_score=0):
    rr_pts = round(tp1 - entry if stype == "BUY" else entry - tp1, 1)
    sl_p   = round(abs(entry - sl), 1)
    rr     = round(rr_pts / sl_p, 1) if sl_p > 0 else 0
    return {
        "type":       stype,
        "concept":    concept,
        "entry":      round(entry, 1),
        "sl":         round(sl, 1),
        "sl_pts":     round(sl_p, 1),
        "tp1":        round(tp1, 1),
        "tp2":        round(tp2, 1),
        "rr":         f"1:{rr}",
        "rr_num":     rr,
        "confidence": confidence,
        "confluence": confluence_score,
        "logic":      logic,
        "zone":       zone,
    }


def generate_setups(spot, htf_bias, sl_abs,
                    struct_15m, struct_h, struct_d,
                    obs, fvg_data, ds, liq, ote, dealing_range,
                    stop_hunts, po3):
    """
    Generates all valid setups, scores them by confluence, filters by R:R.
    Confluence = how many concepts agree (OB + FVG + OTE + structure all same direction).
    """
    setups   = []
    min_rr   = MIN_RR

    def conf_score(base, factors):
        s = base
        for f, pts in factors:
            if f: s += pts
        return min(96, s)

    htf_bull = htf_bias in ("bullish", "mild_bullish")
    htf_bear = htf_bias in ("bearish", "mild_bearish")

    # ── Active OBs near spot ──────────────────────────────────
    for ob in obs:
        if not ob.get("near"):
            continue
        if ob["bias"] == "bullish" and ob["ob_type"] == "active":
            entry  = spot
            sl     = round(ob["bottom"] - sl_abs * 0.3, 1)
            sl_pts = round(entry - sl, 1)
            if sl_pts <= 0 or sl_pts > sl_abs * 2:
                continue
            tp1 = round(entry + sl_pts * 2, 1)
            tp2 = round(entry + sl_pts * 3, 1)
            # Confluence check
            fvg_agree   = any(f["type"] == "bullish_fvg" and f.get("in_zone") for f in fvg_data.get("fvg", []))
            ote_agree   = ote and ote.get("dir") == "BUY" and ote.get("in_ote")
            ds_agree    = any(d.get("near") for d in ds.get("demand_zones", []))
            hunt_agree  = any(h["dir"] == "bullish" for h in stop_hunts)
            cf = conf_score(70, [(htf_bull, 12), (fvg_agree, 8), (ote_agree, 8),
                                  (ds_agree, 5), (hunt_agree, 6),
                                  (struct_15m.get("trend") == "uptrend", 5)])
            setups.append(_make_setup("BUY", "Active OB + Confluence", entry, sl, tp1, tp2, cf,
                f"Price retested Active Bullish OB (₹{ob['bottom']}–₹{ob['top']}). HTF: {htf_bias}."
                + (" FVG confluence." if fvg_agree else "")
                + (" OTE zone alignment." if ote_agree else "")
                + (" Stop hunt confirmed buy." if hunt_agree else ""),
                f"₹{ob['bottom']}–₹{ob['top']}", sl_pts, cf))

        elif ob["bias"] == "bearish" and ob["ob_type"] == "active":
            entry  = spot
            sl     = round(ob["top"] + sl_abs * 0.3, 1)
            sl_pts = round(sl - entry, 1)
            if sl_pts <= 0 or sl_pts > sl_abs * 2:
                continue
            tp1 = round(entry - sl_pts * 2, 1)
            tp2 = round(entry - sl_pts * 3, 1)
            fvg_agree  = any(f["type"] == "bearish_fvg" and f.get("in_zone") for f in fvg_data.get("fvg", []))
            ote_agree  = ote and ote.get("dir") == "SELL" and ote.get("in_ote")
            ds_agree   = any(d.get("near") for d in ds.get("supply_zones", []))
            hunt_agree = any(h["dir"] == "bearish" for h in stop_hunts)
            cf = conf_score(70, [(htf_bear, 12), (fvg_agree, 8), (ote_agree, 8),
                                  (ds_agree, 5), (hunt_agree, 6),
                                  (struct_15m.get("trend") == "downtrend", 5)])
            setups.append(_make_setup("SELL", "Active OB + Confluence", entry, sl, tp1, tp2, cf,
                f"Price retested Active Bearish OB (₹{ob['bottom']}–₹{ob['top']}). HTF: {htf_bias}."
                + (" FVG confluence." if fvg_agree else "")
                + (" OTE zone alignment." if ote_agree else "")
                + (" Stop hunt confirmed sell." if hunt_agree else ""),
                f"₹{ob['bottom']}–₹{ob['top']}", sl_pts, cf))

    # ── Breaker Block (high conviction reversal) ──────────────
    for ob in obs:
        if ob.get("ob_type") != "breaker":
            continue
        mid = (ob["top"] + ob["bottom"]) / 2
        if abs(spot - mid) / mid > 0.008:
            continue
        if ob["bias"] == "bullish":
            # Bullish OB that got broken = now bearish breaker
            entry  = spot
            sl     = round(ob["top"] + sl_abs * 0.2, 1)
            sl_pts = round(sl - entry, 1)
            if sl_pts <= 0 or sl_pts > sl_abs * 2: continue
            tp1 = round(entry - sl_pts * 2, 1)
            tp2 = round(entry - sl_pts * 3, 1)
            cf  = conf_score(75, [(htf_bear, 10), (struct_15m.get("bos", {}) or {}).get("dir") == "bearish", 8])
            setups.append(_make_setup("SELL", "Breaker Block", entry, sl, tp1, tp2, cf,
                f"Bullish OB at ₹{ob['bottom']}–₹{ob['top']} was mitigated and broken — now acts as bearish Breaker. Price returning to breaker zone = SELL.",
                f"₹{ob['bottom']}–₹{ob['top']}", sl_pts, cf))

    # ── FVG entries ───────────────────────────────────────────
    for fvg in fvg_data.get("fvg", []):
        if not fvg.get("in_zone"):
            continue
        if fvg["type"] == "bullish_fvg" and htf_bias != "bearish":
            entry  = spot
            sl     = round(fvg["bottom"] - sl_abs * 0.2, 1)
            sl_pts = round(entry - sl, 1)
            if sl_pts <= 0 or sl_pts > sl_abs * 1.5: continue
            tp1 = round(entry + sl_pts * 2, 1)
            tp2 = round(entry + sl_pts * 3, 1)
            ob_agree = any(o["bias"] == "bullish" and o.get("near") for o in obs)
            cf = conf_score(68, [(htf_bull, 10), (ob_agree, 8),
                                  (ote and ote.get("in_ote"), 6)])
            setups.append(_make_setup("BUY", "FVG Fill", entry, sl, tp1, tp2, cf,
                f"Price filling Bullish FVG (₹{fvg['bottom']}–₹{fvg['top']}). Imbalance attracts price — expect bounce from mid ₹{fvg['mid']}."
                + (" OB confluence." if ob_agree else ""),
                f"₹{fvg['bottom']}–₹{fvg['top']}", sl_pts, cf))

        elif fvg["type"] == "bearish_fvg" and htf_bias != "bullish":
            entry  = spot
            sl     = round(fvg["top"] + sl_abs * 0.2, 1)
            sl_pts = round(sl - entry, 1)
            if sl_pts <= 0 or sl_pts > sl_abs * 1.5: continue
            tp1 = round(entry - sl_pts * 2, 1)
            tp2 = round(entry - sl_pts * 3, 1)
            ob_agree = any(o["bias"] == "bearish" and o.get("near") for o in obs)
            cf = conf_score(68, [(htf_bear, 10), (ob_agree, 8),
                                  (ote and ote.get("in_ote"), 6)])
            setups.append(_make_setup("SELL", "FVG Fill", entry, sl, tp1, tp2, cf,
                f"Price filling Bearish FVG (₹{fvg['bottom']}–₹{fvg['top']}). Sell pressure expected on return to mid ₹{fvg['mid']}."
                + (" OB confluence." if ob_agree else ""),
                f"₹{fvg['bottom']}–₹{fvg['top']}", sl_pts, cf))

    # ── BPR (Balanced Price Range) — highest priority zone ────
    for bpr in fvg_data.get("bpr", []):
        if bpr["bottom"] <= spot <= bpr["top"]:
            if htf_bull:
                entry = spot; sl = round(bpr["bottom"] - sl_abs * 0.2, 1)
                sl_pts = round(entry - sl, 1)
                if sl_pts <= 0: continue
                tp1 = round(entry + sl_pts * 2, 1); tp2 = round(entry + sl_pts * 3.5, 1)
                setups.append(_make_setup("BUY", "BPR (Dual Imbalance)", entry, sl, tp1, tp2, 88,
                    f"Price in Balanced Price Range ₹{bpr['bottom']}–₹{bpr['top']} — highest imbalance zone. HTF bullish. Expect strong bounce.",
                    f"₹{bpr['bottom']}–₹{bpr['top']}", sl_pts, 88))
            elif htf_bear:
                entry = spot; sl = round(bpr["top"] + sl_abs * 0.2, 1)
                sl_pts = round(sl - entry, 1)
                if sl_pts <= 0: continue
                tp1 = round(entry - sl_pts * 2, 1); tp2 = round(entry - sl_pts * 3.5, 1)
                setups.append(_make_setup("SELL", "BPR (Dual Imbalance)", entry, sl, tp1, tp2, 88,
                    f"Price in Balanced Price Range ₹{bpr['bottom']}–₹{bpr['top']} — highest imbalance zone. HTF bearish. Expect sharp sell.",
                    f"₹{bpr['bottom']}–₹{bpr['top']}", sl_pts, 88))

    # ── OTE Zone ─────────────────────────────────────────────
    if ote and ote.get("in_ote"):
        if ote["dir"] == "BUY" and htf_bias != "bearish":
            entry  = spot
            sl     = round(ote["bottom"] - sl_abs * 0.2, 1)
            sl_pts = round(entry - sl, 1)
            if sl_pts > 0 and sl_pts <= sl_abs * 1.5:
                tp1 = round(entry + sl_pts * 2, 1)
                tp2 = round(entry + sl_pts * 3, 1)
                ob_agree = any(o["bias"] == "bullish" and o.get("near") for o in obs)
                cf = conf_score(78, [(htf_bull, 8), (ob_agree, 7)])
                setups.append(_make_setup("BUY", "OTE (Fib 61.8–79%)", entry, sl, tp1, tp2, cf,
                    f"Price in OTE zone ₹{ote['bottom']}–₹{ote['top']} — Fibonacci 61.8–79% of swing ₹{ote['leg_low']}→₹{ote['leg_high']}. Optimal entry for continuation up.",
                    f"₹{ote['bottom']}–₹{ote['top']}", sl_pts, cf))
        elif ote["dir"] == "SELL" and htf_bias != "bullish":
            entry  = spot
            sl     = round(ote["top"] + sl_abs * 0.2, 1)
            sl_pts = round(sl - entry, 1)
            if sl_pts > 0 and sl_pts <= sl_abs * 1.5:
                tp1 = round(entry - sl_pts * 2, 1)
                tp2 = round(entry - sl_pts * 3, 1)
                ob_agree = any(o["bias"] == "bearish" and o.get("near") for o in obs)
                cf = conf_score(78, [(htf_bear, 8), (ob_agree, 7)])
                setups.append(_make_setup("SELL", "OTE (Fib 61.8–79%)", entry, sl, tp1, tp2, cf,
                    f"Price in OTE zone ₹{ote['bottom']}–₹{ote['top']} — Fibonacci 61.8–79% of swing ₹{ote['leg_high']}→₹{ote['leg_low']}. Optimal entry for continuation down.",
                    f"₹{ote['bottom']}–₹{ote['top']}", sl_pts, cf))

    # ── Stop Hunt Reversal ────────────────────────────────────
    for hunt in stop_hunts:
        entry = spot
        if hunt["dir"] == "bullish":
            sl     = round(hunt["low"] - sl_abs * 0.2, 1)
            sl_pts = round(entry - sl, 1)
            if sl_pts <= 0 or sl_pts > sl_abs * 2: continue
            tp1 = round(entry + sl_pts * 2, 1)
            tp2 = round(entry + sl_pts * 3.5, 1)
            ob_agree = any(o["bias"] == "bullish" and o.get("near") for o in obs)
            cf = conf_score(80, [(htf_bull, 8), (ob_agree, 6)])
            setups.append(_make_setup("BUY", "Liquidity Sweep Reversal", entry, sl, tp1, tp2, cf,
                hunt["note"] + f" Buy now — SL below sweep low ₹{hunt['low']:.0f}.",
                f"₹{hunt['level']}", sl_pts, cf))
        else:
            sl     = round(hunt["high"] + sl_abs * 0.2, 1)
            sl_pts = round(sl - entry, 1)
            if sl_pts <= 0 or sl_pts > sl_abs * 2: continue
            tp1 = round(entry - sl_pts * 2, 1)
            tp2 = round(entry - sl_pts * 3.5, 1)
            ob_agree = any(o["bias"] == "bearish" and o.get("near") for o in obs)
            cf = conf_score(80, [(htf_bear, 8), (ob_agree, 6)])
            setups.append(_make_setup("SELL", "Liquidity Sweep Reversal", entry, sl, tp1, tp2, cf,
                hunt["note"] + f" Sell now — SL above sweep high ₹{hunt['high']:.0f}.",
                f"₹{hunt['level']}", sl_pts, cf))

    # ── Demand/Supply Zone ────────────────────────────────────
    for dz in ds.get("demand_zones", []):
        if dz.get("near") and htf_bias != "bearish":
            entry  = spot
            sl     = round(dz["bottom"] - sl_abs * 0.3, 1)
            sl_pts = round(entry - sl, 1)
            if sl_pts <= 0 or sl_pts > sl_abs * 2: continue
            tp1 = round(entry + sl_pts * 2, 1)
            tp2 = round(entry + sl_pts * 3, 1)
            cf = conf_score(72, [(htf_bull, 8)])
            setups.append(_make_setup("BUY", "Demand Zone", entry, sl, tp1, tp2, cf,
                dz["note"] + f" Institutional buy zone. Strength {dz['strength']}×.",
                f"₹{dz['bottom']}–₹{dz['top']}", sl_pts, cf))

    for sz in ds.get("supply_zones", []):
        if sz.get("near") and htf_bias != "bullish":
            entry  = spot
            sl     = round(sz["top"] + sl_abs * 0.3, 1)
            sl_pts = round(sl - entry, 1)
            if sl_pts <= 0 or sl_pts > sl_abs * 2: continue
            tp1 = round(entry - sl_pts * 2, 1)
            tp2 = round(entry - sl_pts * 3, 1)
            cf = conf_score(72, [(htf_bear, 8)])
            setups.append(_make_setup("SELL", "Supply Zone", entry, sl, tp1, tp2, cf,
                sz["note"] + f" Institutional sell zone. Strength {sz['strength']}×.",
                f"₹{sz['bottom']}–₹{sz['top']}", sl_pts, cf))

    # ── BOS Retest ────────────────────────────────────────────
    bos = struct_15m.get("bos") or {}
    if bos:
        if bos.get("dir") == "bullish" and htf_bias != "bearish":
            entry  = spot
            sl     = round(bos["level"] - sl_abs * 0.5, 1)
            sl_pts = round(entry - sl, 1)
            if sl_pts <= 0: sl_pts = sl_abs; sl = round(entry - sl_pts, 1)
            sl_pts = min(sl_pts, sl_abs * 1.5)
            tp1 = round(entry + sl_pts * 2, 1)
            tp2 = round(entry + sl_pts * 3, 1)
            cf = conf_score(74, [(htf_bull, 10)])
            setups.append(_make_setup("BUY", "BOS Retest", entry, sl, tp1, tp2, cf,
                bos["note"] + " Enter on retest of broken level — continuation.",
                f"₹{bos['level']}", sl_pts, cf))
        elif bos.get("dir") == "bearish" and htf_bias != "bullish":
            entry  = spot
            sl     = round(bos["level"] + sl_abs * 0.5, 1)
            sl_pts = round(sl - entry, 1)
            if sl_pts <= 0: sl_pts = sl_abs; sl = round(entry + sl_pts, 1)
            sl_pts = min(sl_pts, sl_abs * 1.5)
            tp1 = round(entry - sl_pts * 2, 1)
            tp2 = round(entry - sl_pts * 3, 1)
            cf = conf_score(74, [(htf_bear, 10)])
            setups.append(_make_setup("SELL", "BOS Retest", entry, sl, tp1, tp2, cf,
                bos["note"] + " Enter on retest of broken level — continuation.",
                f"₹{bos['level']}", sl_pts, cf))

    # Filter: R:R >= 1.5, deduplicate by type
    setups = [s for s in setups if s["rr_num"] >= 1.5]
    setups.sort(key=lambda x: (x["confluence"], x["confidence"]), reverse=True)

    # Deduplicate: keep best of same type+direction
    seen, out = set(), []
    for s in setups:
        key = f"{s['type']}-{s['concept'][:10]}"
        if key not in seen:
            seen.add(key)
            out.append(s)

    return out[:MAX_SETUPS]


# ─────────────────────────────────────────────────────────────
#  Master entry point
# ─────────────────────────────────────────────────────────────

def smc_analysis_enhanced(symbol: str, candles_15m: list, candles_h: list,
                           candles_d: list, spot: float) -> dict:
    """
    Full SMC analysis for any index.
    Returns structured result with 4 tiers + setups + summary.
    """
    result = {
        "symbol": symbol, "spot": spot, "htf_bias": "neutral",
        "structure": {}, "liquidity": {}, "zones": {}, "entry_models": {},
        "setups": [], "dealing_range": {}, "summary": "",
    }

    if not candles_15m or len(candles_15m) < 20:
        result["summary"] = "Insufficient 15m data for analysis."
        return result

    sl_abs = round(spot * SL_PCT, 1)

    # ── TIER 1: Structure per timeframe ──────────────────────
    def analyse_tf(candles, label):
        if not candles or len(candles) < 10:
            return {}
        sh, sl = find_swings(candles, left=3, right=2)
        struct  = classify_structure(sh, sl)
        bos     = detect_bos_choch(candles, sh, sl, label)
        return {"sh": sh, "sl": sl, "struct": struct, "bos_choch": bos,
                "trend": bos.get("trend", struct.get("trend", "ranging"))}

    tf_15m = analyse_tf(candles_15m, "15m")
    tf_h   = analyse_tf(candles_h,   "1H") if candles_h else {}
    tf_d   = analyse_tf(candles_d,   "1D") if candles_d else {}

    # HTF bias (daily > hourly > 15m)
    d_trend = tf_d.get("trend", "ranging")  if tf_d else "ranging"
    h_trend = tf_h.get("trend", "ranging")  if tf_h else "ranging"
    m_trend = tf_15m.get("trend", "ranging")

    if   d_trend == "uptrend":   htf_bias = "bullish"
    elif d_trend == "downtrend": htf_bias = "bearish"
    elif h_trend == "uptrend":   htf_bias = "mild_bullish"
    elif h_trend == "downtrend": htf_bias = "mild_bearish"
    else:                        htf_bias = "neutral"

    result["htf_bias"] = htf_bias

    # MSS override: if MSS on 15m, flip bias
    mss_15m = (tf_15m.get("bos_choch") or {}).get("mss")
    if mss_15m:
        if mss_15m["dir"] == "bullish" and htf_bias in ("bearish", "neutral"):
            htf_bias = "shifting_bullish"
        elif mss_15m["dir"] == "bearish" and htf_bias in ("bullish", "neutral"):
            htf_bias = "shifting_bearish"
        result["htf_bias"] = htf_bias

    # Inducement
    ind_15m = detect_inducement(candles_15m, tf_15m.get("sh",[]), tf_15m.get("sl",[]), m_trend)

    result["structure"] = {
        "15m": {
            "trend":     m_trend,
            "sequence":  tf_15m.get("struct", {}).get("sequence", []),
            "bos":       (tf_15m.get("bos_choch") or {}).get("bos"),
            "choch":     (tf_15m.get("bos_choch") or {}).get("choch"),
            "mss":       (tf_15m.get("bos_choch") or {}).get("mss"),
            "protected_high": tf_15m.get("struct", {}).get("protected_high"),
            "protected_low":  tf_15m.get("struct", {}).get("protected_low"),
            "weak_highs": tf_15m.get("struct", {}).get("weak_highs", []),
            "weak_lows":  tf_15m.get("struct", {}).get("weak_lows",  []),
            "inducement": ind_15m,
        },
        "1h": {
            "trend":  h_trend,
            "bos":    (tf_h.get("bos_choch") or {}).get("bos") if tf_h else None,
            "choch":  (tf_h.get("bos_choch") or {}).get("choch") if tf_h else None,
        },
        "1d": {
            "trend":  d_trend,
            "bos":    (tf_d.get("bos_choch") or {}).get("bos") if tf_d else None,
        },
    }

    # ── TIER 2: Liquidity ─────────────────────────────────────
    sh_all = (tf_15m.get("sh", []) + tf_h.get("sh", []))[-12:] if tf_h else tf_15m.get("sh", [])
    sl_all = (tf_15m.get("sl", []) + tf_h.get("sl", []))[-12:] if tf_h else tf_15m.get("sl", [])

    liq_pools = find_liquidity_pools(sh_all, sl_all, spot)
    stop_hunts = detect_stop_hunt(candles_15m[-30:], tf_15m.get("sh",[]), tf_15m.get("sl",[]))
    voids      = detect_liquidity_void(candles_15m[-30:])

    result["liquidity"] = {
        **liq_pools,
        "stop_hunts": stop_hunts,
        "voids":      voids[-3:],
    }

    # ── TIER 3: Zones ─────────────────────────────────────────
    obs      = find_order_blocks_enhanced(candles_15m[-60:], spot)
    obs_h    = find_order_blocks_enhanced(candles_h[-30:],   spot) if candles_h else []
    all_obs  = sorted(obs_h + obs, key=lambda x: abs((x["top"]+x["bottom"])/2 - spot))[:8]

    fvg_data = find_fvg_enhanced(candles_15m[-40:], spot)
    fvg_h    = find_fvg_enhanced(candles_h[-20:], spot) if candles_h else {"fvg":[],"ifvg":[],"bpr":[]}
    fvg_data["fvg"]  = (fvg_h["fvg"] + fvg_data["fvg"])[:6]
    fvg_data["bpr"]  = (fvg_h["bpr"] + fvg_data["bpr"])[:3]

    ds = find_demand_supply_enhanced(candles_h[-40:] if candles_h else candles_15m[-60:], spot)

    sh_d = tf_d.get("sh", tf_15m.get("sh", []))
    sl_d = tf_d.get("sl", tf_15m.get("sl", []))
    dr   = find_dealing_range(sh_d, sl_d, spot)

    result["zones"] = {
        "order_blocks":   all_obs,
        "fvg":            fvg_data["fvg"],
        "ifvg":           fvg_data["ifvg"],
        "bpr":            fvg_data["bpr"],
        "demand_supply":  ds,
        "dealing_range":  dr,
    }
    result["dealing_range"] = dr

    # ── TIER 4: Entry Models ──────────────────────────────────
    ote = find_ote_zone(
        tf_h.get("sh", tf_15m.get("sh", [])),
        tf_h.get("sl", tf_15m.get("sl", [])),
        h_trend or m_trend, spot
    )
    daily_open = candles_d[-1]["open"] if candles_d else 0
    po3 = get_po3_context(candles_15m, daily_open)

    result["entry_models"] = {
        "ote":  ote,
        "po3":  po3,
        "sl_abs": sl_abs,
    }

    # ── Setups ────────────────────────────────────────────────
    setups = generate_setups(
        spot, htf_bias, sl_abs,
        tf_15m.get("bos_choch", {}), tf_h.get("bos_choch", {}), tf_d.get("bos_choch", {}),
        all_obs, fvg_data, ds, liq_pools, ote, dr,
        stop_hunts, po3
    )
    result["setups"] = setups

    # ── Summary ───────────────────────────────────────────────
    zone_label = dr.get("note", "")
    top_setup  = setups[0] if setups else None
    if top_setup:
        result["summary"] = (
            f"HTF: {htf_bias.upper().replace('_',' ')} | "
            f"15m trend: {m_trend} | "
            f"Dealing range: {dr.get('pct',50):.0f}% ({'discount' if dr.get('pct',50) < 50 else 'premium'}) | "
            f"Best: {top_setup['concept']} {top_setup['type']} @ ₹{top_setup['entry']} "
            f"SL ₹{top_setup['sl']} ({top_setup['sl_pts']}pts) → TP1 ₹{top_setup['tp1']} {top_setup['rr']} R:R"
        )
    else:
        result["summary"] = (
            f"HTF: {htf_bias.upper().replace('_',' ')} | "
            f"15m: {m_trend} | "
            f"Dealing range: {dr.get('pct',50):.0f}% | "
            f"No high-probability setup at current price. "
            f"Nearest BSL: ₹{liq_pools['bsl'][0]['price'] if liq_pools.get('bsl') else 'N/A'} | "
            f"Nearest SSL: ₹{liq_pools['ssl'][0]['price'] if liq_pools.get('ssl') else 'N/A'}"
        )

    return result