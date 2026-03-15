"""
TradeEdge Pro v3 — SMC (Smart Money Concepts) Engine
For index trading: NIFTY, BANKNIFTY
Concepts: Order Blocks, FVG, BOS/CHoCH, Demand/Supply Zones
1:2 R:R enforced. Max SL 10 points on index (0.04-0.1% range).
"""

from core.indicators import closes, highs, lows, ema_value, atr


# ════════════════════════════════════════════════════════════════
#  Swing High / Low Detection
# ════════════════════════════════════════════════════════════════

def find_swing_highs(candles: list, left: int = 3, right: int = 2) -> list:
    result = []
    for i in range(left, len(candles) - right):
        hi = candles[i]["high"]
        if all(candles[i-j]["high"] < hi for j in range(1, left+1)) and \
           all(candles[i+j]["high"] < hi for j in range(1, right+1)):
            result.append({"index": i, "price": hi, "candle": candles[i]})
    return result


def find_swing_lows(candles: list, left: int = 3, right: int = 2) -> list:
    result = []
    for i in range(left, len(candles) - right):
        lo = candles[i]["low"]
        if all(candles[i-j]["low"] > lo for j in range(1, left+1)) and \
           all(candles[i+j]["low"] > lo for j in range(1, right+1)):
            result.append({"index": i, "price": lo, "candle": candles[i]})
    return result


# ════════════════════════════════════════════════════════════════
#  Break of Structure (BOS) / Change of Character (CHoCH)
# ════════════════════════════════════════════════════════════════

def detect_structure(candles: list) -> dict:
    """
    BOS  = price breaks last swing high/low in same direction → trend continuation
    CHoCH = price breaks structure in OPPOSITE direction → trend reversal signal
    """
    if len(candles) < 20:
        return {}

    sh = find_swing_highs(candles[-30:], left=3, right=2)
    sl = find_swing_lows(candles[-30:],  left=3, right=2)
    curr = candles[-1]["close"]

    result = {"bos": None, "choch": None, "trend": "sideways", "last_sh": None, "last_sl": None}

    if sh:
        result["last_sh"] = sh[-1]["price"]
    if sl:
        result["last_sl"] = sl[-1]["price"]

    # Determine current trend
    if sh and sl and len(sh) >= 2 and len(sl) >= 2:
        hh = sh[-1]["price"] > sh[-2]["price"]   # Higher High
        hl = sl[-1]["price"] > sl[-2]["price"]   # Higher Low
        lh = sh[-1]["price"] < sh[-2]["price"]   # Lower High
        ll = sl[-1]["price"] < sl[-2]["price"]   # Lower Low

        if hh and hl:
            result["trend"] = "uptrend"
        elif lh and ll:
            result["trend"] = "downtrend"

    # BOS: break of last swing high (bullish continuation)
    if sh and curr > sh[-1]["price"] * 1.001:
        result["bos"] = {"direction": "bullish", "level": sh[-1]["price"],
                         "note": f"Price broke swing high ₹{sh[-1]['price']:.0f} — Bullish BOS"}

    # BOS: break of last swing low (bearish continuation)
    elif sl and curr < sl[-1]["price"] * 0.999:
        result["bos"] = {"direction": "bearish", "level": sl[-1]["price"],
                         "note": f"Price broke swing low ₹{sl[-1]['price']:.0f} — Bearish BOS"}

    # CHoCH: in uptrend, price breaks a swing low = potential reversal
    if result["trend"] == "uptrend" and sl and curr < sl[-1]["price"] * 0.999:
        result["choch"] = {"direction": "bearish_reversal", "level": sl[-1]["price"],
                           "note": "CHoCH — Uptrend broken. Potential reversal to bearish."}

    # CHoCH: in downtrend, price breaks a swing high = potential reversal
    if result["trend"] == "downtrend" and sh and curr > sh[-1]["price"] * 1.001:
        result["choch"] = {"direction": "bullish_reversal", "level": sh[-1]["price"],
                           "note": "CHoCH — Downtrend broken. Potential reversal to bullish."}

    return result


# ════════════════════════════════════════════════════════════════
#  Order Blocks
# ════════════════════════════════════════════════════════════════

