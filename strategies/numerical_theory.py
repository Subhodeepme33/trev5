"""
TradeEdge Pro v3 — Numerical Theory Scanner
Logic:
  1. Scan F&O stocks that moved 2.5% to 3%+ intraday (strict filter)
  2. Find their ATM/near options
  3. Detect option that hit an intraday high but hasn't crossed it yet
  4. Alert if current price is within 1-2% of that high (breakout imminent)
  5. Show entry at: option_high * 1.02 (2% above high = fresh breakout)
  6. 1:2 R:R enforced. Consider IV and theta decay.
"""

import math
from core.kite_core import get_ohlc_batch, get_option_quote, get_fno_instruments, get_ltp_batch


# ════════════════════════════════════════════════════════════════
#  IV / Theta helpers (simplified without QuantLib)
# ════════════════════════════════════════════════════════════════

def estimate_iv_regime(option_high: float, spot: float, strike: float) -> dict:
    """
    Rough IV assessment from premium relative to spot.
    < 0.5% of spot → very low IV (cheap, good to buy)
    0.5–1.5%       → normal
    > 1.5%         → expensive, theta hurts fast
    """
    pct = option_high / spot * 100
    if pct < 0.3:
        return {"regime": "low_iv", "note": "Cheap premium. Low theta risk. Good to buy.", "ok": True}
    elif pct < 0.8:
        return {"regime": "normal_iv", "note": "Normal premium. Manageable theta decay.", "ok": True}
    elif pct < 1.5:
        return {"regime": "high_iv", "note": "High premium. Theta decay aggressive. Shorter hold.", "ok": True}
    else:
        return {"regime": "very_high_iv", "note": "Very expensive. Avoid buying — theta will destroy.", "ok": False}


def days_to_expiry_theta_note(days: int) -> str:
    if days <= 1:   return "⚠️ Expiry today — extreme theta decay. Very short holds only."
    elif days <= 3: return "⚠️ < 3 days to expiry — fast theta. Scalp only."
    elif days <= 7: return "Normal theta. Good for intraday + BTST."
    else:           return "Low theta decay. Options relatively safe to hold."


# ════════════════════════════════════════════════════════════════
#  Stock mover detection
# ════════════════════════════════════════════════════════════════

def find_big_movers(ohlc_data: dict, min_move: float = 2.5, max_move: float = 8.0) -> list:
    """
    From batch OHLC, find stocks that moved 2.5–8% intraday (open to current).
    Returns sorted list of (symbol, data, move_pct, direction)
    """
    movers = []
    for sym, q in ohlc_data.items():
        open_p = q.get("open", 0)
        close  = q.get("close", 0)
        if open_p <= 0:
            continue
        move = round((close - open_p) / open_p * 100, 2)
        if min_move <= abs(move) <= max_move:
            movers.append({
                "symbol":    sym,
                "open":      open_p,
                "high":      q.get("high", 0),
                "low":       q.get("low",  0),
                "ltp":       close,
                "move_pct":  move,
                "direction": "bullish" if move > 0 else "bearish",
                "volume":    q.get("volume", 0),
            })
    movers.sort(key=lambda x: abs(x["move_pct"]), reverse=True)
    return movers


# ════════════════════════════════════════════════════════════════
#  Option High Break scanner
# ════════════════════════════════════════════════════════════════

def get_option_for_mover(kite, symbol: str, spot: float, direction: str) -> dict:
    """
    For a moving stock, find the most liquid near-ATM option.
    Bullish mover → ATM Call (CE)
    Bearish mover → ATM Put (PE)
    """
    try:
        fno_insts = get_fno_instruments(kite)
        options   = [i for i in fno_insts
                     if i["name"] == symbol
                     and i["segment"] == "NFO-OPT"]
        if not options:
            return {}

        opt_type = "CE" if direction == "bullish" else "PE"
        options  = [i for i in options if i["instrument_type"] == opt_type]
        if not options:
            return {}

        # Nearest expiry
        expiries = sorted(set(i["expiry"] for i in options))
        near_exp = expiries[0]
        exp_opts = [i for i in options if i["expiry"] == near_exp]

        # ATM strike
        strikes   = sorted(set(i["strike"] for i in exp_opts))
        atm       = min(strikes, key=lambda x: abs(x - spot))
        atm_inst  = next((i for i in exp_opts if i["strike"] == atm), None)
        if not atm_inst:
            return {}

        import datetime
        days_to_exp = (near_exp - datetime.date.today()).days if near_exp else 7

        return {
            "instrument":  atm_inst,
            "strike":      atm,
            "type":        opt_type,
            "expiry":      str(near_exp),
            "days_to_exp": days_to_exp,
        }
    except Exception as e:
        return {}


