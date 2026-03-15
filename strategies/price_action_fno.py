"""
TradeEdge Pro — Price Action Stock Options Scanner
===================================================
Direction from price structure ONLY. No RSI, MACD, or MTF scoring.
Sector alignment from actual NSE sector indices.
Confidence: 8 factors, 0-100, Grade A/B/C.
SL: 2.5% of capital deployed in option position.
Every card shows full reasoning — why this stock, why this strike.

Flow (strict order):
  1. Key levels (pivot-based, freshness + touch-count scored)
  2. Candle quality at level (pin bar > engulfing > inside bar > doji)
  3. Volume structure (3-layer validation)
  4. Nifty structure alignment
  5. Sector index alignment (actual NSE indices)
  6. Relative strength vs Nifty (10-day)
  7. OI confirmation (from bigplayer STATE data)
  8. Strike selection (delta sweet spot by setup type)
  9. Expiry timing (monthly expiry band)
  10. Confidence score → Grade → reasons → warnings → trade dict

Knockout conditions (score = 0, card not shown):
  - Bearish close candle at/below support (level failing)
  - Relative weakness > 5% vs Nifty in 10 days
  - Last 6 days to monthly expiry
  - Premium already up > 40% today
  - Nifty in confirmed downtrend AND no sector strength (for CE)
"""

import datetime
import math
from core.db import get_candles, get_levels, save_levels


# ─────────────────────────────────────────────────────────────
#  Sector Mapping — stock → NSE sector index
# ─────────────────────────────────────────────────────────────

SECTOR_MAP = {
    # Banking
    "HDFCBANK":   "NIFTY BANK", "ICICIBANK":  "NIFTY BANK",
    "SBIN":       "NIFTY BANK", "AXISBANK":   "NIFTY BANK",
    "KOTAKBANK":  "NIFTY BANK", "BANKBARODA": "NIFTY BANK",
    "INDUSINDBK": "NIFTY BANK", "FEDERALBNK": "NIFTY BANK",
    "BANDHANBNK": "NIFTY BANK", "IDFCFIRSTB": "NIFTY BANK",
    "AUBANK":     "NIFTY BANK", "RBLBANK":    "NIFTY BANK",

    # IT
    "TCS":     "NIFTY IT", "INFY":    "NIFTY IT",
    "WIPRO":   "NIFTY IT", "HCLTECH": "NIFTY IT",
    "TECHM":   "NIFTY IT", "LTIM":    "NIFTY IT",
    "MPHASIS": "NIFTY IT", "COFORGE": "NIFTY IT",
    "PERSISTENT": "NIFTY IT", "OFSS": "NIFTY IT",

    # Auto
    "MARUTI":    "NIFTY AUTO", "TATAMOTORS": "NIFTY AUTO",
    "M&M":       "NIFTY AUTO", "BAJAJ-AUTO": "NIFTY AUTO",
    "EICHERMOT": "NIFTY AUTO", "HEROMOTOCO": "NIFTY AUTO",
    "BALKRISIND":"NIFTY AUTO", "MOTHERSON":  "NIFTY AUTO",
    "TVSMOTOR":  "NIFTY AUTO", "BOSCHLTD":   "NIFTY AUTO",

    # Pharma
    "SUNPHARMA": "NIFTY PHARMA", "DRREDDY":   "NIFTY PHARMA",
    "CIPLA":     "NIFTY PHARMA", "DIVISLAB":  "NIFTY PHARMA",
    "APOLLOHOSP":"NIFTY PHARMA", "ALKEM":     "NIFTY PHARMA",
    "TORNTPHARM":"NIFTY PHARMA", "BIOCON":    "NIFTY PHARMA",
    "LUPIN":     "NIFTY PHARMA", "ABBOTINDIA":"NIFTY PHARMA",

    # Metal
    "TATASTEEL": "NIFTY METAL", "JSWSTEEL":  "NIFTY METAL",
    "HINDALCO":  "NIFTY METAL", "VEDL":      "NIFTY METAL",
    "SAIL":      "NIFTY METAL", "NMDC":      "NIFTY METAL",
    "NATIONALUM":"NIFTY METAL", "JINDALSTEL":"NIFTY METAL",

    # FMCG
    "HINDUNILVR":"NIFTY FMCG", "ITC":       "NIFTY FMCG",
    "NESTLEIND": "NIFTY FMCG", "BRITANNIA": "NIFTY FMCG",
    "DABUR":     "NIFTY FMCG", "MARICO":    "NIFTY FMCG",
    "COLPAL":    "NIFTY FMCG", "GODREJCP":  "NIFTY FMCG",

    # Financial Services
    "BAJFINANCE":  "NIFTY FIN SERVICE", "BAJAJFINSV":  "NIFTY FIN SERVICE",
    "SBILIFE":     "NIFTY FIN SERVICE", "HDFCLIFE":    "NIFTY FIN SERVICE",
    "ICICIGI":     "NIFTY FIN SERVICE", "MUTHOOTFIN":  "NIFTY FIN SERVICE",
    "CHOLAFIN":    "NIFTY FIN SERVICE", "POONAWALLA":  "NIFTY FIN SERVICE",

    # Energy / Oil & Gas
    "RELIANCE":  "NIFTY OIL AND GAS", "ONGC":    "NIFTY OIL AND GAS",
    "BPCL":      "NIFTY OIL AND GAS", "IOC":     "NIFTY OIL AND GAS",
    "GAIL":      "NIFTY OIL AND GAS", "OIL":     "NIFTY OIL AND GAS",

    # Power / Infra
    "POWERGRID": "NIFTY INFRA", "NTPC":     "NIFTY INFRA",
    "ADANIPORTS":"NIFTY INFRA", "ADANIENT": "NIFTY INFRA",
    "DLF":       "NIFTY REALTY","LODHA":    "NIFTY REALTY",
    "PRESTIGE":  "NIFTY REALTY","OBEROIRLTY":"NIFTY REALTY",

    # Consumer / Retail
    "ZOMATO":  "NIFTY CONSUMER", "DMART":   "NIFTY CONSUMER",
    "TRENT":   "NIFTY CONSUMER", "TITAN":   "NIFTY CONSUMER",
    "PAGEIND": "NIFTY CONSUMER",
}

# Zerodha kite symbol for each sector index
SECTOR_KITE_SYM = {
    "NIFTY BANK":        "NIFTY BANK",
    "NIFTY IT":          "NIFTY IT",
    "NIFTY AUTO":        "NIFTY AUTO",
    "NIFTY PHARMA":      "NIFTY PHARMA",
    "NIFTY METAL":       "NIFTY METAL",
    "NIFTY FMCG":        "NIFTY FMCG",
    "NIFTY FIN SERVICE": "NIFTY FIN SERVICE",
    "NIFTY OIL AND GAS": "NIFTY OIL AND GAS",
    "NIFTY INFRA":       "NIFTY INFRA",
    "NIFTY REALTY":      "NIFTY REALTY",
    "NIFTY CONSUMER":    "NIFTY CONSUMER",
}