def find_order_blocks(candles: list) -> list:
    """
    Bullish OB: Last bearish candle before a strong bullish move (impulse up).
    Bearish OB: Last bullish candle before a strong bearish move (impulse down).
    Price returning to OB = high probability reversal zone.
    """
    obs = []
    if len(candles) < 10:
        return obs

    for i in range(2, len(candles) - 3):
        c    = candles[i]
        body = abs(c["close"] - c["open"])
        rng  = c["high"] - c["low"]
        if rng == 0:
            continue

        # Bullish OB: bearish candle followed by 2+ bullish candles with expansion
        if c["close"] < c["open"]:  # bearish candle
            next_moves = [candles[i+j]["close"] - candles[i+j]["open"] for j in range(1, 4) if i+j < len(candles)]
            if len(next_moves) >= 2 and sum(1 for m in next_moves if m > 0) >= 2:
                move_up = candles[min(i+3, len(candles)-1)]["high"] - c["low"]
                if move_up > rng * 1.5:
                    obs.append({
                        "type":    "bullish_ob",
                        "index":   i,
                        "top":     round(c["open"], 2),
                        "bottom":  round(c["low"],  2),
                        "mid":     round((c["open"] + c["low"]) / 2, 2),
                        "date":    str(c.get("date", "")),
                        "note":    f"Bullish OB zone ₹{c['low']:.0f}–₹{c['open']:.0f}. Buy on retest.",
                    })

        # Bearish OB: bullish candle followed by 2+ bearish candles with expansion
        elif c["close"] > c["open"]:  # bullish candle
            next_moves = [candles[i+j]["open"] - candles[i+j]["close"] for j in range(1, 4) if i+j < len(candles)]
            if len(next_moves) >= 2 and sum(1 for m in next_moves if m > 0) >= 2:
                move_dn = c["high"] - candles[min(i+3, len(candles)-1)]["low"]
                if move_dn > rng * 1.5:
                    obs.append({
                        "type":    "bearish_ob",
                        "index":   i,
                        "top":     round(c["high"],  2),
                        "bottom":  round(c["close"], 2),
                        "mid":     round((c["high"] + c["close"]) / 2, 2),
                        "date":    str(c.get("date", "")),
                        "note":    f"Bearish OB zone ₹{c['close']:.0f}–₹{c['high']:.0f}. Sell on retest.",
                    })

    return obs


# ════════════════════════════════════════════════════════════════
#  Fair Value Gaps (FVG / Imbalance)
# ════════════════════════════════════════════════════════════════

def find_fvg(candles: list, min_gap_pct: float = 0.05) -> list:
    """
    3-candle pattern:
    Bullish FVG: candle[i-1].high < candle[i+1].low → gap up (unfilled)
    Bearish FVG: candle[i-1].low  > candle[i+1].high → gap down (unfilled)
    """
    fvgs = []
    if len(candles) < 3:
        return fvgs

    for i in range(1, len(candles) - 1):
        c1, c2, c3 = candles[i-1], candles[i], candles[i+1]

        # Bullish FVG
        gap_top    = c3["low"]
        gap_bottom = c1["high"]
        if gap_top > gap_bottom:
            gap_size = gap_top - gap_bottom
            mid      = (c2["close"] + c2["open"]) / 2
            if gap_size / mid >= min_gap_pct / 100:
                fvgs.append({
                    "type":   "bullish_fvg",
                    "index":  i,
                    "top":    round(gap_top,    2),
                    "bottom": round(gap_bottom, 2),
                    "mid":    round((gap_top + gap_bottom) / 2, 2),
                    "filled": False,
                    "date":   str(c2.get("date", "")),
                    "note":   f"Bullish FVG ₹{gap_bottom:.0f}–₹{gap_top:.0f}. Price likely returns to fill.",
                })

        # Bearish FVG
        gap_top2    = c1["low"]
        gap_bottom2 = c3["high"]
        if gap_top2 > gap_bottom2:
            gap_size = gap_top2 - gap_bottom2
            mid      = (c2["close"] + c2["open"]) / 2
            if gap_size / mid >= min_gap_pct / 100:
                fvgs.append({
                    "type":   "bearish_fvg",
                    "index":  i,
                    "top":    round(gap_top2,    2),
                    "bottom": round(gap_bottom2, 2),
                    "mid":    round((gap_top2 + gap_bottom2) / 2, 2),
                    "filled": False,
                    "date":   str(c2.get("date", "")),
                    "note":   f"Bearish FVG ₹{gap_bottom2:.0f}–₹{gap_top2:.0f}. Selling pressure expected on revisit.",
                })

    # Mark filled FVGs (price crossed through)
    curr = candles[-1]["close"]
    for f in fvgs:
        if f["type"] == "bullish_fvg" and curr < f["bottom"]:
            f["filled"] = True
        elif f["type"] == "bearish_fvg" and curr > f["top"]:
            f["filled"] = True

    return [f for f in fvgs if not f["filled"]]


