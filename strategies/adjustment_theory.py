"""
TradeEdge Pro — Adjustment Theory Scanner
==========================================
Based on expiry-day premium oscillation mechanics.

Core logic (from the strategy):
  1. On expiry day after 2:45 PM, market pins to nearest ATM strike
  2. To decay BOTH call and put to zero, market MUST oscillate up and down
  3. Each oscillation compresses one leg far below its "fair value"
  4. That compressed leg is the BUY opportunity — it WILL recover on next oscillation
  5. Premium cannot go to true zero before 3:25 PM — gives reversal probability

Fair Value formula:
  - Straddle value = CE + PE combined
  - Fair share of each leg = straddle_value / 2  (at exact ATM)
  - If one leg < 35% of straddle → it's compressed / undervalued
  - "Correct value" = 45–50% of current straddle (what it should be)
  - Target = 65–75% recovery toward correct value
  - SL = 45% below entry premium (in rupees, not %)

Expiry schedule (NSE):
  NIFTY       → Thursday
  BANKNIFTY   → Wednesday
  FINNIFTY    → Tuesday
  MIDCPNIFTY  → Monday
  SENSEX(BSE) → Friday
"""

import datetime
from core.kite_core import (
    get_fno_instruments, get_option_quote, _pace, QUOTE_DELAY
)

# ─────────────────────────────────────────────
#  Expiry detection
# ─────────────────────────────────────────────

# Correct expiry weekdays as per NSE/BSE rules (0=Mon, 1=Tue, 2=Wed, 3=Thu, 4=Fri):
#   Tuesday  → NIFTY (weekly), BANKNIFTY (monthly), MIDCPNIFTY (monthly), FINNIFTY (monthly)
#   Thursday → SENSEX (weekly), BANKEX (monthly)
# Note: If expiry day is a market holiday, it moves to the previous trading day.

EXPIRY_WEEKDAYS = {
    "NIFTY":      1,   # Tuesday  — weekly
    "BANKNIFTY":  1,   # Tuesday  — monthly
    "FINNIFTY":   1,   # Tuesday  — monthly
    "MIDCPNIFTY": 1,   # Tuesday  — monthly
    "SENSEX":     3,   # Thursday — weekly
    "BANKEX":     3,   # Thursday — monthly
}

# NSE/BSE market holidays (update annually) — expiry shifts to previous trading day
MARKET_HOLIDAYS_2025 = {
    datetime.date(2025, 1, 26),   # Republic Day
    datetime.date(2025, 3, 14),   # Holi
    datetime.date(2025, 4, 14),   # Dr. Ambedkar Jayanti
    datetime.date(2025, 4, 18),   # Good Friday
    datetime.date(2025, 5, 1),    # Maharashtra Day
    datetime.date(2025, 8, 15),   # Independence Day
    datetime.date(2025, 10, 2),   # Gandhi Jayanti
    datetime.date(2025, 10, 24),  # Diwali Laxmi Pujan
    datetime.date(2025, 11, 5),   # Diwali Balipratipada
    datetime.date(2025, 12, 25),  # Christmas
}

MARKET_HOLIDAYS_2026 = {
    datetime.date(2026, 1, 26),   # Republic Day
    datetime.date(2026, 3, 3),    # Holi
    datetime.date(2026, 4, 3),    # Good Friday
    datetime.date(2026, 4, 14),   # Dr. Ambedkar Jayanti
    datetime.date(2026, 5, 1),    # Maharashtra Day
    datetime.date(2026, 8, 15),   # Independence Day
    datetime.date(2026, 10, 2),   # Gandhi Jayanti
    datetime.date(2026, 12, 25),  # Christmas
}

MARKET_HOLIDAYS = MARKET_HOLIDAYS_2025 | MARKET_HOLIDAYS_2026

def is_trading_day(d: datetime.date) -> bool:
    """Returns True if the given date is a trading day (not weekend, not holiday)."""
    return d.weekday() < 5 and d not in MARKET_HOLIDAYS

def effective_expiry_date(target_weekday: int) -> datetime.date:
    """
    Find the next (or current) date that falls on target_weekday.
    If that date is a holiday, walk backwards to the previous trading day.
    """
    today = datetime.date.today()
    days_ahead = (target_weekday - today.weekday()) % 7
    expiry = today + datetime.timedelta(days=days_ahead)

    # Walk back if holiday
    while not is_trading_day(expiry):
        expiry -= datetime.timedelta(days=1)

    return expiry

