"""
TradeEdge Pro — Index Trend Options Scanner
===========================================
Philosophy:
  The INDEX is the compass — read its structure first.
  Then find a STOCK from that same index which mirrors the structure.

  PRIMARY  : Price action (candle patterns, swing structure, key levels) + Volume
  SECONDARY: Indicators (EMA, RSI) — only for confirmation/tiebreak

Index analysis:
  1. Swing structure   — HH+HL = uptrend, LH+LL = downtrend, mixed = sideways
  2. Momentum          — net 5d and 10d price move
  3. Today's candle    — close quality, body size, range expansion
  4. Volume            — expanding volume confirms direction
  5. Hourly context    — intraday alignment

Stock selection (from that index's actual constituents only):
  1. PA pattern at key level — engulfing, hammer, pin bar, inside day breakout
  2. Volume confirmation     — pattern must have above-avg volume ideally
  3. Swing alignment         — stock structure matches index direction
  4. EMA / RSI               — secondary tiebreak only

Indices: BANKNIFTY, NIFTYIT, NIFTYPHARMA, NIFTYAUTO, NIFTYFMCG, NIFTYMETAL, FINNIFTY

VIX gates:
  > 25   → NO TRADES (premiums too inflated)
  18–25  → Grade A only (score ≥ 70), premium < 4.5% of spot
  13–18  → Normal,  premium < 2.5% of spot
  < 13   → Cheap,   premium < 1.5% of spot

Option levels:
  SL      → 35% below entry
  Target1 → 80% above entry  (book partial here)
  Target2 → 160% above entry (runner)
"""


# ─────────────────────────────────────────────────────────────
#  Utility helpers
# ─────────────────────────────────────────────────────────────

def _ema(values, period):
    if len(values) < period:
        return None
    k = 2 / (period + 1)
    e = sum(values[:period]) / period
    for v in values[period:]:
        e = v * k + e * (1 - k)
    return round(e, 2)


def _rsi(values, period=14):
    if len(values) < period + 1:
        return None
    deltas = [values[i] - values[i-1] for i in range(1, len(values))]
    gains  = [max(d, 0)      for d in deltas]
    losses = [abs(min(d, 0)) for d in deltas]
    ag = sum(gains[:period])  / period
    al = sum(losses[:period]) / period
    for i in range(period, len(deltas)):
        ag = (ag * (period - 1) + gains[i])  / period
        al = (al * (period - 1) + losses[i]) / period
    return 100.0 if al == 0 else round(100 - 100 / (1 + ag / al), 1)


def _avg_vol(candles, period=20):
    vols = [c.get("volume", 0) for c in candles[-(period + 1):-1]]
    return sum(vols) / len(vols) if vols else 1


def _close_str(c):
    """0 = closed at low, 1 = closed at high."""
    rng = c["high"] - c["low"]
    return (c["close"] - c["low"]) / rng if rng > 0 else 0.5


def _body_ratio(c):
    rng = c["high"] - c["low"]
    return abs(c["close"] - c["open"]) / rng if rng > 0 else 0


def _pivot_highs(candles, left=3, right=2):
    out = []
    for i in range(left, len(candles) - right):
        h = candles[i]["high"]
        if (all(candles[i-j]["high"] <= h for j in range(1, left+1)) and
                all(candles[i+j]["high"] <= h for j in range(1, right+1))):
            out.append((i, h))
    return out


def _pivot_lows(candles, left=3, right=2):
    out = []
    for i in range(left, len(candles) - right):
        l = candles[i]["low"]
        if (all(candles[i-j]["low"] >= l for j in range(1, left+1)) and
                all(candles[i+j]["low"] >= l for j in range(1, right+1))):
            out.append((i, l))
    return out


# ─────────────────────────────────────────────────────────────
#  Sector index configuration — actual NSE constituents
# ─────────────────────────────────────────────────────────────

