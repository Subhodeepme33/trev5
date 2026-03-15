"""
TradeEdge Pro v3 — Flask App
"""
import json, os, datetime, threading, urllib.request
from pathlib import Path
from flask import Flask, render_template, jsonify, request

app = Flask(__name__)
app.secret_key = os.urandom(24)

STATE = {
    "kite": None, "authenticated": False,
    "scan_running": False, "scan_cancel": False,
    "scan_progress": 0, "scan_status": "",
    "scan_log": [],
    "intraday_results": [], "btst_results": [],
    "swing_results": [], "fno_results": [], "hc_swing_results": [], "indextrend_results": [], "berlin_results": {},
    "numerical_results": [], "market_overview": {}, "adjustment_results": {},
    "bigplayer_results": {},
    "last_scan": None, "vix": None,
    "vix_regime": {}, "nifty_dir": "sideways",
}

SESSION_FILE = Path("session.json")
CONFIG_FILE  = Path("config.json")


def load_config():
    if CONFIG_FILE.exists():
        return json.loads(CONFIG_FILE.read_text())
    return {
        "api_key": "", "api_secret": "", "claude_api_key": "",
        "capital": 100000, "max_risk": 0.02,
        "swing_watchlist": [
            "RELIANCE","TCS","INFY","HDFCBANK","ICICIBANK","BAJFINANCE",
            "SBIN","TATAMOTORS","AXISBANK","WIPRO","SUNPHARMA","ADANIENT",
            "MARUTI","TITAN","DMART","ZOMATO","ADANIPORTS","COALINDIA",
            "NTPC","HCLTECH","TECHM","PERSISTENT","ANGELONE","CDSL"
        ],
        "btst_watchlist": [
            # Nifty 50
            "RELIANCE","TCS","HDFCBANK","ICICIBANK","INFY","HINDUNILVR","ITC","SBIN",
            "BHARTIARTL","BAJFINANCE","LT","KOTAKBANK","AXISBANK","ASIANPAINT","MARUTI",
            "TITAN","SUNPHARMA","NESTLEIND","ULTRACEMCO","WIPRO","HCLTECH","TECHM",
            "POWERGRID","NTPC","ONGC","COALINDIA","TATAMOTORS","ADANIENT","ADANIPORTS",
            "BAJAJFINSV","M&M","JSWSTEEL","TATASTEEL","GRASIM","CIPLA","DRREDDY",
            "DIVISLAB","APOLLOHOSP","EICHERMOT","HEROMOTOCO","BAJAJ-AUTO","BRITANNIA",
            "TATACONSUM","INDUSINDBK","BPCL","HDFCLIFE","SBILIFE","HINDALCO","VEDL",
            # Nifty Next 50 / Midcap 150 liquid names
            "SIEMENS","HAVELLS","PIDILITIND","BERGEPAINT","MARICO","DABUR",
            "GODREJCP","COLPAL","MCDOWELL-N","TRENT","NAUKRI","ZOMATO","PAYTM",
            "DMART","NYKAA","POLICYBZR","IRCTC","IRFC","RVNL","BEL","HAL","BHEL",
            "CONCOR","RECLTD","PFC","CANBK","BANKBARODA","FEDERALBNK","IDFCFIRSTB",
            "RBLBANK","BANDHANBNK","AUBANK","MUTHOOTFIN","CHOLAFIN","BAJAJHFL",
            "SHRIRAMFIN","M&MFIN","ABCAPITAL","HDFCAMC","ICICIGI","NIACL","STARHEALTH",
            "AUROPHARMA","LUPIN","TORNTPHARM","BIOCON","LAURUSLABS","GLENMARK",
            "ZYDUSLIFE","IPCA","ALKEM","ABBOTINDIA","PFIZER","GLAXO","SANOFI",
            "TATACHEM","UPL","COROMANDEL","PIIND","CHAMBLFERT","DEEPAKFERT",
            "HINDZINC","NATIONALUM","NMDC","SAIL","JSWENERGY","TATAPOWER",
            "ADANIGREEN","ADANIPOWER","CESC","TORNTPOWER","NTPCGREEN",
            "PERSISTENT","LTIM","MPHASIS","COFORGE","OFSS","KPITTECH","LTTS",
            "TATAELXSI","HEXAWARE","CYIENT","ZENSAR","RATEGAIN","NEWGEN",
            "ASTRAL","SUPREMEIND","CERA","KAJARIA","GRINDWELL","CUMMINSIND",
            "THERMAX","ABB","VOLTAS","BLUESTARCO","WHIRLPOOL","CROMPTON","HAVELLS",
            "PAGEIND","RAYMOND","KALYANKJIL","TITAN","SENCO","PCJEWELLER",
            "VMART","TRENT","SHOPERSTOP","ABFRL","MANYAVAR","VEDANT",
            "CGPOWER","SOLARINDS","BDL","MAZDOCK","COCHINSHIP","GRSE",
            "APOLLOTYRE","BALKRISIND","CEATLTD","MRF","MOTHERSON","BORORENEW",
            "BHARATFORG","KALYANIFRG","SUNDRMFAST","ENDURANCE","MINDAIND",
            "MCX","CDSL","BSE","ANGELONE","IIFL","MOTILALOFS","360ONE",
            "PGHH","HONAUT","BOSCHLTD","MBOTICS","TIMKEN","SKFINDIA",
            "JUBLFOOD","DEVYANI","WESTLIFE","SAPPHIRE","BARBEQUE",
            "OBEROIRLTY","DLF","GODREJPROP","PRESTIGE","BRIGADE","MAHLIFE",
            "CLEAN","LALPATHLAB","METROPOLIS","KIMS","MAXHEALTH","FORTIS",
        ],
        "fno_watchlist": [
            "NIFTY","BANKNIFTY","RELIANCE","TCS","INFY","HDFCBANK",
            "ICICIBANK","BAJFINANCE","SBIN","TATAMOTORS","AXISBANK",
            "WIPRO","SUNPHARMA","ADANIENT","MARUTI","ADANIPORTS",
            "TECHM","HCLTECH","TITAN","ZOMATO","DMART"
        ]
    }