def is_expiry_today(index: str) -> bool:
    """Check if today is the effective expiry day for the given index."""
    target_wd = EXPIRY_WEEKDAYS.get(index, -1)
    if target_wd < 0:
        return False
    return effective_expiry_date(target_wd) == datetime.date.today()

def expiry_indices_today() -> list:
    """Return all indices whose effective expiry falls on today."""
    return [idx for idx in EXPIRY_WEEKDAYS if is_expiry_today(idx)]

def minutes_to_expiry() -> int:
    """Minutes remaining until 3:25 PM (option expiry close)."""
    now = datetime.datetime.now()
    expiry_time = now.replace(hour=15, minute=25, second=0, microsecond=0)
    delta = (expiry_time - now).total_seconds() / 60
    return max(0, int(delta))

def is_adjustment_window() -> bool:
    """
    Adjustment Theory works best 2:45 PM to 3:20 PM.
    Outside this window signals are less reliable.
    """
    now = datetime.datetime.now().time()
    start = datetime.time(14, 45)
    end   = datetime.time(15, 20)
    return start <= now <= end

def time_zone_label() -> str:
    now = datetime.datetime.now().time()
    if now < datetime.time(14, 45):
        return "early"       # too early
    elif now < datetime.time(15, 0):
        return "warming_up"  # 2:45–3:00 — can trade but less reliable
    elif now < datetime.time(15, 15):
        return "prime"       # 3:00–3:15 — best window
    elif now < datetime.time(15, 20):
        return "late"        # 3:15–3:20 — last trades, tighter SL
    else:
        return "closed"      # after 3:20 — no new entries


# ─────────────────────────────────────────────
#  ATM strike finder
# ─────────────────────────────────────────────

def get_atm_strike(spot: float, step: int) -> float:
    """Round spot to nearest ATM strike given step size."""
    return round(round(spot / step) * step, 2)

INDEX_STEP = {
    "NIFTY":      50,
    "BANKNIFTY":  100,
    "FINNIFTY":   50,
    "MIDCPNIFTY": 25,
    "SENSEX":     100,
    "BANKEX":     100,
}

INDEX_SPOT_KEY = {
    "NIFTY":      "NSE:NIFTY 50",
    "BANKNIFTY":  "NSE:NIFTY BANK",
    "FINNIFTY":   "NSE:NIFTY FIN SERVICE",
    "MIDCPNIFTY": "NSE:NIFTY MID SELECT",
    "SENSEX":     "BSE:SENSEX",
    "BANKEX":     "BSE:BANKEX",
}

# Exchange segment — SENSEX and BANKEX trade on BSE Futures & Options (BFO)
INDEX_SEGMENT = {
    "NIFTY":      "NFO-OPT",
    "BANKNIFTY":  "NFO-OPT",
    "FINNIFTY":   "NFO-OPT",
    "MIDCPNIFTY": "NFO-OPT",
    "SENSEX":     "BFO-OPT",
    "BANKEX":     "BFO-OPT",
}

INDEX_EXCHANGE_PREFIX = {
    "NIFTY":      "NFO",
    "BANKNIFTY":  "NFO",
    "FINNIFTY":   "NFO",
    "MIDCPNIFTY": "NFO",
    "SENSEX":     "BFO",
    "BANKEX":     "BFO",
}


# ─────────────────────────────────────────────
#  Fair value & signal calculations
# ─────────────────────────────────────────────