# ════════════════════════════════════════════════════════════════
#  Demand / Supply Zones
# ════════════════════════════════════════════════════════════════

def find_demand_supply(candles: list) -> dict:
    """
    Demand Zone: Strong bullish move originating from a consolidation/base → buy zone
    Supply Zone: Strong bearish move originating from a consolidation/base → sell zone
    Uses: base candles (small bodies) followed by explosive moves.
    """
    if len(candles) < 10:
        return {}

    demand_zones = []
    supply_zones = []
    avg_body     = sum(abs(c["close"] - c["open"]) for c in candles) / len(candles)

    for i in range(1, len(candles) - 2):
        body = abs(candles[i]["close"] - candles[i]["open"])
        rng  = candles[i]["high"] - candles[i]["low"]

        # Base candle: small body (consolidation)
        if body < avg_body * 0.5:
            next_c = candles[i + 1]
            next_body  = abs(next_c["close"] - next_c["open"])
            next_range = next_c["high"] - next_c["low"]

            # Explosive bullish move next → this is a demand zone
            if (next_c["close"] > next_c["open"]
                    and next_body > avg_body * 2.0
                    and next_range > rng * 2.0):
                demand_zones.append({
                    "top":    round(candles[i]["high"], 2),
                    "bottom": round(candles[i]["low"],  2),
                    "mid":    round((candles[i]["high"] + candles[i]["low"]) / 2, 2),
                    "strength": round(next_body / avg_body, 1),
                    "date":   str(candles[i].get("date", "")),
                    "note":   f"Demand Zone ₹{candles[i]['low']:.0f}–₹{candles[i]['high']:.0f}. Explosive move originated here.",
                })

            # Explosive bearish move next → this is a supply zone
            elif (next_c["close"] < next_c["open"]
                    and next_body > avg_body * 2.0
                    and next_range > rng * 2.0):
                supply_zones.append({
                    "top":    round(candles[i]["high"], 2),
                    "bottom": round(candles[i]["low"],  2),
                    "mid":    round((candles[i]["high"] + candles[i]["low"]) / 2, 2),
                    "strength": round(next_body / avg_body, 1),
                    "date":   str(candles[i].get("date", "")),
                    "note":   f"Supply Zone ₹{candles[i]['low']:.0f}–₹{candles[i]['high']:.0f}. Selling pressure expected.",
                })

    # Sort by recency (last = most recent)
    return {
        "demand_zones": demand_zones[-3:],
        "supply_zones": supply_zones[-3:],
    }


# ════════════════════════════════════════════════════════════════
#  Master SMC Analysis (full run for one index)
#  Enforces 1:2 R:R, max SL = 10 pts for index
# ════════════════════════════════════════════════════════════════