def save_config(cfg): CONFIG_FILE.write_text(json.dumps(cfg, indent=2))

def is_market_open():
    now = datetime.datetime.now()
    return now.replace(hour=9,minute=15,second=0) <= now <= now.replace(hour=15,minute=30,second=0) and now.weekday() < 5

def try_restore_session(api_key, api_secret):
    try:
        from kiteconnect import KiteConnect
        if SESSION_FILE.exists():
            d = json.loads(SESSION_FILE.read_text())
            if d.get("date") == datetime.date.today().isoformat():
                kite = KiteConnect(api_key=api_key)
                kite.set_access_token(d["access_token"])
                kite.profile()
                STATE["kite"] = kite; STATE["authenticated"] = True
                return True
    except: pass
    return False

def complete_login(api_key, api_secret, request_token):
    try:
        from kiteconnect import KiteConnect
        kite = KiteConnect(api_key=api_key)
        data = kite.generate_session(request_token, api_secret=api_secret)
        kite.set_access_token(data["access_token"])
        SESSION_FILE.write_text(json.dumps({
            "access_token": data["access_token"],
            "date": datetime.date.today().isoformat()
        }))
        STATE["kite"] = kite; STATE["authenticated"] = True
        return {"success": True}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.route("/")
def index():
    cfg = load_config()
    if not STATE["authenticated"] and cfg.get("api_key"):
        try_restore_session(cfg["api_key"], cfg["api_secret"])
    return render_template("index.html")

@app.route("/callback")
def callback():
    return render_template("callback.html", token=request.args.get("request_token",""))

@app.route("/api/config", methods=["GET","POST"])
def api_config():
    if request.method == "POST":
        cfg = request.json; save_config(cfg)
        if cfg.get("api_key"): try_restore_session(cfg["api_key"], cfg["api_secret"])
        return jsonify({"success": True})
    return jsonify(load_config())

@app.route("/api/login_url")
def api_login_url():
    cfg = load_config()
    if not cfg.get("api_key"): return jsonify({"error":"API key not set"}), 400
    try:
        from kiteconnect import KiteConnect
        return jsonify({"url": KiteConnect(api_key=cfg["api_key"]).login_url()})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/complete_login", methods=["POST"])
def api_complete_login():
    cfg = load_config()
    return jsonify(complete_login(cfg["api_key"], cfg["api_secret"],
                                  request.json.get("request_token","")))

@app.route("/api/auth_status")
def api_auth_status():
    return jsonify({"authenticated": STATE["authenticated"], "last_scan": STATE["last_scan"]})

