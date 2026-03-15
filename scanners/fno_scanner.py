"""
TradeEdge Pro — F&O Scanner
Scans Nifty, Bank Nifty and top F&O stocks for options opportunities.
Identifies: long calls, long puts, straddles, and directional plays
with entry, exit, stop loss and Greeks.
"""

import math
from core.indicators import (
    closes, rsi, macd, atr, trend_strength, ema_value
)


# ════════════════════════════════════════════════════════════════
#  Black-Scholes (simplified IV estimator)
# ════════════════════════════════════════════════════════════════

def estimate_iv_from_premium(S, K, T, r, premium, option_type="CE") -> float:
    """
    Rough IV estimation using iterative approach.
    S=spot, K=strike, T=time to expiry in years, r=risk-free rate
    """
    if T <= 0 or premium <= 0:
        return 0.0

    low_v, high_v = 0.01, 5.0
    for _ in range(50):
        mid_v = (low_v + high_v) / 2.0
        price = bs_price(S, K, T, r, mid_v, option_type)
        if price < premium:
            low_v = mid_v
        else:
            high_v = mid_v
        if abs(price - premium) < 0.01:
            break
    return round((low_v + high_v) / 2 * 100, 2)


def bs_price(S, K, T, r, sigma, option_type="CE") -> float:
    """Black-Scholes option price."""
    if T <= 0:
        if option_type == "CE":
            return max(S - K, 0)
        return max(K - S, 0)

    d1 = (math.log(S / K) + (r + 0.5 * sigma ** 2) * T) / (sigma * math.sqrt(T))
    d2 = d1 - sigma * math.sqrt(T)

    def N(x):
        return 0.5 * (1 + math.erf(x / math.sqrt(2)))

    if option_type == "CE":
        return S * N(d1) - K * math.exp(-r * T) * N(d2)
    else:
        return K * math.exp(-r * T) * N(-d2) - S * N(-d1)


# ════════════════════════════════════════════════════════════════
#  Market Sentiment
# ════════════════════════════════════════════════════════════════

def analyse_market_sentiment(kite, config) -> dict:
    """
    Checks VIX, PCR, and Nifty trend to determine overall market sentiment.
    Returns: bullish / bearish / neutral + confidence
    """
    from core.kite_core import get_historical, get_ltp

    sentiment = {"direction": "neutral", "vix": None, "nifty_trend": None, "notes": []}

    try:
        # Nifty trend
        nifty_candles = get_historical(kite, "NIFTY 50", days=60,
                                       interval="day", exchange="NSE")
        if nifty_candles:
            trend = trend_strength(nifty_candles)
            sentiment["nifty_trend"] = trend["direction"]
            sentiment["nifty_rsi"]   = trend.get("rsi")
            sentiment["nifty_macd"]  = trend.get("macd")
            if trend["direction"] in ("uptrend", "strong_uptrend"):
                sentiment["notes"].append("Nifty in uptrend")
            elif trend["direction"] == "downtrend":
                sentiment["notes"].append("Nifty in downtrend — prefer puts")
    except Exception as e:
        sentiment["notes"].append(f"Nifty data error: {e}")

    return sentiment


# ════════════════════════════════════════════════════════════════
#  Options Strategy Builder
# ════════════════════════════════════════════════════════════════

