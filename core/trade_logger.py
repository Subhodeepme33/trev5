"""
TradeEdge Pro — Daily Trade Logger
===================================
Logs every scan's results into a per-day Excel workbook.

File: logs/TradeEdge_YYYY-MM-DD.xlsx
  - New file created each trading day automatically
  - Each scan type → its own sheet ("Swing", "Swing Lite", etc.)
  - Multiple scans on same day → same sheet, new "Scan N" block appended
  - Each Scan block starts with: "Scan N — DD-Mon-YYYY  HH:MM:SS"
  - Grade A rows → green fill, Grade B → amber fill

Usage (called automatically by master_scanner after each scan):
    from core.trade_logger import log_scan_results
    log_scan_results(scan_type, results_dict)

Scan types → Sheet names:
    "intraday"   → "Intraday"
    "btst"       → "BTST"
    "swing"      → "Swing"
    "hcswing"    → "Swing Lite"
    "indextrend" → "Index Trend"
    "fno"        → "F&O"
    "numerical"  → "Numerical Theory"
    "bigplayer"  → "Big Players"
    "both"       → writes all populated segments
"""

import datetime
import os
from pathlib import Path
import openpyxl
from openpyxl.styles import (
    Font, PatternFill, Alignment, Border, Side, GradientFill
)
from openpyxl.utils import get_column_letter

# ─────────────────────────────────────────────────────────────
#  Config
# ─────────────────────────────────────────────────────────────

LOG_DIR = Path("logs")

# Scan type → sheet name
SHEET_NAMES = {
    "intraday":   "Intraday",
    "btst":       "BTST",
    "swing":      "Swing",
    "hcswing":    "Swing Lite",
    "indextrend": "Index Trend",
    "fno":        "F&O",
    "numerical":  "Numerical Theory",
    "bigplayer":  "Big Players",
    "berlin":     "Berlin Rules",
}

# STATE key → scan type (for "both" runs)
STATE_KEY_TO_SCAN = {
    "intraday_results":  "intraday",
    "btst_results":      "btst",
    "swing_results":     "swing",
    "hc_swing_results":  "hcswing",
    "indextrend_results":"indextrend",
    "fno_results":       "fno",
    "numerical_results": "numerical",
    "bigplayer_results": "bigplayer",
    "berlin_results":    "berlin",
}

# ── Colours ───────────────────────────────────────────────────
COL_NAVY     = "1B3A6B"
COL_BLUE     = "2563EB"
COL_TEAL     = "0D9488"
COL_GREEN_A  = "DCFCE7"   # Grade A row fill
COL_AMBER_B  = "FEF3C7"   # Grade B row fill
COL_WHITE    = "FFFFFF"
COL_SCAN_HDR = "E0E7FF"   # Scan-N header row
COL_COL_HDR  = "1B3A6B"   # Column header row (dark navy)
COL_GRAY     = "F3F4F6"   # Alternating row
COL_VIXBLK   = "FEE2E2"   # VIX blocked row

# ── Column definitions per sheet ─────────────────────────────
#   Each entry: (key_in_result_dict, display_header, col_width)
#   Special key "__BLANK__" inserts an empty spacer column.

