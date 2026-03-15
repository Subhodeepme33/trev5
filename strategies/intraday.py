"""
TradeEdge Pro v3 — Intraday Strategies (SMC + Technical Fusion)
================================================================
Combines SMC concepts (Order Blocks, FVG, BOS/CHoCH, Demand/Supply)
with classical intraday technicals (ORB, VWAP, Supertrend+EMA, Gap&Go)
and nearline breakout/breakdown detection with volume confirmation.

Signal states:
  BUILDING   — price approaching key level, volume picking up, prepare entry
  TRIGGERED  — price touched the level (entry candidate)
  CONFIRMED  — level broken + volume + SMC confluence align (act now)

Confidence score (0-100):
  HTF trend alignment     +20
  BOS / CHoCH confirmation+15
  Order Block confluence  +15
  FVG in trade direction  +10
  Volume surge            +15
  Supertrend alignment    +10
  EMA stack (9 > 21 > 50) + 8
  RSI not extreme against  + 7
  Max possible:           100
  Trade threshold:         60   (show signal)
  High-confidence:         78   (strong signal)
"""

from core.indicators import (
    closes, highs, lows, volumes,
    ema_value, rsi, macd, atr, volume_surge,
)
from strategies.smc import (
    detect_structure, find_order_blocks, find_fvg,
    find_demand_supply, find_swing_highs, find_swing_lows,
)

SIGNAL_THRESHOLD    = 60
HIGH_CONF_THRESHOLD = 78


# ----------------------------------------------------------------
#  VWAP
# ----------------------------------------------------------------
def calculate_vwap(candles):
    total_pv = sum((c["high"] + c["low"] + c["close"]) / 3 * c["volume"] for c in candles)
    total_v  = sum(c["volume"] for c in candles)
    return round(total_pv / total_v, 2) if total_v > 0 else 0.0


# ----------------------------------------------------------------
#  Supertrend
# ----------------------------------------------------------------
def supertrend(candles, period=10, multiplier=3.0):
    if len(candles) < period + 1:
        return []
    results = []
    for i in range(period, len(candles)):
        window = candles[max(0, i - period):i + 1]
        a   = atr(window, period) or 1
        hl2 = (candles[i]["high"] + candles[i]["low"]) / 2
        results.append({
            "index": i,
            "upper": round(hl2 + multiplier * a, 2),
            "lower": round(hl2 - multiplier * a, 2),
            "trend": "up" if candles[i]["close"] > (hl2 - multiplier * a) else "down",
            "close": candles[i]["close"],
        })
    return results