def scan_numerical_theory(kite, fno_watchlist: list, log_fn) -> list:
    """
    Main scanner:
    1. Filter out index instruments (NIFTY, BANKNIFTY) — they're not equity stocks
    2. Batch fetch all F&O stock prices
    3. Filter stocks that moved 2.5%+ intraday (open to current)
    4. For each mover, fetch near-ATM option quote
    5. Check if option is near/at its intraday high
    6. Build signal: entry = high * 1.015, SL = 40% below entry, T1 = 1:2 R:R
    """
    INDEX_SYMBOLS = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "SENSEX", "NIFTYNXT50"}
    # Popular F&O stocks as fallback if watchlist is empty or index-only
    FALLBACK_FNO = [
        "RELIANCE","TCS","INFY","HDFCBANK","ICICIBANK","SBIN","AXISBANK","WIPRO","BAJFINANCE",
        "TATAMOTORS","KOTAKBANK","MARUTI","NTPC","ONGC","SUNPHARMA","ADANIENT","HINDALCO",
        "TATASTEEL","JSWSTEEL","LT","HCLTECH","TECHM","BAJAJ-AUTO","HEROMOTOCO","TITAN",
        "COALINDIA","BPCL","IOC","GRASIM","ULTRACEMCO","DIVISLAB","DRREDDY","CIPLA",
        "POWERGRID","NESTLEIND","ITC","BRITANNIA","M&M","EICHERMOT","BAJAJFINSV",
    ]

    stock_list = [s for s in fno_watchlist if s not in INDEX_SYMBOLS]
    if not stock_list:
        stock_list = FALLBACK_FNO
        log_fn("  ℹ️  Using default F&O stock list (add stocks to F&O Watchlist in Settings for custom list)")

    results = []
    log_fn("🔢 Numerical Theory Scanner")
    log_fn(f"  Scanning {len(stock_list)} F&O stocks for 2.5%+ intraday movers...")

    # Step 1: batch fetch (single API call for price, one for volume)
    ohlc = get_ohlc_batch(kite, stock_list, exchange="NSE", batch_size=200)
    if not ohlc:
        log_fn("  ⚠️  Could not fetch OHLC data")
        return []

    log_fn(f"  Got data for {len(ohlc)} stocks")

    # Step 2: find movers — use open-to-current move
    movers = find_big_movers(ohlc, min_move=2.5, max_move=12.0)
    log_fn(f"  Stocks moved 2.5%+: {len(movers)} → {', '.join(m['symbol'] for m in movers[:10])}")

    if not movers:
        log_fn("  — No qualifying movers today (need 2.5%+ from open)")
        return []

    # Step 3-5: for each mover, find option
    for mover in movers[:20]:
        sym = mover["symbol"]
        log_fn(f"  [{sym}] {mover['direction'].upper()} {mover['move_pct']:+.1f}% | LTP ₹{mover['ltp']}")
        try:
            opt_info = get_option_for_mover(kite, sym, mover["ltp"], mover["direction"])
            if not opt_info:
                log_fn(f"    — No option found for {sym}")
                continue

            inst = opt_info["instrument"]
            q    = get_option_quote(kite, inst)
            if not q or not q.get("ltp"):
                log_fn(f"    — Option quote unavailable")
                continue

            opt_ltp  = q["ltp"]
            opt_high = q.get("high", 0) or opt_ltp * 1.03
            opt_low  = q.get("low",  0) or opt_ltp * 0.7

            if opt_high <= 0 or opt_ltp <= 0:
                continue

            # Is current near the high? (within 6% below high)
            pct_from_high = (opt_ltp - opt_high) / opt_high * 100  # negative = below high
            near_high     = -6.0 <= pct_from_high <= 0.0

            if not near_high:
                log_fn(f"    — ₹{opt_ltp:.1f} vs high ₹{opt_high:.1f} ({pct_from_high:.1f}%) — too far")
                continue

            # Signal levels
            entry_trigger = round(opt_high * 1.015, 1)  # 1.5% above high = confirmed breakout
            sl            = round(entry_trigger * 0.60,  1)   # 40% premium risk
            target1       = round(entry_trigger + (entry_trigger - sl) * 2, 1)
            target2       = round(entry_trigger + (entry_trigger - sl) * 3, 1)

            iv_info    = estimate_iv_regime(opt_ltp, mover["ltp"], opt_info["strike"])
            theta_note = days_to_expiry_theta_note(opt_info["days_to_exp"])

            conf = 60
            if abs(mover["move_pct"]) >= 3.0: conf += 12
            if abs(mover["move_pct"]) >= 4.0: conf += 8
            if iv_info["ok"]:                 conf += 8
            if opt_info["days_to_exp"] >= 5:  conf += 5
            if pct_from_high >= -2.0:         conf += 8   # very close to high
            conf = min(88, conf)

            results.append({
                "symbol":        sym,
                "type":          "Numerical Theory",
                "strategy":      "option_breakout",
                "direction":     mover["direction"],
                "stock_move":    mover["move_pct"],
                "stock_ltp":     mover["ltp"],
                "option_type":   opt_info["type"],
                "strike":        opt_info["strike"],
                "expiry":        opt_info["expiry"],
                "days_to_exp":   opt_info["days_to_exp"],
                "option_ltp":    opt_ltp,
                "option_high":   opt_high,
                "option_low":    opt_low,
                "pct_from_high": round(pct_from_high, 1),
                "entry_trigger": entry_trigger,
                "sl":            sl,
                "target1":       target1,
                "target2":       target2,
                "risk":          round(entry_trigger - sl, 1),
                "reward1":       round(target1 - entry_trigger, 1),
                "rr":            "1:2",
                "iv_regime":     iv_info["regime"],
                "iv_note":       iv_info["note"],
                "theta_note":    theta_note,
                "confidence":    conf,
                "logic": (
                    f"{sym} moved {mover['move_pct']:+.1f}% intraday. "
                    f"{opt_info['type']} {opt_info['strike']} hit high ₹{opt_high:.1f}. "
                    f"Current ₹{opt_ltp:.1f} ({abs(pct_from_high):.1f}% below high). "
                    f"Buy only if crosses ₹{entry_trigger:.1f}."
                ),
                "entry_note": f"BUY ONLY if {sym} {opt_info['type']} {opt_info['strike']} crosses ₹{entry_trigger:.1f}. Never buy at market.",
            })
            log_fn(f"    ✅ {opt_info['type']} {opt_info['strike']} | LTP ₹{opt_ltp:.1f} | High ₹{opt_high:.1f} | Trigger ₹{entry_trigger:.1f}")

        except Exception as e:
            log_fn(f"    ❌ {sym}: {e}")

    results.sort(key=lambda x: x["confidence"], reverse=True)
    return results


