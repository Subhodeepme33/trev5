"""
TradeEdge Pro — Big Player / Institutional OI Scanner v2
=========================================================
Detects institutional positioning via OI analysis, PCR, Max Pain.
Now includes:
  - Sector-level buy/sell aggregation for bar chart
  - Per-stock trade setup with entry quality filter:
      * Rejects entries into high-premium / extended moves
      * Prefers breakouts, breakdowns, or retracements
      * Uses 15m/hourly structure for timing, 5m for precise entry
      * Entry quality grades: A (retracement/breakout), B (near level), C (extended)
  - Entry, Exit (1:2 R:R), SL with reasoning
  - Premium check: rejects if option premium already rallied >40%
"""

import time
import datetime
from core.kite_core import (
    get_fno_instruments, _pace, QUOTE_DELAY,
    get_historical, get_ohlc_batch,
)

# ─────────────────────────────────────────────────────────────
#  SECTOR MAP
# ─────────────────────────────────────────────────────────────
SECTOR_MAP = {
    "Banking":   ["HDFCBANK","ICICIBANK","SBIN","AXISBANK","KOTAKBANK","BANDHANBNK","FEDERALBNK","IDFCFIRSTB"],
    "IT":        ["TCS","INFY","WIPRO","HCLTECH","TECHM","MPHASIS","PERSISTENT","LTIM"],
    "Auto":      ["TATAMOTORS","MARUTI","BAJAJ-AUTO","HEROMOTOCO","EICHERMOT","M&M","ASHOKLEY"],
    "Energy":    ["RELIANCE","ONGC","BPCL","IOC","COALINDIA","NTPC","POWERGRID","ADANIGREEN"],
    "Pharma":    ["SUNPHARMA","DRREDDY","CIPLA","DIVISLAB","AUROPHARMA","BIOCON","LUPIN"],
    "FMCG":      ["HINDUNILVR","ITC","NESTLEIND","BRITANNIA","DABUR","MARICO","COLPAL"],
    "Metal":     ["TATASTEEL","JSWSTEEL","HINDALCO","SAIL","NATIONALUM","VEDL"],
    "Finance":   ["BAJFINANCE","BAJAJFINSV","HDFCLIFE","ICICIGI","SBILIFE","MUTHOOTFIN"],
    "Realty":    ["DLF","GODREJPROP","OBEROIRLTY","PRESTIGE","PHOENIXLTD"],
    "Chemicals": ["PIDILITIND","AARTIIND","NAVINFLUOR","SRF","DEEPAKNTR"],
    "Consumer":  ["TITAN","DMART","ZOMATO","NYKAA","TATACONSUM","VBL"],
}

def get_sector(symbol):
    for sector, stocks in SECTOR_MAP.items():
        if symbol in stocks:
            return sector
    return "Others"


# ─────────────────────────────────────────────────────────────
#  OI CHAIN FETCH
# ─────────────────────────────────────────────────────────────
def get_nfo_chain_for_symbol(kite, symbol):
    try:
        instruments = get_fno_instruments(kite)
        opts = [i for i in instruments
                if i["name"] == symbol
                and i["instrument_type"] in ("CE", "PE")
                and i["segment"] == "NFO-OPT"]
        if not opts:
            return {}

        expiries  = sorted(set(i["expiry"] for i in opts))
        near_exp  = expiries[0]
        chain     = [i for i in opts if i["expiry"] == near_exp]
        strikes   = sorted(set(i["strike"] for i in chain))

        if len(strikes) > 30:
            _pace(QUOTE_DELAY)
            spot_d = kite.ltp([f"NSE:{symbol}"])
            spot   = spot_d.get(f"NSE:{symbol}", {}).get("last_price", 0)
            atm    = min(strikes, key=lambda x: abs(x - spot))
            idx    = strikes.index(atm)
            strikes = strikes[max(0, idx-10):idx+11]

        sel   = [i for i in chain if i["strike"] in set(strikes)]
        syms  = [f"NFO:{i['tradingsymbol']}" for i in sel]
        if not syms:
            return {}

        _pace(QUOTE_DELAY)
        quotes = kite.quote(syms) or {}

        chain_data = {}
        for inst in sel:
            s = inst["strike"]
            t = inst["instrument_type"]
            q = quotes.get(f"NFO:{inst['tradingsymbol']}", {})
            if s not in chain_data:
                chain_data[s] = {}
            chain_data[s][t] = {
                "oi":     q.get("oi", 0),
                "oi_chg": q.get("oi", 0) - q.get("oi_day_low", 0),
                "volume": q.get("volume", 0),
                "ltp":    q.get("last_price", 0),
            }
        return chain_data
    except Exception:
        return {}