# ================================================================
#  CONFIDENCE SCORING ENGINE
# ================================================================
def score_signal(direction, candles_15m, candles_hourly, candles_daily, ltp, vwap=0.0):
    """
    Score a long/short signal 0-100 using 8 SMC+technical factors.
    Returns dict with score, breakdown per factor, reasons list.
    """
    score     = 0
    breakdown = {}
    reasons   = []

    c15 = closes(candles_15m)
    a15 = atr(candles_15m) or (ltp * 0.005)

    # 1. HTF Trend Alignment (+20)
    struct_daily  = detect_structure(candles_daily)  if len(candles_daily)  >= 20 else {}
    struct_hourly = detect_structure(candles_hourly) if len(candles_hourly) >= 20 else {}
    htf_trend = "neutral"
    if struct_daily.get("trend") == "uptrend" or struct_hourly.get("trend") == "uptrend":
        htf_trend = "uptrend"
    elif struct_daily.get("trend") == "downtrend" or struct_hourly.get("trend") == "downtrend":
        htf_trend = "downtrend"

    if (direction == "long" and htf_trend == "uptrend") or (direction == "short" and htf_trend == "downtrend"):
        score += 20; breakdown["htf"] = 20
        reasons.append("HTF trend (" + htf_trend + ") aligns with trade direction")
    elif htf_trend == "neutral":
        score += 10; breakdown["htf"] = 10
        reasons.append("HTF trend neutral")
    else:
        breakdown["htf"] = 0
        reasons.append("WARNING HTF trend (" + htf_trend + ") opposes direction")

    # 2. BOS / CHoCH on 15m (+15)
    struct_15m = detect_structure(candles_15m) if len(candles_15m) >= 20 else {}
    bos_15m    = struct_15m.get("bos")
    choch_15m  = struct_15m.get("choch")
    bos_score  = 0
    if bos_15m:
        if (direction == "long" and bos_15m["direction"] == "bullish") or \
           (direction == "short" and bos_15m["direction"] == "bearish"):
            bos_score = 15
            reasons.append("BOS confirmed: " + bos_15m.get("note", ""))
    if bos_score == 0 and choch_15m:
        if (direction == "long" and "bullish" in choch_15m.get("direction", "")) or \
           (direction == "short" and "bearish" in choch_15m.get("direction", "")):
            bos_score = 12
            reasons.append("CHoCH reversal: " + choch_15m.get("note", ""))
    score += bos_score; breakdown["bos_choch"] = bos_score

    # 3. Order Block (+15)
    obs = find_order_blocks(candles_15m[-50:])
    if candles_hourly:
        obs = find_order_blocks(candles_hourly[-30:]) + obs
    ob_score = 0; ob_note = ""
    for ob in reversed(obs):
        if direction == "long" and ob["type"] == "bullish_ob":
            if ob["bottom"] <= ltp <= ob["top"] * 1.008:
                ob_score = 15; ob_note = "Price inside Bullish OB " + str(ob["bottom"]) + "-" + str(ob["top"]); break
            elif ltp <= ob["top"] * 1.015:
                ob_score = 8;  ob_note = "Approaching Bullish OB at " + str(ob["bottom"]) + "-" + str(ob["top"]); break
        elif direction == "short" and ob["type"] == "bearish_ob":
            if ob["bottom"] * 0.992 <= ltp <= ob["top"]:
                ob_score = 15; ob_note = "Price inside Bearish OB " + str(ob["bottom"]) + "-" + str(ob["top"]); break
            elif ltp >= ob["bottom"] * 0.985:
                ob_score = 8;  ob_note = "Approaching Bearish OB at " + str(ob["bottom"]) + "-" + str(ob["top"]); break
    if ob_note: reasons.append(ob_note)
    score += ob_score; breakdown["order_block"] = ob_score

    # 4. FVG in path (+10)
    fvg_list = find_fvg(candles_15m[-40:])
    if candles_hourly:
        fvg_list = find_fvg(candles_hourly[-20:]) + fvg_list
    fvg_score = 0; fvg_note = ""
    for fvg in reversed(fvg_list):
        if direction == "long" and fvg["type"] == "bullish_fvg" and fvg["bottom"] <= ltp <= fvg["top"]:
            fvg_score = 10; fvg_note = "Inside Bullish FVG " + str(fvg["bottom"]) + "-" + str(fvg["top"]); break
        elif direction == "short" and fvg["type"] == "bearish_fvg" and fvg["bottom"] <= ltp <= fvg["top"]:
            fvg_score = 10; fvg_note = "Inside Bearish FVG " + str(fvg["bottom"]) + "-" + str(fvg["top"]); break
    if fvg_note: reasons.append(fvg_note)
    score += fvg_score; breakdown["fvg"] = fvg_score

    # 5. Volume surge (+15)
    vol       = volume_surge(candles_15m, period=min(10, len(candles_15m) - 1), factor=1.5)
    vol_ratio = vol.get("ratio", 1.0)
    if vol.get("surge") and vol_ratio >= 2.0:
        score += 15; breakdown["volume"] = 15
        reasons.append("Strong volume surge " + str(round(vol_ratio,1)) + "x — institutional activity")
    elif vol.get("surge") and vol_ratio >= 1.5:
        score += 10; breakdown["volume"] = 10
        reasons.append("Volume elevated " + str(round(vol_ratio,1)) + "x — conviction rising")
    elif vol_ratio >= 1.2:
        score += 5; breakdown["volume"] = 5
        reasons.append("Volume slightly above average " + str(round(vol_ratio,1)) + "x")
    else:
        breakdown["volume"] = 0
        reasons.append("Volume weak " + str(round(vol_ratio,1)) + "x — wait for surge")

    # 6. Supertrend (+10/15 on flip)
    st = supertrend(candles_15m)
    st_score = 0; st_trend = None
    if st and len(st) >= 2:
        st_trend     = st[-1]["trend"]
        just_flipped = st[-1]["trend"] != st[-2]["trend"]
        if (direction == "long" and st_trend == "up") or (direction == "short" and st_trend == "down"):
            st_score = 15 if just_flipped else 10
            reasons.append("Supertrend " + st_trend.upper() + (" — JUST FLIPPED" if just_flipped else ""))
        else:
            reasons.append("Supertrend " + st_trend.upper() + " — opposes direction")
    score += st_score; breakdown["supertrend"] = st_score

    # 7. EMA stack (+8)
    e9  = ema_value(c15, 9)
    e21 = ema_value(c15, 21)
    e50 = ema_value(c15, 50) if len(c15) >= 50 else None
    ema_score = 0
    if e9 and e21:
        if direction == "long":
            if e9 > e21 and (e50 is None or e21 > e50):
                ema_score = 8; reasons.append("EMA stack bullish 9>" + str(round(e9)) + " 21>" + str(round(e21)) + (" 50>" + str(round(e50)) if e50 else ""))
            elif e9 > e21:
                ema_score = 5; reasons.append("EMA9 above EMA21 — short-term bullish")
        elif direction == "short":
            if e9 < e21 and (e50 is None or e21 < e50):
                ema_score = 8; reasons.append("EMA stack bearish 9<21<50")
            elif e9 < e21:
                ema_score = 5; reasons.append("EMA9 below EMA21 — short-term bearish")
    score += ema_score; breakdown["ema_stack"] = ema_score

    # 8. RSI filter (+7)
    r = rsi(c15, 14)
    rsi_score = 0
    if r:
        if direction == "long":
            if 40 <= r <= 65:   rsi_score = 7; reasons.append("RSI " + str(round(r)) + " healthy range for long")
            elif r < 40:        rsi_score = 5; reasons.append("RSI " + str(round(r)) + " oversold — bounce potential")
            else:               reasons.append("WARNING RSI " + str(round(r)) + " overbought — risky long")
        elif direction == "short":
            if 35 <= r <= 60:   rsi_score = 7; reasons.append("RSI " + str(round(r)) + " healthy range for short")
            elif r > 60:        rsi_score = 5; reasons.append("RSI " + str(round(r)) + " elevated — short candidate")
            else:               reasons.append("WARNING RSI " + str(round(r)) + " oversold — risky short")
    score += rsi_score; breakdown["rsi"] = rsi_score

    # VWAP context note
    if vwap and ltp:
        pct = (ltp - vwap) / vwap * 100
        if direction == "long" and pct < -0.3:
            reasons.append("Price " + str(round(abs(pct),1)) + "% below VWAP — mean-reversion long")
        elif direction == "long" and pct > 0.3:
            reasons.append("Price " + str(round(pct,1)) + "% above VWAP — momentum long")
        elif direction == "short" and pct > 0.3:
            reasons.append("Price " + str(round(pct,1)) + "% above VWAP — mean-reversion short")

    score = min(100, score)
    conf_label = ("STRONG" if score >= HIGH_CONF_THRESHOLD else
                  "VALID"  if score >= SIGNAL_THRESHOLD     else "LOW")

    return {
        "score":       score,
        "breakdown":   breakdown,
        "reasons":     reasons,
        "htf_trend":   htf_trend,
        "vol_ratio":   round(vol_ratio, 1),
        "rsi_val":     round(r, 1) if r else None,
        "st_trend":    st_trend,
        "e9":          round(e9, 2) if e9 else None,
        "e21":         round(e21, 2) if e21 else None,
        "conf_label":  conf_label,
        "confidence_label": (
            "STRONG" if score >= HIGH_CONF_THRESHOLD else
            "VALID"  if score >= SIGNAL_THRESHOLD else "LOW"
        ),
    }