LOT_SIZES = {
    "RELIANCE":250, "TCS":150, "INFY":300,
    "HDFCBANK":550, "ICICIBANK":700, "SBIN":1500,
    "BAJFINANCE":125, "TATAMOTORS":1400, "AXISBANK":1200,
    "WIPRO":1500, "SUNPHARMA":700, "ADANIENT":250,
    "MARUTI":100, "ADANIPORTS":1250, "ZOMATO":4500,
    "HCLTECH":350, "KOTAKBANK":400, "ITC":3200,
    "LT":150, "ONGC":1925, "TITAN":375, "DIVISLAB":150,
    "HINDUNILVR":300, "NESTLEIND":40, "BAJAJ-AUTO":75,
    "DRREDDY":125, "CIPLA":650, "M&M":350,
    "NTPC":2250, "POWERGRID":2700, "COALINDIA":1400,
    "EICHERMOT":50, "TATASTEEL":1425, "JSWSTEEL":675,
    "BRITANNIA":200, "HEROMOTOCO":150, "TECHM":600,
    "INDUSINDBK":700, "BPCL":1800, "GAIL":3850,
    "LTIM":150, "DLF":3300, "TRENT":275, "DABUR":1250,
    "VEDL":2000, "SAIL":3500, "HINDALCO":1075,
    "BANKBARODA":1350, "FEDERALBNK":5000, "LUPIN":425,
}
DEFAULT_LOT = 500


# ─────────────────────────────────────────────────────────────
#  Primitive helpers (no imports from accuracy_engine)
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
    return round(sum(trs[-period:]) / min(period, len(trs)), 2) if trs else None


def _avg_vol(candles, period=20):
    vols = [c.get("volume", 0) for c in candles[-(period+1):-1]]
    return sum(vols) / len(vols) if vols else 0


def _candle_body_pct(c):
    rng = c["high"] - c["low"]
    return abs(c["close"] - c["open"]) / rng if rng > 0 else 0


def _stock_trend(candles) -> dict:
    """
    Determine stock's own price trend from EMA20 and EMA50.
    Returns: trend (bullish/bearish/sideways), ema20, ema50, valid_ce, valid_pe
    """
    closes = [c["close"] for c in candles]
    ema20  = _ema(closes, 20)
    ema50  = _ema(closes, 50)
    ltp    = closes[-1]

    if ema20 is None or ema50 is None:
        return {"trend": "sideways", "ema20": None, "ema50": None,
                "valid_ce": True, "valid_pe": True}

    above_ema20 = ltp > ema20
    above_ema50 = ltp > ema50

    # HH/HL check (last 3 swing direction via simple close comparison)
    recent_closes = closes[-20:]
    mid   = len(recent_closes) // 2
    first_half_high = max(recent_closes[:mid])
    sec_half_high   = max(recent_closes[mid:])
    first_half_low  = min(recent_closes[:mid])
    sec_half_low    = min(recent_closes[mid:])
    hh = sec_half_high > first_half_high
    hl = sec_half_low  > first_half_low

    if above_ema20 and above_ema50:
        trend = "bullish"
    elif not above_ema20 and not above_ema50:
        trend = "bearish"
    else:
        trend = "sideways"

    # CE valid only if stock is at least sideways and not making LL
    valid_ce = trend in ("bullish", "sideways") and not (not hh and not hl)
    # PE valid only if stock is at least sideways and not making HH
    valid_pe = trend in ("bearish", "sideways") and not (hh and hl)

    # Hard rules: bearish → no CE, bullish → no PE
    if trend == "bearish": valid_ce = False
    if trend == "bullish": valid_pe = False

    return {
        "trend":    trend,
        "ema20":    round(ema20, 2),
        "ema50":    round(ema50, 2),
        "valid_ce": valid_ce,
        "valid_pe": valid_pe,
    }


def _returns_10d(candles):
    """Return 10-day % change."""
    if len(candles) < 11:
        return 0.0
    return round((candles[-1]["close"] - candles[-11]["close"])
                 / candles[-11]["close"] * 100, 2)


# ─────────────────────────────────────────────────────────────
#  1. Monthly Expiry
# ─────────────────────────────────────────────────────────────

def _last_thursday_of_month(year, month):
    """Returns the last Thursday of a given month."""
    import calendar
    last_day = calendar.monthrange(year, month)[1]
    d = datetime.date(year, month, last_day)
    # Thursday = 3
    offset = (d.weekday() - 3) % 7
    return d - datetime.timedelta(days=offset)


def get_expiry_info() -> dict:
    """
    Returns days to next monthly expiry and the expiry band label.
    Stock options expire on last Thursday of each month.
    """
    today = datetime.date.today()
    year, month = today.year, today.month

    exp = _last_thursday_of_month(year, month)
    if exp <= today:
        # Current month expired, use next month
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1
        exp = _last_thursday_of_month(year, month)

    dte = (exp - today).days

    if dte <= 6:
        band, band_pts = "Expiry week — avoid", 0
    elif dte <= 15:
        band, band_pts = "Optimal window", 10
    elif dte <= 22:
        band, band_pts = "Good window", 8
    else:
        band, band_pts = "Early cycle", 6

    return {
        "dte":       dte,
        "expiry":    exp.strftime("%d %b"),
        "band":      band,
        "band_pts":  band_pts,
        "avoid":     dte <= 6,
    }


# ─────────────────────────────────────────────────────────────
#  2. Key Levels — pivot-based, freshness + touch count
# ─────────────────────────────────────────────────────────────

def _pivot_highs(candles, left=5, right=3):
    pts = []
    for i in range(left, len(candles) - right):
        h = candles[i]["high"]
        if (all(candles[i-j]["high"] <= h for j in range(1, left+1)) and
                all(candles[i+j]["high"] <= h for j in range(1, right+1))):
            pts.append({"price": h, "idx": i})
    return pts


def _pivot_lows(candles, left=5, right=3):
    pts = []
    for i in range(left, len(candles) - right):
        l = candles[i]["low"]
        if (all(candles[i-j]["low"] >= l for j in range(1, left+1)) and
                all(candles[i+j]["low"] >= l for j in range(1, right+1))):
            pts.append({"price": l, "idx": i})
    return pts


def _count_touches(candles, level, tolerance_pct=0.008, lookback=60):
    """How many times has price touched this level in the last `lookback` candles."""
    tol = level * tolerance_pct
    count = 0
    for c in candles[-lookback:]:
        if abs(c["high"] - level) <= tol or abs(c["low"] - level) <= tol:
            count += 1
    return count


def _is_flipped(candles, level, direction="support", lookback=20):
    """
    Was price clearly on the OTHER side of this level before coming back?
    direction='support' → was price above level, now retesting from above (flip)
    direction='resistance' → was price below level, now retesting from below
    """
    recent = candles[-(lookback+5):-5]
    if direction == "support":
        return sum(1 for c in recent if c["low"] > level) >= lookback // 2
    else:
        return sum(1 for c in recent if c["high"] < level) >= lookback // 2


def _make_level_candidate(price, ltype, signal_bias, touches, flipped, dist_pct, tol_active, ltp, idx):
    fresh_pts = 20 if touches == 1 else 15 if touches == 2 else 8 if touches == 3 else 0
    return {
        "price":         round(price, 2),
        "type":          ltype,
        "signal_bias":   signal_bias,
        "touch_count":   touches,
        "is_flipped":    flipped,
        "freshness_pts": fresh_pts,
        "dist_pct":      round(abs(dist_pct), 2),
        "status":        "ACTIVE" if abs(price - ltp) <= tol_active else "WATCH",
        "idx":           idx,
    }