COLUMNS = {
    "Intraday": [
        ("symbol",      "Symbol",      12),
        ("signal",      "Signal",       8),
        ("strategy",    "Strategy",    18),
        ("pattern",     "Pattern",     22),
        ("ltp",         "LTP ₹",       10),
        ("entry",       "Entry ₹",     10),
        ("sl",          "SL ₹",        10),
        ("sl_pct",      "SL %",         8),
        ("rr",          "R:R",          8),
        ("grade",       "Grade",        7),
        ("confidence",  "Conf %",       8),
        ("vol_ratio",   "Vol ×",        8),
        ("timeframe",   "TF",           8),
        ("htf_trend",   "HTF Trend",   12),
        ("note",        "Note",        55),
    ],
    "BTST": [
        ("symbol",      "Symbol",      12),
        ("signal",      "Signal",       8),
        ("setup_type",  "Setup",       22),
        ("pattern",     "Pattern",     22),
        ("ltp",         "LTP ₹",       10),
        ("entry",       "Entry ₹",     10),
        ("sl",          "SL ₹",        10),
        ("sl_pct",      "SL %",         8),
        ("target1",     "Target 1 ₹",  12),
        ("target2",     "Target 2 ₹",  12),
        ("rr_ratio",    "R:R",          8),
        ("grade",       "Grade",        7),
        ("confidence",  "Conf %",       8),
        ("vol_ratio",   "Vol ×",        8),
        ("vol_surge",   "Vol Surge",    10),
        ("key_level",   "Key Level ₹", 12),
        ("holding",     "Holding",     14),
        ("note",        "Note",        55),
    ],
    "Swing": [
        ("symbol",      "Symbol",      12),
        ("signal",      "Signal",       8),
        ("pattern",     "Pattern",     25),
        ("ltp",         "LTP ₹",       10),
        ("entry",       "Entry ₹",     10),
        ("sl",          "SL ₹",        10),
        ("sl_pct",      "SL %",         8),
        ("target1",     "Target 1 ₹",  12),
        ("target2",     "Target 2 ₹",  12),
        ("rr_ratio",    "R:R",          8),
        ("grade",       "Grade",        7),
        ("confidence",  "Conf %",       8),
        ("qty",         "Qty (shares)", 12),
        ("max_loss",    "Max Loss ₹",  12),
        ("key_level",   "Key Level ₹", 12),
        ("level_type",  "Level Type",  18),
        ("vol_ratio",   "Vol ×",        8),
        ("ema21",       "EMA21 ₹",     10),
        ("ema50",       "EMA50 ₹",     10),
        ("w52_high",    "52W High ₹",  12),
        ("holding_days","Holding",     12),
        ("all_setups",  "# Setups",     9),
        ("note",        "Note",        60),
    ],
    "Swing Lite": [
        ("symbol",      "Symbol",      12),
        ("signal",      "Signal",       8),
        ("setup",       "Setup",       25),
        ("ltp",         "LTP ₹",       10),
        ("entry",       "Entry ₹",     10),
        ("sl",          "SL ₹",        10),
        ("sl_pct",      "SL %",         8),
        ("target1",     "Target 1 ₹",  12),
        ("target2",     "Target 2 ₹",  12),
        ("rr_ratio",    "R:R",          8),
        ("grade",       "Grade",        7),
        ("confidence",  "Conf %",       8),
        ("rs_pct",      "RS %",         9),
        ("vol_ratio",   "Vol ×",        8),
        ("key_level",   "Key Level ₹", 12),
        ("level_type",  "Level Type",  18),
        ("holding_days","Holding",     14),
        ("note",        "Note",        60),
    ],
    "Index Trend": [
        ("index_label",  "Index",       14),
        ("signal",       "Signal",       7),
        ("symbol",       "Symbol",      12),
        ("setup",        "PA Pattern",  22),
        ("index_trend",  "Idx Trend",   12),
        ("index_strength","Idx Str %",  10),
        ("swing_note",   "Swing Note",  28),
        ("today_candle", "Today Candle",18),
        ("net5d",        "5d Move %",   10),
        ("spot",         "Spot ₹",      10),
        ("strike",       "Strike",      10),
        ("option_symbol","Option",      18),
        ("expiry",       "Expiry",      12),
        ("entry",        "Entry ₹",     10),
        ("sl",           "SL ₹",        10),
        ("target1",      "Target 1 ₹",  12),
        ("target2",      "Target 2 ₹",  12),
        ("rr_ratio",     "R:R",          8),
        ("grade",        "Grade",        7),
        ("confidence",   "Conf %",       8),
        ("premium_pct",  "Prem % Spot", 12),
        ("premium_check","Prem Check",  12),
        ("vix",          "VIX",          7),
        ("vol_ratio",    "Vol ×",        8),
        ("at_level",     "At Level",     9),
        ("note",         "Note",        60),
    ],
    "F&O": [
        ("symbol",       "Symbol",      12),
        ("signal",       "Signal",       7),
        ("sector",       "Sector",      14),
        ("setup_type",   "Setup",       18),
        ("status",       "Status",      10),
        ("ltp",          "LTP ₹",       10),
        ("key_level",    "Key Level ₹", 12),
        ("level_type",   "Level Type",  18),
        ("strike",       "Strike",      10),
        ("est_premium",  "Est Prem ₹",  12),
        ("sl_premium",   "SL Prem ₹",   12),
        ("target_premium","T1 Prem ₹",  12),
        ("rr_label",     "R:R",          8),
        ("sl_stock",     "SL Stock ₹",  12),
        ("target_stock", "T1 Stock ₹",  12),
        ("days_to_exp",  "DTE",          7),
        ("expiry_band",  "Expiry Band", 14),
        ("lot_size",     "Lot Size",    10),
        ("cost_per_lot", "Cost/Lot ₹",  12),
        ("grade",        "Grade",        7),
        ("confidence",   "Conf %",       8),
        ("vol_ratio",    "Vol ×",        8),
        ("rs_pct",       "RS %",         9),
        ("reason_summary","Reasons",    35),
        ("note",         "Note",        55),
    ],
    "Numerical Theory": [
        ("symbol",       "Symbol",      12),
        ("direction",    "Direction",   12),
        ("option_type",  "Option",       8),
        ("stock_ltp",    "Stock LTP ₹", 12),
        ("stock_move",   "Move %",       9),
        ("strike",       "Strike",      10),
        ("expiry",       "Expiry",      12),
        ("days_to_exp",  "DTE",          7),
        ("option_ltp",   "Opt LTP ₹",  10),
        ("entry_trigger","Entry Trig ₹",14),
        ("sl",           "SL ₹",        10),
        ("risk",         "Risk ₹",       9),
        ("rr",           "R:R",          8),
        ("iv_regime",    "IV Regime",   12),
        ("iv_note",      "IV Note",     25),
        ("theta_note",   "Theta Note",  25),
        ("confidence",   "Conf %",       8),
        ("pct_from_high","% from High",  12),
        ("entry_note",   "Entry Note",  40),
    ],
    "Big Players": [
        ("sector",       "Sector",      16),
        ("symbol",       "Symbol",      12),
        ("spot",         "Spot ₹",      10),
        ("direction",    "Direction",   12),
        ("confidence",   "Conf %",       8),
        ("move_pct",     "Move %",       9),
        ("chain_strikes","Chain Strikes",14),
        ("extended",     "Extended",    10),
        ("note",         "Note",        50),
    ],
    "Berlin Rules": [
        ("symbol",       "Symbol",      12),
        ("signal",       "Signal",       8),
        ("rule",         "Rule",        10),
        ("rule_desc",    "Rule Description", 38),
        ("timeframe",    "Timeframe",   10),
        ("ltp",          "LTP ₹",       10),
        ("entry",        "Entry ₹",     10),
        ("sl",           "SL ₹",        10),
        ("sl_pct",       "SL %",         8),
        ("target1",      "Target 1 ₹",  12),
        ("target2",      "Target 2 ₹",  12),
        ("rr_ratio",     "R:R",          8),
        ("grade",        "Grade",        7),
        ("confidence",   "Conf %",       8),
        ("hourly_bias",  "Hourly Bias", 12),
        ("ema7_hourly",  "EMA7 Hourly ₹",14),
        ("ema7_15m",     "EMA7 15min ₹",14),
        ("day_high",     "Day High ₹",  12),
        ("day_low",      "Day Low ₹",   12),
        ("week_high",    "Week High ₹", 12),
        ("week_low",     "Week Low ₹",  12),
        ("note",         "Note",        65),
    ],
}