# ════════════════════════════════════════════════════════════════
#  Market Overview — Top Gainers/Losers/Volume
# ════════════════════════════════════════════════════════════════

def get_market_overview(kite, all_symbols: list, log_fn=None) -> dict:
    """
    Fetches batch OHLC for all symbols and returns:
    - Top 10 gainers
    - Top 10 losers
    - Top volume surge stocks
    - Bullish / bearish lists
    All from a single or two batch API calls.
    """
    if log_fn: log_fn("📊 Fetching market overview...")
    ohlc = get_ohlc_batch(kite, all_symbols, exchange="NSE", batch_size=200)
    if not ohlc:
        return {}

    data = []
    for sym, q in ohlc.items():
        data.append({
            "symbol":     sym,
            "ltp":        q["close"],
            "open":       q["open"],
            "high":       q["high"],
            "low":        q["low"],
            "change_pct": q["change_pct"],
            "volume":     q["volume"],
        })

    gainers  = sorted([d for d in data if d["change_pct"] > 0],
                      key=lambda x: x["change_pct"], reverse=True)[:10]
    losers   = sorted([d for d in data if d["change_pct"] < 0],
                      key=lambda x: x["change_pct"])[:10]
    # Volume surge: volume vs simple estimate (no historical needed)
    vol_sorted = sorted(data, key=lambda x: x["volume"], reverse=True)[:10]
    bullish  = [d for d in data if d["change_pct"] > 1.5]
    bearish  = [d for d in data if d["change_pct"] < -1.5]

    if log_fn:
        log_fn(f"  Gainers: {len(gainers)} | Losers: {len(losers)} | Bullish: {len(bullish)} | Bearish: {len(bearish)}")

    return {
        "gainers":  gainers,
        "losers":   losers,
        "volume":   vol_sorted,
        "bullish":  bullish,
        "bearish":  bearish,
        "total":    len(data),
    }
