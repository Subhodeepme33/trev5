"""
TradeEdge Pro v3 — Options Chain Analyzer
PCR, Max Pain, IV Rank, OI Buildup, Expiry day 0DTE strategy
"""

from core.indicators import closes, rsi, trend_strength
from strategies.accuracy_engine import get_vix_regime


# ════════════════════════════════════════════════════════════════
#  Options Chain Analysis
# ════════════════════════════════════════════════════════════════

def analyse_options_chain(kite, underlying: str, spot: float, vix: float) -> dict:
    """Full options chain analysis for Nifty / BankNifty / stocks."""
    try:
        instruments = kite.instruments("NFO")
        options = [i for i in instruments
                   if i["name"] == underlying
                   and i["instrument_type"] in ("CE", "PE")
                   and i["segment"] == "NFO-OPT"]
        if not options:
            return {}

        expiries = sorted(set(i["expiry"] for i in options))
        near_exp = expiries[0]

        chain_opts = [i for i in options if i["expiry"] == near_exp]
        strikes    = sorted(set(i["strike"] for i in chain_opts))
        atm_strike = min(strikes, key=lambda x: abs(x - spot))

        # Get quotes for ATM ± 5 strikes
        atm_idx   = strikes.index(atm_strike)
        sel_range = strikes[max(0, atm_idx-5): atm_idx+6]

        symbols = [f"NFO:{i['tradingsymbol']}" for i in chain_opts
                   if i["strike"] in sel_range][:30]

        if not symbols:
            return {}

        quotes = {}
        try:
            quotes = kite.quote(symbols)
        except:
            pass

        chain_data = []
        total_ce_oi = 0
        total_pe_oi = 0
        max_pain_data = {}

        for strike in sel_range:
            ce_inst = next((i for i in chain_opts if i["strike"] == strike and i["instrument_type"] == "CE"), None)
            pe_inst = next((i for i in chain_opts if i["strike"] == strike and i["instrument_type"] == "PE"), None)

            ce_q = quotes.get(f"NFO:{ce_inst['tradingsymbol']}", {}) if ce_inst else {}
            pe_q = quotes.get(f"NFO:{pe_inst['tradingsymbol']}", {}) if pe_inst else {}

            ce_oi  = ce_q.get("oi", 0)
            pe_oi  = pe_q.get("oi", 0)
            ce_ltp = ce_q.get("last_price", 0)
            pe_ltp = pe_q.get("last_price", 0)

            total_ce_oi += ce_oi
            total_pe_oi += pe_oi

            max_pain_data[strike] = {"ce_oi": ce_oi, "pe_oi": pe_oi}

            chain_data.append({
                "strike":    strike,
                "is_atm":   strike == atm_strike,
                "ce_ltp":   ce_ltp,
                "ce_oi":    ce_oi,
                "ce_iv":    ce_q.get("iv", 0),
                "ce_volume": ce_q.get("volume", 0),
                "pe_ltp":   pe_ltp,
                "pe_oi":    pe_oi,
                "pe_iv":    pe_q.get("iv", 0),
                "pe_volume": pe_q.get("volume", 0),
                "pcr":      round(pe_oi / ce_oi, 2) if ce_oi > 0 else 0,
            })

        # PCR
        pcr = round(total_pe_oi / total_ce_oi, 2) if total_ce_oi > 0 else 1.0

        # Max Pain
        max_pain = _calc_max_pain(max_pain_data)

        # ATM data
        atm_row = next((r for r in chain_data if r["is_atm"]), {})
        atm_ce  = atm_row.get("ce_ltp", 0)
        atm_pe  = atm_row.get("pe_ltp", 0)

        # VIX analysis
        vix_r = get_vix_regime(vix)

        # Signal from PCR
        if pcr > 1.5:   pcr_signal = "Bullish (heavy put writing = support)"
        elif pcr > 1.2: pcr_signal = "Mildly Bullish"
        elif pcr < 0.7: pcr_signal = "Bearish (heavy call writing = resistance)"
        elif pcr < 0.9: pcr_signal = "Mildly Bearish"
        else:           pcr_signal = "Neutral"

        # 0DTE / expiry strategy
        expiry_strategy = {}
        if near_exp.weekday() == 3:  # Thursday = expiry day
            expiry_strategy = _expiry_strategy(spot, atm_ce, atm_pe, atm_strike, vix_r)

        return {
            "underlying":  underlying,
            "spot":        spot,
            "expiry":      str(near_exp),
            "atm_strike":  atm_strike,
            "chain":       chain_data,
            "pcr":         pcr,
            "pcr_signal":  pcr_signal,
            "max_pain":    max_pain,
            "total_ce_oi": total_ce_oi,
            "total_pe_oi": total_pe_oi,
            "atm_ce_ltp":  atm_ce,
            "atm_pe_ltp":  atm_pe,
            "vix_regime":  vix_r,
            "expiry_strategy": expiry_strategy,
        }

    except Exception as e:
        return {"error": str(e)}


def _calc_max_pain(pain_data: dict) -> float:
    """Max pain = strike where total OI loss is minimum."""
    if not pain_data:
        return 0
    strikes = sorted(pain_data.keys())
    losses  = {}
    for s in strikes:
        loss = 0
        for k, v in pain_data.items():
            if s > k:  loss += v["ce_oi"] * (s - k)
            if s < k:  loss += v["pe_oi"] * (k - s)
        losses[s] = loss
    return min(losses, key=losses.get)


def _expiry_strategy(spot, atm_ce, atm_pe, atm_strike, vix_r) -> dict:
    """0DTE expiry day strategy."""
    if not atm_ce or not atm_pe:
        return {}
    total = atm_ce + atm_pe
    if vix_r["regime"] in ("fear",):
        return {"recommendation": "Avoid 0DTE on high VIX day", "reason": vix_r["note"]}
    return {
        "recommendation": "ORB + Options",
        "strategy":       "Buy ATM CE if Nifty breaks 15min high, ATM PE if breaks 15min low",
        "ce_entry":       atm_ce,
        "pe_entry":       atm_pe,
        "ce_sl":          round(atm_ce * 0.4, 1),
        "pe_sl":          round(atm_pe * 0.4, 1),
        "ce_target":      round(atm_ce * 2.0, 1),
        "pe_target":      round(atm_pe * 2.0, 1),
        "note":           f"Total straddle cost ₹{total:.0f}. Risk one side, let other ride.",
    }


# ════════════════════════════════════════════════════════════════
#  OI Buildup Scanner
# ════════════════════════════════════════════════════════════════

def oi_buildup_signal(chain_data: list, spot: float) -> dict:
    """
    Long Buildup: Price up + OI up = bullish accumulation
    Short Buildup: Price down + OI up = bearish pressure
    """
    if not chain_data:
        return {}

    # Find strike with highest OI change
    max_ce = max(chain_data, key=lambda x: x.get("ce_oi", 0), default={})
    max_pe = max(chain_data, key=lambda x: x.get("pe_oi", 0), default={})

    resistance = max_ce.get("strike", 0)  # Highest CE OI = resistance
    support    = max_pe.get("strike", 0)  # Highest PE OI = support

    return {
        "resistance": resistance,
        "support":    support,
        "note": f"Max CE OI at {resistance} (resistance). Max PE OI at {support} (support).",
        "range": f"Market likely to stay between {support} – {resistance} near expiry"
    }