def smc_analysis(symbol: str, candles_15min: list, candles_hourly: list,
                 candles_daily: list, spot: float) -> dict:
    """
    Full SMC analysis for an index symbol.
    Returns tradeable setups with 1:2 R:R, SL ≤ 10 pts.
    """
    MAX_SL   = 10.0   # points
    MIN_RR   = 2.0    # minimum reward:risk

    result = {
        "symbol":    symbol,
        "spot":      spot,
        "structure": {},
        "order_blocks": [],
        "fvg":       [],
        "demand_supply": {},
        "setups":    [],
        "summary":   "",
    }

    if not candles_15min or len(candles_15min) < 20:
        return result

    # ── Structure ─────────────────────────────────────────────
    struct_15m  = detect_structure(candles_15min)
    struct_hour = detect_structure(candles_hourly) if candles_hourly else {}
    struct_day  = detect_structure(candles_daily)  if candles_daily  else {}
    result["structure"] = {
        "15min": struct_15m, "hourly": struct_hour, "daily": struct_day
    }

    # ── Higher TF bias (daily + hourly) ──────────────────────
    htf_bias = "neutral"
    if struct_day.get("trend") == "uptrend" or struct_hour.get("trend") == "uptrend":
        htf_bias = "bullish"
    elif struct_day.get("trend") == "downtrend" or struct_hour.get("trend") == "downtrend":
        htf_bias = "bearish"

    # ── Order Blocks ──────────────────────────────────────────
    obs_15m  = find_order_blocks(candles_15min[-50:])
    obs_hour = find_order_blocks(candles_hourly[-30:]) if candles_hourly else []
    all_obs  = obs_hour + obs_15m   # hourly OBs have more weight
    result["order_blocks"] = all_obs[-6:]

    # ── FVG ───────────────────────────────────────────────────
    fvg_15m  = find_fvg(candles_15min[-40:])
    fvg_hour = find_fvg(candles_hourly[-20:]) if candles_hourly else []
    all_fvg  = fvg_hour + fvg_15m
    result["fvg"] = all_fvg[-4:]

    # ── Demand / Supply ───────────────────────────────────────
    ds = find_demand_supply(candles_hourly[-40:]) if candles_hourly else \
         find_demand_supply(candles_15min[-60:])
    result["demand_supply"] = ds

    # ── Generate Tradeable Setups ─────────────────────────────
    setups = []

    # SETUP 1: Price at Bullish OB + HTF bullish bias
    for ob in all_obs:
        if ob["type"] == "bullish_ob" and ob["bottom"] <= spot <= ob["top"] * 1.005:
            if htf_bias in ("bullish", "neutral"):
                sl     = round(ob["bottom"] - 3, 1)   # just below OB bottom
                sl_pts = round(spot - sl, 1)
                if sl_pts > MAX_SL:
                    sl    = round(spot - MAX_SL, 1)
                    sl_pts = MAX_SL
                tp1  = round(spot + sl_pts * MIN_RR, 1)
                tp2  = round(spot + sl_pts * 3,       1)
                setups.append({
                    "type":    "BUY",
                    "concept": "Order Block",
                    "entry":   spot,
                    "sl":      sl,
                    "sl_pts":  sl_pts,
                    "tp1":     tp1,
                    "tp2":     tp2,
                    "rr":      f"1:{MIN_RR}",
                    "confidence": 82 if htf_bias == "bullish" else 70,
                    "logic":   f"Price retested Bullish OB ({ob['bottom']}–{ob['top']}). HTF trend: {htf_bias}. Strong demand zone.",
                    "zone":    f"₹{ob['bottom']}–₹{ob['top']}",
                })

    # SETUP 2: Price at Bearish OB + HTF bearish bias
    for ob in all_obs:
        if ob["type"] == "bearish_ob" and ob["bottom"] * 0.995 <= spot <= ob["top"]:
            if htf_bias in ("bearish", "neutral"):
                sl     = round(ob["top"] + 3, 1)
                sl_pts = round(sl - spot, 1)
                if sl_pts > MAX_SL:
                    sl    = round(spot + MAX_SL, 1)
                    sl_pts = MAX_SL
                tp1  = round(spot - sl_pts * MIN_RR, 1)
                tp2  = round(spot - sl_pts * 3,       1)
                setups.append({
                    "type":    "SELL",
                    "concept": "Order Block",
                    "entry":   spot,
                    "sl":      sl,
                    "sl_pts":  sl_pts,
                    "tp1":     tp1,
                    "tp2":     tp2,
                    "rr":      f"1:{MIN_RR}",
                    "confidence": 82 if htf_bias == "bearish" else 70,
                    "logic":   f"Price retested Bearish OB ({ob['bottom']}–{ob['top']}). HTF trend: {htf_bias}. Strong supply zone.",
                    "zone":    f"₹{ob['bottom']}–₹{ob['top']}",
                })

    # SETUP 3: Price entering Bullish FVG
    for fvg in all_fvg:
        if fvg["type"] == "bullish_fvg" and fvg["bottom"] <= spot <= fvg["top"]:
            sl_pts = min(round(spot - fvg["bottom"] + 2, 1), MAX_SL)
            sl     = round(spot - sl_pts, 1)
            tp1    = round(spot + sl_pts * MIN_RR, 1)
            setups.append({
                "type":    "BUY",
                "concept": "Fair Value Gap",
                "entry":   spot,
                "sl":      sl,
                "sl_pts":  sl_pts,
                "tp1":     tp1,
                "tp2":     round(spot + sl_pts * 3, 1),
                "rr":      f"1:{MIN_RR}",
                "confidence": 75,
                "logic":   f"Price filling Bullish FVG ({fvg['bottom']}–{fvg['top']}). Imbalance attracts price. Expect bounce from mid.",
                "zone":    f"₹{fvg['bottom']}–₹{fvg['top']}",
            })

    # SETUP 4: Price entering Bearish FVG
    for fvg in all_fvg:
        if fvg["type"] == "bearish_fvg" and fvg["bottom"] <= spot <= fvg["top"]:
            sl_pts = min(round(fvg["top"] - spot + 2, 1), MAX_SL)
            sl     = round(spot + sl_pts, 1)
            tp1    = round(spot - sl_pts * MIN_RR, 1)
            setups.append({
                "type":    "SELL",
                "concept": "Fair Value Gap",
                "entry":   spot,
                "sl":      sl,
                "sl_pts":  sl_pts,
                "tp1":     tp1,
                "tp2":     round(spot - sl_pts * 3, 1),
                "rr":      f"1:{MIN_RR}",
                "confidence": 75,
                "logic":   f"Price filling Bearish FVG ({fvg['bottom']}–{fvg['top']}). Sell pressure from imbalance zone.",
                "zone":    f"₹{fvg['bottom']}–₹{fvg['top']}",
            })

    # SETUP 5: Demand Zone bounce
    for dz in ds.get("demand_zones", []):
        if dz["bottom"] * 0.998 <= spot <= dz["top"] * 1.002 and htf_bias != "bearish":
            sl_pts = min(round(spot - dz["bottom"] + 2, 1), MAX_SL)
            sl     = round(spot - sl_pts, 1)
            tp1    = round(spot + sl_pts * MIN_RR, 1)
            setups.append({
                "type":    "BUY",
                "concept": "Demand Zone",
                "entry":   spot,
                "sl":      sl,
                "sl_pts":  sl_pts,
                "tp1":     tp1,
                "tp2":     round(spot + sl_pts * 3, 1),
                "rr":      f"1:{MIN_RR}",
                "confidence": 78,
                "logic":   f"Price at Demand Zone (₹{dz['bottom']}–₹{dz['top']}). Strength {dz['strength']}x avg. Institutional buying area.",
                "zone":    f"₹{dz['bottom']}–₹{dz['top']}",
            })

    # SETUP 6: BOS trade — enter on pullback after BOS
    if struct_15m.get("bos"):
        bos = struct_15m["bos"]
        if bos["direction"] == "bullish" and htf_bias in ("bullish", "neutral"):
            sl     = round(bos["level"] - 5, 1)
            sl_pts = min(round(spot - sl, 1), MAX_SL)
            sl     = round(spot - sl_pts, 1)
            tp1    = round(spot + sl_pts * MIN_RR, 1)
            setups.append({
                "type":    "BUY",
                "concept": "BOS Retest",
                "entry":   spot,
                "sl":      sl,
                "sl_pts":  sl_pts,
                "tp1":     tp1,
                "tp2":     round(spot + sl_pts * 3, 1),
                "rr":      f"1:{MIN_RR}",
                "confidence": 80,
                "logic":   bos["note"] + " Enter on retest of broken level. Continuation trade.",
                "zone":    f"₹{bos['level']}",
            })

    # Sort by confidence
    setups.sort(key=lambda x: x["confidence"], reverse=True)
    result["setups"] = setups[:5]   # Top 5 setups only

    # Summary
    if setups:
        top = setups[0]
        result["summary"] = (
            f"HTF Bias: {htf_bias.upper()} | "
            f"Best Setup: {top['concept']} {top['type']} @ ₹{top['entry']} | "
            f"SL: ₹{top['sl']} ({top['sl_pts']} pts) | "
            f"TP1: ₹{top['tp1']} | R:R {top['rr']}"
        )
    else:
        result["summary"] = f"HTF Bias: {htf_bias.upper()} | No high-confidence setup at current price. Wait for retest."

    result["htf_bias"] = htf_bias
    return result