INDEX_SECTORS = {

    "BANKNIFTY": {
        "label":    "Bank Nifty",
        "kite_sym": "NIFTY BANK",
        "exchange": "NSE",
        "icon":     "🏦",
        "stocks": [
            "HDFCBANK", "ICICIBANK", "AXISBANK", "SBIN", "KOTAKBANK",
            "INDUSINDBK", "FEDERALBNK", "IDFCFIRSTB", "BANDHANBNK", "AUBANK",
        ],
    },

    "NIFTYIT": {
        "label":    "Nifty IT",
        "kite_sym": "NIFTY IT",
        "exchange": "NSE",
        "icon":     "💻",
        "stocks": [
            "TCS", "INFY", "HCLTECH", "WIPRO", "TECHM",
            "LTIM", "PERSISTENT", "MPHASIS", "COFORGE", "OFSS",
        ],
    },

    "NIFTYPHARMA": {
        "label":    "Nifty Pharma",
        "kite_sym": "NIFTY PHARMA",
        "exchange": "NSE",
        "icon":     "💊",
        "stocks": [
            "SUNPHARMA", "DRREDDY", "CIPLA", "DIVISLAB", "LUPIN",
            "AUROPHARMA", "TORNTPHARM", "ALKEM", "ZYDUSLIFE", "BIOCON",
        ],
    },

    "NIFTYAUTO": {
        "label":    "Nifty Auto",
        "kite_sym": "NIFTY AUTO",
        "exchange": "NSE",
        "icon":     "🚗",
        "stocks": [
            "MARUTI", "TATAMOTORS", "M&M", "BAJAJ-AUTO", "EICHERMOT",
            "HEROMOTOCO", "TVSMOTOR", "BALKRISIND", "MOTHERSON", "BOSCHLTD",
        ],
    },

    "NIFTYFMCG": {
        "label":    "Nifty FMCG",
        "kite_sym": "NIFTY FMCG",
        "exchange": "NSE",
        "icon":     "🛒",
        "stocks": [
            "HINDUNILVR", "ITC", "NESTLEIND", "BRITANNIA", "DABUR",
            "MARICO", "COLPAL", "GODREJCP", "TATACONSUM", "MCDOWELL-N",
        ],
    },

    "NIFTYMETAL": {
        "label":    "Nifty Metal",
        "kite_sym": "NIFTY METAL",
        "exchange": "NSE",
        "icon":     "⚙️",
        "stocks": [
            "TATASTEEL", "JSWSTEEL", "HINDALCO", "VEDL", "SAIL",
            "NMDC", "NATIONALUM", "COALINDIA", "HINDCOPPER", "JINDALSTEL",
        ],
    },

    "FINNIFTY": {
        "label":    "Fin Nifty",
        "kite_sym": "NIFTY FIN SERVICE",
        "exchange": "NSE",
        "icon":     "💰",
        "stocks": [
            "BAJFINANCE", "BAJAJFINSV", "SBILIFE", "HDFCLIFE", "ICICIGI",
            "CHOLAFIN", "MUTHOOTFIN", "SHRIRAMFIN", "RECLTD", "PFC",
        ],
    },
}


# ─────────────────────────────────────────────────────────────
#  Step 1 — Index Structure Analysis (PA first)
# ─────────────────────────────────────────────────────────────