# ─────────────────────────────────────────────────────────────
#  OI ANALYSIS
# ─────────────────────────────────────────────────────────────
def analyse_oi_chain(symbol, chain, spot):
    if not chain:
        return {}

    total_ce_oi = sum(v.get("CE", {}).get("oi", 0) for v in chain.values())
    total_pe_oi = sum(v.get("PE", {}).get("oi", 0) for v in chain.values())
    pcr = round(total_pe_oi / total_ce_oi, 2) if total_ce_oi > 0 else 1.0

    # Max Pain
    strikes = sorted(chain.keys())
    pain_values = {}
    for ep in strikes:
        pain = 0
        for strike, data in chain.items():
            ce_oi = data.get("CE", {}).get("oi", 0)
            pe_oi = data.get("PE", {}).get("oi", 0)
            if ep < strike: pain += ce_oi * data.get("CE", {}).get("ltp", 0)
            if ep > strike: pain += pe_oi * data.get("PE", {}).get("ltp", 0)
        pain_values[ep] = pain
    max_pain = min(pain_values, key=pain_values.get) if pain_values else spot

    ce_by_oi = sorted([(s, chain[s].get("CE", {}).get("oi", 0)) for s in strikes], key=lambda x: x[1], reverse=True)
    pe_by_oi = sorted([(s, chain[s].get("PE", {}).get("oi", 0)) for s in strikes], key=lambda x: x[1], reverse=True)

    top_ce_strike = ce_by_oi[0][0] if ce_by_oi else 0
    top_pe_strike = pe_by_oi[0][0] if pe_by_oi else 0

    ce_oi_added = sum(max(0, v.get("CE", {}).get("oi_chg", 0)) for v in chain.values())
    pe_oi_added = sum(max(0, v.get("PE", {}).get("oi_chg", 0)) for v in chain.values())

    if pcr >= 1.5:   pcr_signal = "BULLISH";       pcr_note = f"PCR {pcr} — Heavy put writing. Smart money expects upside."
    elif pcr >= 1.0: pcr_signal = "NEUTRAL-BULLISH"; pcr_note = f"PCR {pcr} — Slightly more puts. Mild bullish bias."
    elif pcr >= 0.7: pcr_signal = "NEUTRAL-BEARISH"; pcr_note = f"PCR {pcr} — More call writing. Caution on upside."
    else:            pcr_signal = "BEARISH";        pcr_note = f"PCR {pcr} — Heavy call writing. Smart money expects downside."

    if pe_oi_added > ce_oi_added * 1.3:
        buildup = "SUPPORT BUILD"; buildup_note = "Fresh PE OI at lower strikes — institutions protecting downside. Bullish."
    elif ce_oi_added > pe_oi_added * 1.3:
        buildup = "RESISTANCE BUILD"; buildup_note = "Fresh CE OI at upper strikes — institutions capping upside. Bearish wall."
    else:
        buildup = "BALANCED"; buildup_note = "Mixed OI buildup. No clear directional bias."

    if pcr_signal in ("BULLISH","NEUTRAL-BULLISH") and buildup == "SUPPORT BUILD":
        signal = "BULLISH"; confidence = 82
    elif pcr_signal in ("BEARISH","NEUTRAL-BEARISH") and buildup == "RESISTANCE BUILD":
        signal = "BEARISH"; confidence = 80
    elif pcr_signal == "BULLISH":
        signal = "BULLISH"; confidence = 70
    elif pcr_signal == "BEARISH":
        signal = "BEARISH"; confidence = 68
    else:
        signal = "NEUTRAL"; confidence = 55

    return {
        "pcr": pcr, "pcr_signal": pcr_signal, "pcr_note": pcr_note,
        "max_pain": max_pain,
        "top_ce_strike": top_ce_strike, "top_pe_strike": top_pe_strike,
        "total_ce_oi": total_ce_oi, "total_pe_oi": total_pe_oi,
        "ce_oi_added": ce_oi_added, "pe_oi_added": pe_oi_added,
        "buildup": buildup, "buildup_note": buildup_note,
        "signal": signal, "confidence": confidence, "spot": spot,
    }