# ================================================================
#  NEARLINE BREAKOUT / BREAKDOWN DETECTOR
# ================================================================
def detect_nearline_levels(candles_15m, candles_hourly, candles_daily, ltp, proximity_pct=0.40):
    """
    Find key SMC + technical levels within proximity_pct% of current price.
    Returns sorted list of nearline alerts with state NEARING / BUILDING / TRIGGERED.
    """
    levels = []

    def pct_dist(price):
        return abs(ltp - price) / ltp * 100 if ltp else 999

    vol        = volume_surge(candles_15m, period=min(5, len(candles_15m) - 1), factor=1.2)
    vol_rising = vol.get("surge", False) or vol.get("ratio", 1.0) >= 1.2

    def state_for(price):
        d = pct_dist(price)
        if d <= 0.05:   return "TRIGGERED"
        if d <= 0.15 and vol_rising: return "BUILDING"
        if d <= proximity_pct:       return "NEARING"
        return None

    # Swing highs/lows (15m and hourly)
    for clist, tf in [(candles_15m, "15m"), (candles_hourly, "H1")]:
        if not clist or len(clist) < 10:
            continue
        for sh in find_swing_highs(clist[-40:])[-3:]:
            st = state_for(sh["price"])
            if st:
                levels.append({
                    "level": sh["price"], "type": "Swing High", "timeframe": tf,
                    "direction": "short", "state": st,
                    "dist_pct": round(pct_dist(sh["price"]), 2),
                    "above": ltp < sh["price"],
                    "note": tf + " Swing High ₹" + str(round(sh["price"],2)) + " — resistance",
                })
        for sl_pt in find_swing_lows(clist[-40:])[-3:]:
            st = state_for(sl_pt["price"])
            if st:
                levels.append({
                    "level": sl_pt["price"], "type": "Swing Low", "timeframe": tf,
                    "direction": "long", "state": st,
                    "dist_pct": round(pct_dist(sl_pt["price"]), 2),
                    "above": ltp > sl_pt["price"],
                    "note": tf + " Swing Low ₹" + str(round(sl_pt["price"],2)) + " — support",
                })

    # Order Blocks
    obs = find_order_blocks(candles_15m[-50:])
    if candles_hourly:
        obs = find_order_blocks(candles_hourly[-30:]) + obs
    for ob in obs[-6:]:
        for edge, edge_name in [(ob["top"], "Top"), (ob["bottom"], "Bottom")]:
            st = state_for(edge)
            if st:
                dir_ = "long" if ob["type"] == "bullish_ob" else "short"
                levels.append({
                    "level": edge, "type": "OB " + edge_name, "timeframe": "SMC",
                    "direction": dir_, "state": st,
                    "dist_pct": round(pct_dist(edge), 2),
                    "above": ltp < edge,
                    "note": ("Bullish" if dir_=="long" else "Bearish") + " Order Block " + edge_name + " ₹" + str(edge),
                })

    # FVG edges
    fvgs = find_fvg(candles_15m[-40:])
    if candles_hourly:
        fvgs = find_fvg(candles_hourly[-20:]) + fvgs
    for fvg in fvgs[-4:]:
        for edge in [fvg["top"], fvg["bottom"]]:
            st = state_for(edge)
            if st:
                levels.append({
                    "level": edge, "type": "FVG Edge", "timeframe": "SMC",
                    "direction": "long" if fvg["type"] == "bullish_fvg" else "short",
                    "state": st, "dist_pct": round(pct_dist(edge), 2),
                    "above": ltp < edge,
                    "note": "FVG edge ₹" + str(edge),
                })

    # Demand / Supply zones
    ds = find_demand_supply(candles_hourly[-40:]) if candles_hourly else \
         find_demand_supply(candles_15m[-60:])
    for dz in ds.get("demand_zones", []):
        for edge in [dz["top"], dz["bottom"]]:
            st = state_for(edge)
            if st:
                levels.append({
                    "level": edge, "type": "Demand Zone", "timeframe": "SMC",
                    "direction": "long", "state": st,
                    "dist_pct": round(pct_dist(edge), 2), "above": ltp < edge,
                    "note": "Demand Zone edge ₹" + str(edge) + " strength " + str(dz["strength"]) + "x",
                })
    for sz in ds.get("supply_zones", []):
        for edge in [sz["top"], sz["bottom"]]:
            st = state_for(edge)
            if st:
                levels.append({
                    "level": edge, "type": "Supply Zone", "timeframe": "SMC",
                    "direction": "short", "state": st,
                    "dist_pct": round(pct_dist(edge), 2), "above": ltp < edge,
                    "note": "Supply Zone edge ₹" + str(edge) + " strength " + str(sz["strength"]) + "x",
                })

    # Sort by closeness, deduplicate levels within 0.1%
    levels.sort(key=lambda x: x["dist_pct"])
    deduped = []
    for lv in levels:
        if not deduped or abs(lv["level"] - deduped[-1]["level"]) / ltp * 100 > 0.10:
            deduped.append(lv)
    return deduped[:8]