def calculate_fair_value(call_ltp: float, put_ltp: float, spot: float, strike: float) -> dict:
    """
    Given current call and put premiums, compute:
    - straddle_value: combined premium
    - fair_value_ce: what CE *should* be worth at current spot
    - fair_value_pe: what PE *should* be worth at current spot
    - compressed_leg: which side is undervalued
    - compression_ratio: how compressed (0.0 = totally crushed, 1.0 = balanced)

    At exact ATM: CE ≈ PE ≈ straddle/2
    If spot drifted above strike: CE gets intrinsic + more, PE gets crushed
    Adjustment: fair_value uses mid-point theory — the crushed leg should
    recover to ~45% of straddle when market oscillates back.
    """
    straddle = round(call_ltp + put_ltp, 2)
    if straddle <= 0:
        return {}

    # Intrinsic value
    intrinsic_ce = max(0, spot - strike)
    intrinsic_pe = max(0, strike - spot)

    # Time value (extrinsic) remaining
    tv_ce = max(0, call_ltp - intrinsic_ce)
    tv_pe = max(0, put_ltp - intrinsic_pe)

    # Fair value of each leg:
    # The "correct" value during oscillation = intrinsic + ~40-50% of total time value
    total_tv = tv_ce + tv_pe
    fair_ce = round(intrinsic_ce + total_tv * 0.50, 2)
    fair_pe = round(intrinsic_pe + total_tv * 0.50, 2)

    # Compression ratio: how far below fair value is the current price?
    # ratio < 0.40 = significantly compressed = buy signal
    ratio_ce = round(call_ltp / fair_ce, 2) if fair_ce > 0.5 else 1.0
    ratio_pe = round(put_ltp  / fair_pe, 2) if fair_pe > 0.5 else 1.0

    # Determine which leg is more compressed
    if ratio_ce < ratio_pe and ratio_ce < 0.55:
        compressed = "CE"
        compressed_ltp   = call_ltp
        compressed_fair  = fair_ce
        compressed_ratio = ratio_ce
    elif ratio_pe < ratio_ce and ratio_pe < 0.55:
        compressed = "PE"
        compressed_ltp   = put_ltp
        compressed_fair  = fair_pe
        compressed_ratio = ratio_pe
    else:
        compressed = None
        compressed_ltp   = min(call_ltp, put_ltp)
        compressed_fair  = min(fair_ce, fair_pe)
        compressed_ratio = min(ratio_ce, ratio_pe)

    return {
        "straddle":         straddle,
        "call_ltp":         call_ltp,
        "put_ltp":          put_ltp,
        "fair_ce":          fair_ce,
        "fair_pe":          fair_pe,
        "ratio_ce":         ratio_ce,
        "ratio_pe":         ratio_pe,
        "compressed_leg":   compressed,
        "compressed_ltp":   compressed_ltp,
        "compressed_fair":  compressed_fair,
        "compression_ratio":compressed_ratio,
        "intrinsic_ce":     round(intrinsic_ce, 2),
        "intrinsic_pe":     round(intrinsic_pe, 2),
        "total_tv":         round(total_tv, 2),
    }