@app.route("/api/market")
def api_market():
    if not STATE["authenticated"]: return jsonify({"error":"Not authenticated"}), 401
    kite = STATE["kite"]
    try:
        # quote() returns last_price + ohlc.close (prev close) + change% in one call
        # Most reliable for indices including INDIA VIX
        quote_data = kite.quote(["NSE:NIFTY 50", "NSE:NIFTY BANK", "NSE:INDIA VIX"])

        def parse(sym):
            q    = quote_data.get(sym, {})
            ltp  = q.get("last_price", 0)
            prev = q.get("ohlc", {}).get("close", 0)
            chg  = q.get("change", round((ltp - prev) / prev * 100, 2) if prev else 0)
            return {"ltp": ltp, "change": round(float(chg), 2), "prev": prev}

        vix_val = parse("NSE:INDIA VIX")["ltp"]
        from strategies.accuracy_engine import get_vix_regime
        STATE["vix"] = vix_val
        STATE["vix_regime"] = get_vix_regime(vix_val)
        return jsonify({
            "nifty":     parse("NSE:NIFTY 50"),
            "banknifty": parse("NSE:NIFTY BANK"),
            "vix":       parse("NSE:INDIA VIX"),
            "vix_regime": STATE["vix_regime"],
            "market_open": is_market_open(),
            "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
        })
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route("/api/scan/start", methods=["POST"])
def api_scan_start():
    if not STATE["authenticated"]: return jsonify({"error":"Not authenticated"}), 401
    if STATE["scan_running"]:      return jsonify({"error":"Scan already running"}), 400
    scan_type = request.json.get("type", "both")
    STATE["scan_cancel"] = False
    # Only reset the segment being scanned (don't wipe other segments)
    seg_map = {
        "intraday": ["intraday_results"],
        "btst":     ["btst_results"],
        "swing":    ["swing_results"],
        "hcswing":  ["hc_swing_results"],
        "fno":      ["fno_results"],
        "numerical":["numerical_results"],
        "bigplayer":["bigplayer_results"],
        "overview": ["market_overview"],
        "indextrend": ["indextrend_results"],
        "berlin":     ["berlin_results"],
        "both":     ["intraday_results","btst_results","swing_results","hc_swing_results","fno_results","numerical_results","indextrend_results","berlin_results","market_overview"],
    }
    for key in seg_map.get(scan_type, []):
        STATE[key] = [] if isinstance(STATE.get(key), list) else {}
    STATE["scan_log"] = []
    cfg = load_config()
    from scanners.master_scanner import run_full_scan
    threading.Thread(target=run_full_scan, args=(STATE["kite"], scan_type, cfg, STATE), daemon=True).start()
    return jsonify({"success": True})

@app.route("/api/scan/cancel", methods=["POST"])
def api_scan_cancel():
    if STATE["scan_running"]:
        STATE["scan_cancel"] = True
        STATE["scan_status"] = "⛔ Cancelling..."
        return jsonify({"success": True})
    return jsonify({"error": "No scan running"}), 400

@app.route("/api/scan/status")
def api_scan_status():
    return jsonify({
        "running":  STATE["scan_running"],
        "progress": STATE["scan_progress"],
        "status":   STATE["scan_status"],
        "log":      STATE["scan_log"][-50:],
    })

@app.route("/api/cache/stats")
def api_cache_stats():
    from core.cache import stats
    return jsonify(stats())

@app.route("/api/cache/clear", methods=["POST"])
def api_cache_clear():
    from core.cache import invalidate
    invalidate()
    return jsonify({"cleared": True})

@app.route("/api/results")
def api_results():
    return jsonify({
        "intraday":   STATE["intraday_results"],
        "btst":       STATE["btst_results"],
        "swing":      STATE["swing_results"],
            "hcswing":    STATE["hc_swing_results"],
        "indextrend": STATE["indextrend_results"],
        "berlin":     STATE["berlin_results"],
        "fno":        STATE["fno_results"],
        "numerical":  STATE["numerical_results"],
        "bigplayer":  STATE.get("bigplayer_results", {}),
        "overview":   STATE["market_overview"],
        "last_scan":  STATE["last_scan"],
        "vix":        STATE.get("vix"),
        "vix_regime": STATE.get("vix_regime", {}),
        "nifty_dir":  STATE.get("nifty_dir", "sideways"),
    })