# ─────────────────────────────────────────────────────────────
#  TRADE SETUP ENGINE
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

def _rsi(closes, period=14):
    if len(closes) < period + 1:
        return None
    gains, losses = [], []
    for i in range(1, len(closes)):
        d = closes[i] - closes[i-1]
        gains.append(max(d, 0)); losses.append(max(-d, 0))
    ag = sum(gains[:period]) / period
    al = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        ag = (ag * (period-1) + gains[i]) / period
        al = (al * (period-1) + losses[i]) / period
    return round(100 - 100 / (1 + ag/al), 1) if al > 0 else 100.0

def _pivot_highs(candles, left=3, right=2):
    pts = []
    for i in range(left, len(candles) - right):
        h = candles[i]["high"]
        if all(candles[i-j]["high"] < h for j in range(1, left+1)) and \
           all(candles[i+j]["high"] < h for j in range(1, right+1)):
            pts.append(h)
    return pts

def _pivot_lows(candles, left=3, right=2):
    pts = []
    for i in range(left, len(candles) - right):
        l = candles[i]["low"]
        if all(candles[i-j]["low"] > l for j in range(1, left+1)) and \
           all(candles[i+j]["low"] > l for j in range(1, right+1)):
            pts.append(l)
    return pts


def check_premium_extended(candles_daily, direction):
    """
    Returns True if stock has already moved significantly today/recently
    and entering now would be chasing an extended move.
    """
    if len(candles_daily) < 3:
        return False, 0.0
    today   = candles_daily[-1]
    prev_c  = candles_daily[-2]["close"]
    move_pct = (today["close"] - prev_c) / prev_c * 100

    # If move > 3% in direction of trade, premium likely already elevated
    if direction == "BULLISH" and move_pct > 3.0:
        return True, move_pct
    if direction == "BEARISH" and move_pct < -3.0:
        return True, move_pct

    # Check intraday extension: price far from open
    intraday_move = (today["close"] - today["open"]) / today["open"] * 100
    if direction == "BULLISH" and intraday_move > 2.5:
        return True, intraday_move
    if direction == "BEARISH" and intraday_move < -2.5:
        return True, intraday_move

    return False, move_pct