def build_trade_signal(index: str, strike: float, leg: str, ltp: float,
                       fair_value: float, straddle: float, spot: float,
                       dte_minutes: int, time_zone: str) -> dict:
    """
    Build a complete trade signal with entry, SL, targets, correct value note.

    Target logic (from the strategy):
      - Conservative T1 = 65% recovery toward fair value
      - Aggressive  T2 = 85% recovery toward fair value
      - Pyramid add    = 30% below entry (if it dips more)

    SL logic:
      - Prime time (3:00–3:15): SL = 45% of entry
      - Late time  (3:15–3:20): SL = 35% of entry (tighter — less time to recover)
      - Warming up (2:45–3:00): SL = 50% of entry (more time, can breathe)
    """
    if ltp <= 0 or fair_value <= 0:
        return {}

    # SL multiplier based on time
    sl_mult = {"prime": 0.45, "late": 0.35, "warming_up": 0.50}.get(time_zone, 0.45)

    entry    = round(ltp, 2)
    sl       = round(entry * (1 - sl_mult), 2)
    sl       = max(sl, 0.30)  # never below ₹0.30 (tick size floor)

    # Targets: partial recovery to fair value
    gap      = fair_value - entry
    target1  = round(entry + gap * 0.60, 2)  # 60% recovery
    target2  = round(entry + gap * 0.85, 2)  # 85% recovery

    # Pyramid add level (buy more if it dips 30% below entry)
    pyramid  = round(entry * 0.70, 2)
    pyramid  = max(pyramid, 0.25)

    # ROI calculations
    roi_t1 = round((target1 - entry) / entry * 100, 1)
    roi_t2 = round((target2 - entry) / entry * 100, 1)

    # Confidence based on compression depth and time zone
    compression_pct = round((1 - ltp / fair_value) * 100, 1)
    base_conf = 55
    if compression_pct >= 50: base_conf += 20
    elif compression_pct >= 35: base_conf += 12
    elif compression_pct >= 20: base_conf += 5

    if time_zone == "prime":   base_conf += 10
    elif time_zone == "late":  base_conf += 5
    elif time_zone == "early": base_conf -= 15

    if dte_minutes <= 10:  base_conf -= 10  # very risky near close
    elif dte_minutes >= 30: base_conf += 5

    confidence = min(88, max(40, base_conf))

    # Human-readable signal sentence
    signal_text = (
        f"BUY {index} {int(strike)} {leg} at ₹{entry} "
        f"for target ₹{target1} (T1) / ₹{target2} (T2). "
        f"Stop loss at ₹{sl}."
    )

    correct_value_note = (
        f"Fair value of this {leg} should be ₹{fair_value} based on current straddle ₹{straddle}. "
        f"It is undervalued by {compression_pct}% due to one-sided market pressure. "
        f"When market oscillates back, premium should recover toward ₹{fair_value}."
    )

    why_note = (
        f"{'Call' if leg == 'CE' else 'Put'} has been crushed as market moved "
        f"{'up' if leg == 'PE' else 'down'}. "
        f"Market must oscillate to decay both premiums — the beaten leg will recover. "
        f"Straddle = ₹{straddle}. Each leg's fair share ≈ ₹{fair_value}. "
        f"Current price ₹{entry} is {compression_pct}% below fair value."
    )

    return {
        "index":          index,
        "strike":         strike,
        "leg":            leg,
        "option_symbol":  f"{index} {int(strike)} {leg}",
        "signal_text":    signal_text,
        "entry":          entry,
        "sl":             sl,
        "target1":        target1,
        "target2":        target2,
        "pyramid_add":    pyramid,
        "fair_value":     fair_value,
        "straddle":       straddle,
        "spot":           spot,
        "roi_t1":         roi_t1,
        "roi_t2":         roi_t2,
        "compression_pct":compression_pct,
        "correct_value_note": correct_value_note,
        "why_note":       why_note,
        "confidence":     confidence,
        "time_zone":      time_zone,
        "dte_minutes":    dte_minutes,
        "sl_pct":         round(sl_mult * 100, 0),
    }


# ─────────────────────────────────────────────
#  Option chain fetcher for ATM straddle
# ─────────────────────────────────────────────

def fetch_atm_straddle(kite, index: str, spot: float) -> dict:
    """
    Fetch live CE and PE premiums for the ATM strike of the given index.
    Returns {strike, ce_ltp, pe_ltp, ce_sym, pe_sym, expiry}
    """
    step   = INDEX_STEP.get(index, 50)
    strike = get_atm_strike(spot, step)

    # Also check one strike above/below for "nearest straddle" logic
    strikes_to_check = [strike - step, strike, strike + step]

    try:
        instruments = get_fno_instruments(kite)
        today = datetime.date.today()

        # Filter to this index, options only, nearest expiry
        segment = INDEX_SEGMENT.get(index, "NFO-OPT")
        opts = [i for i in instruments
                if i["name"] == index
                and i["instrument_type"] in ("CE", "PE")
                and i["segment"] == segment
                and i["expiry"] >= today]

        if not opts:
            return {}

        expiries   = sorted(set(i["expiry"] for i in opts))
        near_exp   = expiries[0]
        exp_opts   = [i for i in opts if i["expiry"] == near_exp]

        # Find best ATM by fetching quick LTP for the 3 strikes
        best_strike = strike
        best_total  = None

        for s in strikes_to_check:
            ce_inst = next((i for i in exp_opts if i["strike"] == s and i["instrument_type"] == "CE"), None)
            pe_inst = next((i for i in exp_opts if i["strike"] == s and i["instrument_type"] == "PE"), None)
            if not ce_inst or not pe_inst:
                continue
            try:
                _pace(QUOTE_DELAY)
                exch = INDEX_EXCHANGE_PREFIX.get(index, "NFO")
                ce_key = f"{exch}:{ce_inst['tradingsymbol']}"
                pe_key = f"{exch}:{pe_inst['tradingsymbol']}"
                q = kite.quote([ce_key, pe_key])
                ce_ltp = q.get(ce_key, {}).get("last_price", 0)
                pe_ltp = q.get(pe_key, {}).get("last_price", 0)
                total  = ce_ltp + pe_ltp
                # Nearest straddle = the one with lowest combined value (closest to ATM)
                if best_total is None or total < best_total:
                    best_total  = total
                    best_strike = s
                    best_ce_ltp = ce_ltp
                    best_pe_ltp = pe_ltp
                    best_ce_sym = ce_inst["tradingsymbol"]
                    best_pe_sym = pe_inst["tradingsymbol"]
                    best_expiry = str(near_exp)
            except Exception:
                continue

        if best_total is None:
            return {}

        return {
            "strike":   best_strike,
            "ce_ltp":   best_ce_ltp,
            "pe_ltp":   best_pe_ltp,
            "ce_sym":   best_ce_sym,
            "pe_sym":   best_pe_sym,
            "expiry":   best_expiry,
            "straddle": round(best_ce_ltp + best_pe_ltp, 2),
        }

    except Exception as e:
        return {}