def _best_candidate(lst):
    """Pick best from a list: ACTIVE > WATCH, flipped > not, fewer touches, nearest."""
    if not lst:
        return None
    lst.sort(key=lambda x: (
        0 if x["status"] == "ACTIVE" else 1,
        0 if x["is_flipped"] else 1,
        x["touch_count"],
        x["dist_pct"],
    ))
    return lst[0]


def find_nearest_level(candles, ltp, atr_val) -> dict | None:
    """
    Find the best CE level AND best PE level independently within 1.5% of price.
    Returns {ce_level, pe_level} — caller picks based on stock trend.

    CE candidates:
      - Resistance just above price (breakout play)
      - Flipped support (was resistance, now support = bounce play)

    PE candidates:
      - Support just below price breaking down
      - Flipped resistance (was support, now resistance = sell play)
    """
    ph = _pivot_highs(candles)
    pl = _pivot_lows(candles)

    tol_active = ltp * 0.005   # within 0.5% = price is at the level
    tol_watch  = ltp * 0.015   # within 1.5% = approaching the level

    ce_candidates = []
    pe_candidates = []

    # ── Pivot HIGHS (resistance zones) ─────────────────────
    for p in ph[-12:]:
        dist_pct = (p["price"] - ltp) / ltp * 100

        # CE: resistance just above → breakout candidate
        if 0.0 <= dist_pct <= 1.5:
            touches = _count_touches(candles, p["price"])
            flipped = _is_flipped(candles, p["price"], "resistance")
            ce_candidates.append(_make_level_candidate(
                p["price"], "resistance", "CE", touches, flipped, dist_pct, tol_active, ltp, p["idx"]))

        # PE: price just broke above resistance then pulled back = flipped resistance now acts as supply
        # (price is 0–1% below a resistance it recently touched)
        if -1.0 <= dist_pct < 0.0:
            touches = _count_touches(candles, p["price"])
            pe_candidates.append(_make_level_candidate(
                p["price"], "resistance_supply", "PE", touches, False, dist_pct, tol_active, ltp, p["idx"]))

    # ── Pivot LOWS (support zones) ──────────────────────────
    for p in pl[-12:]:
        dist_pct = (ltp - p["price"]) / ltp * 100

        # PE: support just below → breakdown candidate
        if 0.0 <= dist_pct <= 1.5:
            touches = _count_touches(candles, p["price"])
            flipped = _is_flipped(candles, p["price"], "support")

            # Flipped support (was resistance, now retesting as support) = CE bounce
            if flipped:
                ce_candidates.append(_make_level_candidate(
                    p["price"], "support_flipped", "CE", touches, True, dist_pct, tol_active, ltp, p["idx"]))
            else:
                # Non-flipped support = PE breakdown candidate
                pe_candidates.append(_make_level_candidate(
                    p["price"], "support", "PE", touches, False, dist_pct, tol_active, ltp, p["idx"]))

        # CE: price just dipped below support then recovered = stop hunt / liquidity sweep → bounce
        if -1.0 <= dist_pct < 0.0:
            touches = _count_touches(candles, p["price"])
            ce_candidates.append(_make_level_candidate(
                p["price"], "support_sweep", "CE", touches, True, dist_pct, tol_active, ltp, p["idx"]))

    return {
        "ce": _best_candidate(ce_candidates),
        "pe": _best_candidate(pe_candidates),
    }


# ─────────────────────────────────────────────────────────────
#  3. Candle Quality at Level
# ─────────────────────────────────────────────────────────────

def classify_candle_for_signal(candles, signal="CE") -> dict:
    """
    Direction-aware candle classifier.
    For CE: bullish candles score high, strong bearish = knockout.
    For PE: bearish candles score high, strong bullish = knockout.
    """
    if len(candles) < 3:
        return {"pattern": "unknown", "pts": 0, "label": "unknown", "knockout": False}

    curr = candles[-1]
    prev = candles[-2]

    body_pct   = _candle_body_pct(curr)
    rng        = curr["high"] - curr["low"]
    upper_wick = (curr["high"] - max(curr["open"], curr["close"])) / rng if rng > 0 else 0
    lower_wick = (min(curr["open"], curr["close"]) - curr["low"])  / rng if rng > 0 else 0
    is_bullish = curr["close"] > curr["open"]
    is_bearish = curr["close"] < curr["open"]

    # ── Patterns always scored by their actual direction ──
    # Hammer / Pin bar bottom
    if lower_wick >= 0.60 and body_pct <= 0.30:
        if signal == "CE":
            return {"pattern": "hammer", "pts": 15,
                    "label": "🔨 Hammer — strong rejection of lows, buyers absorbed selling",
                    "knockout": False}
        else:  # PE — hammer at resistance = buyers showed up = bad for PE
            return {"pattern": "hammer_at_res", "pts": -5,
                    "label": "🔨 Hammer (bullish) at resistance — weakens PE setup",
                    "knockout": False}

    # Shooting star / Pin bar top
    if upper_wick >= 0.60 and body_pct <= 0.30:
        if signal == "PE":
            return {"pattern": "shooting_star", "pts": 15,
                    "label": "🌠 Shooting Star — sellers rejected highs, perfect PE entry candle",
                    "knockout": False}
        else:  # CE — shooting star = sellers at resistance = bad for CE
            return {"pattern": "shooting_star_ce", "pts": -5,
                    "label": "🌠 Shooting Star at resistance — weakens CE setup",
                    "knockout": False}

    # Bullish engulfing
    if (is_bullish and curr["open"] < prev["close"] and
            curr["close"] > prev["open"] and body_pct >= 0.55):
        if signal == "CE":
            return {"pattern": "bullish_engulfing", "pts": 13,
                    "label": "🕯 Bullish Engulfing — absorbed bearish candle, buyers in control",
                    "knockout": False}
        else:  # PE — strong bullish engulfing = bad for PE
            return {"pattern": "bullish_engulfing_pe", "pts": 0,
                    "label": "🕯 Bullish Engulfing — buyers showed strength, weakens PE",
                    "knockout": True}

    # Bearish engulfing
    if (is_bearish and curr["open"] > prev["close"] and
            curr["close"] < prev["open"] and body_pct >= 0.55):
        if signal == "PE":
            return {"pattern": "bearish_engulfing", "pts": 13,
                    "label": "🕯 Bearish Engulfing — sellers took complete control, ideal PE entry",
                    "knockout": False}
        else:  # CE — bearish engulfing at support = level failing
            return {"pattern": "bearish_engulfing_ce", "pts": -20,
                    "label": "❌ Bearish Engulfing at support — level failing, CE invalidated",
                    "knockout": True}

    # Inside bar — compression before expansion (directionally neutral, good for both)
    if curr["high"] <= prev["high"] and curr["low"] >= prev["low"]:
        return {"pattern": "inside_bar", "pts": 8,
                "label": "📦 Inside Bar — compression, breakout/breakdown expected",
                "knockout": False}

    # Doji — indecision
    if body_pct <= 0.10:
        return {"pattern": "doji", "pts": 4,
                "label": "➖ Doji — indecision, confirmation needed",
                "knockout": False}

    # Strong bullish close
    if is_bullish and body_pct >= 0.60:
        if signal == "CE":
            return {"pattern": "strong_bullish", "pts": 10,
                    "label": "✅ Strong Bullish candle — momentum up, buyers in control",
                    "knockout": False}
        else:  # PE — strong bull at resistance = buyers pushing through = knockout
            return {"pattern": "strong_bullish_pe", "pts": -20,
                    "label": "❌ Strong Bullish close at resistance — sellers failed, PE invalidated",
                    "knockout": True}

    # Strong bearish close
    if is_bearish and body_pct >= 0.60:
        if signal == "PE":
            return {"pattern": "strong_bearish", "pts": 10,
                    "label": "✅ Strong Bearish candle — momentum down, sellers in control",
                    "knockout": False}
        else:  # CE — strong bear at support = level failing = knockout
            return {"pattern": "bearish_close", "pts": -20,
                    "label": "❌ Strong Bearish close at support — level failing, CE invalidated",
                    "knockout": True}

    return {"pattern": "neutral", "pts": 3,
            "label": "Neutral candle — no clear directional bias",
            "knockout": False}