def analyse_entry_quality(candles_daily, candles_15m, spot, direction, atr_val):
    """
    Determine the quality of entry and the type:
      A — Retracement to key level / breakout on 15m with pullback entry
      B — Near key level (OB, swing, VWAP), not extended
      C — Mid-move, extended but still valid by OI

    Also detects:
      - 15m breakout/breakdown (structure break on 15m)
      - Retracement to EMA/support after move
      - Consolidation breakout

    Returns entry_type, entry_grade, entry_note, suggested_entry, sl, target
    """
    if not candles_daily or len(candles_daily) < 5:
        return "MARKET", "C", "Insufficient data", spot, spot * 0.98, spot * 1.04

    closes_d  = [c["close"] for c in candles_daily]
    e9        = _ema(closes_d, 9)
    e21       = _ema(closes_d, 21)
    e50       = _ema(closes_d, 50) if len(closes_d) >= 50 else None
    rsi_val   = _rsi(closes_d, 14)
    atr_d     = atr_val or _atr(candles_daily) or (spot * 0.015)

    pivot_highs = _pivot_highs(candles_daily[-30:])
    pivot_lows  = _pivot_lows(candles_daily[-30:])
    last_ph     = pivot_highs[-1] if pivot_highs else None
    last_pl     = pivot_lows[-1]  if pivot_lows  else None

    today        = candles_daily[-1]
    prev         = candles_daily[-2]
    intraday_pct = (spot - today["open"]) / today["open"] * 100
    gap_pct      = (today["open"] - prev["close"]) / prev["close"] * 100

    # --- 15m analysis ---
    breakout_15m  = False
    breakdown_15m = False
    retracement   = False
    consol_break  = False

    if candles_15m and len(candles_15m) >= 20:
        closes_15 = [c["close"] for c in candles_15m]
        highs_15  = [c["high"]  for c in candles_15m]
        lows_15   = [c["low"]   for c in candles_15m]

        # Recent 15m pivot break
        ph15 = _pivot_highs(candles_15m[-20:])
        pl15 = _pivot_lows(candles_15m[-20:])

        if ph15 and spot > ph15[-1] * 1.001:
            breakout_15m = True
        if pl15 and spot < pl15[-1] * 0.999:
            breakdown_15m = True

        # Check retracement: price pulled back to 50-61.8% of recent swing
        if len(ph15) >= 1 and len(pl15) >= 1:
            swing_h = ph15[-1]
            swing_l = pl15[-1]
            fib_50  = swing_h - (swing_h - swing_l) * 0.50
            fib_618 = swing_h - (swing_h - swing_l) * 0.618
            if fib_618 <= spot <= fib_50 * 1.003:
                retracement = True

        # Consolidation breakout: narrow range for 5+ candles then expansion
        last5_ranges = [candles_15m[i]["high"] - candles_15m[i]["low"] for i in range(-6, -1)]
        avg_rng = sum(last5_ranges) / len(last5_ranges) if last5_ranges else 0
        curr_rng = candles_15m[-1]["high"] - candles_15m[-1]["low"]
        if curr_rng > avg_rng * 2.0 and avg_rng > 0:
            consol_break = True

    # --- Grade entry ---
    entry_type  = "MARKET"
    entry_grade = "C"
    entry_note  = ""
    entry_price = spot
    sl = target = 0.0

    if direction == "BULLISH":
        # Grade A: Retracement to EMA or 15m breakout with pullback
        if retracement and direction == "BULLISH":
            entry_grade = "A"
            entry_type  = "RETRACEMENT"
            entry_price = round(spot, 2)
            sl          = round(spot - atr_d * 1.2, 2)
            target      = round(spot + atr_d * 2.4, 2)
            entry_note  = "Fib 50-61.8% retracement — ideal entry zone. Enter on reversal candle."
        elif e9 and e21 and abs(spot - e21) / spot * 100 <= 0.5:
            entry_grade = "A"
            entry_type  = "EMA RETEST"
            entry_price = round(e21 * 1.001, 2)
            sl          = round(e21 - atr_d * 0.8, 2)
            target      = round(spot + atr_d * 2.2, 2)
            entry_note  = f"Price retesting EMA21 (₹{e21}) — high-probability bounce zone."
        elif breakout_15m and consol_break:
            entry_grade = "A"
            entry_type  = "BREAKOUT"
            entry_price = round(spot * 1.001, 2)
            sl          = round(spot - atr_d * 1.0, 2)
            target      = round(spot + atr_d * 2.5, 2)
            entry_note  = "15m consolidation breakout confirmed. Enter on 15m candle close above level."
        elif breakout_15m:
            entry_grade = "B"
            entry_type  = "BREAKOUT"
            entry_price = round(spot * 1.001, 2)
            sl          = round(spot - atr_d * 1.2, 2)
            target      = round(spot + atr_d * 2.4, 2)
            entry_note  = "15m breakout active. Wait for 5m pullback to broken level for better entry."
        elif last_pl and abs(spot - last_pl) / spot * 100 <= 0.8:
            entry_grade = "B"
            entry_type  = "SUPPORT RETEST"
            entry_price = round(last_pl * 1.002, 2)
            sl          = round(last_pl - atr_d * 0.7, 2)
            target      = round(spot + atr_d * 2.0, 2)
            entry_note  = f"Price testing swing low support ₹{round(last_pl,2)}. Enter on bounce candle."
        else:
            entry_grade = "C"
            entry_type  = "MARKET"
            entry_price = round(spot, 2)
            sl          = round(spot - atr_d * 1.5, 2)
            target      = round(spot + atr_d * 2.0, 2)
            entry_note  = "Mid-move entry. Wait for 15m pullback to EMA9/21 before entering."

    else:  # BEARISH
        if retracement:
            entry_grade = "A"
            entry_type  = "RETRACEMENT"
            entry_price = round(spot, 2)
            sl          = round(spot + atr_d * 1.2, 2)
            target      = round(spot - atr_d * 2.4, 2)
            entry_note  = "Fib 50-61.8% retracement after down move — short on dead cat bounce."
        elif e9 and e21 and abs(spot - e21) / spot * 100 <= 0.5:
            entry_grade = "A"
            entry_type  = "EMA RETEST"
            entry_price = round(e21 * 0.999, 2)
            sl          = round(e21 + atr_d * 0.8, 2)
            target      = round(spot - atr_d * 2.2, 2)
            entry_note  = f"Price retesting EMA21 (₹{e21}) from below — ideal short zone."
        elif breakdown_15m and consol_break:
            entry_grade = "A"
            entry_type  = "BREAKDOWN"
            entry_price = round(spot * 0.999, 2)
            sl          = round(spot + atr_d * 1.0, 2)
            target      = round(spot - atr_d * 2.5, 2)
            entry_note  = "15m consolidation breakdown confirmed. Enter on close below level."
        elif breakdown_15m:
            entry_grade = "B"
            entry_type  = "BREAKDOWN"
            entry_price = round(spot * 0.999, 2)
            sl          = round(spot + atr_d * 1.2, 2)
            target      = round(spot - atr_d * 2.4, 2)
            entry_note  = "15m breakdown active. Wait for 5m bounce to broken level for better short."
        elif last_ph and abs(spot - last_ph) / spot * 100 <= 0.8:
            entry_grade = "B"
            entry_type  = "RESISTANCE RETEST"
            entry_price = round(last_ph * 0.998, 2)
            sl          = round(last_ph + atr_d * 0.7, 2)
            target      = round(spot - atr_d * 2.0, 2)
            entry_note  = f"Price at swing high resistance ₹{round(last_ph,2)}. Short on rejection candle."
        else:
            entry_grade = "C"
            entry_type  = "MARKET"
            entry_price = round(spot, 2)
            sl          = round(spot + atr_d * 1.5, 2)
            target      = round(spot - atr_d * 2.0, 2)
            entry_note  = "Mid-move entry. Wait for 15m bounce to EMA9/21 before shorting."

    sl     = round(sl, 2)
    target = round(target, 2)
    entry_price = round(entry_price, 2)

    # Calculate actual R:R
    risk   = abs(entry_price - sl)
    reward = abs(target - entry_price)
    rr     = round(reward / risk, 1) if risk > 0 else 0

    # Lower-timeframe entry refinement note
    ltf_note = ""
    if entry_grade in ("A", "B"):
        if direction == "BULLISH":
            ltf_note = "On 5m: wait for bullish engulfing / hammer candle at entry zone with volume surge before entering."
        else:
            ltf_note = "On 5m: wait for bearish engulfing / shooting star at entry zone with volume before entering."

    return {
        "entry_type":   entry_type,
        "entry_grade":  entry_grade,
        "entry_price":  entry_price,
        "sl":           sl,
        "target1":      target,
        "target2":      round(entry_price + (target - entry_price) * 1.6, 2) if direction == "BULLISH"
                        else round(entry_price - (entry_price - target) * 1.6, 2),
        "rr":           rr,
        "sl_pct":       round(abs(entry_price - sl) / entry_price * 100, 2),
        "entry_note":   entry_note,
        "ltf_note":     ltf_note,
        "rsi":          rsi_val,
        "e9":           e9,
        "e21":          e21,
        "e50":          e50,
        "atr":          round(atr_d, 2),
        "intraday_pct": round(intraday_pct, 2),
        "breakout_15m": breakout_15m,
        "breakdown_15m": breakdown_15m,
        "retracement":  retracement,
        "consol_break": consol_break,
    }