# ─────────────────────────────────────────────
#  Main scanner — called from master_scanner
# ─────────────────────────────────────────────

def scan_adjustment_theory(kite, log_fn) -> dict:
    """
    Main entry point. Returns dict with:
      - signals: list of trade signals
      - market_context: expiry info, time zone, indices expiring
      - straddle_data: raw straddle values per index
    """
    result = {
        "signals":        [],
        "straddle_data":  {},
        "market_context": {},
        "error":          None,
    }

    # 1. Check which indices expire today
    expiring = expiry_indices_today()
    tz        = time_zone_label()
    dte_min   = minutes_to_expiry()

    result["market_context"] = {
        "expiring_today": expiring,
        "time_zone":      tz,
        "dte_minutes":    dte_min,
        "is_window":      is_adjustment_window(),
        "current_time":   datetime.datetime.now().strftime("%H:%M:%S"),
    }

    # Always continue — show straddle data regardless of time / expiry day
    # Signals are only generated inside the 2:45–3:20 PM window on expiry day
    # Outside that window: straddle data still shown, signals suppressed with a note

    if not expiring:
        result["warning"] = "No index expiry today. Showing nearest straddle for reference. Signals only fire on expiry day."
        log_fn("ℹ️  No expiry today — showing reference straddle only.")
        # Show NIFTY + BANKNIFTY as reference straddle on non-expiry days
        # Show one Tuesday index and one Thursday index as reference
        expiring = ["NIFTY", "SENSEX"]
    elif tz == "closed":
        result["warning"] = "Market closed (after 3:20 PM). No new entry signals. Showing final straddle snapshot."
        log_fn("⛔ After 3:20 PM — showing final straddle snapshot only.")
    elif tz == "early":
        result["warning"] = f"Window opens at 2:45 PM ({dte_min} min away). Showing live straddle for preparation."
        log_fn(f"⏳ {dte_min} min before window — showing pre-market straddle.")

    log_fn(f"📊 Scanning: {', '.join(expiring)}")
    log_fn(f"   Time zone: {tz.upper()} | {dte_min} min to 3:25 PM")

    # 2. Scan each expiring index
    for index in expiring:
        log_fn(f"\n📊 Scanning {index}...")
        try:
            # Get spot price
            spot_key = INDEX_SPOT_KEY.get(index)
            if not spot_key:
                log_fn(f"   ⚠️  Unknown spot key for {index}")
                continue

            exchange = spot_key.split(":")[0]
            _pace(QUOTE_DELAY)
            spot_data = kite.ltp([spot_key])
            spot = spot_data.get(spot_key, {}).get("last_price", 0)
            if spot <= 0:
                log_fn(f"   ❌ Could not fetch spot for {index}")
                continue

            log_fn(f"   Spot: ₹{spot:,.2f}")

            # 3. Fetch ATM straddle
            straddle_data = fetch_atm_straddle(kite, index, spot)
            if not straddle_data:
                log_fn(f"   ❌ Could not fetch straddle data for {index}")
                continue

            strike   = straddle_data["strike"]
            ce_ltp   = straddle_data["ce_ltp"]
            pe_ltp   = straddle_data["pe_ltp"]
            straddle = straddle_data["straddle"]

            log_fn(f"   ATM Strike: {int(strike)} | CE ₹{ce_ltp} | PE ₹{pe_ltp} | Straddle ₹{straddle}")

            result["straddle_data"][index] = {
                **straddle_data,
                "spot": spot,
                "index": index,
            }

            # 4. Calculate fair values and check for compression
            fv = calculate_fair_value(ce_ltp, pe_ltp, spot, strike)
            if not fv:
                log_fn(f"   ⚠️  Could not calculate fair value")
                continue

            log_fn(f"   Fair CE: ₹{fv['fair_ce']} | Fair PE: ₹{fv['fair_pe']}")
            log_fn(f"   Ratio CE: {fv['ratio_ce']} | Ratio PE: {fv['ratio_pe']}")

            # 5. Build signals — only during active window on actual expiry day
            is_real_expiry = index in expiry_indices_today()
            generate_signals = is_real_expiry and tz in ("prime", "late", "warming_up")

            if not generate_signals:
                window_msg = (
                    "Signal window opens at 2:45 PM." if tz == "early"
                    else "Window closed — no new entries after 3:20 PM." if tz == "closed"
                    else "Signals fire on expiry day only."
                )
                result["straddle_data"][index]["status"] = tz
                result["straddle_data"][index]["note"] = (
                    f"Live straddle: CE ₹{ce_ltp} | PE ₹{pe_ltp} | Total ₹{straddle}. "
                    f"Fair value: CE ≈ ₹{fv['fair_ce']} | PE ≈ ₹{fv['fair_pe']}. "
                    + window_msg
                )
                log_fn(f"   ℹ️  {index}: straddle data shown, signals suppressed ({tz})")
                continue

            signals_found = 0

            # Check CE compression
            if fv["ratio_ce"] < 0.60:
                sig = build_trade_signal(
                    index, strike, "CE", ce_ltp,
                    fv["fair_ce"], straddle, spot, dte_min, tz
                )
                if sig:
                    sig["ce_sym"] = straddle_data.get("ce_sym", "")
                    sig["pe_sym"] = straddle_data.get("pe_sym", "")
                    sig["expiry"] = straddle_data.get("expiry", "")
                    sig["fv_data"] = fv
                    result["signals"].append(sig)
                    signals_found += 1
                    log_fn(f"   ✅ CE compressed {fv['ratio_ce']} → BUY signal at ₹{ce_ltp} | T1 ₹{sig['target1']} | SL ₹{sig['sl']}")

            # Check PE compression
            if fv["ratio_pe"] < 0.60:
                sig = build_trade_signal(
                    index, strike, "PE", pe_ltp,
                    fv["fair_pe"], straddle, spot, dte_min, tz
                )
                if sig:
                    sig["ce_sym"] = straddle_data.get("ce_sym", "")
                    sig["pe_sym"] = straddle_data.get("pe_sym", "")
                    sig["expiry"] = straddle_data.get("expiry", "")
                    sig["fv_data"] = fv
                    result["signals"].append(sig)
                    signals_found += 1
                    log_fn(f"   ✅ PE compressed {fv['ratio_pe']} → BUY signal at ₹{pe_ltp} | T1 ₹{sig['target1']} | SL ₹{sig['sl']}")

            # If neither leg is significantly compressed — both near fair value
            if signals_found == 0:
                log_fn(f"   — Both legs near fair value. No entry signal now. Wait for oscillation.")
                # Still show straddle context, just no trade
                result["straddle_data"][index]["status"] = "balanced"
                result["straddle_data"][index]["note"] = (
                    f"Straddle ₹{straddle} is balanced. "
                    f"CE ₹{ce_ltp} vs fair ₹{fv['fair_ce']}. "
                    f"PE ₹{pe_ltp} vs fair ₹{fv['fair_pe']}. "
                    f"Wait for market to move one side before buying the other."
                )
            else:
                result["straddle_data"][index]["status"] = "signal"

        except Exception as e:
            log_fn(f"   ❌ {index} error: {e}")
            continue

    total = len(result["signals"])
    log_fn(f"\n🎯 Adjustment scan done — {total} signal{'s' if total != 1 else ''} found")
    return result