# ================================================================
#  ORB — SMC ENHANCED
# ================================================================
def orb_signal(candles_15m, candles_daily, candles_hourly=None):
    if not candles_15m or len(candles_15m) < 3:
        return {}

    or_high  = candles_15m[0]["high"]
    or_low   = candles_15m[0]["low"]
    or_range = or_high - or_low
    ltp      = candles_15m[-1]["close"]
    a        = atr(candles_daily) if candles_daily else or_range * 0.5
    vol      = volume_surge(candles_15m, period=min(10, len(candles_15m) - 1), factor=1.5)
    vwap     = calculate_vwap(candles_15m)
    hourly   = candles_hourly or []
    daily    = candles_daily  or []

    dist_to_high = (or_high - ltp) / ltp * 100
    dist_to_low  = (ltp - or_low)  / ltp * 100

    # BUILDING — nearing OR high
    if 0 < dist_to_high <= 0.30:
        sc = score_signal("long", candles_15m, hourly, daily, ltp, vwap)
        if sc["score"] >= SIGNAL_THRESHOLD - 10:
            target1 = round(or_high + or_range * 1.0, 2)
            target2 = round(or_high + or_range * 2.0, 2)
            sl      = round(or_low - or_range * 0.2, 2)
            return {
                "signal": "LONG", "state": "BUILDING", "pattern": "ORB Pre-Breakout",
                "strategy": "intraday",
                "entry": round(or_high * 1.001, 2),
                "entry_note": "Enter on close above ₹" + str(or_high) + " with rising volume",
                "sl": sl, "target1": target1, "target2": target2,
                "or_high": or_high, "or_low": or_low, "vwap": vwap,
                "vol_ratio": vol.get("ratio", 1), "dist_pct": round(dist_to_high, 2),
                "confidence": sc["score"], "conf_label": sc["conf_label"],
                "reasons": sc["reasons"], "breakdown": sc["breakdown"],
                "rr": round((target1 - or_high) / (or_high - sl), 1) if or_high > sl else 0,
                "sl_pct": round((or_high - sl) / or_high * 100, 2),
                "exit_time": "15:15",
                "note": "Price " + str(round(dist_to_high,2)) + "% from OR high ₹" + str(or_high) + " — prepare long. Vol " + str(round(vol.get("ratio",1),1)) + "x",
            }

    # CONFIRMED breakout above OR high
    elif ltp > or_high * 1.001 and vol.get("surge"):
        sc = score_signal("long", candles_15m, hourly, daily, ltp, vwap)
        if sc["score"] >= SIGNAL_THRESHOLD:
            target1 = round(or_high + or_range * 1.0, 2)
            target2 = round(or_high + or_range * 2.0, 2)
            sl      = round(or_high - or_range * 0.3, 2)
            return {
                "signal": "LONG", "state": "CONFIRMED", "pattern": "ORB Breakout",
                "strategy": "intraday",
                "entry": round(ltp, 2), "sl": sl, "target1": target1, "target2": target2,
                "or_high": or_high, "or_low": or_low, "vwap": vwap,
                "vol_ratio": vol.get("ratio", 1),
                "confidence": sc["score"], "conf_label": sc["conf_label"],
                "reasons": sc["reasons"], "breakdown": sc["breakdown"],
                "rr": round((target1 - ltp) / (ltp - sl), 1) if ltp > sl else 0,
                "sl_pct": round((ltp - sl) / ltp * 100, 2),
                "exit_time": "15:15",
                "note": "ORB breakout confirmed. Vol " + str(round(vol.get("ratio",1),1)) + "x. Score " + str(sc["score"]) + "/100.",
            }

    # BUILDING — nearing OR low
    elif 0 < dist_to_low <= 0.30:
        sc = score_signal("short", candles_15m, hourly, daily, ltp, vwap)
        if sc["score"] >= SIGNAL_THRESHOLD - 10:
            target1 = round(or_low - or_range * 1.0, 2)
            target2 = round(or_low - or_range * 2.0, 2)
            sl      = round(or_high + or_range * 0.2, 2)
            return {
                "signal": "SHORT", "state": "BUILDING", "pattern": "ORB Pre-Breakdown",
                "strategy": "intraday",
                "entry": round(or_low * 0.999, 2),
                "entry_note": "Enter on close below ₹" + str(or_low) + " with rising volume",
                "sl": sl, "target1": target1, "target2": target2,
                "or_high": or_high, "or_low": or_low, "vwap": vwap,
                "vol_ratio": vol.get("ratio", 1), "dist_pct": round(dist_to_low, 2),
                "confidence": sc["score"], "conf_label": sc["conf_label"],
                "reasons": sc["reasons"], "breakdown": sc["breakdown"],
                "rr": round((or_low - target1) / (sl - or_low), 1) if sl > or_low else 0,
                "sl_pct": round((sl - or_low) / or_low * 100, 2),
                "exit_time": "15:15",
                "note": "Price " + str(round(dist_to_low,2)) + "% above OR low ₹" + str(or_low) + " — watch breakdown. Vol " + str(round(vol.get("ratio",1),1)) + "x",
            }

    # CONFIRMED breakdown below OR low
    elif ltp < or_low * 0.999 and vol.get("surge"):
        sc = score_signal("short", candles_15m, hourly, daily, ltp, vwap)
        if sc["score"] >= SIGNAL_THRESHOLD:
            target1 = round(or_low - or_range * 1.0, 2)
            target2 = round(or_low - or_range * 2.0, 2)
            sl      = round(or_low + or_range * 0.3, 2)
            return {
                "signal": "SHORT", "state": "CONFIRMED", "pattern": "ORB Breakdown",
                "strategy": "intraday",
                "entry": round(ltp, 2), "sl": sl, "target1": target1, "target2": target2,
                "or_high": or_high, "or_low": or_low, "vwap": vwap,
                "vol_ratio": vol.get("ratio", 1),
                "confidence": sc["score"], "conf_label": sc["conf_label"],
                "reasons": sc["reasons"], "breakdown": sc["breakdown"],
                "rr": round((ltp - target1) / (sl - ltp), 1) if sl > ltp else 0,
                "sl_pct": round((sl - ltp) / ltp * 100, 2),
                "exit_time": "15:15",
                "note": "ORB breakdown confirmed. Vol " + str(round(vol.get("ratio",1),1)) + "x. Score " + str(sc["score"]) + "/100.",
            }

    return {}