# ─────────────────────────────────────────────────────────────
#  Style helpers
# ─────────────────────────────────────────────────────────────

def _fill(hex_color):
    return PatternFill("solid", fgColor=hex_color)

def _font(bold=False, color="000000", size=10):
    return Font(bold=bold, color=color, size=size, name="Arial")

def _border_thin():
    s = Side(style="thin", color="CCCCCC")
    return Border(left=s, right=s, top=s, bottom=s)

def _center():
    return Alignment(horizontal="center", vertical="center", wrap_text=False)

def _left():
    return Alignment(horizontal="left", vertical="center", wrap_text=True)

def _grade_fill(grade):
    if grade == "A":   return _fill(COL_GREEN_A)
    if grade == "B":   return _fill(COL_AMBER_B)
    return _fill(COL_WHITE)

def _row_fill(grade, row_idx):
    if grade == "A":   return _fill(COL_GREEN_A)
    if grade == "B":   return _fill(COL_AMBER_B)
    return _fill(COL_WHITE if row_idx % 2 == 0 else COL_GRAY)


# ─────────────────────────────────────────────────────────────
#  File path
# ─────────────────────────────────────────────────────────────

def _log_path() -> Path:
    LOG_DIR.mkdir(exist_ok=True)
    date_str = datetime.date.today().isoformat()
    return LOG_DIR / f"TradeEdge_{date_str}.xlsx"


# ─────────────────────────────────────────────────────────────
#  Get or create workbook / sheet
# ─────────────────────────────────────────────────────────────

def _open_workbook() -> openpyxl.Workbook:
    path = _log_path()
    if path.exists():
        return openpyxl.load_workbook(str(path))
    wb = openpyxl.Workbook()
    # Remove default empty sheet
    if "Sheet" in wb.sheetnames:
        del wb["Sheet"]
    return wb