# Keep old name as alias so nothing else breaks
def classify_candle(candles) -> dict:
    return classify_candle_for_signal(candles, "CE")


# ─────────────────────────────────────────────────────────────
#  4. Volume Structure — 3 Layer
# ─────────────────────────────────────────────────────────────

def validate_volume_3layer(candles) -> dict:
    """
    Layer 1: consolidation volume declining (last 5 candles before today)
    Layer 2: breakout / trigger candle volume > 1.3x avg
    Layer 3: if retracement present (2nd-last candle), volume < breakout
    Returns pts (0-15), layers_passed, vol_ratio, summary
    """
    if len(candles) < 15:
        return {"pts": 0, "layers_passed": 0, "vol_ratio": 1.0, "summary": "Insufficient data"}

    avg_vol   = _avg_vol(candles, 20)
    curr_vol  = candles[-1].get("volume", 0)
    prev_vol  = candles[-2].get("volume", 0)
    vol_ratio = curr_vol / avg_vol if avg_vol > 0 else 1.0

    consol_vols = [c.get("volume", 0) for c in candles[-8:-2]]
    consol_declining = len(consol_vols) >= 4 and (
        consol_vols[-1] < consol_vols[0] * 0.85
    )

    breakout_surge = vol_ratio >= 1.30
    retracement_ok = prev_vol < curr_vol   # today's vol (trigger) > yesterday's (retracement)

    layers = sum([consol_declining, breakout_surge, retracement_ok])

    if layers == 3:
        pts, summary = 15, "All 3 volume layers ✅ — declining consolidation vol, breakout surge, healthy retracement"
    elif layers == 2:
        pts, summary = 10, f"2/3 volume layers — vol ratio {round(vol_ratio,1)}x avg"
    elif layers == 1:
        pts, summary = 5,  "1/3 volume layers — weak confirmation"
    else:
        pts, summary = 0,  "No volume confirmation — treat with caution"

    return {
        "pts":            pts,
        "layers_passed":  layers,
        "vol_ratio":      round(vol_ratio, 2),
        "vol_surge":      vol_ratio >= 1.5,
        "consol_decline": consol_declining,
        "breakout_surge": breakout_surge,
        "summary":        summary,
    }


# ─────────────────────────────────────────────────────────────
#  5. Nifty Structure Context
# ─────────────────────────────────────────────────────────────

def get_nifty_context(kite) -> dict:
    """
    Reads Nifty 50 from DB or fetches. Returns structure state.
    """
    try:
        from core.db import get_candles as db_get
        from core.kite_core import get_historical
        candles = db_get("NIFTY 50", "day", days=60)
        if not candles or len(candles) < 30:
            candles = get_historical(kite, "NIFTY 50", days=60, interval="day", exchange="NSE")
        if not candles or len(candles) < 30:
            return {"pts": 5, "direction": "unknown", "label": "Nifty data unavailable"}

        closes  = [c["close"] for c in candles]
        e21     = _ema(closes, 21)
        e50     = _ema(closes, 50)
        ltp     = closes[-1]
        ret5d   = (ltp - closes[-6]) / closes[-6] * 100 if len(closes) >= 6 else 0

        if ltp > e21 > e50 and ret5d > -1:
            direction, pts = "bullish", 10
            label = f"Nifty above EMA21 (₹{e21}) and EMA50 (₹{e50}) — bullish structure intact"
        elif ltp > e21 and ret5d > -2:
            direction, pts = "mild_bullish", 7
            label = f"Nifty above EMA21 — mild bullish, watch for continuation"
        elif ltp < e21 and ltp > e50:
            direction, pts = "pullback", 5
            label = f"Nifty between EMA21 and EMA50 — pullback zone, selective trades only"
        elif ltp < e50:
            direction, pts = "bearish", 0
            label = f"Nifty below EMA50 — avoid CE trades unless sector very strong"
        else:
            direction, pts = "sideways", 5
            label = "Nifty sideways — stock-specific setups only"

        return {"pts": pts, "direction": direction, "label": label, "ltp": ltp}
    except Exception as e:
        return {"pts": 5, "direction": "unknown", "label": f"Nifty error: {e}"}


# ─────────────────────────────────────────────────────────────
#  6. Sector Alignment — actual NSE sector indices
# ─────────────────────────────────────────────────────────────

_sector_cache = {}   # in-memory cache within a scan run

def get_sector_alignment(symbol, kite, ltp, atr_val) -> dict:
    """
    Fetches sector index candles (DB first, API fallback).
    Checks if sector index is:
      - At a key level (within 0.8% of pivot high/low)
      - Breaking out (above recent 20-day high)
      - In pullback (between EMA21 and EMA50)
      - Weak (below EMA50)
    """
    sector = SECTOR_MAP.get(symbol, None)
    if not sector:
        return {"pts": 3, "sector": "General", "label": "No sector mapping — general market", "aligned": True}

    sector_sym = SECTOR_KITE_SYM.get(sector, sector)

    try:
        # Cache sector candles within same scan run
        if sector_sym not in _sector_cache:
            from core.db import get_candles as db_get
            from core.kite_core import get_historical
            sc = db_get(sector_sym, "day", days=90)
            if not sc or len(sc) < 30:
                sc = get_historical(kite, sector_sym, days=90, interval="day", exchange="NSE")
            _sector_cache[sector_sym] = sc or []

        sc = _sector_cache[sector_sym]
        if not sc or len(sc) < 20:
            return {"pts": 5, "sector": sector, "label": f"{sector}: data unavailable, assuming neutral", "aligned": True}

        s_closes = [c["close"] for c in sc]
        s_ltp    = s_closes[-1]
        s_e21    = _ema(s_closes, 21)
        s_e50    = _ema(s_closes, 50)
        s_20h    = max(c["high"] for c in sc[-20:])
        s_20l    = min(c["low"]  for c in sc[-20:])
        s_atr    = _atr(sc) or s_ltp * 0.01
        ret10    = (s_ltp - s_closes[-11]) / s_closes[-11] * 100 if len(s_closes) >= 11 else 0

        # Breakout: sector above 20-day high
        if s_ltp >= s_20h * 0.998:
            pts, label = 10, f"{sector} at 20-day breakout ₹{round(s_ltp,0)} — sector momentum strong"
            aligned = True
        # Healthy pullback to EMA21
        elif s_e21 and abs(s_ltp - s_e21) / s_ltp <= 0.012 and s_ltp > s_e50:
            pts, label = 8, f"{sector} pulling back to EMA21 ₹{round(s_e21,0)} — healthy dip in uptrend"
            aligned = True
        # Above EMA21 — uptrend
        elif s_e21 and s_ltp > s_e21:
            pts, label = 6, f"{sector} above EMA21 ₹{round(s_e21,0)} — uptrend intact"
            aligned = True
        # Between EMA21 and EMA50
        elif s_e21 and s_e50 and s_e50 < s_ltp < s_e21:
            pts, label = 4, f"{sector} between EMA21 and EMA50 — weak, trades with caution"
            aligned = False
        # Below EMA50 — downtrend
        else:
            pts, label = 0, f"{sector} below EMA50 — sector in downtrend, avoid CE"
            aligned = False

        return {
            "pts":     pts, "sector":  sector,
            "label":   label, "aligned": aligned,
            "ret10d":  round(ret10, 2),
        }
    except Exception as e:
        return {"pts": 3, "sector": sector, "label": f"{sector}: error {e}", "aligned": True}