# ================================================================
#  VWAP + SMC
# ================================================================
def vwap_signal(candles_5m, candles_hourly=None, candles_daily=None):
    if not candles_5m or len(candles_5m) < 20:
        return {}

    vwap = calculate_vwap(candles_5m)
    ltp  = candles_5m[-1]["close"]
    prev = candles_5m[-2]["close"]
    c    = closes(candles_5m)
    r    = rsi(c, 14)
    a    = atr(candles_5m) or (ltp * 0.005)
    pct  = (ltp - vwap) / vwap * 100
    hourly = candles_hourly or []
    daily  = candles_daily  or []

    if not r or abs(pct) > 1.5:
        return {}

    # LONG confirmed
    if pct <= -0.25 and r < 45 and ltp > prev:
        sc = score_signal("long", candles_5m, hourly, daily, ltp, vwap)
        if sc["score"] >= SIGNAL_THRESHOLD:
            sl = round(ltp - a * 1.5, 2)
            return {
                "signal": "LONG", "state": "CONFIRMED" if sc["score"] >= HIGH_CONF_THRESHOLD else "TRIGGERED",
                "pattern": "VWAP Bounce", "strategy": "intraday",
                "entry": round(ltp,2), "sl": sl,
                "target1": round(vwap,2), "target2": round(vwap + a*1.5,2),
                "vwap": vwap, "pct_from_vwap": round(pct,2), "rsi": round(r,1),
                "vol_ratio": sc["vol_ratio"],
                "confidence": sc["score"], "conf_label": sc["conf_label"],
                "reasons": sc["reasons"], "breakdown": sc["breakdown"],
                "rr": round((vwap - ltp)/(ltp - sl),1) if ltp > sl else 0,
                "sl_pct": round((ltp - sl)/ltp*100,2),
                "exit_time": "15:15",
                "note": "Price " + str(round(abs(pct),1)) + "% below VWAP, RSI " + str(round(r)) + ", bouncing. Score " + str(sc["score"]) + "/100.",
            }

    # LONG building — approaching VWAP from below
    elif -0.5 <= pct < -0.25 and r < 50 and ltp > prev:
        sc = score_signal("long", candles_5m, hourly, daily, ltp, vwap)
        if sc["score"] >= SIGNAL_THRESHOLD - 10:
            return {
                "signal": "LONG", "state": "BUILDING",
                "pattern": "VWAP Reclaim Attempt", "strategy": "intraday",
                "entry": round(vwap * 1.001, 2),
                "entry_note": "Enter on sustained close above VWAP ₹" + str(vwap),
                "sl": round(ltp - a, 2),
                "target1": round(vwap + a, 2), "target2": round(vwap + a*2.5, 2),
                "vwap": vwap, "pct_from_vwap": round(pct,2), "rsi": round(r,1),
                "confidence": sc["score"], "conf_label": sc["conf_label"],
                "reasons": sc["reasons"], "breakdown": sc["breakdown"],
                "exit_time": "15:15",
                "note": "Building toward VWAP ₹" + str(vwap) + ". " + str(round(abs(pct),1)) + "% away. Watch for reclaim.",
            }

    # SHORT confirmed
    elif pct >= 0.25 and r > 58 and ltp < prev:
        sc = score_signal("short", candles_5m, hourly, daily, ltp, vwap)
        if sc["score"] >= SIGNAL_THRESHOLD:
            sl = round(ltp + a * 1.5, 2)
            return {
                "signal": "SHORT", "state": "CONFIRMED" if sc["score"] >= HIGH_CONF_THRESHOLD else "TRIGGERED",
                "pattern": "VWAP Rejection", "strategy": "intraday",
                "entry": round(ltp,2), "sl": sl,
                "target1": round(vwap,2), "target2": round(vwap - a*1.5,2),
                "vwap": vwap, "pct_from_vwap": round(pct,2), "rsi": round(r,1),
                "vol_ratio": sc["vol_ratio"],
                "confidence": sc["score"], "conf_label": sc["conf_label"],
                "reasons": sc["reasons"], "breakdown": sc["breakdown"],
                "rr": round((ltp - vwap)/(sl - ltp),1) if sl > ltp else 0,
                "sl_pct": round((sl - ltp)/ltp*100,2),
                "exit_time": "15:15",
                "note": "Price " + str(round(pct,1)) + "% above VWAP, RSI " + str(round(r)) + ", rejecting. Score " + str(sc["score"]) + "/100.",
            }

    return {}