def _get_or_create_sheet(wb, sheet_name):
    if sheet_name in wb.sheetnames:
        return wb[sheet_name]
    ws = wb.create_sheet(sheet_name)
    return ws


def _next_scan_number(ws) -> int:
    """Count existing 'Scan N' header rows to determine next scan number."""
    count = 0
    for row in ws.iter_rows(values_only=True):
        if row and row[0] and str(row[0]).startswith("Scan "):
            count += 1
    return count + 1


# ─────────────────────────────────────────────────────────────
#  Write a single scan block to a sheet
# ─────────────────────────────────────────────────────────────

def _write_scan_block(ws, sheet_name, results, scan_num, scan_dt):
    """
    Appends one scan block to ws:
      - Blank spacer (if not first row)
      - "Scan N — DD-Mon-YYYY  HH:MM:SS" merged header
      - Column headers row
      - Data rows (one per result, colour coded by grade)
    """
    cols = COLUMNS.get(sheet_name, [])
    if not cols:
        return

    n_cols = len(cols)
    start_row = ws.max_row + 1 if ws.max_row and ws.max_row > 1 else 1

    # Add spacer between scan blocks (not before the very first)
    if start_row > 1:
        start_row += 1

    # ── Scan header row ───────────────────────────────────────
    dt_str = scan_dt.strftime("%d-%b-%Y  %H:%M:%S")
    scan_label = f"Scan {scan_num} \u2014 {dt_str}"
    cell = ws.cell(row=start_row, column=1, value=scan_label)
    cell.fill      = _fill(COL_SCAN_HDR)
    cell.font      = _font(bold=True, color=COL_NAVY, size=11)
    cell.alignment = _center()
    cell.border    = _border_thin()
    if n_cols > 1:
        ws.merge_cells(
            start_row=start_row, start_column=1,
            end_row=start_row,   end_column=n_cols
        )
    start_row += 1

    # ── Handle VIX-blocked special case (Index Trend) ─────────
    real_results = [r for r in results if not r.get("vix_blocked")]
    blocked      = [r for r in results if r.get("vix_blocked")]

    if blocked:
        b = blocked[0]
        msg = f"⛔ VIX {b.get('vix','?')} — {b.get('message','Premiums too high')}"
        cell = ws.cell(row=start_row, column=1, value=msg)
        cell.fill      = _fill(COL_VIXBLK)
        cell.font      = _font(bold=True, color="DC2626", size=10)
        cell.alignment = _left()
        cell.border    = _border_thin()
        if n_cols > 1:
            ws.merge_cells(
                start_row=start_row, start_column=1,
                end_row=start_row,   end_column=n_cols
            )
        start_row += 1

    if not real_results:
        # No tradeable results — write "No setups" row
        cell = ws.cell(row=start_row, column=1, value="No setups found in this scan.")
        cell.fill      = _fill(COL_WHITE)
        cell.font      = _font(color="888888", size=10)
        cell.alignment = _left()
        if n_cols > 1:
            ws.merge_cells(
                start_row=start_row, start_column=1,
                end_row=start_row,   end_column=n_cols
            )
        return

    # ── Column headers ─────────────────────────────────────────
    for ci, (_, header, _) in enumerate(cols, start=1):
        cell = ws.cell(row=start_row, column=ci, value=header)
        cell.fill      = _fill(COL_COL_HDR)
        cell.font      = _font(bold=True, color="FFFFFF", size=10)
        cell.alignment = _center()
        cell.border    = _border_thin()
    start_row += 1

    # ── Set column widths (once, idempotent) ──────────────────
    for ci, (_, _, width) in enumerate(cols, start=1):
        col_letter = get_column_letter(ci)
        current = ws.column_dimensions[col_letter].width
        if current < width:
            ws.column_dimensions[col_letter].width = width

    # ── Data rows ──────────────────────────────────────────────
    for ri, result in enumerate(real_results):
        grade = result.get("grade", "")
        row_fill = _row_fill(grade, ri)

        for ci, (key, _, _) in enumerate(cols, start=1):
            raw = result.get(key, "")

            # Format value
            if raw is None:
                val = ""
            elif isinstance(raw, bool):
                val = "Yes" if raw else "No"
            elif isinstance(raw, float):
                val = round(raw, 2)
            elif isinstance(raw, list):
                val = ", ".join(str(x) for x in raw[:5])
            else:
                val = raw

            cell = ws.cell(row=start_row, column=ci, value=val)
            cell.fill      = row_fill
            cell.font      = _font(bold=(key == "grade"), size=10,
                                   color="1B3A6B" if key == "symbol" else "000000")
            cell.alignment = _left() if key in ("note","reason_summary","entry_note","logic") else _center()
            cell.border    = _border_thin()

        start_row += 1

    # Freeze top rows (scan header + col header) on first write
    if ws.freeze_panes is None:
        # Row 1 = scan header, row 2 = col headers → freeze at row 3
        ws.freeze_panes = "A3"