# ─────────────────────────────────────────────────────────────
#  7. Relative Strength vs Nifty
# ─────────────────────────────────────────────────────────────

def get_relative_strength(candles) -> dict:
    """
    10-day return of stock vs Nifty 10-day return.
    Reads Nifty from DB.
    """
    try:
        from core.db import get_candles as db_get
        nifty = db_get("NIFTY 50", "day", days=20)
        if not nifty or len(nifty) < 11:
            return {"pts": 5, "rs_pct": 0.0, "label": "RS data unavailable"}

        stock_ret  = _returns_10d(candles)
        nifty_ret  = _returns_10d(nifty)
        rs_pct     = round(stock_ret - nifty_ret, 2)

        if rs_pct >= 4:
            pts = 10; label = f"Strong RS +{rs_pct}% vs Nifty — institutional accumulation"
        elif rs_pct >= 2:
            pts = 8;  label = f"Outperforming Nifty by +{rs_pct}% — relative strength positive"
        elif rs_pct >= 0:
            pts = 5;  label = f"Inline with Nifty ({rs_pct}%) — neutral relative strength"
        elif rs_pct >= -3:
            pts = 2;  label = f"Lagging Nifty by {rs_pct}% — weak RS, reduce conviction"
        else:
            pts = 0;  label = f"Underperforming Nifty by {rs_pct}% — avoid CE, consider PE"

        return {"pts": pts, "rs_pct": rs_pct, "label": label,
                "knockout": rs_pct <= -5}
    except Exception:
        return {"pts": 5, "rs_pct": 0.0, "label": "RS: could not compute", "knockout": False}


# ─────────────────────────────────────────────────────────────
#  8. OI Confirmation (from bigplayer STATE data)
# ─────────────────────────────────────────────────────────────

def get_oi_confirmation(symbol, bigplayer_data) -> dict:
    """
    Looks up OI data for the symbol from bigplayer_results.
    bigplayer_data: STATE["bigplayer_results"]["results"] list
    """
    default = {"pts": 3, "pcr": None, "label": "OI data not available — run Big Player scan first"}
    if not bigplayer_data:
        return default

    results = bigplayer_data.get("results", [])
    entry   = next((r for r in results if r.get("symbol") == symbol), None)
    if not entry:
        return default

    pcr      = entry.get("pcr")
    oi_dir   = entry.get("signal", "")
    max_pain = entry.get("max_pain")
    conf_val = entry.get("confidence", 50)

    if pcr and pcr >= 1.3 and oi_dir == "BUY":
        pts = 10; label = f"PCR {pcr} — put writers defending, strong support from option chain"
    elif pcr and pcr >= 1.1:
        pts = 7;  label = f"PCR {pcr} — mild put bias, support building"
    elif pcr and pcr <= 0.7 and oi_dir == "SELL":
        pts = 8;  label = f"PCR {pcr} — heavy call writing, PE trade confirmed by OI"
    elif pcr:
        pts = 4;  label = f"PCR {pcr} — neutral OI structure"
    else:
        pts = 3;  label = "OI data present but PCR not computed"

    return {"pts": pts, "pcr": pcr, "label": label, "max_pain": max_pain}


# ─────────────────────────────────────────────────────────────
#  9. Strike Selection & Option Trade Builder
# ─────────────────────────────────────────────────────────────

def _round_to_strike(price, tick=50):
    """Round price to nearest option strike (default 50-point intervals)."""
    return round(round(price / tick) * tick, 0)


def _tick_size(ltp):
    """
    NSE stock option strike intervals (approximate, based on price band).
    Below ₹250    → ₹5
    ₹250–₹500    → ₹10
    ₹500–₹1000   → ₹20
    ₹1000–₹2500  → ₹50
    Above ₹2500  → ₹100
    """
    if ltp < 250:   return 5
    if ltp < 500:   return 10
    if ltp < 1000:  return 20
    if ltp < 2500:  return 50
    return 100


def _bs_premium(ltp, strike, dte, atr_val, opt_type="CE") -> float:
    """
    Black-Scholes with vol-skew adjustment.
    OTM calls on stocks far from strike are significantly cheaper in real markets
    due to skew — ATR-based IV overestimates. We apply a distance discount.
    """
    if dte <= 0 or not atr_val:
        return 0.0
    T  = max(dte, 1) / 252

    # Base IV from ATR — annualised realised vol
    iv_base = (atr_val / ltp) * math.sqrt(252)
    iv_base = max(0.12, min(iv_base, 0.90))   # cap at 90%

    # Moneyness: positive = OTM call, negative = ITM call
    moneyness_pct = (strike - ltp) / ltp  # e.g. +0.04 = 4% OTM CE
    if opt_type == "CE":
        otm_pct = max(0, moneyness_pct)    # only OTM portion matters
    else:
        otm_pct = max(0, -moneyness_pct)

    # Skew discount: OTM options are cheaper than BS predicts
    # Real market charges ~40-60% less for options 3%+ OTM
    # Linear discount: 0% at ATM → 50% discount at 5% OTM → 70% at 10% OTM
    skew_discount = min(0.70, otm_pct * 10.0)   # 10% OTM → 70% cheaper
    iv = iv_base * (1 - skew_discount * 0.6)    # apply partial skew correction
    iv = max(0.10, iv)

    d1 = (math.log(ltp / strike) + 0.5 * iv**2 * T) / (iv * math.sqrt(T))
    d2 = d1 - iv * math.sqrt(T)

    def N(x):
        return 0.5 * (1 + math.erf(x / math.sqrt(2)))

    r = 0.065
    if opt_type == "CE":
        price = ltp * N(d1) - strike * math.exp(-r * T) * N(d2)
    else:
        price = strike * math.exp(-r * T) * N(-d2) - ltp * N(-d1)

    return max(0.25, round(price, 2))