# ================================================================
#  SUPERTREND + EMA + SMC
# ================================================================
def supertrend_ema_signal(candles_5m, candles_hourly=None, candles_daily=None):
    if not candles_5m or len(candles_5m) < 35:
        return {}

    c    = closes(candles_5m)
    st   = supertrend(candles_5m)
    ltp  = c[-1]
    a    = atr(candles_5m) or (ltp * 0.005)
    vwap = calculate_vwap(candles_5m)
    hourly = candles_hourly or []
    daily  = candles_daily  or []

    if len(st) < 2:
        return {}

    curr_trend   = st[-1]["trend"]
    prev_trend   = st[-2]["trend"]
    just_flipped = curr_trend != prev_trend
    e9_c  = ema_value(c, 9);   e21_c = ema_value(c, 21)
    e9_p  = ema_value(c[:-1], 9); e21_p = ema_value(c[:-1], 21)

    if not all([e9_c, e21_c, e9_p, e21_p]):
        return {}

    ema_cross_up   = e9_c > e21_c and e9_p <= e21_p
    ema_cross_down = e9_c < e21_c and e9_p >= e21_p

    # LONG confirmed
    if curr_trend == "up" and (just_flipped or ema_cross_up):
        sc = score_signal("long", candles_5m, hourly, daily, ltp, vwap)
        if sc["score"] >= SIGNAL_THRESHOLD:
            sl = round(st[-1]["lower"] - a * 0.3, 2)
            return {
                "signal": "LONG",
                "state": "CONFIRMED" if (just_flipped and sc["score"] >= HIGH_CONF_THRESHOLD) else "TRIGGERED",
                "pattern": "Supertrend Flip + EMA" if just_flipped else "Supertrend + EMA Cross",
                "strategy": "intraday",
                "entry": round(ltp,2), "sl": sl,
                "target1": round(ltp + a*2,2), "target2": round(ltp + a*4,2),
                "vwap": vwap, "vol_ratio": sc["vol_ratio"],
                "confidence": sc["score"], "conf_label": sc["conf_label"],
                "reasons": sc["reasons"], "breakdown": sc["breakdown"],
                "rr": round((ltp + a*2 - ltp)/(ltp - sl),1) if ltp > sl else 0,
                "sl_pct": round((ltp - sl)/ltp*100,2),
                "exit_time": "15:15",
                "note": ("ST FLIPPED UP" if just_flipped else "ST UP") + " + EMA9 " + ("crossed" if ema_cross_up else "above") + " EMA21. Score " + str(sc["score"]) + "/100. Trail SL to ST lower.",
            }

    # LONG building — ST up, no cross yet
    elif curr_trend == "up" and e9_c > e21_c and not just_flipped:
        sc = score_signal("long", candles_5m, hourly, daily, ltp, vwap)
        if sc["score"] >= SIGNAL_THRESHOLD:
            return {
                "signal": "LONG", "state": "BUILDING",
                "pattern": "Supertrend Up — Watching EMA", "strategy": "intraday",
                "entry": round(e21_c * 1.001, 2),
                "entry_note": "Enter on EMA9 decisive cross above EMA21 with volume",
                "sl": round(st[-1]["lower"],2),
                "target1": round(ltp + a*2,2), "target2": round(ltp + a*4,2),
                "vwap": vwap, "confidence": sc["score"], "conf_label": sc["conf_label"],
                "reasons": sc["reasons"], "breakdown": sc["breakdown"],
                "exit_time": "15:15",
                "note": "ST UP. EMA9(" + str(round(e9_c)) + ") above EMA21(" + str(round(e21_c)) + "). Wait for momentum + volume surge.",
            }

    # SHORT confirmed
    elif curr_trend == "down" and (just_flipped or ema_cross_down):
        sc = score_signal("short", candles_5m, hourly, daily, ltp, vwap)
        if sc["score"] >= SIGNAL_THRESHOLD:
            sl = round(st[-1]["upper"] + a * 0.3, 2)
            return {
                "signal": "SHORT",
                "state": "CONFIRMED" if (just_flipped and sc["score"] >= HIGH_CONF_THRESHOLD) else "TRIGGERED",
                "pattern": "Supertrend Flip + EMA" if just_flipped else "Supertrend + EMA Cross",
                "strategy": "intraday",
                "entry": round(ltp,2), "sl": sl,
                "target1": round(ltp - a*2,2), "target2": round(ltp - a*4,2),
                "vwap": vwap, "vol_ratio": sc["vol_ratio"],
                "confidence": sc["score"], "conf_label": sc["conf_label"],
                "reasons": sc["reasons"], "breakdown": sc["breakdown"],
                "rr": round((ltp - (ltp - a*2))/(sl - ltp),1) if sl > ltp else 0,
                "sl_pct": round((sl - ltp)/ltp*100,2),
                "exit_time": "15:15",
                "note": ("ST FLIPPED DOWN" if just_flipped else "ST DOWN") + " + EMA9 " + ("crossed" if ema_cross_down else "below") + " EMA21. Score " + str(sc["score"]) + "/100. Trail SL to ST upper.",
            }

    return {}


