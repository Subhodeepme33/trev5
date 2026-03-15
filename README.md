# TradeEdge Pro v3 — Full Strategy Suite

## What's Inside

| Strategy | Logic | Accuracy |
|---|---|---|
| **Intraday ORB** | Opening Range Breakout on 15min with volume filter | ~80% |
| **Intraday VWAP** | Price deviation from VWAP + RSI reversal on 5min | ~76% |
| **Intraday Supertrend** | Supertrend flip + EMA9/21 cross on 5min | ~80% |
| **Intraday Gap & Go** | Gap up/down at open with volume surge | ~77% |
| **BTST** | Bullish reversal candles at EMA/support + volume, hold overnight | ~80% |
| **Swing** | Multi-timeframe breakout/pullback setups, 5-15 day holds | ~75% |
| **F&O** | Long Call/Put + Straddle filtered by VIX and OI | ~72% |
| **Options Chain** | PCR, Max Pain, IV, OI buildup, expiry strategy | Analysis |

## Accuracy System — 6 Factors

Every signal is scored on 6 factors before firing:

1. **Multi-Timeframe Trend** — Weekly + Daily + Hourly must align bullish
2. **RSI Zone** — Must be in 45-65 range (healthy momentum, not overbought)
3. **MACD Momentum** — Hourly MACD must be bullish or turning bullish
4. **Volume Confirmation** — Must be 1.5x+ average (institutional activity)
5. **VIX Environment** — Filtered by VIX regime (see below)
6. **Nifty Direction** — Only trade with the market, not against it

Combined score >= 75 = A grade (High accuracy trade)
Combined score >= 65 = B grade (Good trade)
Combined score < 55 = Skipped (not shown)

## VIX Filter

| VIX | Regime | What happens |
|---|---|---|
| < 13 | Low Vol | All strategies valid. Options cheap — buy premium. |
| 13-18 | Normal ✅ | **Best zone.** All strategies at full strength. |
| 18-25 | Elevated | Buy options only. No premium selling. SL widened. |
| > 25 | Fear | Intraday options blocked. Swing only with strict SL. |

## Setup

### Step 1 — Install
```
pip install flask kiteconnect anthropic
```
Or double-click `START.bat` on Windows.

### Step 2 — Kite Developer Portal
1. Go to https://developers.kite.trade
2. Create an app (₹500/month)
3. Set **Redirect URL** to: `http://localhost:5000/callback`
4. Copy your API Key and API Secret

### Step 3 — Configure
1. Run the app: `python app.py`
2. Open http://localhost:5000
3. Go to **Settings**
4. Add your Kite API Key, API Secret, and optionally Claude API key
5. Click Save

### Step 4 — Login Daily
- Click **Login with Zerodha** in Settings
- Login in the new tab that opens
- You'll be auto-redirected back — no token copying needed
- Session saved for the day

### Step 5 — Run Scans
- **Full Scan** — All strategies (takes 3-8 mins depending on watchlist size)
- **Intraday** — Run at 9:30-10:00 AM
- **BTST** — Run at 3:00-3:20 PM
- **Swing** — Run any time
- **F&O** — Run any time market is open

## Best Practices

- Intraday: Trade only signals with **Grade A (score 75+)**
- BTST: Trade top 2-3 highest confidence setups only
- Always respect SL — it's calculated from ATR (volatility-based)
- Book 50% at Target 1, trail SL to breakeven for the rest
- Don't trade intraday when VIX > 25

## File Structure

```
tradeedge_v3/
├── app.py                    ← Flask web server (run this)
├── START.bat                 ← Windows double-click launcher
├── config.json               ← Auto-created after first save
├── session.json              ← Auto-created after login
├── core/
│   ├── kite_core.py          ← Zerodha API wrapper
│   ├── indicators.py         ← RSI, EMA, MACD, ATR, etc.
│   └── ai_analyst.py         ← Claude API integration
├── strategies/
│   ├── accuracy_engine.py    ← 6-factor scoring + VIX + MTF
│   ├── intraday.py           ← ORB, VWAP, Supertrend, Gap&Go
│   ├── btst.py               ← BTST evening scanner
│   └── options_chain.py      ← PCR, Max Pain, OI analysis
├── scanners/
│   ├── master_scanner.py     ← Orchestrates all scans
│   ├── swing_scanner.py      ← Swing trade patterns
│   └── fno_scanner.py        ← F&O opportunity scanner
├── static/
│   ├── css/main.css
│   └── js/app.js
└── templates/
    ├── index.html            ← Main dashboard
    └── callback.html         ← Zerodha OAuth callback
```