def fetch_real_premium(kite, symbol: str, strike: float, opt_type: str,
                       ltp: float, dte: int, atr_val: float) -> dict:
    """
    Fetch ACTUAL market premium for a stock option from Kite.
    Falls back to Black-Scholes if API fails.
    Returns: {premium, source, oi, bid, ask, spread_pct}
    """
    result = {"premium": 0.0, "source": "model", "oi": 0, "bid": 0, "ask": 0, "spread_pct": 0}
    try:
        from core.kite_core import get_options_chain, get_option_quote
        # get_fno_instruments is cached 60 min — no repeated downloads
        chain = get_options_chain(kite, symbol)   # uses cached NFO instrument list
        if not chain:
            raise ValueError("empty chain")

        # Find the specific strike + type in the chain
        target = next(
            (i for i in chain
             if abs(i["strike"] - strike) < 1.0
             and i["instrument_type"] == opt_type),
            None
        )
        if not target:
            # Find nearest available strike
            same_type = [i for i in chain if i["instrument_type"] == opt_type]
            if not same_type:
                raise ValueError("no instruments of type")
            target = min(same_type, key=lambda x: abs(x["strike"] - strike))

        q = get_option_quote(kite, target)
        prem = q.get("ltp", 0)
        if prem and prem > 0.1:
            bid  = q.get("bid", 0)
            ask  = q.get("ask", 0)
            spread_pct = round((ask - bid) / prem * 100, 1) if prem > 0 else 0
            result.update({
                "premium":    round(prem, 2),
                "source":     "market",
                "oi":         q.get("oi", 0),
                "bid":        bid,
                "ask":        ask,
                "spread_pct": spread_pct,
                "strike":     target["strike"],   # actual available strike
            })
            return result
    except Exception:
        pass

    # Fallback to Black-Scholes
    bs = _bs_premium(ltp, strike, dte, atr_val, opt_type)
    result["premium"] = bs
    return result


def select_strike_and_build(ltp, signal, level_info, atr_val, dte,
                             capital, lot_size, symbol, kite=None) -> dict:
    """
    Picks the right strike based on setup type and computes all option trade fields.
    Delta sweet spots:
      - Retest/flipped: ATM (delta 0.45-0.55) — confirmed level, high delta
      - Breakout:       Slightly OTM (delta 0.35-0.45) — lower premium, better R:R
      - Watch/early:    OTM (delta 0.25-0.35) — cheapest, needs the move to happen
    SL definition: position sized so total cost = 2.5% of capital (max loss = full premium).
    """
    tick     = _tick_size(ltp)           # ← use actual ltp, not symbol name
    atm      = _round_to_strike(ltp, tick)

    # Strike selection by setup type
    level_type = level_info.get("type", "resistance")
    is_flipped = level_info.get("is_flipped", False)
    status     = level_info.get("status", "WATCH")

    if signal == "CE":
        if is_flipped and status == "ACTIVE":
            # Retest of flipped resistance-now-support: buy ATM — best delta
            strike     = atm
            setup_type = "Flipped Level Retest"
            delta_band = "0.45–0.55 (ATM)"
        elif status == "ACTIVE":
            # Breakout in progress: one strike OTM for better R:R
            strike     = _round_to_strike(ltp + tick, tick)
            setup_type = "Breakout Entry"
            delta_band = "0.35–0.45 (slight OTM)"
        else:
            # Watching — price approaching level, OTM strike at the level
            strike     = _round_to_strike(level_info["price"] + tick, tick)
            setup_type = "Anticipation (Watching)"
            delta_band = "0.25–0.35 (OTM)"
    else:  # PE
        if is_flipped and status == "ACTIVE":
            strike     = atm
            setup_type = "Flipped Level Retest"
            delta_band = "0.45–0.55 (ATM)"
        elif status == "ACTIVE":
            strike     = _round_to_strike(ltp - tick, tick)
            setup_type = "Breakdown Entry"
            delta_band = "0.35–0.45 (slight OTM)"
        else:
            strike     = _round_to_strike(level_info["price"] - tick, tick)
            setup_type = "Anticipation (Watching)"
            delta_band = "0.25–0.35 (OTM)"

    # Fetch actual market premium (falls back to BS model if API fails)
    prem_data    = fetch_real_premium(kite, symbol, strike, signal, ltp, dte, atr_val)
    # Use actual available strike from chain if market price was fetched
    if prem_data.get("source") == "market" and prem_data.get("strike"):
        strike   = prem_data["strike"]
    est_prem     = prem_data["premium"]
    prem_source  = prem_data["source"]
    option_oi    = prem_data.get("oi", 0)
    spread_pct   = prem_data.get("spread_pct", 0)

    # Liquidity knockout: OI < 500 lots or spread > 3% of premium
    if option_oi > 0 and option_oi < 500:
        return None   # insufficient OI liquidity
    if spread_pct > 3.0 and prem_source == "market":
        return None   # too wide bid-ask spread

    # Model reliability check: if using BS estimate, premium must be < 8% of stock price
    # (real OTM premiums are almost never above this — BS was clearly wrong if so)
    if prem_source == "model" and est_prem > ltp * 0.08:
        return None   # BS model giving unrealistic estimate — skip trade

    # Target: 2× for ATM/slight OTM, 3× for deeper OTM anticipation plays
    if setup_type == "Anticipation (Watching)":
        target_prem = round(est_prem * 3.0, 1)
    else:
        target_prem = round(est_prem * 2.0, 1)

    # Premium SL: exit if premium drops 50% (practical for real options)
    sl_premium   = round(est_prem * 0.5, 1)
    sl_premium   = max(sl_premium, 0.5)

    # Stock-level SL and target (from key level and ATR)
    if signal == "CE":
        sl_stock     = round(level_info["price"] - atr_val * 0.5, 2)
        target_stock = round(ltp + atr_val * 3, 2)
    else:
        sl_stock     = round(level_info["price"] + atr_val * 0.5, 2)
        target_stock = round(ltp - atr_val * 3, 2)

    # Position sizing — Option B:
    # Allocate so that hitting the SL (50% stop on premium) = 2.5% of capital.
    # Max risk at SL = capital × 2.5%
    # SL loss per lot = est_prem × 0.5 × lot_size (50% stop)
    # Lots = risk_capital / sl_loss_per_lot
    sl_pct        = 0.50                                       # exit at 50% premium drop
    risk_capital  = round(capital * 0.025, 0)                  # 2.5% of total capital
    cost_per_lot  = round(est_prem * lot_size, 0)              # full cost to buy 1 lot
    sl_loss_per_lot = round(est_prem * sl_pct * lot_size, 0)   # loss if SL is hit (50% drop)
    if sl_loss_per_lot <= 0:
        sl_loss_per_lot = cost_per_lot                         # fallback: full loss
    lots_for_2pct   = max(1, int(risk_capital / sl_loss_per_lot))
    total_deployed  = round(lots_for_2pct * cost_per_lot, 0)   # total capital going into trade
    max_loss_at_sl  = round(lots_for_2pct * sl_loss_per_lot, 0) # loss if SL is hit

    stock_risk   = abs(ltp - sl_stock)
    stock_reward = abs(target_stock - ltp)
    rr_val       = round(stock_reward / stock_risk, 1) if stock_risk > 0 else 0
    rr_label_str = f"1:{rr_val}"

    return {
        "strike":       int(strike),
        "est_premium":  est_prem,
        "sl_premium":   sl_premium,
        "target_premium": target_prem,
        "prem_source":  prem_source,
        "spread_pct":   spread_pct,
        "option_oi":    option_oi,
        "setup_type":   setup_type,
        "delta_band":   delta_band,
        "sl_stock":     sl_stock,
        "target_stock": target_stock,
        "lot_size":        lot_size,
        "lots_for_2pct":   lots_for_2pct,
        "cost_per_lot":    int(cost_per_lot),
        "total_deployed":  int(total_deployed),
        "max_loss_at_sl":  int(max_loss_at_sl),
        "max_loss_2pct":   int(max_loss_at_sl),   # alias kept for JS compat
        "rr_label":     rr_label_str,
        "rr_num":       rr_val,
    }