def analyse_index(candles_day, candles_hr=None):
    """
    Read the index like a price-action trader.

    Returns dict with:
      direction  : "uptrend" | "downtrend" | "sideways"
      signal     : "CE" | "PE" | None
      strength   : 0–100 (how convincing the trend is)
      swing_note : description of swing structure seen
      net5d/net10d: recent momentum %
      today_candle: candle quality description
      vol_note   : volume context
    """
    if not candles_day or len(candles_day) < 22:
        return {"direction": "sideways", "strength": 0, "signal": None}

    closes = [c["close"] for c in candles_day]
    ltp    = candles_day[-1]["close"]
    up_pts = 0
    dn_pts = 0

    # ── 1. SWING STRUCTURE (highest weight — 40 pts) ─────────
    # Identify pivot highs and lows over last 25 candles
    recent = candles_day[-25:]
    ph = _pivot_highs(recent, left=3, right=2)
    pl = _pivot_lows(recent,  left=3, right=2)

    swing_note = "insufficient pivots"
    if len(ph) >= 2 and len(pl) >= 2:
        hh = ph[-1][1] > ph[-2][1]
        hl = pl[-1][1] > pl[-2][1]
        lh = ph[-1][1] < ph[-2][1]
        ll = pl[-1][1] < pl[-2][1]
        if hh and hl:
            up_pts += 40; swing_note = "HH + HL — clean uptrend"
        elif lh and ll:
            dn_pts += 40; swing_note = "LH + LL — clean downtrend"
        elif hh:
            up_pts += 18; swing_note = "Higher highs (partial up)"
        elif lh:
            dn_pts += 18; swing_note = "Lower highs (partial down)"
        elif hl:
            up_pts += 10; swing_note = "Higher lows (base building)"
        elif ll:
            dn_pts += 10; swing_note = "Lower lows (base breaking)"
        else:
            swing_note = "Mixed structure — sideways"
    elif len(ph) >= 2:
        if ph[-1][1] > ph[-2][1]: up_pts += 15; swing_note = "Higher highs forming"
        else:                      dn_pts += 15; swing_note = "Lower highs forming"
    elif len(pl) >= 2:
        if pl[-1][1] > pl[-2][1]: up_pts += 15; swing_note = "Higher lows forming"
        else:                      dn_pts += 15; swing_note = "Lower lows forming"

    # ── 2. RECENT MOMENTUM (25 pts) ──────────────────────────
    net5d  = round((ltp - closes[-6])  / closes[-6]  * 100, 2) if len(closes) > 6  else 0
    net10d = round((ltp - closes[-11]) / closes[-11] * 100, 2) if len(closes) > 11 else 0

    if net5d > 2.0:     up_pts += 15
    elif net5d > 0.8:   up_pts += 8
    elif net5d < -2.0:  dn_pts += 15
    elif net5d < -0.8:  dn_pts += 8

    if net10d > 4.0:    up_pts += 10
    elif net10d > 1.5:  up_pts += 5
    elif net10d < -4.0: dn_pts += 10
    elif net10d < -1.5: dn_pts += 5

    # ── 3. TODAY'S CANDLE QUALITY (20 pts) ───────────────────
    today    = candles_day[-1]
    cs       = _close_str(today)
    br       = _body_ratio(today)
    rng      = today["high"] - today["low"]
    avg_rng  = sum(c["high"] - c["low"] for c in candles_day[-10:-1]) / 9

    today_candle = "neutral"
    if cs >= 0.70 and br >= 0.40:
        up_pts += 20; today_candle = "strong bullish close"
    elif cs >= 0.55:
        up_pts += 10; today_candle = "mild bullish close"
    elif cs <= 0.30 and br >= 0.40:
        dn_pts += 20; today_candle = "strong bearish close"
    elif cs <= 0.45:
        dn_pts += 10; today_candle = "mild bearish close"
    else:
        today_candle = "indecision candle"

    # ── 4. VOLUME (amplifier — not standalone signal) ─────────
    avg_v    = _avg_vol(candles_day, 10)
    today_v  = today.get("volume", 0)
    vol_r    = today_v / avg_v if avg_v > 0 else 1.0
    vol_note = ""

    if vol_r >= 1.5:
        vol_note = f"volume surge {vol_r:.1f}× avg"
        # Volume amplifies the candle direction
        if cs >= 0.55:   up_pts += 10
        elif cs <= 0.45: dn_pts += 10
    elif vol_r >= 1.2:
        vol_note = f"above-avg volume {vol_r:.1f}×"
        if cs >= 0.55:   up_pts += 5
        elif cs <= 0.45: dn_pts += 5
    elif vol_r < 0.7:
        vol_note = f"low volume {vol_r:.1f}× — weak signal"

    # ── 5. HOURLY CONTEXT (alignment check) ──────────────────
    hr_note = ""
    if candles_hr and len(candles_hr) >= 6:
        hr_c   = [c["close"] for c in candles_hr[-6:]]
        hr_net = (hr_c[-1] - hr_c[0]) / hr_c[0] * 100
        if hr_net > 0.4:
            if up_pts > dn_pts: up_pts += 8; hr_note = "hourly aligned up"
            else:                dn_pts -= 6; hr_note = "hourly diverging"
        elif hr_net < -0.4:
            if dn_pts > up_pts: dn_pts += 8; hr_note = "hourly aligned down"
            else:                up_pts -= 6; hr_note = "hourly diverging"

    # ── 6. EMA CONTEXT (secondary, low weight) ────────────────
    ema21 = _ema(closes, 21)
    ema50 = _ema(closes, 50)
    if ema21 and ema50:
        if ltp > ema21 > ema50:   up_pts += 6
        elif ltp < ema21 < ema50: dn_pts += 6

    # ── Decision ─────────────────────────────────────────────
    # Need a clear margin to avoid false signals in choppy markets
    strength = min(100, max(up_pts, dn_pts))
    if up_pts > dn_pts + 18:
        direction = "uptrend"
    elif dn_pts > up_pts + 18:
        direction = "downtrend"
    else:
        direction = "sideways"

    # Key level for display
    key_level = None
    if direction == "uptrend"   and pl: key_level = round(pl[-1][1], 2)
    if direction == "downtrend" and ph: key_level = round(ph[-1][1], 2)

    return {
        "direction":    direction,
        "signal":       "CE" if direction == "uptrend" else ("PE" if direction == "downtrend" else None),
        "strength":     strength,
        "ltp":          round(ltp, 2),
        "ema21":        round(ema21, 2) if ema21 else None,
        "ema50":        round(ema50, 2) if ema50 else None,
        "net5d":        net5d,
        "net10d":       net10d,
        "swing_note":   swing_note,
        "today_candle": today_candle,
        "vol_note":     vol_note,
        "hr_note":      hr_note,
        "key_level":    key_level,
        "up_pts":       up_pts,
        "dn_pts":       dn_pts,
    }