@app.route("/api/bigplayer")
def api_bigplayer():
    if not STATE["authenticated"]: return jsonify({"error":"Not authenticated"}), 401
    cached = STATE.get("bigplayer_results", {})
    if cached and isinstance(cached, dict) and cached.get("results"):
        return jsonify(cached)
    cfg = load_config()
    from scanners.bigplayer_scanner import scan_bigplayer_positions
    try:
        results = scan_bigplayer_positions(STATE["kite"], cfg.get("fno_watchlist", []), lambda m: None)
        STATE["bigplayer_results"] = results
        return jsonify(results)
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route("/api/smc")
def api_smc():
    if not STATE["authenticated"]: return jsonify({"error":"Not authenticated"}), 401
    symbol = request.args.get("symbol", "NIFTY")
    kite   = STATE["kite"]
    try:
        from core.kite_core import get_historical
        from strategies.smc_enhanced import smc_analysis_enhanced, INDEX_CONFIG

        cfg = INDEX_CONFIG.get(symbol, INDEX_CONFIG["NIFTY"])
        kite_sym = cfg["kite_sym"]
        exchange = cfg["exchange"]

        # Correct exchange-aware LTP key
        ltp_key = f"{exchange}:{kite_sym}"
        spot_d  = kite.ltp([ltp_key])
        spot    = spot_d.get(ltp_key, {}).get("last_price", 0)
        if spot <= 0:
            return jsonify({"error": f"Could not fetch spot for {symbol} ({ltp_key})"})

        c15  = get_historical(kite, kite_sym, days=5,   interval="15minute", exchange=exchange)
        chr_ = get_historical(kite, kite_sym, days=30,  interval="60minute", exchange=exchange)
        cday = get_historical(kite, kite_sym, days=180, interval="day",      exchange=exchange)

        result = smc_analysis_enhanced(symbol, c15, chr_, cday, spot)
        result["label"] = cfg["label"]
        return jsonify(result)
    except Exception as e:
        import traceback
        return jsonify({"error": str(e), "trace": traceback.format_exc()})

@app.route("/api/overview")
def api_overview():
    if not STATE["authenticated"]: return jsonify({"error":"Not authenticated"}), 401
    # Return cached overview or trigger a fresh one
    ov = STATE.get("market_overview", {})
    if ov:
        return jsonify(ov)
    # Quick fresh fetch
    try:
        cfg = load_config()
        all_sym = cfg.get("swing_watchlist",[]) + cfg.get("fno_watchlist",[])
        from strategies.numerical_theory import get_market_overview
        ov = get_market_overview(STATE["kite"], list(set(all_sym)))
        STATE["market_overview"] = ov
        return jsonify(ov)
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route("/api/adjustment")
def api_adjustment():
    if not STATE["authenticated"]: return jsonify({"error": "Not authenticated"}), 401
    # Return cached if available and fresh (within 60s)
    cached = STATE.get("adjustment_results", {})
    import time
    if cached and (time.time() - cached.get("_ts", 0)) < 60:
        return jsonify(cached)
    try:
        from strategies.adjustment_theory import scan_adjustment_theory
        log_buf = []
        result = scan_adjustment_theory(STATE["kite"], lambda m: log_buf.append(m))
        result["_ts"] = time.time()
        result["log"] = log_buf
        STATE["adjustment_results"] = result
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e), "signals": [], "straddle_data": {}, "market_context": {}})

@app.route("/api/adjustment/refresh", methods=["POST"])
def api_adjustment_refresh():
    """Force-clear cache and re-scan."""
    if not STATE["authenticated"]: return jsonify({"error": "Not authenticated"}), 401
    STATE["adjustment_results"] = {}
    return api_adjustment()