# ─────────────────────────────────────────────────────────────
#  10. Confidence Scoring — 8 factors, reasons, knockouts
# ─────────────────────────────────────────────────────────────

def score_confidence(level_info, candle_info, vol_info, nifty_ctx,
                     sector_info, rs_info, oi_info, expiry_info,
                     option_info, stock_trend="unknown") -> dict:
    """
    Scores 8 factors. Returns score (0-100), grade, reasons list,
    warnings list, reason_summary string, and knockout flag.
    """
    reasons  = []
    warnings = []
    score    = 0
    knockout = False

    # ── Factor 1: Key level quality (20 pts) ──
    lv_pts = level_info.get("freshness_pts", 0)
    flip_bonus = 5 if level_info.get("is_flipped") else 0
    f1 = min(20, lv_pts + flip_bonus)
    score += f1
    touch = level_info.get("touch_count", 0)
    flip_txt = " (Flipped level — highest quality)" if level_info.get("is_flipped") else ""
    reasons.append(
        f"{'✅' if f1>=15 else '⚠️' if f1>=8 else '❌'} "
        f"Key level ₹{level_info['price']} — "
        f"{touch} touch(es){flip_txt} → {f1}/20 pts"
    )

    # ── Factor 2: Candle quality (15 pts) ──
    f2 = max(0, candle_info.get("pts", 0))
    score += f2
    if candle_info.get("knockout"):
        knockout = True
        warnings.append("⛔ Bearish candle at level — structure at risk, trade invalidated")
    reasons.append(
        f"{'✅' if f2>=12 else '⚠️' if f2>=6 else '❌'} "
        f"Candle: {candle_info.get('label','—')} → {f2}/15 pts"
    )

    # ── Factor 3: Volume (15 pts) ──
    f3 = vol_info.get("pts", 0)
    score += f3
    reasons.append(
        f"{'✅' if f3>=12 else '⚠️' if f3>=6 else '❌'} "
        f"Volume: {vol_info.get('summary','—')} → {f3}/15 pts"
    )

    # ── Factor 4: Nifty alignment (10 pts) ──
    f4 = nifty_ctx.get("pts", 5)
    score += f4
    reasons.append(
        f"{'✅' if f4>=8 else '⚠️' if f4>=4 else '❌'} "
        f"Nifty: {nifty_ctx.get('label','—')} → {f4}/10 pts"
    )
    if nifty_ctx.get("direction") == "bearish":
        warnings.append("⚠️ Nifty below EMA50 — CE trades carry higher market risk")

    # ── Factor 5: Sector alignment (10 pts) ──
    f5 = sector_info.get("pts", 3)
    score += f5
    reasons.append(
        f"{'✅' if f5>=8 else '⚠️' if f5>=4 else '❌'} "
        f"Sector: {sector_info.get('label','—')} → {f5}/10 pts"
    )
    if not sector_info.get("aligned", True):
        warnings.append(f"⚠️ {sector_info.get('sector','Sector')} in downtrend — headwind for this trade")

    # ── Factor 6: Relative strength (10 pts) ──
    f6 = rs_info.get("pts", 5)
    score += f6
    reasons.append(
        f"{'✅' if f6>=8 else '⚠️' if f6>=4 else '❌'} "
        f"RS: {rs_info.get('label','—')} → {f6}/10 pts"
    )
    if rs_info.get("knockout"):
        knockout = True
        warnings.append("⛔ Stock underperforming Nifty by >5% — momentum against the trade")

    # ── Factor 7: OI confirmation (10 pts) ──
    f7 = oi_info.get("pts", 3)
    score += f7
    reasons.append(
        f"{'✅' if f7>=8 else '⚠️' if f7>=4 else '❌'} "
        f"OI: {oi_info.get('label','—')} → {f7}/10 pts"
    )

    # ── Factor 8: Expiry timing (10 pts) ──
    f8 = expiry_info.get("band_pts", 0)
    score += f8
    reasons.append(
        f"{'✅' if f8>=8 else '⚠️' if f8>=4 else '❌'} "
        f"Expiry: {expiry_info.get('dte','?')}d to {expiry_info.get('expiry','?')} "
        f"— {expiry_info.get('band','?')} → {f8}/10 pts"
    )
    if expiry_info.get("avoid"):
        knockout = True
        warnings.append(f"⛔ Only {expiry_info['dte']} days to expiry — theta decay too aggressive, wait for next cycle")

    # Option R:R check
    rr = option_info.get("rr_num", 0)
    if rr >= 2.5:
        score += 5; warnings_rr = None
    elif rr >= 1.5:
        score += 3; warnings_rr = None
    else:
        warnings_rr = f"⚠️ Stock R:R {rr}:1 below 1.5:1 — consider waiting for better entry level"
    if warnings_rr:
        warnings.append(warnings_rr)

    score = max(0, min(100, score))

    if knockout:
        score = 0
        grade = "X"
    elif score >= 80:
        grade = "A"
    elif score >= 65:
        grade = "B"
    elif score >= 50:
        grade = "C"
    else:
        grade = "D"

    # Reason summary — one-paragraph human explanation
    prem_src = option_info.get('prem_source', 'model')
    prem_label = '(live market price)' if prem_src == 'market' else '(estimated, BS model)'
    reason_summary = (
        f"<strong>Stock trend: {stock_trend.upper()}</strong>. "
        f"{level_info.get('type','').title()} level ₹{level_info['price']}"
        f"{' (flipped)' if level_info.get('is_flipped') else ''}. "
        f"Candle: {candle_info.get('pattern','').replace('_',' ')}. "
        f"Vol {vol_info.get('vol_ratio','?')}× ({vol_info.get('layers_passed',0)}/3 layers). "
        f"{nifty_ctx.get('label','—')}. "
        f"{sector_info.get('label','—')}. "
        f"RS: {rs_info.get('rs_pct',0):+.1f}% vs Nifty. "
        f"Strike {option_info.get('strike','?')} "
        f"{'ATM' if option_info.get('delta_band','').startswith('0.45') else 'OTM'}. "
        f"Premium ₹{option_info.get('est_premium','?')} {prem_label}. "
        f"Expiry {expiry_info.get('expiry','?')} ({expiry_info.get('band','?')})."
    )

    return {
        "score":         score,
        "grade":         grade,
        "reasons":       reasons,
        "warnings":      warnings,
        "reason_summary":reason_summary,
        "knockout":      knockout,
    }


# ─────────────────────────────────────────────────────────────
#  11. Main Entry Point
# ─────────────────────────────────────────────────────────────