# ─────────────────────────────────────────────────────────────
#  Step 2 — PA Pattern Detection on a stock
# ─────────────────────────────────────────────────────────────

def _detect_pa_pattern(candles, signal):
    """
    Detect candle patterns aligned with the index direction.
    Returns: (pattern_name str, quality int 0–3, at_key_level bool)

    quality 3 = excellent (high-prob pattern at a key level)
    quality 2 = good
    quality 1 = acceptable (weaker pattern, volume must compensate)
    """
    if len(candles) < 6:
        return None, 0, False

    c0 = candles[-1]   # today
    c1 = candles[-2]   # yesterday
    c2 = candles[-3]   # 2 days ago

    cs0  = _close_str(c0)
    br0  = _body_ratio(c0)
    rng0 = c0["high"] - c0["low"]
    avg_rng = sum(c["high"] - c["low"] for c in candles[-10:-1]) / 9

    ltp     = c0["close"]
    recent  = candles[-22:]
    ph      = _pivot_highs(recent, left=3, right=2)
    pl      = _pivot_lows(recent,  left=3, right=2)

    # Is price currently near a key support or resistance level?
    near_support    = any(abs(ltp - lv[1]) / ltp < 0.02 for lv in pl[-3:]) if pl else False
    near_resistance = any(abs(ltp - lv[1]) / ltp < 0.02 for lv in ph[-3:]) if ph else False

    if signal == "CE":  # Looking for bullish PA

        # Pattern 1: Bullish Engulfing — strongest reversal pattern
        if (c1["close"] < c1["open"]               # yesterday was red
                and c0["close"] > c0["open"]        # today is green
                and c0["open"]  <= c1["close"]      # gap down or open inside
                and c0["close"] >= c1["open"]       # body engulfs prev body
                and br0 >= 0.45):
            return "Bullish Engulfing", (3 if near_support else 2), near_support

        # Pattern 2: Hammer / Pin Bar — rejection of lows
        lower_wick = min(c0["close"], c0["open"]) - c0["low"]
        upper_wick = c0["high"] - max(c0["close"], c0["open"])
        body       = abs(c0["close"] - c0["open"])
        if (rng0 > 0
                and lower_wick >= rng0 * 0.55
                and upper_wick <= rng0 * 0.20
                and body       >= rng0 * 0.08):
            return "Hammer / Pin Bar", (3 if near_support else 2), near_support

        # Pattern 3: Morning Star (3-candle reversal)
        if (c2["close"] < c2["open"]
                and abs(c1["close"] - c1["open"]) <= (c2["open"] - c2["close"]) * 0.40
                and c0["close"] > c0["open"]
                and c0["close"] > (c2["open"] + c2["close"]) / 2):
            return "Morning Star", 3, near_support

        # Pattern 4: Inside Day Breakout — consolidation resolved up
        if (c1["high"] <= c2["high"]
                and c1["low"]  >= c2["low"]
                and c0["close"] > c2["high"]
                and c0["close"] > c0["open"]):
            return "Inside Day Breakout", 2, False

        # Pattern 5: Strong Momentum Close — trending day
        if (cs0 >= 0.75
                and br0 >= 0.50
                and rng0 >= avg_rng * 1.1
                and c0["close"] > c0["open"]
                and c0["close"] > c1["close"]):
            return "Strong Momentum Close", (2 if near_support else 1), near_support

        # Pattern 6: EMA21 Bounce — pullback to moving average
        closes_ = [c["close"] for c in candles]
        ema21   = _ema(closes_, 21)
        if ema21:
            prox = (ltp - ema21) / ema21
            if (-0.012 <= prox <= 0.025
                    and c0["close"] > c0["open"]
                    and cs0 >= 0.50):
                return "EMA21 Bounce", 2, True

    else:  # PE — looking for bearish PA

        # Pattern 1: Bearish Engulfing
        if (c1["close"] > c1["open"]
                and c0["close"] < c0["open"]
                and c0["open"]  >= c1["close"]
                and c0["close"] <= c1["open"]
                and br0 >= 0.45):
            return "Bearish Engulfing", (3 if near_resistance else 2), near_resistance

        # Pattern 2: Shooting Star — rejection of highs
        upper_wick = c0["high"] - max(c0["close"], c0["open"])
        lower_wick = min(c0["close"], c0["open"]) - c0["low"]
        body       = abs(c0["close"] - c0["open"])
        if (rng0 > 0
                and upper_wick >= rng0 * 0.55
                and lower_wick <= rng0 * 0.20
                and body       >= rng0 * 0.08):
            return "Shooting Star", (3 if near_resistance else 2), near_resistance

        # Pattern 3: Evening Star (3-candle reversal)
        if (c2["close"] > c2["open"]
                and abs(c1["close"] - c1["open"]) <= (c2["close"] - c2["open"]) * 0.40
                and c0["close"] < c0["open"]
                and c0["close"] < (c2["open"] + c2["close"]) / 2):
            return "Evening Star", 3, near_resistance

        # Pattern 4: Inside Day Breakdown
        if (c1["high"] <= c2["high"]
                and c1["low"]  >= c2["low"]
                and c0["close"] < c2["low"]
                and c0["close"] < c0["open"]):
            return "Inside Day Breakdown", 2, False

        # Pattern 5: Strong Bearish Close
        if (cs0 <= 0.25
                and br0 >= 0.50
                and rng0 >= avg_rng * 1.1
                and c0["close"] < c0["open"]
                and c0["close"] < c1["close"]):
            return "Strong Bearish Close", (2 if near_resistance else 1), near_resistance

        # Pattern 6: EMA21 Rejection
        closes_ = [c["close"] for c in candles]
        ema21   = _ema(closes_, 21)
        if ema21:
            prox = (ema21 - ltp) / ema21
            if (-0.012 <= prox <= 0.025
                    and c0["close"] < c0["open"]
                    and cs0 <= 0.50):
                return "EMA21 Rejection", 2, True

    return None, 0, False