@app.route("/api/ai_ask", methods=["POST"])
def api_ai_ask():
    q   = request.json.get("question","")
    cfg = load_config(); key = cfg.get("claude_api_key","")
    if not key or "your_" in key:
        return jsonify({"answer":"Add Claude API key in Settings."})
    vix  = STATE.get("vix", 15)
    vixr = STATE.get("vix_regime",{}).get("regime","normal")
    nd   = STATE.get("nifty_dir","sideways")
    system = f"""You are an expert Indian stock market analyst specializing in NSE/BSE.
Current market context: VIX={vix:.1f} ({vixr}), Nifty trend={nd}.
You understand SMC (Smart Money Concepts), intraday ORB, VWAP, Numerical Theory options scanning.
Give direct, actionable 120-150 word answers. Reference current VIX/market context."""
    try:
        payload = json.dumps({"model":"claude-sonnet-4-20250514","max_tokens":400,
            "system":system,"messages":[{"role":"user","content":q}]}).encode()
        req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=payload,
            headers={"Content-Type":"application/json","x-api-key":key,"anthropic-version":"2023-06-01"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            return jsonify({"answer": json.loads(resp.read())["content"][0]["text"]})
    except Exception as e:
        return jsonify({"answer": f"Error: {e}"})


# ── Top Stocks for Today ─────────────────────────────────────────────

@app.route("/api/top_stocks")
def api_top_stocks():
    if not STATE["authenticated"]:
        return jsonify({"error": "Not authenticated", "stocks": []}), 401
    cfg = load_config()
    watchlist = cfg.get("swing_watchlist", [])
    log_buf = []
    if not watchlist:
        return jsonify({
            "error": "swing_watchlist is empty — add stocks in Settings",
            "stocks": [], "log": [],
            "index_direction": "sideways", "index_strength": 0,
            "index_note": "No watchlist configured",
            "generated_at": datetime.datetime.now().strftime("%H:%M:%S"),
            "watchlist_count": 0,
        })
    try:
        from strategies.top_stocks import get_top_stocks_today
        result = get_top_stocks_today(STATE["kite"], watchlist,
                                      log_fn=lambda m: log_buf.append(m))
        result["log"] = log_buf
        result["watchlist_count"] = len(watchlist)
        return jsonify(result)
    except Exception as e:
        import traceback
        tb = traceback.format_exc()
        log_buf.append(f"EXCEPTION: {e}")
        log_buf.append(tb[-500:])
        return jsonify({"error": str(e), "stocks": [], "log": log_buf,
                        "index_direction": "sideways", "index_strength": 0,
                        "index_note": str(e), "watchlist_count": len(watchlist),
                        "generated_at": datetime.datetime.now().strftime("%H:%M:%S")})


# ── Trade Log routes ────────────────────────────────────────────────

@app.route("/api/log/list")
def api_log_list():
    from core.trade_logger import list_log_files
    return jsonify({"files": list_log_files()})

@app.route("/api/log/download")
def api_log_download():
    from flask import send_file
    from core.trade_logger import get_log_path
    path = Path(get_log_path())
    if not path.exists():
        return jsonify({"error": "No log file for today yet. Run a scan first."}), 404
    return send_file(str(path), as_attachment=True,
                     download_name=path.name,
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

@app.route("/api/log/download/<filename>")
def api_log_download_named(filename):
    from flask import send_file
    from core.trade_logger import LOG_DIR
    path = Path("logs") / filename
    if not path.exists() or not filename.startswith("TradeEdge_"):
        return jsonify({"error": "File not found"}), 404
    return send_file(str(path), as_attachment=True,
                     download_name=filename,
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ── DB Sync routes (swing only) ───────────────────────────────────

@app.route("/api/sync/status")
def api_sync_status():
    from core.sync import sync_status
    return jsonify(sync_status())

@app.route("/api/sync/start", methods=["POST"])
def api_sync_start():
    if not STATE["authenticated"]:
        return jsonify({"error": "Not authenticated"}), 401
    force = request.json.get("force", False) if request.is_json else False
    cfg   = load_config()
    syms  = list(set(cfg.get("swing_watchlist", []) + cfg.get("fno_watchlist", [])))
    from core.sync import run_sync
    threading.Thread(
        target=run_sync,
        args=(STATE["kite"], syms),
        kwargs={"force": force},
        daemon=True, name="manual_sync"
    ).start()
    return jsonify({"started": True, "symbols": len(syms), "force": force})


# ── Init DB on startup ────────────────────────────────────────────

def _init_db():
    try:
        from core.db import init_db
        init_db()
        print("  ✅ SQLite DB ready")
    except Exception as e:
        print(f"  ⚠️  DB init error: {e}")

_init_db()


if __name__ == "__main__":
    print("\n" + "="*55)
    print("  ⬡  TradeEdge Pro v3 — Full Strategy Suite")
    print("  Open: http://localhost:5000")
    print("="*55 + "\n")
    app.run(debug=False, host="0.0.0.0", port=5000)