def scan_pa_fno(symbol: str, kite, candles_daily: list,
                config: dict, bigplayer_data: dict = None) -> dict | None:
    """
    Full price action F&O scanner for one stock.
    Returns trade dict or None if no valid setup found.
    """
    if len(candles_daily) < 60:
        return None

    ltp     = candles_daily[-1]["close"]
    atr_val = _atr(candles_daily) or ltp * 0.015
    capital = config.get("CAPITAL", 100000)
    lot     = LOT_SIZES.get(symbol, DEFAULT_LOT)

    # 0. Stock's own trend — must match signal direction (prevents CE on bearish stocks)
    stock_trend_info = _stock_trend(candles_daily)
    stock_trend      = stock_trend_info["trend"]

    # 1. Key levels — get best CE and PE candidates separately
    levels = find_nearest_level(candles_daily, ltp, atr_val)
    if not levels:
        return None

    # 2. Choose signal direction based on stock trend (hard gate first)
    #    Stock trend decides which level to use — never the other way around
    high_20d = max(c["high"] for c in candles_daily[-20:])
    low_20d  = min(c["low"]  for c in candles_daily[-20:])

    ce_level = levels.get("ce")
    pe_level = levels.get("pe")

    # Decide signal: stock trend is the primary driver
    # bearish trend  → PE first, CE only if no PE level
    # bullish trend  → CE first, PE only if no CE level
    # sideways trend → pick whichever level is ACTIVE; prefer CE for breakouts, PE for breakdowns
    signal     = None
    level_info = None

    if stock_trend == "bearish":
        # Bearish stock: look for PE breakdown setup first
        if pe_level:
            signal, level_info = "PE", pe_level
        # Even a bearish stock can bounce at a flipped support → allow CE if explicitly flipped
        elif ce_level and ce_level.get("is_flipped") and ce_level.get("status") == "ACTIVE":
            signal, level_info = "CE", ce_level
        else:
            return None

    elif stock_trend == "bullish":
        # Bullish stock: CE breakout/retest first
        if ce_level and (high_20d - ltp) / high_20d <= 0.08:
            signal, level_info = "CE", ce_level
        elif pe_level and pe_level.get("is_flipped"):
            pass  # bullish stock hitting flipped supply — valid PE but skip for now
        else:
            if ce_level:
                signal, level_info = "CE", ce_level
            else:
                return None

    else:  # sideways
        # For sideways stocks pick based on which level is closer and ACTIVE
        ce_active = ce_level and ce_level.get("status") == "ACTIVE"
        pe_active = pe_level and pe_level.get("status") == "ACTIVE"
        if ce_active and not pe_active:
            signal, level_info = "CE", ce_level
        elif pe_active and not ce_active:
            signal, level_info = "PE", pe_level
        elif ce_active and pe_active:
            # Both active — pick whichever has fresher level (higher freshness_pts)
            if (ce_level.get("freshness_pts", 0) >= pe_level.get("freshness_pts", 0)):
                signal, level_info = "CE", ce_level
            else:
                signal, level_info = "PE", pe_level
        elif ce_level:
            signal, level_info = "CE", ce_level
        elif pe_level:
            signal, level_info = "PE", pe_level
        else:
            return None

    if signal is None or level_info is None:
        return None

    # 3. Candle at level — direction-aware (bearish candle = good for PE, bad for CE)
    candle_info = classify_candle_for_signal(candles_daily, signal)
    if candle_info.get("knockout"):
        return None   # Candle structure invalidates trade direction

    # 4. Volume
    vol_info = validate_volume_3layer(candles_daily)

    # 5. Nifty context
    nifty_ctx = get_nifty_context(kite)

    # CE knockout: if Nifty bearish AND sector weak → no CE
    if signal == "CE" and nifty_ctx.get("direction") == "bearish":
        sector_check = get_sector_alignment(symbol, kite, ltp, atr_val)
        if not sector_check.get("aligned", True):
            # Flip to PE if valid, else skip
            if pe_level and stock_trend_info.get("valid_pe"):
                signal     = "PE"
                level_info = pe_level
            else:
                return None

    # PE confirmation: bearish Nifty + weak sector = both support PE
    # (no knockout here — this is additive for PE confidence scoring)

    # 6. Sector alignment
    sector_info = get_sector_alignment(symbol, kite, ltp, atr_val)

    # 7. Relative strength
    rs_info = get_relative_strength(candles_daily)
    if rs_info.get("knockout"):
        if signal == "CE":
            # Strong RS weakness (>5% underperform) — flip to PE if not already
            if pe_level and stock_trend_info.get("valid_pe"):
                signal     = "PE"
                level_info = pe_level
            else:
                return None   # No PE level to flip to, skip stock
        # For PE: strong RS weakness is actually confirmation, not a knockout

    # 8. OI confirmation
    oi_info = get_oi_confirmation(symbol, bigplayer_data)

    # 9. Expiry
    expiry_info = get_expiry_info()
    if expiry_info.get("avoid"):
        return None   # Last week of expiry — don't show

    # 10. Strike + option trade
    option_info = select_strike_and_build(
        ltp, signal, level_info, atr_val,
        expiry_info["dte"], capital, lot, symbol, kite=kite
    )
    if option_info is None:
        return None   # liquidity knockout (OI < 500 or spread > 3%)

    # 11. Confidence score
    score_result = score_confidence(
        level_info, candle_info, vol_info, nifty_ctx,
        sector_info, rs_info, oi_info, expiry_info, option_info,
        stock_trend=stock_trend
    )

    # Don't show Grade D or knockout
    if score_result["grade"] in ("D", "X") or score_result["score"] < 50:
        return None

    return {
        # Identity
        "symbol":        symbol,
        "signal":        signal,
        "sector":        sector_info.get("sector", "General"),
        "status":        level_info.get("status", "WATCH"),
        "setup_type":    option_info.get("setup_type", ""),
        "stock_trend":   stock_trend,
        "prem_source":   option_info.get("prem_source", "model"),
        "spread_pct":    option_info.get("spread_pct", 0),

        # Scores
        "confidence":    score_result["score"],
        "grade":         score_result["grade"],
        "reasons":       score_result["reasons"],
        "warnings":      score_result["warnings"],
        "reason_summary":score_result["reason_summary"],

        # Stock levels
        "ltp":           round(ltp, 2),
        "key_level":     level_info["price"],
        "level_type":    level_info.get("type", ""),
        "is_mtf_level":  level_info.get("is_flipped", False),
        "sl_stock":      option_info["sl_stock"],
        "target_stock":  option_info["target_stock"],
        "rr_label":      option_info["rr_label"],

        # Option specifics
        "strike":        option_info["strike"],
        "est_premium":   option_info["est_premium"],
        "sl_premium":    option_info["sl_premium"],
        "target_premium":option_info["target_premium"],
        "delta_band":    option_info["delta_band"],
        "days_to_exp":   expiry_info["dte"],
        "expiry_band":   expiry_info["band"],

        # Position sizing
        "lot_size":       lot,
        "lots_for_2pct":  option_info["lots_for_2pct"],
        "cost_per_lot":   option_info["cost_per_lot"],
        "total_deployed": option_info["total_deployed"],
        "max_loss_at_sl": option_info["max_loss_at_sl"],
        "max_loss_2pct":  option_info["max_loss_at_sl"],   # alias for JS compat

        # Badges
        "vol_surge":     vol_info.get("vol_surge", False),
        "vol_ratio":     vol_info.get("vol_ratio", 1.0),
        "rs_pct":        rs_info.get("rs_pct", 0.0),
        "pre_result":    False,   # placeholder for future earnings flag
        "stock_trend":   stock_trend,
        "prem_model":    option_info.get("prem_source", "model") == "model",  # True = estimated, not live
    }