# ================================================================
#  GAP & GO — SMC ENHANCED
# ================================================================
def gap_go_signal(candles_daily, candles_hourly=None, candles_15m=None, gap_min_pct=1.5):
    if not candles_daily or len(candles_daily) < 3:
        return {}

    prev_close = candles_daily[-2]["close"]
    today_open = candles_daily[-1]["open"]
    today_ltp  = candles_daily[-1]["close"]
    gap_pct    = (today_open - prev_close) / prev_close * 100
    a          = atr(candles_daily) or (today_ltp * 0.01)
    vol        = volume_surge(candles_daily)

    if abs(gap_pct) < gap_min_pct:
        return {}

    ref  = candles_15m if candles_15m and len(candles_15m) >= 20 else candles_daily
    vwap = calculate_vwap(ref)
    hourly = candles_hourly or []

    if gap_pct >= gap_min_pct and vol.get("surge") and today_ltp > today_open:
        sc = score_signal("long", ref, hourly, candles_daily, today_ltp, vwap)
        if sc["score"] >= SIGNAL_THRESHOLD:
            sl = round(today_open - a * 0.5, 2)
            return {
                "signal": "LONG", "state": "CONFIRMED", "pattern": "Gap & Go",
                "strategy": "intraday",
                "entry": round(today_ltp,2), "sl": sl,
                "target1": round(today_open + (today_open - prev_close)*0.5,2),
                "target2": round(today_open + (today_open - prev_close)*1.0,2),
                "gap_pct": round(gap_pct,2), "vwap": vwap,
                "vol_ratio": vol.get("ratio",1),
                "confidence": sc["score"], "conf_label": sc["conf_label"],
                "reasons": sc["reasons"], "breakdown": sc["breakdown"],
                "rr": round(((today_open+(today_open-prev_close)*0.5)-today_ltp)/(today_ltp-sl),1) if today_ltp>sl else 0,
                "sl_pct": round((today_ltp-sl)/today_ltp*100,2),
                "exit_time": "13:00",
                "note": "Gapped up " + str(round(gap_pct,1)) + "% with " + str(round(vol.get("ratio",1),1)) + "x vol. Score " + str(sc["score"]) + "/100. Exit by 1 PM.",
            }

    elif gap_pct <= -gap_min_pct and vol.get("surge") and today_ltp < today_open:
        sc = score_signal("short", ref, hourly, candles_daily, today_ltp, vwap)
        if sc["score"] >= SIGNAL_THRESHOLD:
            sl = round(today_open + a * 0.5, 2)
            return {
                "signal": "SHORT", "state": "CONFIRMED", "pattern": "Gap & Go (Short)",
                "strategy": "intraday",
                "entry": round(today_ltp,2), "sl": sl,
                "target1": round(today_open - (prev_close-today_open)*0.5,2),
                "target2": round(today_open - (prev_close-today_open)*1.0,2),
                "gap_pct": round(gap_pct,2), "vwap": vwap,
                "vol_ratio": vol.get("ratio",1),
                "confidence": sc["score"], "conf_label": sc["conf_label"],
                "reasons": sc["reasons"], "breakdown": sc["breakdown"],
                "rr": round((today_ltp-(today_open-(prev_close-today_open)*0.5))/(sl-today_ltp),1) if sl>today_ltp else 0,
                "sl_pct": round((sl-today_ltp)/today_ltp*100,2),
                "exit_time": "13:00",
                "note": "Gapped down " + str(round(abs(gap_pct),1)) + "% with " + str(round(vol.get("ratio",1),1)) + "x vol. Score " + str(sc["score"]) + "/100.",
            }

    return {}