# ─────────────────────────────────────────────────────────────
#  Step 3 — Stock PA Scorer
# ─────────────────────────────────────────────────────────────

def score_stock_pa(sym, candles, signal):
    """
    Score a stock purely on price action + volume.
    Indicators are secondary tiebreakers only.

    Returns: (score 0-100, pattern_name, detail_dict)
    Returns: (0, None, {}) if no valid PA setup found.
    """
    if not candles or len(candles) < 22:
        return 0, None, {}

    closes  = [c["close"] for c in candles]
    ltp     = closes[-1]
    avg_vol = _avg_vol(candles, 20)
    today_v = candles[-1].get("volume", 0)
    vol_r   = today_v / avg_vol if avg_vol > 0 else 1.0

    # ── Detect PA pattern ─────────────────────────────────────
    pattern, pat_quality, at_level = _detect_pa_pattern(candles, signal)
    if not pattern or pat_quality == 0:
        return 0, None, {}

    # ── Base score from pattern quality ──────────────────────
    # Even a quality-1 pattern starts at 38 — enough to pass minimum (> 44)
    # after volume and level bonuses. Quality 3 at key level is a near-certainty.
    score = {3: 52, 2: 44, 1: 36}.get(pat_quality, 36)

    # ── At key level bonus (huge — levels are everything in PA) ─
    if at_level:
        score += 16

    # ── Volume confirmation (fuel behind the move) ────────────
    if vol_r >= 2.5:    score += 20
    elif vol_r >= 1.8:  score += 14
    elif vol_r >= 1.3:  score += 9
    elif vol_r >= 1.0:  score += 4
    elif vol_r < 0.70:  score -= 10   # thin volume = unreliable pattern

    # ── Multi-day PA context (last 3 candles before today) ────
    aligned = 0
    for c_ in candles[-4:-1]:
        if signal == "CE" and c_["close"] > c_["open"]: aligned += 1
        if signal == "PE" and c_["close"] < c_["open"]: aligned += 1
    score += aligned * 4

    # ── Today's close quality ─────────────────────────────────
    cs = _close_str(candles[-1])
    if signal == "CE":
        if cs >= 0.80:   score += 8
        elif cs >= 0.65: score += 4
        elif cs <= 0.30: score -= 8
    else:
        if cs <= 0.20:   score += 8
        elif cs <= 0.35: score += 4
        elif cs >= 0.70: score -= 8

    # ── Swing structure alignment ─────────────────────────────
    recent = candles[-22:]
    ph = _pivot_highs(recent, left=3, right=2)
    pl = _pivot_lows(recent,  left=3, right=2)
    if signal == "CE" and len(ph) >= 2 and len(pl) >= 2:
        if ph[-1][1] >= ph[-2][1] and pl[-1][1] >= pl[-2][1]:
            score += 6   # stock also in HH+HL structure
    elif signal == "PE" and len(ph) >= 2 and len(pl) >= 2:
        if ph[-1][1] <= ph[-2][1] and pl[-1][1] <= pl[-2][1]:
            score += 6   # stock also in LH+LL structure

    # ── RSI — tiebreaker only (±3 pts max) ───────────────────
    rsi_v = _rsi(closes)
    if rsi_v:
        if signal == "CE" and 40 <= rsi_v <= 75: score += 3
        if signal == "PE" and 25 <= rsi_v <= 60: score += 3

    # ── EMA — tiebreaker only (±4 pts max) ───────────────────
    ema21 = _ema(closes, 21)
    ema50 = _ema(closes, 50)
    if ema21:
        if signal == "CE" and ltp > ema21: score += 4
        if signal == "PE" and ltp < ema21: score += 4

    detail = {
        "ltp":        round(ltp, 2),
        "vol_ratio":  round(vol_r, 2),
        "at_level":   at_level,
        "pat_quality":pat_quality,
        "rsi":        rsi_v,
        "ema21":      round(ema21, 2) if ema21 else None,
        "ema50":      round(ema50, 2) if ema50 else None,
        "aligned":    aligned,
        "close_str":  round(cs, 2),
    }

    return min(100, max(0, score)), pattern, detail