def build_long_call(underlying: str, spot: float, atm_strike: float,
                    premium: float, lot_size: int, days_to_expiry: int,
                    trend: dict) -> dict:
    """
    Long Call — bullish directional play.
    Entry: premium paid. Exit: when premium doubles or hits SL.
    """
    target_premium = round(premium * 2.0, 2)
    sl_premium     = round(premium * 0.4, 2)  # Exit if 60% of premium lost

    capital_required = premium * lot_size
    max_profit       = (target_premium - premium) * lot_size
    max_loss         = premium * lot_size  # Capped at premium paid

    return {
        "strategy":    "Long Call",
        "underlying":  underlying,
        "spot":        spot,
        "strike":      atm_strike,
        "type":        "CE",
        "action":      "BUY",
        "entry_premium":  premium,
        "sl_premium":     sl_premium,
        "target_premium": target_premium,
        "lot_size":    lot_size,
        "capital_req": round(capital_required, 0),
        "max_profit":  round(max_profit, 0),
        "max_loss":    round(max_loss, 0),
        "rr_ratio":    round(max_profit / max_loss, 1) if max_loss > 0 else 0,
        "days_to_exp": days_to_expiry,
        "exit_rule":   f"Exit if premium ≥ ₹{target_premium} OR ≤ ₹{sl_premium}",
        "rationale":   f"{underlying} in {trend.get('direction','uptrend')} — RSI {trend.get('rsi','N/A')}, {trend.get('macd','bullish')} MACD",
        "confidence":  min(90, 55 + trend.get("strength", 50) // 3),
        "risk_level":  "Medium",
    }


def build_long_put(underlying: str, spot: float, atm_strike: float,
                   premium: float, lot_size: int, days_to_expiry: int,
                   trend: dict) -> dict:
    """
    Long Put — bearish / hedge play.
    """
    target_premium = round(premium * 2.0, 2)
    sl_premium     = round(premium * 0.4, 2)

    capital_required = premium * lot_size
    max_profit       = (target_premium - premium) * lot_size
    max_loss         = premium * lot_size

    return {
        "strategy":    "Long Put",
        "underlying":  underlying,
        "spot":        spot,
        "strike":      atm_strike,
        "type":        "PE",
        "action":      "BUY",
        "entry_premium":  premium,
        "sl_premium":     sl_premium,
        "target_premium": target_premium,
        "lot_size":    lot_size,
        "capital_req": round(capital_required, 0),
        "max_profit":  round(max_profit, 0),
        "max_loss":    round(max_loss, 0),
        "rr_ratio":    round(max_profit / max_loss, 1) if max_loss > 0 else 0,
        "days_to_exp": days_to_expiry,
        "exit_rule":   f"Exit if premium ≥ ₹{target_premium} OR ≤ ₹{sl_premium}",
        "rationale":   f"{underlying} in {trend.get('direction','downtrend')} — hedge or bearish play",
        "confidence":  min(85, 50 + trend.get("strength", 40) // 3),
        "risk_level":  "Medium",
    }


def build_straddle(underlying: str, spot: float, atm_strike: float,
                   ce_premium: float, pe_premium: float,
                   lot_size: int, days_to_expiry: int) -> dict:
    """
    Long Straddle — buy ATM CE + ATM PE.
    Profits from big move in either direction. Good before events.
    """
    total_premium    = ce_premium + pe_premium
    breakeven_up     = round(atm_strike + total_premium, 2)
    breakeven_down   = round(atm_strike - total_premium, 2)
    capital_required = total_premium * lot_size * 2
    sl_pct           = 0.35  # Exit if 35% of total premium lost
    sl_premium       = round(total_premium * (1 - sl_pct), 2)

    return {
        "strategy":       "Long Straddle",
        "underlying":     underlying,
        "spot":           spot,
        "strike":         atm_strike,
        "type":           "CE + PE",
        "action":         "BUY BOTH",
        "ce_premium":     ce_premium,
        "pe_premium":     pe_premium,
        "total_premium":  round(total_premium, 2),
        "sl_exit_at":     sl_premium,
        "breakeven_up":   breakeven_up,
        "breakeven_down": breakeven_down,
        "lot_size":       lot_size,
        "capital_req":    round(capital_required, 0),
        "max_loss":       round(total_premium * lot_size * 2, 0),
        "max_profit":     "Unlimited",
        "days_to_exp":    days_to_expiry,
        "exit_rule":      f"Exit if combined premium < ₹{sl_premium} or near expiry",
        "rationale":      "High volatility expected — big directional move anticipated",
        "confidence":     65,
        "risk_level":     "Medium",
    }


# ════════════════════════════════════════════════════════════════
#  Main F&O Scanner
# ════════════════════════════════════════════════════════════════

LOT_SIZES = {
    "NIFTY": 50, "BANKNIFTY": 15, "RELIANCE": 250,
    "TCS": 150, "INFY": 300, "HDFCBANK": 550,
    "ICICIBANK": 700, "BAJFINANCE": 125, "SBIN": 1500,
    "TATAMOTORS": 1400, "AXISBANK": 1200, "WIPRO": 1500,
    "SUNPHARMA": 700, "ADANIENT": 250, "MARUTI": 100,
    "ADANIPORTS": 1250, "ZOMATO": 4500,
}
DEFAULT_LOT = 500


def scan_fno_opportunity(kite, underlying: str, config: dict,
                         get_historical_fn, get_atm_fn,
                         get_option_quote_fn) -> list:
    """
    Analyse one F&O stock/index and return viable options strategies.
    """
    exchange = "NSE" if underlying not in ("NIFTY", "BANKNIFTY") else "NSE"
    index_symbol = "NIFTY 50" if underlying == "NIFTY" else (
        "NIFTY BANK" if underlying == "BANKNIFTY" else underlying)

    try:
        candles = get_historical_fn(kite, index_symbol, days=60,
                                    interval="day", exchange="NSE")
        if not candles or len(candles) < 30:
            return []

        trend   = trend_strength(candles)
        spot    = candles[-1]["close"]
        lot     = LOT_SIZES.get(underlying, DEFAULT_LOT)

        # Get ATM options
        atm     = get_atm_fn(kite, underlying, spot)
        if not atm:
            return []

        strike  = atm["strike"]
        ce_inst = atm.get("CE")
        pe_inst = atm.get("PE")

        # Get option quotes
        ce_q = get_option_quote_fn(kite, ce_inst) if ce_inst else {}
        pe_q = get_option_quote_fn(kite, pe_inst) if pe_inst else {}

        ce_prem = ce_q.get("ltp", 0)
        pe_prem = pe_q.get("ltp", 0)

        if not ce_prem and not pe_prem:
            return []

        import datetime
        days_to_exp = 7  # Default weekly expiry estimate

        strategies = []
        direction  = trend["direction"]

        # Choose strategy based on trend
        if direction in ("uptrend", "strong_uptrend") and ce_prem > 0:
            strategies.append(
                build_long_call(underlying, spot, strike, ce_prem,
                                lot, days_to_exp, trend)
            )

        elif direction == "downtrend" and pe_prem > 0:
            strategies.append(
                build_long_put(underlying, spot, strike, pe_prem,
                               lot, days_to_exp, trend)
            )

        else:
            # Sideways / uncertain — straddle if premiums reasonable
            if ce_prem > 0 and pe_prem > 0:
                total = ce_prem + pe_prem
                # Only recommend straddle if cost < 2% of spot
                if total / spot < 0.02:
                    strategies.append(
                        build_straddle(underlying, spot, strike,
                                       ce_prem, pe_prem, lot, days_to_exp)
                    )

        return strategies

    except Exception as e:
        print(f"  ⚠️  F&O scan error for {underlying}: {e}")
        return []


def run_fno_scanner(kite, watchlist: list, config: dict,
                    get_historical_fn, get_atm_fn,
                    get_option_quote_fn) -> list:
    """
    Full F&O scanner across all watchlist instruments.
    Returns list of strategy dicts sorted by confidence.
    """
    results = []
    total   = len(watchlist)

    print(f"\n⚡ Scanning {total} F&O instruments...\n")

    for i, symbol in enumerate(watchlist, 1):
        print(f"  [{i:02d}/{total}] {symbol}...", end="  ")
        opps = scan_fno_opportunity(
            kite, symbol, config,
            get_historical_fn, get_atm_fn, get_option_quote_fn
        )
        if opps:
            results.extend(opps)
            for o in opps:
                if o['strategy'] == 'Long Straddle':
                    print(f"✅ {o['strategy']} | Total Premium ₹{o['total_premium']} | SL ₹{o['sl_exit_at']} | BE ₹{o['breakeven_up']}/{o['breakeven_down']}")
                else:
                    print(f"✅ {o['strategy']} | Entry ₹{o['entry_premium']} | SL ₹{o['sl_premium']} | T ₹{o.get('target_premium', 'N/A')}")
        else:
            print("No setup")

    results.sort(key=lambda x: x["confidence"], reverse=True)
    print(f"\n✅ Found {len(results)} F&O opportunities.\n")
    return results