# ─────────────────────────────────────────────────────────────
#  Big Player special handler (nested structure)
# ─────────────────────────────────────────────────────────────

def _flatten_bigplayer(bp_data) -> list:
    """
    bigplayer_results is a dict with 'results' key containing a list of stocks.
    Flatten into a list of dicts for logging.
    """
    if not bp_data:
        return []
    if isinstance(bp_data, dict) and "results" in bp_data:
        return bp_data.get("results", [])
    if isinstance(bp_data, list):
        return bp_data
    # Sector-keyed dict
    rows = []
    for sector, agg in bp_data.items():
        if isinstance(agg, dict) and "stocks" in agg:
            for s in agg["stocks"]:
                rows.append({**s, "sector": sector})
    return rows


# ─────────────────────────────────────────────────────────────
#  Public API
# ─────────────────────────────────────────────────────────────

def log_scan_results(scan_type: str, state: dict, log_fn=None):
    """
    Main entry point. Called by master_scanner after each scan completes.

    Args:
        scan_type: "intraday" | "btst" | "swing" | "hcswing" | "fno" |
                   "numerical" | "indextrend" | "bigplayer" | "both"
        state:     The full STATE dict (reads result lists from it)
        log_fn:    Optional log function for console feedback
    """
    if log_fn is None:
        log_fn = print

    scan_dt = datetime.datetime.now()

    # Determine which scan types to log
    if scan_type == "both":
        to_log = list(SHEET_NAMES.keys())
    else:
        to_log = [scan_type] if scan_type in SHEET_NAMES else []

    if not to_log:
        log_fn(f"  ⚠️  trade_logger: unknown scan type '{scan_type}'")
        return

    try:
        wb = _open_workbook()
        logged_sheets = []

        for stype in to_log:
            sheet_name = SHEET_NAMES[stype]

            # Get results from STATE
            state_key = {v: k for k, v in SHEET_NAMES.items()}.get(stype)
            if stype == "intraday":  results = state.get("intraday_results",  [])
            elif stype == "btst":    results = state.get("btst_results",       [])
            elif stype == "swing":   results = state.get("swing_results",      [])
            elif stype == "hcswing": results = state.get("hc_swing_results",   [])
            elif stype == "indextrend": results = state.get("indextrend_results", [])
            elif stype == "fno":     results = state.get("fno_results",        [])
            elif stype == "numerical": results = state.get("numerical_results",[])
            elif stype == "bigplayer":
                results = _flatten_bigplayer(state.get("bigplayer_results", {}))
            elif stype == "berlin":
                results = state.get("berlin_results", [])
            else:
                results = []

            # Skip empty sheets when running "both"
            if scan_type == "both" and not results:
                continue

            ws = _get_or_create_sheet(wb, sheet_name)
            scan_num = _next_scan_number(ws)
            _write_scan_block(ws, sheet_name, results, scan_num, scan_dt)
            logged_sheets.append(f"{sheet_name}({len([r for r in results if not r.get('vix_blocked')])})")

        # Reorder sheets: match SHEET_NAMES order
        sheet_order = list(SHEET_NAMES.values())
        # Put any extra sheets at the end
        existing = [s for s in sheet_order if s in wb.sheetnames]
        extras   = [s for s in wb.sheetnames if s not in sheet_order]
        for i, name in enumerate(existing + extras):
            if name in wb.sheetnames:
                wb.move_sheet(name, offset=i - wb.sheetnames.index(name))

        wb.save(str(_log_path()))
        log_fn(f"  📋 Trade log saved → {_log_path().name} | "
               f"Sheets updated: {', '.join(logged_sheets) if logged_sheets else 'none'}")

    except Exception as e:
        import traceback
        log_fn(f"  ❌ Trade logger error: {e}")
        log_fn(traceback.format_exc()[-400:])


def get_log_path() -> str:
    """Return today's log file path (for API response)."""
    return str(_log_path())


def list_log_files() -> list:
    """Return all log files sorted newest-first."""
    LOG_DIR.mkdir(exist_ok=True)
    files = sorted(LOG_DIR.glob("TradeEdge_*.xlsx"), reverse=True)
    return [{"name": f.name, "path": str(f), "size_kb": round(f.stat().st_size / 1024, 1)}
            for f in files]