# ─────────────────────────────────────────────────────────────
#  Premium Sanity Check
# ─────────────────────────────────────────────────────────────

def check_premium(premium, spot, vix):
    """
    Is this premium reasonable for the current VIX?
    Returns: (tradeable bool, label str, note str)
    """
    if spot <= 0 or premium <= 0:
        return False, "unknown", "Cannot check premium"

    pct = (premium / spot) * 100
    v   = float(vix or 15)

    if v < 13:
        thr, env = 1.5,  "low-vol"
    elif v <= 18:
        thr, env = 2.5,  "normal VIX"
    elif v <= 25:
        thr, env = 4.5,  "elevated VIX"
    else:
        return False, "blocked", f"VIX {v:.1f} — fear zone"

    if pct <= thr * 0.55:  return True,  "cheap",         f"Premium {pct:.1f}% of spot — cheap ✅"
    elif pct <= thr:        return True,  "fair",          f"Premium {pct:.1f}% of spot — fair ✅"
    elif pct <= thr * 1.60: return True,  "expensive",     f"Premium {pct:.1f}% of spot — pricey ⚠️ size down"
    else:                   return False, "too_expensive",  f"Premium {pct:.1f}% of spot — too expensive, skip"


# ─────────────────────────────────────────────────────────────
#  Main Entry Point
# ─────────────────────────────────────────────────────────────

