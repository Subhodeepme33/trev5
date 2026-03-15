"""
TradeEdge Pro — AI Analyst
Uses Claude to generate plain-English analysis and rationale
for each swing/F&O trade opportunity found by the scanners.
"""

import json
import urllib.request
import urllib.error


SYSTEM_PROMPT = """You are an expert Indian stock market trader and analyst with 15+ years of 
experience trading NSE/BSE. You specialize in:
- Swing trading: reading charts, identifying patterns, managing risk
- F&O trading: options strategies, Greeks, volatility, expiry dynamics
- Indian market context: FII/DII flows, sector rotation, budget impacts

When given a trade setup, provide:
1. A concise market context (1-2 sentences)
2. Why this setup is valid RIGHT NOW
3. Key risks to watch
4. One specific tip to manage the trade

Keep response to 120-150 words. Be direct and actionable.
Use Indian market terminology. Mention specific levels from the data.
Do NOT add disclaimers — the user knows trading involves risk."""


def get_ai_analysis(trade: dict, claude_api_key: str) -> str:
    """
    Sends a trade setup to Claude and returns plain-English analysis.
    """
    if not claude_api_key or claude_api_key == "your_claude_api_key_here":
        return _fallback_analysis(trade)

    trade_type = trade.get("type", trade.get("strategy", "TRADE"))

    if trade_type == "SWING":
        prompt = f"""Analyse this swing trade setup for {trade['symbol']}:

Pattern: {trade['pattern']}
Current Price: ₹{trade['ltp']}
Entry: ₹{trade['entry']}
Stop Loss: ₹{trade['sl']} ({trade['sl_pct']}% risk)
Target 1: ₹{trade['target1']}
Target 2: ₹{trade['target2']}
R:R Ratio: {trade['rr_ratio']}
Holding Period: {trade['holding']}
RSI: {trade['rsi']}
MACD: {trade['macd']}
EMA9/21: {trade['ema9']}/{trade['ema21']}
Volume Surge: {'Yes' if trade['vol_surge'] else 'No'}
Trend: {trade['trend']}
Confidence: {trade['confidence']}%

Give me your analysis of this setup."""

    else:  # F&O
        prompt = f"""Analyse this F&O options trade:

Underlying: {trade['underlying']}
Spot: ₹{trade['spot']}
Strategy: {trade['strategy']}
Strike: {trade.get('strike', 'ATM')}
{f"Entry Premium: ₹{trade.get('entry_premium', 'N/A')}" if 'entry_premium' in trade else f"CE Premium: ₹{trade.get('ce_premium','N/A')} | PE Premium: ₹{trade.get('pe_premium','N/A')}"}
SL: {f"Exit at ₹{trade.get('sl_premium','N/A')}" if 'sl_premium' in trade else f"Exit if combined < ₹{trade.get('sl_exit_at','N/A')}"}
{f"Target Premium: ₹{trade.get('target_premium','N/A')}" if 'target_premium' in trade else f"Breakeven Up/Down: ₹{trade.get('breakeven_up','N/A')} / ₹{trade.get('breakeven_down','N/A')}"}
Capital Required: ₹{trade['capital_req']}
Days to Expiry: {trade['days_to_exp']}
Rationale: {trade['rationale']}
Confidence: {trade['confidence']}%

Give me your analysis."""

    try:
        payload = json.dumps({
            "model": "claude-sonnet-4-20250514",
            "max_tokens": 300,
            "system": SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": prompt}]
        }).encode("utf-8")

        req = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            data=payload,
            headers={
                "Content-Type":      "application/json",
                "x-api-key":         claude_api_key,
                "anthropic-version": "2023-06-01"
            }
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
            return data["content"][0]["text"].strip()

    except Exception as e:
        return _fallback_analysis(trade)


def _fallback_analysis(trade: dict) -> str:
    """Rule-based fallback if Claude API is unavailable."""
    t = trade.get("type", trade.get("strategy", "TRADE"))

    if t == "SWING":
        rsi = trade.get("rsi", 50) or 50
        rsi_note = "RSI is in a healthy zone" if 45 < rsi < 65 else \
                   "RSI shows overbought conditions — trade with caution" if rsi >= 65 else \
                   "RSI shows oversold — possible bounce"
        return (f"📊 {trade['symbol']} shows a {trade['pattern']} setup in a "
                f"{trade['trend'].replace('_',' ')}. {rsi_note}. "
                f"Entry at ₹{trade['entry']} with a tight stop at ₹{trade['sl']} "
                f"offers a {trade['rr_ratio']} risk-reward. "
                f"Book partial profits at ₹{trade['target1']} and trail stop for ₹{trade['target2']}.")
    else:
        return (f"📊 {trade['strategy']} on {trade['underlying']} — "
                f"{trade.get('rationale','Directional play based on technical setup')}. "
                f"Exit rule: {trade.get('exit_rule','Exit at target or SL')}.")


# ════════════════════════════════════════════════════════════════
#  Batch Analysis
# ════════════════════════════════════════════════════════════════

def enrich_with_ai(trades: list, claude_api_key: str,
                   max_analyses: int = 10) -> list:
    """
    Adds AI analysis to top N trades (by confidence).
    Modifies trades in-place, returns the list.
    """
    top = trades[:max_analyses]
    total = len(top)

    print(f"\n🤖 Generating AI analysis for top {total} setups...\n")

    for i, trade in enumerate(top, 1):
        symbol = trade.get("symbol") or trade.get("underlying", "?")
        print(f"  [{i}/{total}] Analysing {symbol}...", end=" ")
        trade["ai_analysis"] = get_ai_analysis(trade, claude_api_key)
        print("✅")

    return trades