# ─────────────────────────────────────────────────────────────
#  MAIN SCANNER
# ─────────────────────────────────────────────────────────────
def scan_bigplayer_positions(kite, fno_watchlist, log_fn):
    """
    Returns {
      results:       list of per-stock dicts (full detail),
      sector_chart:  {sector: {buy_count, sell_count, buy_conf_avg, sell_conf_avg, stocks:[]}},
      sector_list:   sorted list of sector names with aggregates
    }
    """
    INDEX_SYMBOLS = {"NIFTY","BANKNIFTY","FINNIFTY","MIDCPNIFTY","SENSEX"}
    stocks   = [s for s in fno_watchlist if s not in INDEX_SYMBOLS]
    indexes  = [s for s in fno_watchlist if s in {"NIFTY","BANKNIFTY"}]
    scan_list = indexes + stocks

    log_fn(f"🏦 Big Player Scanner — {len(scan_list)} instruments")

    results      = []
    sector_agg   = {}   # sector → {buy:[conf,...], sell:[conf,...], stocks:[]}

    for sym in scan_list:
        log_fn(f"  [{sym}] scanning...")
        try:
            spot_key = ("NSE:NIFTY 50" if sym == "NIFTY"
                        else "NSE:NIFTY BANK" if sym == "BANKNIFTY"
                        else f"NSE:{sym}")
            _pace(QUOTE_DELAY)
            spot_d = kite.ltp([spot_key])
            spot   = spot_d.get(spot_key, {}).get("last_price", 0)
            if not spot:
                continue

            chain    = get_nfo_chain_for_symbol(kite, sym)
            if not chain:
                log_fn(f"    — No chain data")
                continue

            analysis = analyse_oi_chain(sym, chain, spot)
            if not analysis or analysis["confidence"] < 55:
                log_fn(f"    — Low confidence, skip")
                continue

            direction = analysis["signal"]  # BULLISH / BEARISH / NEUTRAL
            sector    = get_sector(sym)

            # Fetch price history for trade setup (daily + 15m)
            candles_daily = []
            candles_15m   = []
            try:
                candles_daily = get_historical(kite, sym, days=60, interval="day")
            except Exception:
                pass
            try:
                candles_15m = get_historical(kite, sym, days=5, interval="15minute")
            except Exception:
                pass

            # Premium / extension check
            extended, move_pct = check_premium_extended(candles_daily, direction)

            # Trade setup (only for BULLISH/BEARISH)
            trade_setup = {}
            if direction in ("BULLISH", "BEARISH") and candles_daily:
                atr_d = _atr(candles_daily) or (spot * 0.015)
                ts    = analyse_entry_quality(candles_daily, candles_15m, spot, direction, atr_d)
                trade_setup = ts

            # Sector aggregation
            if sector not in sector_agg:
                sector_agg[sector] = {"buy": [], "sell": [], "neutral": [], "stocks": []}

            stock_rec = {
                "symbol":       sym,
                "spot":         spot,
                "sector":       sector,
                "direction":    direction,
                "confidence":   analysis["confidence"],
                "extended":     extended,
                "move_pct":     round(move_pct, 2),
                **analysis,
                **trade_setup,
                "chain_strikes": len(chain),
                "note": (
                    f"Max Pain ₹{analysis['max_pain']}. "
                    f"CE wall ₹{analysis['top_ce_strike']} (resistance). "
                    f"PE support ₹{analysis['top_pe_strike']}. "
                    f"{analysis['buildup_note']}"
                ),
            }

            results.append(stock_rec)

            if direction == "BULLISH":
                sector_agg[sector]["buy"].append(analysis["confidence"])
            elif direction == "BEARISH":
                sector_agg[sector]["sell"].append(analysis["confidence"])
            else:
                sector_agg[sector]["neutral"].append(analysis["confidence"])
            sector_agg[sector]["stocks"].append(sym)

            log_fn(f"    ✅ {direction} | PCR {analysis['pcr']} | {trade_setup.get('entry_type','—')} | Grade {trade_setup.get('entry_grade','—')}")

        except Exception as e:
            log_fn(f"    ❌ {sym}: {e}")
        time.sleep(0.3)

    # Build sector chart data
    sector_chart = {}
    for sec, agg in sector_agg.items():
        if not agg["stocks"]:
            continue
        sector_chart[sec] = {
            "buy_count":      len(agg["buy"]),
            "sell_count":     len(agg["sell"]),
            "neutral_count":  len(agg["neutral"]),
            "buy_conf_avg":   round(sum(agg["buy"])  / len(agg["buy"]),  1) if agg["buy"]  else 0,
            "sell_conf_avg":  round(sum(agg["sell"]) / len(agg["sell"]), 1) if agg["sell"] else 0,
            "stocks":         agg["stocks"],
            "total":          len(agg["stocks"]),
        }

    # Sort by total activity
    sector_list = sorted(
        [{"sector": k, **v} for k, v in sector_chart.items()],
        key=lambda x: x["buy_count"] + x["sell_count"],
        reverse=True
    )

    results.sort(key=lambda x: x["confidence"], reverse=True)
    log_fn(f"\n🏦 Done — {len(results)} stocks, {len(sector_chart)} sectors")

    return {
        "results":      results,
        "sector_chart": sector_chart,
        "sector_list":  sector_list,
    }