def scan_index_trend_options(kite, vix, log_fn=None):
    """
    Scan all 7 sector indices. For each trending index, find the best
    PA-setup stock and build the option trade card.
    """
    if log_fn is None:
        log_fn = print

    from strategies.accuracy_engine import get_vix_regime
    from core.kite_core import get_historical, get_atm_options, get_option_quote
    from core.db import get_candles

    v          = float(vix or 15)
    vix_regime = get_vix_regime(v)

    # Hard VIX block
    if v > 25:
        log_fn(f"  ⛔ VIX {v:.1f} — fear zone. All option trades blocked.")
        return [{
            "vix_blocked": True,
            "vix":         round(v, 1),
            "vix_regime":  vix_regime["regime"],
            "vix_note":    vix_regime["note"],
            "message":     (f"VIX at {v:.1f} — premiums too inflated for options buying. "
                            "Wait for VIX to drop below 25."),
        }]

    results = []

    for idx_key, idx_cfg in INDEX_SECTORS.items():
        log_fn(f"\n  {idx_cfg['icon']} [{idx_cfg['label']}] Analysing structure...")

        try:
            kite_sym = idx_cfg["kite_sym"]
            exchange = idx_cfg["exchange"]

            # ── Fetch index candles — DB first, API fallback ──
            idx_day = get_candles(kite_sym, "day", days=70)
            if not idx_day or len(idx_day) < 22:
                idx_day = get_historical(kite, kite_sym, days=70,
                                          interval="day", exchange=exchange)

            idx_hr = get_candles(kite_sym, "60minute", days=5)
            if not idx_hr or len(idx_hr) < 5:
                try:
                    idx_hr = get_historical(kite, kite_sym, days=5,
                                             interval="60minute", exchange=exchange)
                except Exception:
                    idx_hr = []

            if not idx_day or len(idx_day) < 22:
                log_fn(f"  — insufficient data for {idx_cfg['label']}"); continue

            # ── Analyse index structure ───────────────────────
            idx = analyse_index(idx_day, idx_hr)

            if idx["direction"] == "sideways":
                log_fn(f"  — [{idx_cfg['label']}] sideways "
                       f"(up={idx['up_pts']} vs dn={idx['dn_pts']}) — skip")
                continue

            signal    = idx["signal"]
            arrow     = "📈" if signal == "CE" else "📉"
            log_fn(f"  {arrow} [{idx_cfg['label']}] {idx['direction']} | "
                   f"strength={idx['strength']} | {idx['swing_note']}")
            log_fn(f"      Candle: {idx['today_candle']} | "
                   f"5d={idx['net5d']:+.1f}% 10d={idx['net10d']:+.1f}% | "
                   f"{idx.get('vol_note','')}")

            # ── Score every constituent stock on PA ───────────
            best_sym    = None
            best_score  = 44         # minimum threshold — must have real PA
            best_pat    = None
            best_detail = {}

            for sym in idx_cfg["stocks"]:
                try:
                    candles = get_candles(sym, "day", days=70)
                    if not candles or len(candles) < 22:
                        candles = get_historical(kite, sym, days=70, interval="day")
                    if not candles or len(candles) < 22:
                        continue

                    sc, pat, det = score_stock_pa(sym, candles, signal)
                    if sc > 0:
                        log_fn(f"    [{sym}] score={sc:>3} | {pat or '—':<22} | "
                               f"vol={det.get('vol_ratio',0):.1f}× "
                               f"{'📍at level' if det.get('at_level') else ''}")

                    if sc > best_score:
                        best_score  = sc
                        best_sym    = sym
                        best_pat    = pat
                        best_detail = det

                except Exception as e:
                    log_fn(f"    [{sym}] error: {e}")

            if not best_sym:
                log_fn(f"  — [{idx_cfg['label']}] no PA setup found in any constituent")
                continue

            log_fn(f"  ✅ [{idx_cfg['label']}] → {best_sym} | "
                   f"{best_pat} | score={best_score}")

            # ── Fetch ATM option ──────────────────────────────
            spot = best_detail.get("ltp", 0)
            if spot <= 0:
                continue

            try:
                atm = get_atm_options(kite, best_sym, spot)
                if not atm or not atm.get(signal):
                    log_fn(f"  — [{best_sym}] no ATM {signal} found"); continue

                opt_inst = atm[signal]
                quote    = get_option_quote(kite, opt_inst)
                premium  = quote.get("ltp", 0)
                if premium < 0.5:
                    log_fn(f"  — [{best_sym}] invalid premium {premium}"); continue

            except Exception as e:
                log_fn(f"  — [{best_sym}] option fetch error: {e}"); continue

            # ── Premium check ─────────────────────────────────
            prem_ok, prem_label, prem_note = check_premium(premium, spot, v)
            if not prem_ok:
                log_fn(f"  ⚠️  [{best_sym}] {prem_note}"); continue

            # Elevated VIX gate — only high-conviction setups
            if v > 18 and best_score < 60:
                log_fn(f"  ⚠️  [{best_sym}] VIX elevated — need 60+, got {best_score}"); continue

            # ── Option levels ─────────────────────────────────
            sl      = round(premium * 0.65, 1)
            target1 = round(premium * 1.80, 1)
            target2 = round(premium * 2.60, 1)
            risk    = max(0.1, premium - sl)
            rr      = round((target1 - premium) / risk, 1)

            # ── Confidence + grade ────────────────────────────
            conf = best_score
            conf += min(12, idx["strength"] // 8)    # index strength bonus
            if prem_label == "cheap":       conf += 6
            elif prem_label == "fair":      conf += 3
            elif prem_label == "expensive": conf -= 4
            if idx.get("hr_note") in ("hourly aligned up", "hourly aligned down"):
                conf += 5
            conf  = min(95, max(50, conf))
            grade = "A" if conf >= 75 else "B"

            # ── Trade note ─────────────────────────────────────
            dir_word = "uptrend" if signal == "CE" else "downtrend"
            note = (
                f"{idx_cfg['label']} in {dir_word} — {idx['swing_note']}. "
                f"Net {idx['net5d']:+.1f}% last 5d, today {idx['today_candle']}. "
                f"{best_sym} showing {best_pat}"
                f"{' at key level' if best_detail.get('at_level') else ''}"
                f" (vol {best_detail.get('vol_ratio',1):.1f}×). "
                f"Premium {round(premium/spot*100,1)}% of spot — {prem_label}."
            )

            results.append({
                # Index
                "index":          idx_key,
                "index_label":    idx_cfg["label"],
                "index_icon":     idx_cfg["icon"],
                "index_trend":    idx["direction"],
                "index_strength": idx["strength"],
                "index_ltp":      idx["ltp"],
                "index_ema21":    idx.get("ema21"),
                "index_ema50":    idx.get("ema50"),
                "swing_note":     idx["swing_note"],
                "net5d":          idx["net5d"],
                "net10d":         idx["net10d"],
                "today_candle":   idx["today_candle"],
                # Trade
                "signal":         signal,
                "symbol":         best_sym,
                "setup":          best_pat,
                "spot":           round(spot, 2),
                "strike":         atm["strike"],
                "option_symbol":  opt_inst.get("tradingsymbol", ""),
                "expiry":         str(opt_inst.get("expiry", "")),
                # Levels
                "entry":          round(premium, 1),
                "sl":             sl,
                "target1":        target1,
                "target2":        target2,
                "sl_pct":         round((premium - sl) / premium * 100, 1),
                "rr_ratio":       f"1:{rr}",
                "rr_num":         rr,
                # Premium
                "premium_pct":    round(premium / spot * 100, 2),
                "premium_check":  prem_label,
                "premium_note":   prem_note,
                # Stock detail
                "stock_rsi":      best_detail.get("rsi"),
                "stock_ema21":    best_detail.get("ema21"),
                "vol_ratio":      best_detail.get("vol_ratio", 1.0),
                "at_level":       best_detail.get("at_level", False),
                # Meta
                "confidence":     conf,
                "grade":          grade,
                "vix":            round(v, 1),
                "vix_regime":     vix_regime["regime"],
                "holding":        "Intraday to 2 days",
                "note":           note,
                "option_oi":      quote.get("oi", 0),
                "option_vol":     quote.get("volume", 0),
            })

            log_fn(f"  🎯 [{best_sym} {signal}] Grade {grade} | "
                   f"Conf {conf}% | Entry ₹{premium} SL ₹{sl} T1 ₹{target1}")

        except Exception as e:
            import traceback
            log_fn(f"  ❌ [{idx_cfg['label']}] {e}")
            log_fn(traceback.format_exc()[-400:])

    # Grade A first, then by confidence
    results.sort(
        key=lambda x: (
            0 if x.get("vix_blocked") else 1,
            {"A": 2, "B": 1}.get(x.get("grade", "B"), 0),
            x.get("confidence", 0),
        ),
        reverse=True,
    )

    a = sum(1 for r in results if r.get("grade") == "A" and not r.get("vix_blocked"))
    log_fn(f"\n  🎯 Index Trend done — {len(results)} setups ({a} Grade A) "
           f"across {len(INDEX_SECTORS)} indices")
    return results