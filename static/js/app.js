/* ═══════════════════════════════════════════════
   TradeEdge Pro — Frontend JS
   ═══════════════════════════════════════════════ */

let isAuth = false, scanPoll = null, lastScanType = 'both';
let R = { intraday:[], btst:[], swing:[], fno:[], numerical:[], bigplayer:[], overview:{}, indextrend:[], berlin:{} };

const TITLES = {
  dashboard:'Dashboard', overview:'Market Overview', scan:'Run Scan',
  intraday:'Intraday Signals', btst:'BTST Setups', swing:'Swing Trades',
  fno:'Stock Options', numerical:'Numerical Theory', bigplayer:'Big Players',
  smc:'SMC Analysis', adjustment:'Adjustment Theory', ai:'AI Analyst', settings:'Settings',
  indextrend:'Index Trend Options',
  berlin:'Berlin Rules'
};

/* ── Boot ─────────────────────────────────────── */
async function init() {
  await checkAuth();
  await loadSettings();
  if (isAuth) {
    refreshMarket();
    setInterval(refreshMarket, 15000);
    loadResults();
    loadTopStocks();
  }
}

/* ── Nav ──────────────────────────────────────── */
function nav(id) {
  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.nav-item').forEach(n => n.classList.remove('active'));
  const pg = document.getElementById('page-' + id);
  if (pg) pg.classList.add('active');
  document.querySelectorAll('[data-page="' + id + '"]').forEach(n => n.classList.add('active'));
  set('topTitle', TITLES[id] || id);
  if (id === 'smc' && isAuth) loadSMC();
  if (id === 'dashboard' && isAuth) loadTopStocks();
  if (id === 'overview' && isAuth && !R.overview?.gainers) loadOverview();
  if (id === 'adjustment') { startAdjCountdown(); if (isAuth) loadAdjustment(false); }
  if (id === 'swing') initSwingSyncStatus();
  if (id === 'hcswing') filterHC(_hcFilter);
  if (id === 'indextrend') filterIT(_itFilter);
  if (id === 'berlin') renderBerlinPage();
  if (id === 'settings') loadLogList();
}

/* ── Helpers ──────────────────────────────────── */
const el  = id => document.getElementById(id);
const set = (id, txt) => { const e = el(id); if (e) e.textContent = txt; };
const htm = (id, h) => { const e = el(id); if (e) e.innerHTML = h; };
const show = (id, v) => { const e = el(id); if (e) e.style.display = v ? 'block' : 'none'; };
const fmt  = n => n != null ? Number(n).toLocaleString('en-IN', { maximumFractionDigits: 2 }) : '—';
const pct  = n => n != null ? (n >= 0 ? '+' : '') + Number(n).toFixed(2) + '%' : '—';
const confColor = c => c >= 80 ? 'var(--green)' : c >= 65 ? 'var(--yellow)' : 'var(--text3)';
const EMP  = (icon, msg) => `<div class="empty"><div class="empty-icon">${icon}</div><p>${msg}</p></div>`;

/* ── Auth ─────────────────────────────────────── */
async function checkAuth() {
  const r = await fetch('/api/auth_status').then(r => r.json()).catch(() => ({}));
  isAuth = r.authenticated || false;
  updateAuthUI();
  if (r.last_scan) set('dLastScan', r.last_scan);
}

function updateAuthUI() {
  const b = el('sidebarAuth'), d = el('authDot'), l = el('authLabel');
  if (!b) return;
  if (isAuth) {
    b.className = 'auth-badge connected';
    d.className = 'dot green';
    l.textContent = 'Connected';
    show('loginPrompt', false);
    show('dashContent', true);
  } else {
    b.className = 'auth-badge disconnected';
    d.className = 'dot red';
    l.textContent = 'Not connected';
    show('loginPrompt', true);
    show('dashContent', false);
  }
}

async function startLogin() {
  const r = await fetch('/api/login_url').then(r => r.json()).catch(e => ({ error: e.message }));
  if (r.error) { toast('❌ ' + r.error, 'red'); return; }
  window.open(r.url, '_blank');
  toast('🔐 Zerodha opened — return after login', 'yellow');
  const p = setInterval(async () => {
    await checkAuth();
    if (isAuth) {
      clearInterval(p);
      toast('✅ Connected!', 'green');
      refreshMarket();
      loadResults();
    }
  }, 2500);
  setTimeout(() => clearInterval(p), 120000);
}

/* ── Market data ──────────────────────────────── */
async function refreshMarket() {
  if (!isAuth) return;
  try {
    const d = await fetch('/api/market').then(r => r.json());
    if (d.error) return;

    const niftyChg = d.nifty?.change || 0;
    const bnChg    = d.banknifty?.change || 0;
    const vixVal   = d.vix?.ltp || 0;
    const vr       = d.vix_regime || {};

    // Dashboard cards
    set('dNifty', fmt(d.nifty?.ltp));
    htm('dNiftyC', `<span class="${niftyChg >= 0 ? 'up' : 'down'}">${pct(niftyChg)}</span>`);
    set('dBn', fmt(d.banknifty?.ltp));
    htm('dBnC', `<span class="${bnChg >= 0 ? 'up' : 'down'}">${pct(bnChg)}</span>`);
    set('dVix', fmt(vixVal));
    htm('dVixNote', `<span style="color:${vr.color === 'green' ? 'var(--green)' : vr.color === 'red' ? 'var(--red)' : 'var(--yellow)'}">${(vr.regime || '').toUpperCase()}</span>`);

    // Topbar pills
    htm('mktPills', `
      <div class="market-pill"><span style="color:var(--text3);font-size:10.5px">NIFTY</span><span class="val">${fmt(d.nifty?.ltp)}</span><span class="${niftyChg >= 0 ? 'up' : 'down'}">${pct(niftyChg)}</span></div>
      <div class="market-pill"><span style="color:var(--text3);font-size:10.5px">BNFTY</span><span class="val">${fmt(d.banknifty?.ltp)}</span><span class="${bnChg >= 0 ? 'up' : 'down'}">${pct(bnChg)}</span></div>
      <div class="market-pill"><span style="color:var(--text3);font-size:10.5px">VIX</span><span class="val">${fmt(vixVal)}</span><span style="color:${vr.color === 'green' ? 'var(--green)' : vr.color === 'red' ? 'var(--red)' : 'var(--yellow)'}">${(vr.regime || '').toUpperCase()}</span></div>`);

    // Market status
    const mktDot = el('mktDot');
    if (mktDot) mktDot.className = 'mkt-dot ' + (d.market_open ? 'open' : 'closed');
    set('mktLbl', d.market_open ? 'Market Open' : 'Market Closed');

    // VIX banner
    const banner = el('vixBanner');
    if (banner && vr.regime) {
      banner.className = `vix-banner show ${vr.color || 'yellow'}`;
      banner.innerHTML = `⚡ India VIX ${fmt(vixVal)} — ${vr.note || ''}`;
    }
  } catch (e) { console.warn('Market refresh:', e); }
}

/* ── Scan ─────────────────────────────────────── */
const SCAN_BTNS = ['btnAll','btnIntra','btnBtst','btnSwing','btnHC','btnIT','btnBerlin','btnFno','btnNum','btnBp'];

async function startScan(type) {
  lastScanType = type;
  if (!isAuth) { toast('Login to Zerodha first', 'red'); nav('settings'); return; }
  const r = await fetch('/api/scan/start', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ type })
  }).then(r => r.json()).catch(e => ({ error: e.message }));
  if (r.error) { toast('❌ ' + r.error, 'red'); return; }

  // Reset scan UI
  htm('scanLog', '');
  const pf = el('pFill'); if (pf) pf.style.width = '0%';
  set('pPct', '0%');
  set('pStatus', 'Starting...');
  show('scanResults', false);
  show('btnCancel', true);
  SCAN_BTNS.forEach(id => { const e = el(id); if (e) e.disabled = true; });

  nav('scan');
  toast('Scan started!', 'green');
  if (scanPoll) clearInterval(scanPoll);
  scanPoll = setInterval(pollScan, 1500);
}

async function cancelScan() {
  await fetch('/api/scan/cancel', { method: 'POST' }).catch(() => {});
  toast('Cancelling scan...', 'yellow');
}

async function pollScan() {
  try {
    const d = await fetch('/api/scan/status').then(r => r.json());
    const pf = el('pFill'); if (pf) pf.style.width = (d.progress || 0) + '%';
    set('pPct', (d.progress || 0) + '%');
    set('pStatus', d.status || 'Scanning...');

    const logEl = el('scanLog');
    if (logEl && d.log) {
      logEl.innerHTML = d.log.map(l => {
        if (l.includes('✅')) return `<div class="log-ok">${l}</div>`;
        if (l.includes('❌')) return `<div class="log-err">${l}</div>`;
        if (/^[📊⚡🌙📈🎯🚀🔢🏦🧠]/.test(l)) return `<div class="log-h">${l}</div>`;
        return `<div>${l}</div>`;
      }).join('');
      logEl.scrollTop = logEl.scrollHeight;
    }

    if (!d.running) {
      clearInterval(scanPoll);
      SCAN_BTNS.forEach(id => { const e = el(id); if (e) e.disabled = false; });
      show('btnCancel', false);
      await loadResults();
      renderScanSummary();
      show('scanResults', true);
      const msg = d.status?.includes('Cancelled') ? 'Scan cancelled' : '✅ Scan complete!';
      toast(msg, d.status?.includes('Cancelled') ? 'yellow' : 'green');
    }
  } catch (e) {}
}

/* ── Load results ─────────────────────────────── */
async function loadResults() {
  try {
    const d = await fetch('/api/results').then(r => r.json());
    R = { ...R, ...d };
    if (d.last_scan) set('dLastScan', d.last_scan);

    const segs = ['intraday','btst','swing','hcswing','fno','numerical','indextrend','berlin'];
    const tot  = segs.reduce((a, k) => a + (d[k] || []).length, 0)
                 + (d.bigplayer?.results?.length || 0);
    set('dScanSum', tot > 0 ? `${tot} total setups found` : 'Run a scan to begin');

    segs.forEach(k => {
      const e = el('nb-' + k); if (e) e.textContent = (d[k] || []).length;
    });
    const bpNb = el('nb-bigplayer');
    if (bpNb) bpNb.textContent = d.bigplayer?.results?.length || 0;

    renderAll();
    if (d.overview?.gainers) renderOverview(d.overview);
    // Ensure dashboard content is visible after results load
    if (isAuth) { show('loginPrompt', false); show('dashContent', true); }
  } catch (e) { console.warn('loadResults:', e); }
}

function renderAll() {
  htm('intradayCards', R.intraday?.length ? R.intraday.map(renderTC).join('') : EMP('⚡', 'Run Intraday scan'));
  htm('btstCards',     R.btst?.length     ? R.btst.map(renderTC).join('')     : EMP('🌙', 'Run BTST scan — best after 2:30 PM'));
  htm('swingCards',    R.swing?.length    ? renderSwingCards(R.swing, 'all') : EMP('📈', 'Run Swing scan'));
  htm('hcCards',       R.hcswing?.length  ? renderHCCards(R.hcswing, 'all') : EMP('🔥', 'Run scan — high conviction setups will appear here'));
  htm('fnoCards',      R.fno?.length      ? renderFnoCards(R.fno, 'all') : EMP('🎯', 'Run Stock Options scan'));
  htm('numCards',      R.numerical?.length? R.numerical.map(renderNumerical).join('') : EMP('🔢', 'Run scan — stocks need to have moved 2.5%+'));
  htm('bigplayerCards',R.bigplayer?.results?.length ? R.bigplayer.results.map(renderBigPlayerStock).join('') : EMP('🏦', 'Run Big Player scan'));
  htm('itCards',       R.indextrend?.length ? renderITCards(R.indextrend,'all') : EMP('🧭','Run Index Trend scan'));
  renderBerlinPage();
  if (R.bigplayer?.sector_list) renderBigPlayerPage(R.bigplayer);

  // Dashboard previews
  htm('dIntraday',   R.intraday?.length  ? R.intraday.slice(0,2).map(miniTC).join('')     : EMP('⚡','Run scan'));
  htm('dBtst',       R.btst?.length      ? R.btst.slice(0,2).map(miniTC).join('')         : EMP('🌙','Run scan'));
  htm('dNumerical',  R.numerical?.length ? R.numerical.slice(0,2).map(miniNum).join('')   : EMP('🔢','Run F&O scan'));
  htm('dBigplayer',  R.bigplayer?.results?.length ? R.bigplayer.results.slice(0,2).map(miniBP).join('') : EMP('🏦','Run Big Player scan'));
}

function renderScanSummary() {
  // Show only the columns relevant to the scan type just run
  const segMap = {
    both:      [{key:'intraday',icon:'⚡',label:'Intraday',    cls:'bg',  fn:renderTC},
                {key:'btst',    icon:'🌙',label:'BTST',        cls:'by',  fn:renderTC},
                {key:'numerical',icon:'🔢',label:'Numerical',  cls:'bp',  fn:renderNumerical},
                {key:'fno',     icon:'🎯',label:'Stock Options', cls:'bp',  fn:renderFnoPA}],
    intraday:  [{key:'intraday',icon:'⚡',label:'Intraday Signals', cls:'bg', fn:renderTC}],
    btst:      [{key:'btst',    icon:'🌙',label:'BTST Setups',      cls:'by', fn:renderTC}],
    swing:     [{key:'swing',   icon:'📈',label:'Swing Trades',     cls:'bg', fn:renderTC}],
    fno:       [{key:'fno',     icon:'🎯',label:'Stock Options',      cls:'bp', fn:renderFnoPA}],
    numerical: [{key:'numerical',icon:'🔢',label:'Numerical Theory',cls:'bp', fn:renderNumerical}],
    bigplayer:   [{key:'bigplayer',  icon:'🏦',label:'Big Players',       cls:'bn', fn:renderBigPlayer}],
    indextrend:  [{key:'indextrend', icon:'🧭',label:'Index Trend Options',cls:'bg', fn:renderITCard}],
    berlin:      [{key:'berlin',     icon:'📐',label:'Berlin Rules',         cls:'bp', fn:function(t){return renderBerlinPositionalCard(t);}}],
  };
  const segs = segMap[lastScanType] || segMap.both;
  const cols  = segs.length === 1 ? segs : segs; // always render as list, 2-col grid if 4
  const useGrid = segs.length > 2;
  const cards = segs.map(s => {
    const items = (R[s.key]||[]).slice(0,4);
    const html  = items.length ? items.map(s.fn).join('') : EMP(s.icon, 'No ' + s.label + ' signals found');
    return `<div>
      <div class="sh"><div class="st">${s.icon} ${s.label}</div><span class="badge ${s.cls}">${(R[s.key]||[]).length} found</span></div>
      ${html}
    </div>`;
  }).join('');
  htm('scanResultsInner', useGrid ? `<div class="g2">${cards}</div>` : cards);
}

/* ── Trade Card ───────────────────────────────── */
function renderTC(t) {
  const sig = t.signal || 'LONG';
  const isLong = sig === 'LONG';
  const ai = t.ai_analysis ? `<div class="ai-box">🤖 ${t.ai_analysis}</div>` : '';
  const conf = t.confidence || t.accuracy_score || 70;
  return `<div class="tc ${isLong ? 'long' : 'short'}">
  <div class="tc-head">
    <div>
      <div class="tc-sym">${t.symbol || '—'}</div>
      <div class="tc-meta" style="margin-top:5px">
        <span class="badge ${isLong ? 'bg' : 'br'}">${sig}</span>
        <span class="badge bb">${t.pattern || t.type || '—'}</span>
        ${t.vol_surge ? '<span class="badge bo">🔥 Vol Surge</span>' : ''}
        ${t.vix_regime ? `<span class="badge bn">VIX ${t.vix_regime}</span>` : ''}
      </div>
    </div>
    <div class="acc-badge">
      <div class="acc-score" style="color:${confColor(conf)}">${conf}%</div>
      <div class="acc-grade">${t.accuracy_grade ? 'Grade ' + t.accuracy_grade : 'confidence'}</div>
    </div>
  </div>
  <div class="tc-levels">
    <div class="lv"><div class="lbl">LTP</div><div class="val">₹${fmt(t.ltp || t.entry)}</div></div>
    <div class="lv"><div class="lbl">Entry</div><div class="val v-entry">₹${fmt(t.entry)}</div></div>
    <div class="lv"><div class="lbl">Stop Loss</div><div class="val v-sl">₹${fmt(t.sl)}</div></div>
    <div class="lv"><div class="lbl">Target 1</div><div class="val v-t1">₹${fmt(t.target1)}</div></div>
    <div class="lv"><div class="lbl">Target 2</div><div class="val v-t2">₹${fmt(t.target2)}</div></div>
  </div>
  <div class="tc-stats">
    ${t.rr_ratio||t.rr ? `<span>R:R <strong style="color:var(--primary)">${t.rr_ratio||t.rr}</strong></span>` : ''}
    ${t.holding ? `<span>Hold <strong>${t.holding}</strong></span>` : ''}
    ${t.exit_time ? `<span>Exit by <strong style="color:var(--red)">${t.exit_time}</strong></span>` : ''}
    ${t.vol_ratio ? `<span>Vol <strong>${t.vol_ratio}x</strong></span>` : ''}
    ${t.mtf_score ? `<span>MTF <strong style="color:var(--blue)">${t.mtf_score}</strong></span>` : ''}
    ${t.rsi ? `<span>RSI <strong>${t.rsi}</strong></span>` : ''}
  </div>
  ${t.note ? `<div style="margin-top:8px;font-size:12px;color:var(--text2);line-height:1.6">${t.note}</div>` : ''}
  ${ai}
</div>`;
}

/* ═══════════════════════════════════════════════════════════════
   STOCK OPTIONS — Price Action Cards + Grade / Status Filter
   ═══════════════════════════════════════════════════════════════ */

var _fnoFilter = 'all';

function filterFno(f) {
  _fnoFilter = f;
  document.querySelectorAll('.fno-filter-btn').forEach(function(b) {
    var active = b.dataset.f === f;
    b.style.background = active ? 'var(--accent)' : 'transparent';
    b.style.color = active ? '#fff' : (
      b.dataset.f === 'ACTIVE' ? 'var(--green)'  :
      b.dataset.f === 'A'      ? 'var(--green)'  :
      b.dataset.f === 'WATCH'  ? 'var(--yellow)' :
      b.dataset.f === 'B'      ? 'var(--yellow)' :
      b.dataset.f === 'CE'     ? 'var(--green)'  :
      b.dataset.f === 'PE'     ? 'var(--red)'    : 'var(--text3)'
    );
  });
  htm('fnoCards', R.fno && R.fno.length
    ? renderFnoCards(R.fno, f)
    : EMP('🎯', 'Run Stock Options scan'));
}

function renderFnoCards(results, filter) {
  var filtered = results.filter(function(t) {
    if (filter === 'all')    return true;
    if (filter === 'ACTIVE') return t.status === 'ACTIVE';
    if (filter === 'WATCH')  return t.status === 'WATCH';
    if (filter === 'A')      return t.grade  === 'A';
    if (filter === 'B')      return t.grade  === 'B';
    if (filter === 'CE')     return t.signal === 'CE';
    if (filter === 'PE')     return t.signal === 'PE';
    return true;
  });
  if (!filtered.length) return EMP('🎯', 'No setups match this filter');
  return filtered.map(renderFnoPA).join('');
}

function renderFnoPA(t) {
  var isCE     = t.signal === 'CE';
  var isActive = t.status === 'ACTIVE';
  var grade    = t.grade || 'B';
  var gradeCol = grade === 'A' ? 'var(--green)' : grade === 'B' ? 'var(--yellow)' : 'var(--text3)';
  var dirCol   = isCE ? 'var(--green)' : 'var(--red)';
  var statusBg = isActive
    ? 'background:rgba(0,200,100,0.08);border:1px solid rgba(0,200,100,0.2)'
    : 'background:rgba(255,180,0,0.08);border:1px solid rgba(255,180,0,0.2)';
  var statusLabel = isActive
    ? '<span style="color:var(--green);font-weight:700;font-size:11px">⚡ ACTIVE — Enter now / next open</span>'
    : '<span style="color:var(--yellow);font-weight:700;font-size:11px">👁 WATCH — Plan your entry, not triggered yet</span>';

  var reasons = (t.reasons || []).map(function(r) {
    return '<div style="padding:4px 0;border-bottom:1px solid var(--border);font-size:11.5px;color:var(--text2);line-height:1.5">' + r + '</div>';
  }).join('');

  var warnings = (t.warnings || []).map(function(w) {
    return '<div style="padding:5px 8px;background:rgba(255,150,0,0.08);border-left:3px solid var(--orange);border-radius:0 4px 4px 0;font-size:11.5px;color:var(--orange);margin-top:4px">' + w + '</div>';
  }).join('');

  var mtfBadge = t.is_mtf_level
    ? '<span class="badge" style="background:rgba(100,50,255,0.10);color:#7c3aed;border:1px solid rgba(124,58,237,0.27)">MTF Level</span>' : '';
  var sectorBadge = '<span class="badge bb">' + (t.sector || '') + '</span>';
  var rsBadge = t.rs_pct > 2
    ? '<span class="badge bg" style="font-size:10px">RS +' + t.rs_pct + '%</span>'
    : t.rs_pct < -2 ? '<span class="badge br" style="font-size:10px">RS ' + t.rs_pct + '%</span>' : '';
  var volBadge = t.vol_surge ? '<span class="badge bo">Vol ' + t.vol_ratio + 'x</span>' : '';
  var preResBadge = t.pre_result
    ? '<span class="badge br" style="font-size:10px">Result Season</span>' : '';
  var expBadge = t.days_to_exp <= 7
    ? '<span class="badge br">' + t.days_to_exp + 'd expiry</span>'
    : '<span class="badge bb">' + t.days_to_exp + 'd - ' + (t.expiry_band || '') + '</span>';

  return '<div class="tc ' + (isCE ? 'long' : 'short') + '" style="margin-bottom:16px">'
    + '<div class="tc-head"><div>'
    + '<div class="tc-sym">' + t.symbol + '</div>'
    + '<div class="tc-meta" style="margin-top:6px;flex-wrap:wrap;gap:4px">'
    + '<span class="badge ' + (isCE ? 'bg' : 'br') + '">' + t.signal + '</span>'
    + '<span class="badge" style="background:rgba(0,0,0,0.05);color:var(--text3);font-size:10px">' + (t.stock_trend||'').toUpperCase() + '</span>'
    + (t.prem_source === 'market' ? '<span class="badge" style="background:rgba(0,180,100,0.1);color:var(--green);border:1px solid rgba(0,180,100,0.3);font-size:10px">● Live Price</span>' : '<span class="badge" style="background:rgba(255,150,0,0.1);color:var(--orange);border:1px solid rgba(255,150,0,0.3);font-size:10px">~ Est. Price</span>')
    + sectorBadge + mtfBadge + rsBadge + volBadge + expBadge + preResBadge
    + '</div></div>'
    + '<div style="text-align:right">'
    + '<div style="display:inline-block;padding:4px 13px;border-radius:8px;border:1.5px solid ' + gradeCol + ';background:' + gradeCol + '1a">'
    + '<div style="font-size:19px;font-weight:800;color:' + gradeCol + ';line-height:1">' + grade + '</div>'
    + '<div style="font-size:9px;color:var(--text3);margin-top:1px">GRADE</div></div>'
    + '<div style="font-size:11px;color:var(--text3);margin-top:4px">' + t.confidence + '% conf</div>'
    + '</div></div>'
    + '<div style="padding:7px 11px;border-radius:6px;margin:10px 0 12px;' + statusBg + '">' + statusLabel + '</div>'
    + '<div style="background:' + (isCE ? 'rgba(0,200,100,0.04)' : 'rgba(240,60,60,0.04)') + ';border:1px solid ' + dirCol + '33;border-radius:8px;padding:12px;margin-bottom:12px">'
    + '<div style="font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.5px;color:var(--text3);margin-bottom:9px">Option — ' + t.strike + ' ' + t.signal + '</div>'
    + '<div class="tc-levels" style="grid-template-columns:repeat(5,1fr)">'
    + '<div class="lv"><div class="lbl">Stock LTP</div><div class="val">&#8377;' + fmt(t.ltp) + '</div></div>'
    + '<div class="lv"><div class="lbl">Strike</div><div class="val v-entry">&#8377;' + fmt(t.strike) + '</div></div>'
    + '<div class="lv"><div class="lbl">' + (t.prem_model ? 'Est. Premium' : 'Live Premium') + '</div><div class="val v-entry">' + (t.prem_model ? '<span style="color:var(--orange)">~&#8377;' + fmt(t.est_premium) + '</span>' : '&#8377;' + fmt(t.est_premium)) + '</div></div>'
    + '<div class="lv"><div class="lbl">SL (−50%)</div><div class="val v-sl">&#8377;' + fmt(t.sl_premium) + '</div></div>'
    + '<div class="lv"><div class="lbl">Target (+100–200%)</div><div class="val v-t1">&#8377;' + fmt(t.target_premium) + '</div></div>'
    + '</div></div>'
    + '<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-bottom:12px">'
    + '<div style="padding:8px;background:var(--surface2);border-radius:6px;text-align:center"><div style="font-size:9.5px;color:var(--text3)">Lot Size</div><div style="font-size:14px;font-weight:700">' + (t.lot_size || 500) + '</div></div>'
    + '<div style="padding:8px;background:var(--surface2);border-radius:6px;text-align:center"><div style="font-size:9.5px;color:var(--text3)">Lots (2.5% risk)</div><div style="font-size:14px;font-weight:700;color:var(--accent)">' + (t.lots_for_2pct || 1) + '</div></div>'
    + '<div style="padding:8px;background:var(--surface2);border-radius:6px;text-align:center"><div style="font-size:9.5px;color:var(--text3)">Deployed</div><div style="font-size:14px;font-weight:700">&#8377;' + Number(t.total_deployed || t.cost_per_lot || 0).toLocaleString('en-IN') + '</div></div>'
    + '<div style="padding:8px;background:rgba(255,60,60,0.06);border-radius:6px;text-align:center"><div style="font-size:9.5px;color:var(--text3)">Loss at SL (2.5%)</div><div style="font-size:14px;font-weight:700;color:var(--red)">&#8377;' + Number(t.max_loss_at_sl || t.max_loss_2pct || 0).toLocaleString('en-IN') + '</div></div>'
    + '</div>'
    + '<div style="padding:8px 12px;background:' + (isCE ? 'rgba(0,200,100,0.06)' : 'rgba(240,60,60,0.06)') + ';border-left:3px solid ' + dirCol + ';border-radius:0 6px 6px 0;font-size:12px;color:var(--text2);margin-bottom:10px">'
    + 'Key level &#8377;' + fmt(t.key_level) + (t.is_mtf_level ? ' <strong style="color:#7c3aed">(MTF)</strong>' : '')
    + ' &nbsp;|&nbsp; Stock Target &#8377;' + fmt(t.target_stock)
    + ' &nbsp;|&nbsp; Stock SL &#8377;' + fmt(t.sl_stock)
    + ' &nbsp;|&nbsp; R:R <strong style="color:var(--accent)">' + (t.rr_label || '-') + '</strong>'
    + '</div>'
    + '<div style="padding:10px 12px;background:var(--surface2);border-radius:8px;font-size:12px;color:var(--text2);line-height:1.7;margin-bottom:10px">'
    + '<div style="font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.5px;color:var(--text3);margin-bottom:6px">Why this trade</div>'
    + (t.reason_summary || '')
    + '</div>'
    + '<details style="margin-bottom:8px"><summary style="font-size:11.5px;font-weight:600;color:var(--text3);cursor:pointer;padding:4px 0">Confidence breakdown (' + t.confidence + '/100)</summary>'
    + '<div style="margin-top:8px">' + reasons + '</div></details>'
    + (warnings ? '<div style="margin-top:6px">' + warnings + '</div>' : '')
    + '</div>';
}

var renderFno = renderFnoPA;

/* ── Numerical Theory Card ────────────────────── */
function renderNumerical(t) {
  const isBull = t.direction === 'bullish';
  return `<div class="tc ${isBull ? 'long' : 'short'}">
  <div class="tc-head">
    <div>
      <div class="tc-sym">${t.symbol} <span style="font-size:13px;font-weight:500;color:var(--text2)">${t.option_type} ${t.strike}</span></div>
      <div class="tc-meta" style="margin-top:5px">
        <span class="badge bp">Numerical Theory</span>
        <span class="badge ${isBull ? 'bg' : 'br'}">${(t.direction||'').toUpperCase()}</span>
        <span class="badge bo">${t.stock_move > 0 ? '+' : ''}${t.stock_move}% intraday</span>
        <span class="badge bb">${t.days_to_exp}d expiry</span>
      </div>
    </div>
    <div class="acc-badge"><div class="acc-score" style="color:${confColor(t.confidence)}">${t.confidence}%</div><div class="acc-grade">confidence</div></div>
  </div>
  <div style="background:#f0fdf4;border:1px solid #bbf7d0;border-radius:8px;padding:12px;margin-bottom:10px">
    <div style="font-size:10px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;color:var(--text3);margin-bottom:8px">Option Levels — Enter ONLY on breakout above Day High</div>
    <div class="tc-levels" style="background:transparent;padding:0;margin-bottom:0">
      <div class="lv"><div class="lbl">Current</div><div class="val">₹${t.option_ltp}</div></div>
      <div class="lv"><div class="lbl">Day High ⚡</div><div class="val" style="color:var(--orange)">₹${t.option_high}</div></div>
      <div class="lv"><div class="lbl">Trigger</div><div class="val v-entry">₹${t.entry_trigger}</div></div>
      <div class="lv"><div class="lbl">Stop Loss</div><div class="val v-sl">₹${t.sl}</div></div>
      <div class="lv"><div class="lbl">Target</div><div class="val v-t1">₹${t.target1}</div></div>
    </div>
  </div>
  <div class="tc-stats">
    <span>Risk <strong style="color:var(--red)">₹${t.risk}</strong></span>
    <span>Reward <strong style="color:var(--green)">₹${t.reward1}</strong></span>
    <span>R:R <strong style="color:var(--primary)">${t.rr}</strong></span>
    <span style="color:${(t.pct_from_high||0) >= -2 ? 'var(--green)' : 'var(--text3)'}">
      From High <strong>${t.pct_from_high}%</strong>
    </span>
  </div>
  <div style="margin-top:9px;font-size:12px;color:var(--text2);line-height:1.65">${t.logic}</div>
  <div style="margin-top:8px;padding:8px 12px;background:#fffbeb;border:1px solid #fde68a;border-radius:6px;font-size:12px;color:#92400e;font-weight:500">
    ⚡ ${t.entry_note}
  </div>
  <div style="margin-top:6px;font-size:11px;color:var(--text3)">${t.iv_regime} — ${t.iv_note} &nbsp;·&nbsp; ${t.theta_note}</div>
</div>`;
}


/* ═══════════════════════════════════════════════════════════════
   BIG PLAYER — SECTOR CHART + DRILLDOWN + TRADE SETUP
   ═══════════════════════════════════════════════════════════════ */

let _bpData = null;

function bpTab(tab) {
  var isChart = tab === 'chart';
  el('bp-view-chart').style.display  = isChart ? 'block' : 'none';
  el('bp-view-stocks').style.display = isChart ? 'none'  : 'block';
  el('bp-tab-chart').style.color     = isChart ? 'var(--accent)' : 'var(--text3)';
  el('bp-tab-stocks').style.color    = isChart ? 'var(--text3)'  : 'var(--accent)';
  el('bp-tab-chart').style.borderBottom  = isChart ? '2px solid var(--accent)' : '2px solid transparent';
  el('bp-tab-stocks').style.borderBottom = isChart ? '2px solid transparent'   : '2px solid var(--accent)';
}

function renderBigPlayerPage(data) {
  _bpData = data;
  var sectorList = data.sector_list || [];
  var results    = data.results     || [];
  htm('bpChartWrap',    sectorList.length ? drawSectorChart(sectorList) : EMP('🏦','No sector data — run scan'));
  htm('bigplayerCards', results.length    ? results.map(renderBigPlayerStock).join('') : EMP('🏦','No stock signals found'));
  htm('dBigplayer',     results.length    ? results.slice(0,2).map(miniBP).join('')    : EMP('🏦','Run Big Player scan'));
  var nb = el('nb-bigplayer'); if (nb) nb.textContent = results.length;
  el('nb-berlin') && (el('nb-berlin').textContent = (R.berlin?.positional?.length||0) + (R.berlin?.intraday?.length||0));
}

function drawSectorChart(sectorList) {
  var maxBuy  = Math.max.apply(null, sectorList.map(function(s){return s.buy_count;}));
  var maxSell = Math.max.apply(null, sectorList.map(function(s){return s.sell_count;}));
  var maxVal  = Math.max(maxBuy, maxSell, 1);
  var barH = 26, rowH = barH*2 + 22, labelW = 100, barArea = 240;
  var svgW = labelW + barArea + 80, svgH = sectorList.length * rowH + 54;

  var rows = sectorList.map(function(s, i) {
    var y       = 24 + i * rowH;
    var buyW    = Math.round((s.buy_count  / maxVal) * barArea);
    var sellW   = Math.round((s.sell_count / maxVal) * barArea);
    var secLbl  = s.sector.length > 12 ? s.sector.slice(0,11)+'…' : s.sector;
    var buyTxt  = s.buy_count  > 0 ? s.buy_count  + ' BUY'  + (s.buy_conf_avg  ? ' ' + s.buy_conf_avg  + '%' : '') : '';
    var sellTxt = s.sell_count > 0 ? s.sell_count + ' SELL' + (s.sell_conf_avg ? ' ' + s.sell_conf_avg + '%' : '') : '';
    var sec = s.sector;
    return '<text x="' + (labelW-8) + '" y="' + (y+barH-5) + '" text-anchor="end" '
      + 'style="font-size:12px;font-weight:600;fill:var(--text);font-family:Inter,sans-serif;cursor:pointer"'
      + ' onclick="bpBarClick(\'' + sec + '\',\'all\')">' + secLbl + '</text>'
      + '<rect x="' + labelW + '" y="' + y + '" width="' + Math.max(buyW,4) + '" height="' + barH + '" rx="4"'
      + ' fill="var(--green)" opacity="0.82" style="cursor:pointer"'
      + ' onclick="bpBarClick(\'' + sec + '\',\'buy\')" onmouseenter="this.style.opacity=\'1\'" onmouseleave="this.style.opacity=\'0.82\'"/>'
      + '<text x="' + (labelW + Math.max(buyW,4) + 6) + '" y="' + (y+barH-6) + '"'
      + ' style="font-size:10.5px;fill:var(--green);font-family:var(--mono);font-weight:700">' + buyTxt + '</text>'
      + '<rect x="' + labelW + '" y="' + (y+barH+6) + '" width="' + Math.max(sellW,4) + '" height="' + barH + '" rx="4"'
      + ' fill="var(--red)" opacity="0.82" style="cursor:pointer"'
      + ' onclick="bpBarClick(\'' + sec + '\',\'sell\')" onmouseenter="this.style.opacity=\'1\'" onmouseleave="this.style.opacity=\'0.82\'"/>'
      + '<text x="' + (labelW + Math.max(sellW,4) + 6) + '" y="' + (y+barH*2+4) + '"'
      + ' style="font-size:10.5px;fill:var(--red);font-family:var(--mono);font-weight:700">' + sellTxt + '</text>'
      + '<line x1="' + labelW + '" y1="' + (y+rowH-4) + '" x2="' + (svgW-8) + '" y2="' + (y+rowH-4) + '"'
      + ' stroke="var(--border)" stroke-width="0.5"/>';
  }).join('');

  var legendY = svgH - 18;
  var legend = '<rect x="' + labelW + '" y="' + legendY + '" width="11" height="9" rx="2" fill="var(--green)" opacity="0.82"/>'
    + '<text x="' + (labelW+15) + '" y="' + (legendY+8) + '" style="font-size:10px;fill:var(--text3);font-family:Inter,sans-serif">BUY (put writing / support buildup)</text>'
    + '<rect x="' + (labelW+200) + '" y="' + legendY + '" width="11" height="9" rx="2" fill="var(--red)" opacity="0.82"/>'
    + '<text x="' + (labelW+215) + '" y="' + (legendY+8) + '" style="font-size:10px;fill:var(--text3);font-family:Inter,sans-serif">SELL (call writing / resistance buildup)</text>';

  return '<div style="overflow-x:auto;padding-bottom:4px">'
    + '<div style="font-size:12px;color:var(--text3);margin-bottom:12px">Click any bar to see stocks where big players are building positions in that sector</div>'
    + '<svg width="' + svgW + '" height="' + svgH + '" xmlns="http://www.w3.org/2000/svg" style="display:block;max-width:100%">'
    + '<text x="' + labelW + '" y="16" style="font-size:10px;fill:var(--text3);font-family:Inter,sans-serif">Sector →</text>'
    + '<text x="' + (labelW + barArea/2) + '" y="16" text-anchor="middle" style="font-size:10px;fill:var(--text3);font-family:Inter,sans-serif">Stocks with institutional activity →</text>'
    + rows + legend + '</svg></div>';
}

function bpBarClick(sector, dir) {
  if (!_bpData) return;
  var results = _bpData.results || [];
  var filtered;
  if (dir === 'buy')  filtered = results.filter(function(s){return s.sector===sector && (s.direction==='BULLISH'||s.signal==='BULLISH');});
  else if (dir==='sell') filtered = results.filter(function(s){return s.sector===sector && (s.direction==='BEARISH'||s.signal==='BEARISH');});
  else filtered = results.filter(function(s){return s.sector===sector;});
  if (!filtered.length) filtered = results.filter(function(s){return s.sector===sector;});
  var dirLabel = dir==='buy' ? '🟢 BUY SIDE' : dir==='sell' ? '🔴 SELL SIDE' : '📊 ALL';
  set('bpDrillTitle', sector + ' — ' + dirLabel + ' (' + filtered.length + ' stocks)');
  htm('bpDrillCards', filtered.length
    ? filtered.map(renderBigPlayerStock).join('')
    : '<div class="empty"><p>No setups found for this filter in ' + sector + '</p></div>');
  el('bpDrilldown').style.display = 'block';
  el('bpDrilldown').scrollIntoView({behavior:'smooth', block:'start'});
}

function closeBpDrilldown() { el('bpDrilldown').style.display = 'none'; }

function renderBigPlayerStock(t) {
  var isBull   = t.direction==='BULLISH' || t.signal==='BULLISH';
  var isBear   = t.direction==='BEARISH' || t.signal==='BEARISH';
  var sigClass = isBull ? 'long' : isBear ? 'short' : 'neutral';
  var dirArrow = isBull ? '▲' : isBear ? '▼' : '◆';
  var dirColor = isBull ? 'var(--green)' : isBear ? 'var(--red)' : 'var(--text3)';
  var pcrColor = (t.pcr||0)>=1.3 ? 'var(--green)' : (t.pcr||0)<=0.8 ? 'var(--red)' : 'var(--yellow)';
  var conf     = t.confidence || 0;
  var confCol  = confColor(conf);
  var grade    = t.entry_grade || 'C';
  var gradeCol = grade==='A' ? 'var(--green)' : grade==='B' ? 'var(--yellow)' : 'var(--text3)';

  var extWarn = t.extended
    ? '<div style="padding:9px 12px;background:rgba(255,160,0,0.1);border:1px solid var(--yellow);border-radius:8px;margin-top:10px;font-size:12px;color:var(--yellow)">'
      + '⚠️ <strong>Premium Extended</strong> — stock moved ' + (t.move_pct>0?'+':'') + t.move_pct + '% today. '
      + 'Wait for a retracement before entering. Avoid chasing current momentum.</div>' : '';

  var setupHTML = '';
  if (t.entry_price && t.sl && t.target1) {
    var confluenceNotes = isBull
      ? '• Enter on 5m bullish engulfing / hammer at the entry zone<br>• Volume must be 1.5x+ average on the trigger candle<br>• EMA9 curling up on 5m confirms momentum shift<br>• Avoid entry if 15m candle body is less than 40% of range (indecision)'
      : '• Enter on 5m bearish engulfing / shooting star at the zone<br>• Volume must be 1.5x+ average on breakdown candle<br>• EMA9 curling down on 5m confirms sell pressure<br>• Avoid entry if 15m candle body is less than 40% of range';

    setupHTML = '<div style="margin-top:12px;padding:12px 14px;background:var(--surface2);border-radius:8px">'
      + '<div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:10px">'
      + '<div style="font-size:11px;font-weight:700;color:var(--text3);text-transform:uppercase;letter-spacing:.5px">Trade Setup · 1:2 R:R</div>'
      + '<div style="display:flex;align-items:center;gap:6px">'
      + '<span style="font-size:11px;font-weight:700;padding:2px 9px;border-radius:12px;background:' + gradeCol + '22;color:' + gradeCol + ';border:1px solid ' + gradeCol + '55">Grade ' + grade + '</span>'
      + '<span style="font-size:10px;color:var(--text3)">' + (t.entry_type||'') + '</span>'
      + '</div></div>'
      + '<div class="tc-levels" style="grid-template-columns:repeat(4,1fr)">'
      + '<div class="lv"><div class="lbl">Entry</div><div class="val v-entry">₹' + fmt(t.entry_price) + '</div></div>'
      + '<div class="lv"><div class="lbl">Stop Loss</div><div class="val v-sl">₹' + fmt(t.sl) + ' <span style="font-size:9.5px;color:var(--red)">(' + (t.sl_pct||0) + '%)</span></div></div>'
      + '<div class="lv"><div class="lbl">Target 1</div><div class="val v-t1">₹' + fmt(t.target1) + '</div></div>'
      + '<div class="lv"><div class="lbl">Target 2</div><div class="val v-t2">₹' + fmt(t.target2) + '</div></div>'
      + '</div>'
      + '<div style="margin-top:10px;display:flex;gap:6px;flex-wrap:wrap;align-items:center">'
      + '<span class="badge bn">R:R 1:' + (t.rr||2) + '</span>'
      + (t.breakout_15m  ? '<span class="badge bg">15m Breakout</span>'  : '')
      + (t.breakdown_15m ? '<span class="badge br">15m Breakdown</span>' : '')
      + (t.retracement   ? '<span class="badge bb">Fib Retracement</span>' : '')
      + (t.consol_break  ? '<span class="badge ba">Consol Breakout</span>' : '')
      + (t.rsi  ? '<span class="badge bn">RSI ' + t.rsi + '</span>'          : '')
      + (t.e21  ? '<span class="badge bn">EMA21 ₹' + fmt(t.e21) + '</span>'  : '')
      + '</div>'
      + '<div style="margin-top:10px;padding:9px 11px;border-left:3px solid ' + dirColor + ';background:' + (isBull?'rgba(0,200,100,0.05)':'rgba(240,60,60,0.05)') + ';border-radius:0 6px 6px 0">'
      + '<div style="font-size:11.5px;color:var(--text);line-height:1.65">' + (t.entry_note||'') + '</div>'
      + (t.ltf_note ? '<div style="font-size:11px;color:var(--accent);margin-top:5px">🔍 LTF Timing: ' + t.ltf_note + '</div>' : '')
      + '</div>'
      + '<div style="margin-top:10px;padding:9px 11px;background:var(--surface);border-radius:6px;font-size:11.5px;color:var(--text2);line-height:1.8">'
      + '<strong>5m Entry Checklist:</strong><br>' + confluenceNotes
      + '</div></div>';
  }

  var oiHTML = '<div style="margin-top:10px;padding:9px 12px;background:var(--surface2);border-radius:6px">'
    + '<div style="font-size:10.5px;font-weight:600;color:var(--text3);text-transform:uppercase;letter-spacing:.4px;margin-bottom:7px">OI Positioning</div>'
    + '<div style="display:flex;gap:14px;flex-wrap:wrap;font-size:12px">'
    + '<span>PCR <strong style="color:' + pcrColor + '">' + (t.pcr||'—') + '</strong></span>'
    + '<span>Max Pain <strong class="v-entry">₹' + fmt(t.max_pain) + '</strong></span>'
    + '<span>CE Wall <strong style="color:var(--red)">₹' + fmt(t.top_ce_strike) + '</strong></span>'
    + '<span>PE Floor <strong style="color:var(--green)">₹' + fmt(t.top_pe_strike) + '</strong></span>'
    + '</div>'
    + '<div style="margin-top:6px;font-size:11.5px;color:var(--text2)">' + (t.pcr_note||'') + '</div>'
    + '</div>';

  return '<div class="tc ' + sigClass + '" style="margin-bottom:14px">'
    + '<div class="tc-head"><div>'
    + '<div class="tc-sym"><span style="color:' + dirColor + ';margin-right:4px">' + dirArrow + '</span>'
    + t.symbol + ' <span style="font-size:12px;color:var(--text3);font-weight:400;margin-left:6px">' + (t.sector||'') + '</span></div>'
    + '<div class="tc-meta" style="margin-top:6px">'
    + '<span class="badge ' + (isBull?'bg':isBear?'br':'bn') + '">' + (t.direction||t.signal||'NEUTRAL') + '</span>'
    + '<span class="badge bn">' + (t.buildup||'—') + '</span>'
    + '<span class="badge bb">PCR ' + (t.pcr||'—') + '</span>'
    + (t.extended ? '<span class="badge" style="background:rgba(255,160,0,0.15);color:var(--yellow)">⚠️ EXTENDED</span>' : '')
    + '</div></div>'
    + '<div style="text-align:right">'
    + '<div class="acc-badge"><div class="acc-score" style="color:' + confCol + '">' + conf + '%</div><div class="acc-grade">confidence</div></div>'
    + '<div style="font-size:11px;color:var(--text3);margin-top:4px">Spot ₹' + fmt(t.spot) + '</div>'
    + '</div></div>'
    + extWarn + setupHTML + oiHTML + '</div>';
}

function renderBigPlayer(t) { return renderBigPlayerStock(t); }

/* ── Mini previews for dashboard ─────────────── */
function miniTC(t) {
  var sig = t.signal || 'LONG';
  return '<div class="tc" style="margin-bottom:8px;cursor:pointer;padding:12px 14px" onclick="nav(\'intraday\')">'
    + '<div style="display:flex;justify-content:space-between;align-items:center"><div>'
    + '<div style="font-weight:700;font-size:14px">' + t.symbol + '</div>'
    + '<div style="font-size:11.5px;color:var(--text2);margin-top:2px">' + (t.pattern||'') + ' · <span class="' + (sig==='LONG'?'up':'down') + '">' + sig + '</span></div>'
    + '</div><div style="text-align:right;font-family:var(--mono);font-size:11.5px">'
    + '<div>Entry <span class="v-entry">₹' + fmt(t.entry) + '</span></div>'
    + '<div>T1 <span class="v-t1">₹' + fmt(t.target1) + '</span></div>'
    + '</div></div></div>';
}

function miniNum(t) {
  return '<div class="tc" style="margin-bottom:8px;cursor:pointer;padding:12px 14px" onclick="nav(\'numerical\')">'
    + '<div style="display:flex;justify-content:space-between;align-items:center"><div>'
    + '<div style="font-weight:700;font-size:14px">' + t.symbol + ' <span style="font-weight:500;color:var(--text3)">' + t.option_type + t.strike + '</span></div>'
    + '<div style="font-size:11.5px;color:var(--text2);margin-top:2px">Trigger ₹' + t.entry_trigger + ' · <span class="' + (t.direction==='bullish'?'up':'down') + '">' + t.direction + '</span></div>'
    + '</div><div style="text-align:right;font-size:11px">'
    + '<div style="color:var(--orange);font-weight:600">' + (t.stock_move>0?'+':'') + t.stock_move + '%</div>'
    + '<div style="color:var(--text3)">' + t.confidence + '% conf</div>'
    + '</div></div></div>';
}

function miniBP(t) {
  var isBull = t.direction==='BULLISH' || t.signal==='BULLISH';
  return '<div class="tc ' + (isBull?'long':'short') + '" style="margin-bottom:8px;cursor:pointer;padding:12px 14px" onclick="nav(\'bigplayer\')">'
    + '<div style="display:flex;justify-content:space-between;align-items:center"><div>'
    + '<div style="font-weight:700;font-size:14px">' + t.symbol + ' <span style="font-weight:400;font-size:11px;color:var(--text3)">' + (t.sector||'') + '</span></div>'
    + '<div style="font-size:11.5px;color:var(--text2);margin-top:2px">PCR <strong>' + (t.pcr||'—') + '</strong> · <span class="' + (isBull?'up':'down') + '">' + (t.direction||t.signal||'') + '</span></div>'
    + '</div><div style="text-align:right">'
    + '<div style="font-size:13px;font-weight:700;color:' + confColor(t.confidence||0) + '">' + (t.confidence||0) + '%</div>'
    + (t.entry_price ? '<div style="font-size:11px;color:var(--text3)">Entry ₹' + fmt(t.entry_price) + '</div>' : '')
    + '</div></div></div>';
}


/* ── Market Overview ──────────────────────────── */
async function loadOverview() {
  htm('overviewContent', `<div class="empty"><div class="empty-icon"><span class="spinner"></span></div><p>Loading live market data...</p></div>`);
  try {
    const d = await fetch('/api/overview').then(r => r.json());
    if (d.error) { htm('overviewContent', `<div class="empty"><p>⚠️ ${d.error}</p></div>`); return; }
    renderOverview(d);
  } catch (e) { htm('overviewContent', `<div class="empty"><p>Error: ${e}</p></div>`); }
}

function renderOverview(d) {
  if (!d?.gainers) { htm('overviewContent', EMP('📊', 'No data — click Refresh')); return; }

  const row = s => `<tr>
    <td>${s.symbol}</td>
    <td class="num">₹${fmt(s.ltp)}</td>
    <td class="num ${(s.change_pct||0) >= 0 ? 'up' : 'down'}">${pct(s.change_pct)}</td>
    <td class="num">${Number(s.volume||0).toLocaleString('en-IN')}</td>
  </tr>`;

  const tbl = (title, badgeClass, data, emptyMsg) => `
    <div class="card" style="margin-bottom:14px">
      <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:10px">
        <div class="card-title" style="margin-bottom:0">${title}</div>
        <span class="badge ${badgeClass}">${(data||[]).length}</span>
      </div>
      ${data?.length ? `<table class="mini-table"><thead><tr><th>Symbol</th><th>LTP</th><th>Change</th><th>Volume</th></tr></thead><tbody>${data.map(row).join('')}</tbody></table>` : `<div style="text-align:center;padding:16px;color:var(--text3);font-size:12px">${emptyMsg}</div>`}
    </div>`;

  const breadth = `<div class="card">
    <div class="card-title">Market Breadth</div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:12px">
      <div style="padding:14px;background:#e6f9f4;border-radius:8px;text-align:center">
        <div style="font-size:10px;font-weight:600;color:var(--primary);text-transform:uppercase;margin-bottom:4px">Bullish</div>
        <div style="font-size:28px;font-weight:800;color:var(--green)">${(d.bullish||[]).length}</div>
        <div style="font-size:10px;color:var(--text3)">moved +1.5%+</div>
      </div>
      <div style="padding:14px;background:#fef2f2;border-radius:8px;text-align:center">
        <div style="font-size:10px;font-weight:600;color:var(--red);text-transform:uppercase;margin-bottom:4px">Bearish</div>
        <div style="font-size:28px;font-weight:800;color:var(--red)">${(d.bearish||[]).length}</div>
        <div style="font-size:10px;color:var(--text3)">moved -1.5%+</div>
      </div>
    </div>
    <div style="font-size:12px;color:var(--text2)">Scanned <strong>${d.total||0}</strong> stocks</div>
  </div>`;

  R.overview = d;
  htm('overviewContent', `
    <div class="g2">
      <div>
        ${tbl('🟢 Top Gainers', 'bg', d.gainers, 'No gainers today')}
        ${tbl('🔴 Top Losers', 'br', d.losers, 'No losers today')}
      </div>
      <div>
        ${tbl('🔥 Volume Surge', 'bo', d.volume, 'No volume data')}
        ${breadth}
      </div>
    </div>`);
}

/* ── SMC ──────────────────────────────────────── */

var _smcData = null;
var _smcTab  = 'setups';

function smcTab(tab) {
  _smcTab = tab;
  document.querySelectorAll('.smc-tab').forEach(function(b) {
    b.classList.toggle('active', b.dataset.tab === tab);
  });
  if (_smcData) renderSMCTab(_smcData, tab);
}

async function loadSMC() {
  const sym = el('smcSym')?.value || 'NIFTY';
  _smcData  = null;
  htm('smcContent', `<div class="empty"><div class="empty-icon"><span class="spinner"></span></div><p>Analysing ${sym} across 3 timeframes…</p></div>`);
  try {
    const d = await fetch(`/api/smc?symbol=${sym}`).then(r => r.json());
    if (d.error) { htm('smcContent', `<div class="empty"><p>⚠️ ${d.error}</p></div>`); return; }
    _smcData = d;
    renderSMC(d);
  } catch (e) { htm('smcContent', `<div class="empty"><p>Error: ${e}</p></div>`); }
}

function renderSMC(d) {
  const bias   = d.htf_bias || 'neutral';
  const bLabel = {'bullish':'BULLISH','mild_bullish':'MILD BULLISH',
                  'bearish':'BEARISH','mild_bearish':'MILD BEARISH',
                  'shifting_bullish':'SHIFTING BULLISH ↑','shifting_bearish':'SHIFTING BEARISH ↓',
                  'neutral':'NEUTRAL'}[bias] || bias.toUpperCase();
  const bColor = bias.includes('bull') ? 'var(--green)' : bias.includes('bear') ? 'var(--red)' : 'var(--yellow)';
  const bBg    = bias.includes('bull') ? '#e6f9f4' : bias.includes('bear') ? '#fef2f2' : '#fffbeb';
  const dr     = d.dealing_range || {};
  const po3    = (d.entry_models || {}).po3 || {};
  const sl_abs = (d.entry_models || {}).sl_abs || 0;

  const headerHtml = `
    <div style="padding:14px 16px;background:${bBg};border-radius:10px;margin-bottom:14px;display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:10px">
      <div>
        <div style="font-size:10px;font-weight:600;text-transform:uppercase;color:var(--text3);margin-bottom:2px">HTF Bias — ${d.label || d.symbol}</div>
        <div style="font-size:22px;font-weight:800;color:${bColor}">${bLabel}</div>
        <div style="font-size:11px;color:var(--text3);margin-top:3px">SL basis: ₹${fmt(sl_abs)} (0.15% of spot)</div>
      </div>
      <div style="display:flex;gap:12px;flex-wrap:wrap;align-items:flex-start">
        ${dr.pct != null ? `<div style="text-align:center;padding:8px 14px;background:var(--surface2);border-radius:8px">
          <div style="font-size:10px;color:var(--text3);margin-bottom:2px">Dealing Range</div>
          <div style="font-size:16px;font-weight:700;color:${dr.pct>=50?'var(--red)':'var(--green)'}">${dr.pct}%</div>
          <div style="font-size:10px;color:var(--text3)">${dr.pct>=75?'Premium Extreme':dr.pct>=50?'Premium':dr.pct>=25?'Discount':'Discount Extreme'}</div>
        </div>` : ''}
        ${po3.phase ? `<div style="text-align:center;padding:8px 14px;background:var(--surface2);border-radius:8px;max-width:200px">
          <div style="font-size:10px;color:var(--text3);margin-bottom:2px">PO3 Phase</div>
          <div style="font-size:12px;font-weight:700;color:var(--accent)">${po3.phase.replace(/_/g,' ').toUpperCase()}</div>
        </div>` : ''}
      </div>
    </div>
    <div style="padding:10px 14px;background:var(--surface2);border-radius:8px;font-size:12px;color:var(--text2);line-height:1.6;margin-bottom:14px">
      ${d.summary || ''}
    </div>`;

  htm('smcContent', headerHtml + '<div id="smcTabContent"></div>');
  renderSMCTab(d, _smcTab);
}

function renderSMCTab(d, tab) {
  const el_tab = document.getElementById('smcTabContent');
  if (!el_tab) return;
  if      (tab === 'setups')    el_tab.innerHTML = smcSetupTab(d);
  else if (tab === 'structure') el_tab.innerHTML = smcStructureTab(d);
  else if (tab === 'liquidity') el_tab.innerHTML = smcLiquidityTab(d);
  else if (tab === 'zones')     el_tab.innerHTML = smcZonesTab(d);
}

/* ── Tab 1: Setups ─────────────────────────────── */
function smcSetupTab(d) {
  const setups = d.setups || [];
  if (!setups.length) return EMP('🎯', 'No high-probability setup at current price. Price is between zones — wait for a retest.');

  const card = s => {
    const isBuy   = s.type === 'BUY';
    const dirCol  = isBuy ? 'var(--green)' : 'var(--red)';
    const cColor  = confColor(s.confidence);
    return `<div class="tc ${isBuy?'long':'short'}" style="margin-bottom:12px">
      <div class="tc-head">
        <div>
          <div class="tc-sym">${s.type} — ${s.concept}</div>
          <div class="tc-meta" style="margin-top:5px;flex-wrap:wrap;gap:4px">
            <span class="badge ${isBuy?'bg':'br'}">${s.type}</span>
            <span class="badge bp">${s.concept}</span>
            <span class="badge" style="background:rgba(99,102,241,0.1);color:#4f46e5;border:1px solid rgba(99,102,241,0.2)">Zone ${s.zone}</span>
          </div>
        </div>
        <div style="text-align:right">
          <div class="acc-badge"><div class="acc-score" style="color:${cColor}">${s.confidence}%</div><div class="acc-grade">conf</div></div>
          <div style="font-size:10px;color:var(--text3);margin-top:3px">R:R ${s.rr}</div>
        </div>
      </div>
      <div class="tc-levels" style="grid-template-columns:repeat(5,1fr);margin:10px 0">
        <div class="lv"><div class="lbl">Entry</div><div class="val v-entry">₹${fmt(s.entry)}</div></div>
        <div class="lv"><div class="lbl">Stop Loss</div><div class="val v-sl">₹${fmt(s.sl)} <span style="font-size:9px">(${s.sl_pts}pt)</span></div></div>
        <div class="lv"><div class="lbl">Target 1</div><div class="val v-t1">₹${fmt(s.tp1)}</div></div>
        <div class="lv"><div class="lbl">Target 2</div><div class="val v-t2">₹${fmt(s.tp2)}</div></div>
        <div class="lv"><div class="lbl">R:R</div><div class="val v-rr">${s.rr}</div></div>
      </div>
      <div style="padding:9px 12px;background:${isBuy?'rgba(0,200,100,0.05)':'rgba(240,60,60,0.05)'};border:1px solid ${dirCol}33;border-radius:6px;font-size:12px;color:var(--text2);line-height:1.6">
        🧠 ${s.logic}
      </div>
    </div>`;
  };

  return `<div>${setups.map(card).join('')}</div>`;
}

/* ── Tab 2: Structure ──────────────────────────── */
function smcStructureTab(d) {
  const s15  = (d.structure || {})['15m'] || {};
  const s1h  = (d.structure || {})['1h']  || {};
  const s1d  = (d.structure || {})['1d']  || {};
  const ote  = (d.entry_models || {}).ote;
  const po3  = (d.entry_models || {}).po3 || {};

  const trendBadge = t => {
    const c = t==='uptrend'?'var(--green)':t==='downtrend'?'var(--red)':'var(--yellow)';
    return `<span style="padding:2px 8px;border-radius:12px;background:${c}1a;color:${c};border:1px solid ${c}44;font-size:11px;font-weight:700">${(t||'ranging').toUpperCase()}</span>`;
  };
  const pill = (label, color) => `<span style="padding:3px 9px;border-radius:12px;background:${color}1a;color:${color};border:1px solid ${color}44;font-size:11px">${label}</span>`;
  const noteRow = (icon, text, color) => text ? `<div style="padding:6px 10px;border-left:3px solid ${color||'var(--border)'};margin-bottom:6px;font-size:12px;color:var(--text2);background:var(--surface2);border-radius:0 6px 6px 0">${icon} ${text}</div>` : '';

  // Structure sequence
  const seq15 = s15.sequence || [];
  const seqHtml = seq15.map(s => {
    const c = s.startsWith('H') ? 'var(--green)' : 'var(--red)';
    return `<span style="padding:3px 8px;border-radius:6px;background:${c}1a;color:${c};border:1px solid ${c}44;font-size:12px;font-weight:800;margin:2px">${s}</span>`;
  }).join('');

  // BOS/CHoCH/MSS across TFs
  const bos15  = s15.bos;   const choch15 = s15.choch; const mss15 = s15.mss;
  const bos1h  = s1h.bos;   const choch1h = s1h.choch;
  const bos1d  = s1d.bos;

  const smcEventRow = (evt, color) => evt
    ? `<div style="padding:8px 12px;border-radius:7px;border-left:4px solid ${color};background:${color}0d;margin-bottom:7px;font-size:12px;color:var(--text2)">${evt.note}</div>` : '';

  // Protected / Weak levels
  const weakHighsHtml = (s15.weak_highs||[]).map(w =>
    `<div style="padding:5px 10px;background:rgba(240,60,60,0.06);border-left:3px solid var(--red);border-radius:0 5px 5px 0;font-size:11.5px;color:var(--text2);margin-bottom:5px">${w.note}</div>`).join('');
  const weakLowsHtml = (s15.weak_lows||[]).map(w =>
    `<div style="padding:5px 10px;background:rgba(0,200,100,0.06);border-left:3px solid var(--green);border-radius:0 5px 5px 0;font-size:11.5px;color:var(--text2);margin-bottom:5px">${w.note}</div>`).join('');

  return `
    <!-- MTF Trend Grid -->
    <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-bottom:16px">
      ${[['Daily (HTF)',s1d.trend||'—'],['Hourly (MTF)',s1h.trend||'—'],['15m (LTF)',s15.trend||'—']].map(([lbl,t])=>`
        <div style="padding:12px;background:var(--surface2);border-radius:8px;text-align:center">
          <div style="font-size:10px;color:var(--text3);margin-bottom:6px">${lbl}</div>
          ${trendBadge(t)}
        </div>`).join('')}
    </div>

    <!-- Structure Sequence -->
    ${seq15.length ? `<div style="margin-bottom:14px">
      <div style="font-size:11px;font-weight:700;text-transform:uppercase;color:var(--text3);margin-bottom:6px">15m Swing Sequence</div>
      <div style="display:flex;flex-wrap:wrap;gap:4px">${seqHtml}</div>
    </div>` : ''}

    <!-- BOS / CHoCH / MSS -->
    <div style="margin-bottom:14px">
      <div style="font-size:11px;font-weight:700;text-transform:uppercase;color:var(--text3);margin-bottom:8px">Structure Events</div>
      ${smcEventRow(mss15,  '#7c3aed')}
      ${smcEventRow(choch15,'var(--orange)')}
      ${smcEventRow(bos15,  'var(--green)')}
      ${smcEventRow(choch1h,'var(--orange)')}
      ${smcEventRow(bos1h,  'var(--green)')}
      ${smcEventRow(bos1d,  '#2563eb')}
      ${!mss15&&!choch15&&!bos15&&!bos1h&&!bos1d ? '<div style="font-size:12px;color:var(--text3);padding:6px">No BOS/CHoCH detected in recent candles</div>' : ''}
    </div>

    <!-- Protected levels -->
    <div style="margin-bottom:14px">
      <div style="font-size:11px;font-weight:700;text-transform:uppercase;color:var(--text3);margin-bottom:8px">Protected & Weak Levels</div>
      ${s15.protected_high ? `<div style="padding:6px 12px;background:rgba(240,60,60,0.06);border-left:3px solid var(--red);border-radius:0 6px 6px 0;font-size:12px;color:var(--text2);margin-bottom:5px">🛡 Protected High ₹${fmt(s15.protected_high)} — last swing before BOS, defending this level</div>` : ''}
      ${s15.protected_low  ? `<div style="padding:6px 12px;background:rgba(0,200,100,0.06);border-left:3px solid var(--green);border-radius:0 6px 6px 0;font-size:12px;color:var(--text2);margin-bottom:5px">🛡 Protected Low ₹${fmt(s15.protected_low)} — last swing before BOS, defending this level</div>` : ''}
      ${weakHighsHtml}
      ${weakLowsHtml}
      ${!s15.protected_high&&!s15.protected_low&&!weakHighsHtml&&!weakLowsHtml ? '<div style="font-size:12px;color:var(--text3);padding:6px">Insufficient swings to classify</div>' : ''}
    </div>

    <!-- Inducement -->
    ${s15.inducement ? `<div style="margin-bottom:14px">
      <div style="font-size:11px;font-weight:700;text-transform:uppercase;color:var(--text3);margin-bottom:8px">Inducement</div>
      <div style="padding:8px 12px;background:rgba(251,146,60,0.08);border-left:3px solid var(--orange);border-radius:0 6px 6px 0;font-size:12px;color:var(--text2)">${s15.inducement.note}</div>
    </div>` : ''}

    <!-- OTE Zone -->
    ${ote ? `<div style="margin-bottom:14px">
      <div style="font-size:11px;font-weight:700;text-transform:uppercase;color:var(--text3);margin-bottom:8px">Optimal Trade Entry (OTE)</div>
      <div style="padding:10px 14px;background:${ote.in_ote?'rgba(0,200,100,0.08)':'var(--surface2)'};border:1px solid ${ote.in_ote?'var(--green)':'var(--border)'};border-radius:8px;font-size:12px;color:var(--text2)">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
          <strong style="color:${ote.dir==='BUY'?'var(--green)':'var(--red)'}">${ote.dir} — ₹${fmt(ote.bottom)}–₹${fmt(ote.top)}</strong>
          ${ote.in_ote ? '<span style="color:var(--green);font-weight:700;font-size:11px">⚡ IN ZONE NOW</span>' : ''}
        </div>
        ${ote.note}
      </div>
    </div>` : ''}

    <!-- PO3 -->
    ${po3.phase ? `<div style="margin-bottom:14px">
      <div style="font-size:11px;font-weight:700;text-transform:uppercase;color:var(--text3);margin-bottom:8px">Power of Three (PO3)</div>
      <div style="padding:10px 14px;background:var(--surface2);border-radius:8px;font-size:12px;color:var(--text2)">${po3.note}</div>
    </div>` : ''}
  `;
}

/* ── Tab 3: Liquidity ──────────────────────────── */
function smcLiquidityTab(d) {
  const liq = d.liquidity || {};
  const bsl = liq.bsl || []; const ssl = liq.ssl || [];
  const eqh = liq.eqh || []; const eql = liq.eql || [];
  const hunts = liq.stop_hunts || [];
  const voids = liq.voids || [];

  const liqRow = (item, color, icon) =>
    `<div style="padding:7px 11px;background:var(--surface2);border-left:3px solid ${color};border-radius:0 6px 6px 0;font-size:12px;color:var(--text2);margin-bottom:5px">
      <div style="display:flex;justify-content:space-between;align-items:center">
        <span>${icon} ₹${fmt(item.price)}</span>
        ${item.count ? `<span style="font-size:10px;color:var(--text3)">${item.count}× equal</span>` : ''}
      </div>
      <div style="font-size:10.5px;color:var(--text3);margin-top:2px">${item.note||''}</div>
    </div>`;

  const huntRow = h =>
    `<div style="padding:8px 12px;background:${h.dir==='bullish'?'rgba(0,200,100,0.06)':'rgba(240,60,60,0.06)'};border-left:3px solid ${h.dir==='bullish'?'var(--green)':'var(--red)'};border-radius:0 6px 6px 0;font-size:12px;color:var(--text2);margin-bottom:6px">${h.note}</div>`;

  const voidRow = v =>
    `<div style="padding:7px 11px;background:var(--surface2);border-left:3px solid var(--accent);border-radius:0 6px 6px 0;font-size:11.5px;color:var(--text2);margin-bottom:5px">${v.note}</div>`;

  const section = (title, content, empty) =>
    `<div style="margin-bottom:16px">
       <div style="font-size:11px;font-weight:700;text-transform:uppercase;color:var(--text3);margin-bottom:8px">${title}</div>
       ${content || `<div style="font-size:12px;color:var(--text3);padding:6px">${empty}</div>`}
     </div>`;

  return `
    ${section('🔺 Buy Side Liquidity (BSL) — above price',
      bsl.map(b => liqRow(b, 'var(--red)', '🔺')).join(''),
      'No BSL pools identified above current price')}

    ${section('🔻 Sell Side Liquidity (SSL) — below price',
      ssl.map(b => liqRow(b, 'var(--green)', '🔻')).join(''),
      'No SSL pools identified below current price')}

    ${section('📏 Equal Highs (EQH) — resting BSL',
      eqh.map(e => liqRow(e, 'var(--red)', '📏')).join(''),
      'No equal highs detected')}

    ${section('📏 Equal Lows (EQL) — resting SSL',
      eql.map(e => liqRow(e, 'var(--green)', '📏')).join(''),
      'No equal lows detected')}

    ${section('🎣 Stop Hunts / Liquidity Sweeps',
      hunts.map(huntRow).join(''),
      'No stop hunts detected in recent candles')}

    ${section('⬜ Liquidity Voids — price will fill',
      voids.map(voidRow).join(''),
      'No significant liquidity voids')}
  `;
}

/* ── Tab 4: Zones ──────────────────────────────── */
function smcZonesTab(d) {
  const zones = d.zones || {};
  const obs   = zones.order_blocks   || [];
  const fvgs  = zones.fvg            || [];
  const ifvgs = zones.ifvg           || [];
  const bprs  = zones.bpr            || [];
  const ds    = zones.demand_supply  || {};
  const dr    = zones.dealing_range  || {};

  const obRow = ob => {
    const isBull = ob.bias === 'bullish';
    const typeColors = {active:isBull?'var(--green)':'var(--red)', mitigation:'var(--yellow)', breaker:'#7c3aed'};
    const c = typeColors[ob.ob_type] || 'var(--text3)';
    return `<div style="padding:8px 11px;background:var(--surface2);border-left:3px solid ${c};border-radius:0 6px 6px 0;margin-bottom:6px;font-size:12px;color:var(--text2)${ob.near?';outline:1.5px solid '+c+';outline-offset:-1px':''}">
      <div style="display:flex;justify-content:space-between">
        <strong style="color:${c}">${ob.note}</strong>
        ${ob.near?'<span style="font-size:10px;font-weight:700;color:'+c+'">● NEAR</span>':''}
      </div>
      <div style="font-size:11px;color:var(--text3);margin-top:2px;font-family:var(--mono)">₹${fmt(ob.bottom)} – ₹${fmt(ob.top)} | Mid ₹${fmt(ob.mid)}</div>
    </div>`;
  };

  const fvgRow = f => {
    const isBull = f.type==='bullish_fvg'||f.type==='ifvg_bullish';
    const c = isBull ? 'var(--blue)' : 'var(--red)';
    return `<div style="padding:8px 11px;background:var(--surface2);border-left:3px solid ${c};border-radius:0 6px 6px 0;margin-bottom:6px;font-size:12px;color:var(--text2)${f.in_zone?';outline:1.5px solid '+c+';outline-offset:-1px':''}">
      <div style="display:flex;justify-content:space-between">
        <span>${f.note}</span>
        ${f.in_zone?`<span style="font-size:10px;font-weight:700;color:${c}">● IN GAP</span>`:''}
      </div>
      <div style="font-size:11px;color:var(--text3);margin-top:2px;font-family:var(--mono)">₹${fmt(f.bottom)} – ₹${fmt(f.top)} | Mid ₹${fmt(f.mid)}</div>
    </div>`;
  };

  const bprRow = b =>
    `<div style="padding:8px 11px;background:rgba(124,58,237,0.06);border-left:3px solid #7c3aed;border-radius:0 6px 6px 0;margin-bottom:6px;font-size:12px;color:var(--text2)">
      <strong style="color:#7c3aed">${b.note}</strong>
      <div style="font-size:11px;color:var(--text3);margin-top:2px;font-family:var(--mono)">₹${fmt(b.bottom)} – ₹${fmt(b.top)}</div>
    </div>`;

  const dsRow = (z, isBull) => {
    const c = isBull ? 'var(--green)' : 'var(--red)';
    return `<div style="padding:8px 11px;background:var(--surface2);border-left:3px solid ${c};border-radius:0 6px 6px 0;margin-bottom:6px;font-size:12px;color:var(--text2)${z.near?';outline:1.5px solid '+c+';outline-offset:-1px':''}">
      <div style="display:flex;justify-content:space-between">
        <span>${z.note}</span>
        ${z.near?`<span style="font-size:10px;font-weight:700;color:${c}">● NEAR</span>`:''}
      </div>
    </div>`;
  };

  const section = (title, content, empty) =>
    `<div style="margin-bottom:16px">
       <div style="font-size:11px;font-weight:700;text-transform:uppercase;color:var(--text3);margin-bottom:8px">${title}</div>
       ${content || `<div style="font-size:12px;color:var(--text3);padding:6px">${empty}</div>`}
     </div>`;

  // Dealing range visual bar
  const drBar = dr.pct != null ? (() => {
    const pct = Math.max(0, Math.min(100, dr.pct));
    return `<div style="margin-bottom:16px">
      <div style="font-size:11px;font-weight:700;text-transform:uppercase;color:var(--text3);margin-bottom:8px">📐 Dealing Range (Premium / Discount)</div>
      <div style="padding:10px 14px;background:var(--surface2);border-radius:8px">
        <div style="display:flex;justify-content:space-between;font-size:11px;color:var(--text3);margin-bottom:6px">
          <span>₹${fmt(dr.low)}</span><span>EQ ₹${fmt(dr.eq)}</span><span>₹${fmt(dr.high)}</span>
        </div>
        <div style="height:8px;background:linear-gradient(to right,var(--green),var(--yellow),var(--red));border-radius:4px;position:relative">
          <div style="position:absolute;top:-3px;left:${pct}%;transform:translateX(-50%);width:14px;height:14px;background:var(--text);border-radius:50%;border:2px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,0.3)"></div>
        </div>
        <div style="font-size:11px;color:var(--text3);margin-top:6px">${dr.note||''}</div>
      </div>
    </div>`;
  })() : '';

  return drBar
    + section('📦 Order Blocks (Active / Mitigation / Breaker)',
        obs.map(obRow).join(''),
        'No order blocks detected in recent candles')
    + (bprs.length ? section('⬛ Balanced Price Range (Dual Imbalance — Highest Priority)',
        bprs.map(bprRow).join(''), '') : '')
    + section('⬜ Fair Value Gaps',
        fvgs.map(fvgRow).join(''),
        'No unfilled FVGs')
    + (ifvgs.length ? section('🔄 Inverse FVGs (Filled → Flipped)',
        ifvgs.map(fvgRow).join(''), '') : '')
    + section('🟢 Demand Zones',
        (ds.demand_zones||[]).map(z=>dsRow(z,true)).join(''),
        'No demand zones identified')
    + section('🔴 Supply Zones',
        (ds.supply_zones||[]).map(z=>dsRow(z,false)).join(''),
        'No supply zones identified');
}

/* ── AI Chat ──────────────────────────────────── */
/* ── AI Chat ──────────────────────────────────── */
async function chat() {
  const inp = el('ci'); if (!inp) return;
  const q = inp.value.trim(); if (!q) return;
  const msgs = el('chatMsgs');
  if (msgs) msgs.innerHTML += `<div class="msg msg-u">${q}</div>`;
  inp.value = '';
  const btn = el('chatBtn');
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span>'; }
  const thinking = document.createElement('div');
  thinking.className = 'msg msg-a'; thinking.textContent = 'Thinking...';
  if (msgs) { msgs.appendChild(thinking); msgs.scrollTop = msgs.scrollHeight; }
  try {
    const r = await fetch('/api/ai_ask', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question: q })
    }).then(r => r.json());
    thinking.innerHTML = '🤖 &nbsp;' + (r.answer || 'No response.');
  } catch (e) { thinking.innerHTML = '❌ Error: ' + e; }
  if (btn) { btn.disabled = false; btn.innerHTML = 'Send →'; }
  if (msgs) msgs.scrollTop = msgs.scrollHeight;
}
function qa(b) { const i = el('ci'); if (i) { i.value = b.textContent; chat(); } }

/* ── Settings ─────────────────────────────────── */
async function loadSettings() {
  try {
    const c = await fetch('/api/config').then(r => r.json());
    const s = (id, v) => { const e = el(id); if (e) e.value = v; };
    s('s_key',    c.api_key||'');
    s('s_sec',    c.api_secret||'');
    s('s_claude', c.claude_api_key||'');
    s('s_cap',    c.capital||100000);
    s('s_risk',   (c.max_risk||0.02)*100);
    s('s_sw',     (c.swing_watchlist||[]).join(', '));
    s('s_fn',     (c.fno_watchlist||[]).join(', '));
  } catch (e) {}
}

async function saveSettings() {
  const g = id => { const e = el(id); return e ? e.value.trim() : ''; };
  const cfg = {
    api_key:          g('s_key'),
    api_secret:       g('s_sec'),
    claude_api_key:   g('s_claude'),
    capital:          parseInt(g('s_cap'))||100000,
    max_risk:         (parseFloat(g('s_risk'))||2) / 100,
    swing_watchlist:  g('s_sw').split(',').map(s=>s.trim()).filter(Boolean),
    fno_watchlist:    g('s_fn').split(',').map(s=>s.trim()).filter(Boolean),
  };
  await fetch('/api/config', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(cfg) });
  await checkAuth();
  toast('Settings saved!', 'green');
}

/* ── Toast ────────────────────────────────────── */
function toast(msg, type='green') {
  const t = el('toast'); if (!t) return;
  t.textContent = msg;
  t.className = `show ${type}`;
  clearTimeout(t._timer);
  t._timer = setTimeout(() => t.classList.remove('show'), 3500);
}


/* ── Adjustment Theory ─────────────────────────── */
let adjAutoInterval = null;
let adjCountdownInterval = null;

function startAdjCountdown() {
  if (adjCountdownInterval) clearInterval(adjCountdownInterval);
  adjCountdownInterval = setInterval(() => {
    const now = new Date();
    const exp = new Date(); exp.setHours(15,25,0,0);
    const diff = Math.max(0, Math.floor((exp - now)/1000));
    const badge = el('adjTimerBadge'), label = el('adjCountdown');
    if (!diff) { if(badge) badge.style.display='none'; clearInterval(adjCountdownInterval); return; }
    const m = Math.floor(diff/60), s = diff%60;
    if (label) label.textContent = String(m).padStart(2,'0')+':'+String(s).padStart(2,'0');
    if (badge) {
      badge.style.display = 'inline-flex';
      if (m < 5)       { badge.style.background='#fef2f2'; badge.style.color='#dc2626'; badge.style.borderColor='#fca5a5'; }
      else if (m < 20) { badge.style.background='#fef3c7'; badge.style.color='#d97706'; badge.style.borderColor='#fde68a'; }
      else             { badge.style.background='#f0fdf4'; badge.style.color='#16a34a'; badge.style.borderColor='#bbf7d0'; }
    }
  }, 1000);
}

async function loadAdjustment(forceRefresh) {
  if (!isAuth) { htm('adjContent', '<div class="empty"><p>Login to Zerodha first</p></div>'); return; }
  htm('adjContent', '<div class="empty"><div class="empty-icon"><span class="spinner"></span></div><p>Scanning for adjustment opportunities...</p></div>');
  try {
    const url = forceRefresh ? '/api/adjustment/refresh' : '/api/adjustment';
    const method = forceRefresh ? 'POST' : 'GET';
    const d = await fetch(url, { method }).then(r => r.json());
    renderAdjustment(d);
  } catch(e) { htm('adjContent', '<div class="empty"><p>Error: '+e+'</p></div>'); }
}

function startAdjAutoRefresh() {
  if (adjAutoInterval) clearInterval(adjAutoInterval);
  show('btnAdjStop', true);
  toast('Auto-refresh ON (30s)', 'green');
  adjAutoInterval = setInterval(() => loadAdjustment(true), 30000);
}
function stopAdjAutoRefresh() {
  if (adjAutoInterval) clearInterval(adjAutoInterval);
  adjAutoInterval = null; show('btnAdjStop', false);
  toast('Auto-refresh stopped', 'yellow');
}

function renderAdjustment(d) {
  const ctx  = d.market_context || {};
  const sdata = d.straddle_data || {};
  const sigs  = d.signals || [];

  // Hard API error (network / auth failure)
  if (d.error && !Object.keys(sdata).length && !Object.keys(ctx).length) {
    htm('adjContent', renderAdjError(d.error, ctx)); return;
  }

  // Warning/info banner (shown when outside window or non-expiry day)
  const warningMsg = d.warning || d.error || null;
  const warningBanner = warningMsg
    ? '<div style="padding:12px 16px;background:#fffbeb;border:1px solid #fde68a;border-radius:10px;margin-bottom:16px;font-size:12.5px;color:#78350f;display:flex;align-items:center;gap:10px">'
      + '<span style="font-size:18px">⏳</span>'
      + '<div><strong>' + warningMsg + '</strong><br>'
      + '<span style="font-size:11.5px;opacity:.8">Live straddle data is still displayed below for preparation. Signals will appear automatically once the window opens.</span></div>'
      + '</div>'
    : '';

  // Time zone labels & colours
  const tzColor = { prime:'var(--green)', late:'var(--yellow)', warming_up:'var(--blue)', early:'var(--text3)', closed:'var(--red)' };
  const tzLabel = { prime:'🟢 PRIME WINDOW (3:00–3:15)', late:'🟡 LATE (3:15–3:20)', warming_up:'🔵 WARMING UP (2:45–3:00)', early:'⚪ Too early — wait until 2:45 PM', closed:'🔴 Window closed (after 3:20 PM)' };

  const ctxBar = '<div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:18px">'
    + '<div style="padding:8px 14px;border-radius:9px;background:var(--surface);border:1px solid var(--border);font-size:12px;font-weight:600;color:'+(tzColor[ctx.time_zone]||'var(--text2)')+'">'+( tzLabel[ctx.time_zone]||'')+'</div>'
    + (ctx.expiring_today||[]).map(i => '<div style="padding:8px 14px;border-radius:9px;background:var(--accent-l);border:1px solid #c7ceff;font-size:12px;font-weight:600;color:var(--accent)">'+i+' EXPIRY TODAY</div>').join('')
    + '<div style="padding:8px 14px;border-radius:9px;background:var(--surface2);border:1px solid var(--border);font-size:12px;color:var(--text2)">⏱ '+(ctx.dte_minutes||0)+' min to 3:25 PM</div>'
    + '<div style="margin-left:auto;padding:8px 14px;border-radius:9px;background:var(--surface2);border:1px solid var(--border);font-size:11px;color:var(--text3)">Scanned '+(ctx.current_time||'')+'</div>'
    + '</div>';

  // Straddle snapshot
  const straddleCards = Object.values(sdata).map(s => {
    const fairHalf = (s.straddle/2).toFixed(2);
    const cePct = s.straddle>0 ? Math.round(s.ce_ltp/s.straddle*100) : 50;
    const pePct = s.straddle>0 ? Math.round(s.pe_ltp/s.straddle*100) : 50;
    const ceComp = cePct < 40, peComp = pePct < 40;
    return '<div class="card" style="margin-bottom:14px">'
      + '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:13px">'
      + '<div><div style="font-size:16px;font-weight:700">'+s.index+' <span style="font-size:12px;color:var(--text3);font-weight:400">Strike '+s.strike+'</span></div>'
      + '<div style="font-size:11.5px;color:var(--text2);margin-top:2px">Spot ₹'+fmt(s.spot)+'</div></div>'
      + '<div style="text-align:right"><div style="font-size:22px;font-weight:700">₹'+fmt(s.straddle)+'</div><div style="font-size:9.5px;color:var(--text3)">STRADDLE</div></div></div>'
      + '<div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">'
      + '<div style="padding:12px;border-radius:8px;background:'+(ceComp?'var(--red-l)':'var(--surface2)')+';border:1px solid '+(ceComp?'#fca5a5':'var(--border)')+'"><div style="font-size:9px;font-weight:700;letter-spacing:.6px;text-transform:uppercase;color:var(--text3);margin-bottom:5px">CALL (CE)'+(ceComp?' ⚡ CRUSHED':'')+'</div><div style="font-size:22px;font-weight:700;font-family:var(--mono);color:'+(ceComp?'var(--red)':'var(--text)')+'">₹'+fmt(s.ce_ltp)+'</div><div style="font-size:10.5px;color:var(--text3);margin-top:3px">'+cePct+'% of straddle · Fair ≈ ₹'+fairHalf+'</div></div>'
      + '<div style="padding:12px;border-radius:8px;background:'+(peComp?'var(--red-l)':'var(--surface2)')+';border:1px solid '+(peComp?'#fca5a5':'var(--border)')+'"><div style="font-size:9px;font-weight:700;letter-spacing:.6px;text-transform:uppercase;color:var(--text3);margin-bottom:5px">PUT (PE)'+(peComp?' ⚡ CRUSHED':'')+'</div><div style="font-size:22px;font-weight:700;font-family:var(--mono);color:'+(peComp?'var(--red)':'var(--text)')+'">₹'+fmt(s.pe_ltp)+'</div><div style="font-size:10.5px;color:var(--text3);margin-top:3px">'+pePct+'% of straddle · Fair ≈ ₹'+fairHalf+'</div></div>'
      + '</div>'
      + (s.note ? '<div style="margin-top:10px;font-size:11.5px;color:var(--text2);padding:9px 12px;background:var(--surface2);border-radius:7px">'+s.note+'</div>' : '')
      + '</div>';
  }).join('') || '<div class="empty"><p>No straddle data fetched</p></div>';

  // Signal cards
  const sigCards = sigs.length ? sigs.map(renderAdjSignal).join('')
    : '<div class="empty" style="padding:28px 18px">'
    + '<div class="empty-icon">⚖️</div>'
    + '<p style="font-weight:600;color:var(--text2);margin-bottom:5px">No compressed premiums right now</p>'
    + '<p style="font-size:12px;max-width:280px;margin:0 auto">Both legs near fair value. Wait for market to move one side — the beaten leg becomes the trade. Refresh every 30s.</p>'
    + '</div>';

  // Nav badge
  const nb = el('nb-adjustment');
  if (nb) { nb.textContent = sigs.length>0 ? sigs.length : 'EXPIRY'; nb.style.background = sigs.length>0?'var(--green-l)':'#fef3c7'; nb.style.color = sigs.length>0?'var(--green)':'#d97706'; }

  htm('adjContent',
    warningBanner
    + ctxBar
    + '<div class="g2">'
    + '<div><div class="sh"><div class="st">📊 Live Straddle Monitor</div></div>'+straddleCards+'</div>'
    + '<div><div class="sh"><div class="st">⚡ Trade Signals</div>'+(sigs.length?'<span class="badge bg">'+sigs.length+' signal'+(sigs.length>1?'s':'')+'</span>':'<span class="badge bn">Watching</span>')+'</div>'+sigCards+'</div>'
    + '</div>'
  );
}

function renderAdjSignal(s) {
  const cc = c => c>=75?'var(--green)':c>=60?'var(--yellow)':'var(--text3)';
  const tzNote = { prime:'Best window ✓', late:'Late — tight SL', warming_up:'Early — wider SL' };
  return '<div style="background:var(--surface);border:1.5px solid '+(s.leg==='CE'?'#60a5fa':'#f472b6')+';border-radius:12px;padding:18px;margin-bottom:12px;box-shadow:var(--shadow)">'

    // Headline
    + '<div style="background:'+(s.leg==='CE'?'var(--blue-l)':'var(--red-l)')+';border-radius:8px;padding:13px 15px;margin-bottom:14px;border:1px solid '+(s.leg==='CE'?'#bfdbfe':'#fecdd3')+'">'
    + '<div style="font-size:9.5px;font-weight:700;letter-spacing:.8px;text-transform:uppercase;color:var(--text3);margin-bottom:5px">ADJUSTMENT SIGNAL</div>'
    + '<div style="font-size:15px;font-weight:700;color:var(--text);line-height:1.6">'+s.signal_text+'</div>'
    + '</div>'

    // Levels grid
    + '<div style="display:grid;grid-template-columns:repeat(5,1fr);gap:7px;padding:11px;background:var(--surface2);border-radius:8px;border:1px solid var(--border);margin-bottom:12px">'
    + '<div class="lv"><div class="lbl">ENTRY</div><div class="val v-entry">₹'+fmt(s.entry)+'</div></div>'
    + '<div class="lv"><div class="lbl">STOP LOSS<br><span style="font-size:8px">'+s.sl_pct+'% below</span></div><div class="val v-sl">₹'+fmt(s.sl)+'</div></div>'
    + '<div class="lv"><div class="lbl">TARGET 1<br><span style="font-size:8px;color:var(--green)">+'+s.roi_t1+'%</span></div><div class="val v-t1">₹'+fmt(s.target1)+'</div></div>'
    + '<div class="lv"><div class="lbl">TARGET 2<br><span style="font-size:8px;color:var(--green)">+'+s.roi_t2+'%</span></div><div class="val v-t2">₹'+fmt(s.target2)+'</div></div>'
    + '<div class="lv"><div class="lbl">PYRAMID<br><span style="font-size:8px">add if dips</span></div><div class="val" style="color:var(--purple)">₹'+fmt(s.pyramid_add)+'</div></div>'
    + '</div>'

    // Correct value box
    + '<div style="padding:12px 14px;background:#fffbeb;border:1px solid #fde68a;border-radius:8px;margin-bottom:11px">'
    + '<div style="font-size:9.5px;font-weight:700;letter-spacing:.6px;text-transform:uppercase;color:#92400e;margin-bottom:5px">💡 CORRECT / FAIR VALUE</div>'
    + '<div style="font-size:12px;color:#78350f;line-height:1.7">'+s.correct_value_note+'</div>'
    + '</div>'

    // Why box
    + '<div style="padding:11px 13px;background:var(--purple-l);border:1px solid #d8b4fe;border-radius:8px;margin-bottom:11px;font-size:12px;color:var(--text2);line-height:1.7">'
    + '🧠 <strong style="color:var(--text)">Why this trade:</strong> '+s.why_note
    + '</div>'

    // Stats
    + '<div style="display:flex;gap:9px;flex-wrap:wrap;align-items:center">'
    + '<div style="font-size:20px;font-weight:700;color:'+cc(s.confidence)+'">'+s.confidence+'%</div>'
    + '<div style="font-size:10px;color:var(--text3)">confidence</div>'
    + '<div style="width:1px;height:18px;background:var(--border);margin:0 3px"></div>'
    + '<span class="badge '+(s.leg==='CE'?'bb':'br')+'">'+s.leg+'</span>'
    + '<span class="badge ba">'+s.strike+'</span>'
    + '<span class="badge bn">'+s.dte_minutes+'min left</span>'
    + '<span class="badge '+(s.time_zone==='prime'?'bg':s.time_zone==='late'?'by':'bb')+'">'+(tzNote[s.time_zone]||s.time_zone)+'</span>'
    + '<div style="margin-left:auto;font-size:11px;color:var(--text3)">Crushed '+s.compression_pct+'% below fair</div>'
    + '</div>'
    + '</div>';
}

function renderAdjError(msg, ctx) {
  var expText = (ctx && ctx.expiring_today && ctx.expiring_today.length)
    ? "Today expiry: <strong>" + ctx.expiring_today.join(", ") + "</strong>"
    : "No index expiry today.";
  var ctxLine = ctx
    ? "<div style=\"margin-top:10px;font-size:12px;color:var(--text2)\">" + expText + " &nbsp;·&nbsp; Time: " + (ctx.current_time || "-") + " &nbsp;·&nbsp; " + (ctx.dte_minutes || 0) + " min to 3:25 PM</div>"
    : "";
  return "<div style=\"max-width:520px;margin:40px auto;text-align:center;padding:36px;background:var(--surface);border:1px solid var(--border);border-radius:14px\">"
    + "<div style=\"font-size:40px;margin-bottom:14px\">⚖️</div>"
    + "<div style=\"font-size:15px;font-weight:700;color:var(--text);margin-bottom:9px\">" + (msg || "") + "</div>"
    + "<div style=\"font-size:12.5px;color:var(--text2);line-height:1.7\">Adjustment Theory only works on <strong>expiry day</strong> between <strong>2:45 PM - 3:20 PM</strong>.</div>"
    + ctxLine
    + "<div style=\"margin-top:18px;padding:12px 14px;background:var(--accent-l);border-radius:8px;font-size:12px;color:var(--accent);text-align:left;line-height:1.8\">"
    + "<strong>Expiry schedule:</strong><br>"
    + "Mon: MIDCPNIFTY &nbsp; Tue: FINNIFTY &nbsp; Wed: BANKNIFTY<br>"
    + "Thu: NIFTY &nbsp; Fri: SENSEX"
    + "</div></div>";
}

/* ═══════════════════════════════════════════════════════════════
   SWING — Price Action Cards + DB Sync + Grade Filter
   ═══════════════════════════════════════════════════════════════ */

let _swingFilter = 'all';

function filterSwing(grade) {
  _swingFilter = grade;
  document.querySelectorAll('.swing-grade-btn').forEach(b => {
    var isActive = b.dataset.grade === grade;
    b.style.background = isActive ? 'var(--accent)' : 'transparent';
    b.style.color      = isActive ? '#fff' : (
      b.dataset.grade === 'A'     ? 'var(--green)'  :
      b.dataset.grade === 'B'     ? 'var(--yellow)' :
      b.dataset.grade === 'LONG'  ? 'var(--green)'  :
      b.dataset.grade === 'SHORT' ? 'var(--red)'    : 'var(--text3)'
    );
  });
  htm('swingCards', R.swing?.length
    ? renderSwingCards(R.swing, grade)
    : EMP('📈', 'Run Swing scan'));
}

function renderSwingCards(results, gradeFilter) {
  var filtered = results.filter(function(t) {
    if (gradeFilter === 'all')   return true;
    if (gradeFilter === 'LONG')  return t.signal === 'LONG';
    if (gradeFilter === 'SHORT') return t.signal === 'SHORT';
    return t.grade === gradeFilter;
  });
  if (!filtered.length) return EMP('📈', 'No setups match this filter');
  return filtered.map(renderSwingPA).join('');
}

function renderSwingPA(t) {
  var isLong   = t.signal === 'LONG';
  var grade    = t.grade || 'B';
  var gradeCol = grade === 'A' ? 'var(--green)' : grade === 'B' ? 'var(--yellow)' : 'var(--text3)';
  var conf     = t.confidence || 70;
  var dirArrow = isLong ? '▲' : '▼';
  var dirCol   = isLong ? 'var(--green)' : 'var(--red)';

  var levelBadge = t.level_type
    ? '<span class="badge bb">' + t.level_type + '</span>'
    : '';
  var volBadge = t.vol_surge
    ? '<span class="badge bo">🔥 Vol ' + t.vol_ratio + '×</span>'
    : (t.vol_ratio > 1 ? '<span class="badge bn">Vol ' + t.vol_ratio + '×</span>' : '');

  var statsRow = '<div class="tc-stats">'
    + '<span>Hold <strong>' + (t.holding_days || '5–12d') + '</strong></span>'
    + '<span>R:R <strong style="color:var(--accent)">' + (t.rr_ratio || '—') + '</strong></span>'
    + (t.qty     ? '<span>Qty <strong style="color:var(--accent)">' + t.qty + ' shares</strong></span>' : '')
    + (t.max_loss? '<span>Max Loss <strong style="color:var(--red)">₹' + fmt(t.max_loss) + '</strong></span>' : '')
    + (t.ema21  ? '<span>EMA21 <strong>₹' + fmt(t.ema21) + '</strong></span>' : '')
    + (t.ema50  ? '<span>EMA50 <strong>₹' + fmt(t.ema50) + '</strong></span>' : '')
    + (t.w52_high ? '<span>52W H <strong>₹' + fmt(t.w52_high) + '</strong></span>' : '')
    + (t.all_setups > 1 ? '<span style="color:var(--accent)">+' + (t.all_setups-1) + ' more setups</span>' : '')
    + '</div>';

  var keyLevelBox = t.key_level
    ? '<div style="margin:10px 0;padding:8px 12px;background:' + (isLong ? 'rgba(0,200,100,0.07)' : 'rgba(240,60,60,0.07)') + ';border-left:3px solid ' + dirCol + ';border-radius:0 6px 6px 0;font-size:12px;color:var(--text2)">'
      + '📍 Key level: <strong style="color:' + dirCol + '">₹' + fmt(t.key_level) + '</strong>'
      + (t.level_type ? ' (' + t.level_type + ')' : '') + '</div>'
    : '';

  var noteBox = t.note
    ? '<div style="margin-top:8px;font-size:12px;color:var(--text2);line-height:1.7;padding:9px 11px;background:var(--surface2);border-radius:6px">'
      + t.note + '</div>'
    : '';

  return '<div class="tc ' + (isLong ? 'long' : 'short') + '" style="margin-bottom:14px">'
    + '<div class="tc-head"><div>'
    + '<div class="tc-sym"><span style="color:' + dirCol + ';margin-right:4px">' + dirArrow + '</span>'
    + t.symbol + '</div>'
    + '<div class="tc-meta" style="margin-top:6px">'
    + '<span class="badge ' + (isLong ? 'bg' : 'br') + '">' + t.signal + '</span>'
    + '<span class="badge bb">' + (t.pattern || '—') + '</span>'
    + levelBadge + volBadge
    + '</div></div>'
    + '<div style="text-align:right">'
    + '<div style="display:inline-block;padding:4px 12px;border-radius:8px;border:1.5px solid ' + gradeCol + ';background:' + gradeCol + '18">'
    + '<div style="font-size:18px;font-weight:800;color:' + gradeCol + ';line-height:1">' + grade + '</div>'
    + '<div style="font-size:9.5px;color:var(--text3);margin-top:1px">GRADE</div></div>'
    + '<div style="font-size:11px;color:var(--text3);margin-top:4px">' + conf + '% conf</div>'
    + '</div></div>'
    + '<div class="tc-levels" style="grid-template-columns:repeat(5,1fr);margin-top:12px">'
    + '<div class="lv"><div class="lbl">LTP</div><div class="val">₹' + fmt(t.ltp) + '</div></div>'
    + '<div class="lv"><div class="lbl">Entry</div><div class="val v-entry">₹' + fmt(t.entry) + '</div></div>'
    + '<div class="lv"><div class="lbl">SL</div><div class="val v-sl">₹' + fmt(t.sl) + ' <span style="font-size:9px;color:var(--red)">(' + (t.sl_pct||0) + '%)</span></div></div>'
    + '<div class="lv"><div class="lbl">Target 1</div><div class="val v-t1">₹' + fmt(t.target1) + '</div></div>'
    + '<div class="lv"><div class="lbl">Target 2</div><div class="val v-t2">₹' + fmt(t.target2) + '</div></div>'
    + '</div>'
    + keyLevelBox
    + statsRow
    + noteBox
    + '</div>';
}

/* ═══════════════════════════════════════════════════════════════
   HIGH CONVICTION SWING — RS Leaders, Pocket Pivots, Tight Coils
   ═══════════════════════════════════════════════════════════════ */

let _hcFilter = 'all';

function filterHC(filter) {
  _hcFilter = filter;
  document.querySelectorAll('.hc-filter-btn').forEach(b => {
    var active = b.dataset.filter === filter;
    b.style.background = active ? 'var(--accent)' : 'transparent';
    b.style.color      = active ? '#fff' : (
      b.dataset.filter === 'A'          ? 'var(--green)'  :
      b.dataset.filter === 'RS Breakout'? 'var(--accent)' :
      b.dataset.filter === 'Pocket Pivot'? '#7c3aed'      :
      b.dataset.filter === 'Rotation'   ? 'var(--orange)' : 'var(--text2)'
    );
  });
  var results = R?.hcswing || [];
  htm('hcCards', results.length ? renderHCCards(results, filter) : EMP('🔥', 'Run scan'));
}

function renderHCCards(results, filter) {
  filter = filter || _hcFilter;
  var filtered = filter === 'all' ? results : results.filter(function(t) {
    if (filter === 'A')           return t.grade === 'A';
    if (filter === 'Rotation')    return (t.setup || '').includes('Rotation');
    return (t.setup || '').includes(filter);
  });
  if (!filtered.length) return EMP('🔥', 'No setups match this filter');
  return filtered.map(renderHCCard).join('');
}

function renderHCCard(t) {
  var isLong   = t.signal === 'LONG';
  var dirCol   = isLong ? 'var(--green)' : 'var(--red)';
  var gradeBg  = t.grade === 'A' ? 'rgba(0,200,100,0.08)' : 'rgba(255,180,0,0.06)';
  var gradeCol = t.grade === 'A' ? 'var(--green)' : 'var(--yellow)';

  // Setup type badge color
  var setupColors = {
    'VCP':                    ['#e0f2fe','#0369a1'],
    'Stage 2 Pullback':       ['#d1fae5','#065f46'],
    'RS Breakout':            ['#eff6ff','#1d4ed8'],
    'RS Leader Pullback':     ['#f0fdf4','#15803d'],
    'Tight Coil Breakout':    ['#fdf4ff','#7c3aed'],
    'Pocket Pivot':           ['#fff7ed','#c2410c'],
    'Sector Rotation':        ['#fefce8','#a16207'],
    'Sector Rotation (Market Defensive)': ['#fefce8','#a16207'],
  };
  var sc = setupColors[t.setup] || ['var(--surface2)','var(--text2)'];

  // RS indicator bar
  var rs_pct = t.rs_pct || 0;
  var rsColor = rs_pct >= 5 ? 'var(--green)' : rs_pct >= 0 ? 'var(--accent)' : 'var(--red)';
  var rsBar = '<div style="display:flex;align-items:center;gap:6px;margin-bottom:10px">'
    + '<div style="font-size:10px;color:var(--text3);min-width:80px">RS vs Nifty</div>'
    + '<div style="flex:1;height:5px;background:var(--surface2);border-radius:3px;overflow:hidden">'
    + '<div style="height:100%;width:' + Math.min(100, Math.max(0, 50 + rs_pct * 3)) + '%;background:' + rsColor + ';border-radius:3px"></div></div>'
    + '<div style="font-size:11px;font-weight:700;color:' + rsColor + '">' + (rs_pct >= 0 ? '+' : '') + fmt(rs_pct) + '%</div>'
    + '</div>';

  // 52W high proximity
  var w52bar = t.w52_high ? (function() {
    var pct = Math.round((t.ltp / t.w52_high) * 100);
    return '<div style="display:flex;align-items:center;gap:6px;margin-bottom:10px">'
      + '<div style="font-size:10px;color:var(--text3);min-width:80px">52W High</div>'
      + '<div style="flex:1;height:5px;background:var(--surface2);border-radius:3px;overflow:hidden">'
      + '<div style="height:100%;width:' + pct + '%;background:var(--accent);border-radius:3px"></div></div>'
      + '<div style="font-size:11px;font-weight:600;color:var(--text2)">' + pct + '%</div>'
      + '</div>';
  })() : '';

  // Accumulation bar
  var accumPct = Math.round((t.accum_ratio || 0.5) * 100);
  var accumCol = accumPct >= 60 ? 'var(--green)' : accumPct >= 50 ? 'var(--yellow)' : 'var(--red)';
  var accumBar = '<div style="display:flex;align-items:center;gap:6px;margin-bottom:12px">'
    + '<div style="font-size:10px;color:var(--text3);min-width:80px">Accumulation</div>'
    + '<div style="flex:1;height:5px;background:var(--surface2);border-radius:3px;overflow:hidden">'
    + '<div style="height:100%;width:' + accumPct + '%;background:' + accumCol + ';border-radius:3px"></div></div>'
    + '<div style="font-size:11px;font-weight:600;color:' + accumCol + '">' + accumPct + '%</div>'
    + '</div>';

  // Market context strip (shows when this is a rotation play)
  var nifty_ret_20d = t.nifty_ret_20d || 0;
  var stock_ret_20d = t.stock_ret_20d || 0;
  var mktStrip = (nifty_ret_20d < -1) ?
    '<div style="padding:5px 10px;background:rgba(239,68,68,0.06);border-left:3px solid var(--red);border-radius:0 5px 5px 0;font-size:11px;color:var(--text3);margin-bottom:10px">'
    + '⚠ Nifty down ' + Math.abs(nifty_ret_20d).toFixed(1) + '% (20d) — this stock still up ' + (stock_ret_20d >= 0 ? '+' : '') + stock_ret_20d.toFixed(1) + '% → pure RS strength</div>'
    : '';

  // All setups found badge
  var allSetups = (t.all_setups || []).length > 1 ?
    '<span style="padding:2px 7px;border-radius:10px;background:rgba(99,102,241,0.1);color:#4f46e5;border:1px solid rgba(99,102,241,0.2);font-size:10px;margin-left:4px">+'
    + ((t.all_setups || []).length - 1) + ' more</span>' : '';

  return '<div class="tc long" style="margin-bottom:14px">'
    // Header
    + '<div class="tc-head">'
    + '<div>'
    + '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">'
    + '<div class="tc-sym">' + t.symbol + '</div>'
    + '<span style="padding:3px 9px;border-radius:12px;background:' + sc[0] + ';color:' + sc[1] + ';border:1px solid ' + sc[1] + '33;font-size:11px;font-weight:600">' + (t.setup || '') + '</span>'
    + allSetups
    + '</div>'
    + '<div class="tc-meta" style="margin-top:5px;flex-wrap:wrap;gap:4px">'
    + '<span class="badge bg">LONG</span>'
    + '<span class="badge" style="background:' + gradeBg + ';color:' + gradeCol + ';border:1px solid ' + gradeCol + '44">Grade ' + t.grade + '</span>'
    + '<span class="badge" style="background:var(--surface2);color:var(--text2)">⏱ ' + (t.holding_days || '') + '</span>'
    + (t.accum_strong ? '<span class="badge" style="background:rgba(0,200,100,0.1);color:var(--green);border:1px solid rgba(0,200,100,0.2)">📦 Accumulation</span>' : '')
    + '</div></div>'
    + '<div style="text-align:right">'
    + '<div class="acc-badge"><div class="acc-score" style="color:' + confColor(t.confidence) + '">' + t.confidence + '%</div><div class="acc-grade">conf</div></div>'
    + '<div style="font-size:10px;color:var(--text3);margin-top:2px">R:R ' + (t.rr_ratio || '—') + '</div>'
    + '</div></div>'
    // RS / 52W / Accum bars
    + '<div style="margin:12px 0 0">' + rsBar + w52bar + accumBar + mktStrip + '</div>'
    // Levels grid
    + '<div class="tc-levels" style="grid-template-columns:repeat(5,1fr)">'
    + '<div class="lv"><div class="lbl">LTP</div><div class="val">₹' + fmt(t.ltp) + '</div></div>'
    + '<div class="lv"><div class="lbl">Entry</div><div class="val v-entry">₹' + fmt(t.entry) + '</div></div>'
    + '<div class="lv"><div class="lbl">Stop Loss</div><div class="val v-sl">₹' + fmt(t.sl) + ' <span style="font-size:9px">(' + fmt(t.sl_pct) + '%)</span></div></div>'
    + '<div class="lv"><div class="lbl">Target 1</div><div class="val v-t1">₹' + fmt(t.target1) + '</div></div>'
    + '<div class="lv"><div class="lbl">Target 2</div><div class="val v-t2">₹' + fmt(t.target2) + '</div></div>'
    + '</div>'
    // Position info
    + '<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:10px 0">'
    + '<div style="padding:7px;background:var(--surface2);border-radius:6px;text-align:center"><div style="font-size:9.5px;color:var(--text3)">Qty (2% risk)</div><div style="font-size:14px;font-weight:700;color:var(--accent)">' + (t.qty || 1) + '</div></div>'
    + '<div style="padding:7px;background:rgba(255,60,60,0.06);border-radius:6px;text-align:center"><div style="font-size:9.5px;color:var(--text3)">Max Loss</div><div style="font-size:14px;font-weight:700;color:var(--red)">₹' + Number(t.max_loss || 0).toLocaleString('en-IN') + '</div></div>'
    + '<div style="padding:7px;background:rgba(0,200,100,0.06);border-radius:6px;text-align:center"><div style="font-size:9.5px;color:var(--text3)">Max Gain</div><div style="font-size:14px;font-weight:700;color:var(--green)">₹' + Number(t.max_gain || 0).toLocaleString('en-IN') + '</div></div>'
    + '</div>'
    // Note
    + '<div style="padding:9px 12px;background:rgba(0,100,255,0.04);border:1px solid rgba(0,100,255,0.12);border-radius:6px;font-size:12px;color:var(--text2);line-height:1.6">🔥 ' + (t.note || '') + '</div>'
    + '</div>';
}

/* ── DB Sync ────────────────────────────────────── */
var _syncPoll = null;

async function syncDB(force) {
  var btn = force ? event.target : event.target;
  btn.disabled = true;
  btn.textContent = '⏳ Syncing...';
  set('swingSyncStatus', 'syncing...');
  try {
    await fetch('/api/sync/start', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({force: force})
    });
    _startSyncPoll();
  } catch(e) {
    set('swingSyncStatus', 'sync error');
    btn.disabled = false;
    btn.textContent = force ? '↺ Force Sync' : '⬇ Sync DB';
  }
}

function _startSyncPoll() {
  if (_syncPoll) clearInterval(_syncPoll);
  _syncPoll = setInterval(async function() {
    try {
      var d = await fetch('/api/sync/status').then(r => r.json());
      var st = d.status || '';
      set('swingSyncStatus', st);
      if (!d.running) {
        clearInterval(_syncPoll); _syncPoll = null;
        var stats = d.db || {};
        set('swingSyncStatus',
          stats.symbols
            ? stats.symbols + ' stocks · ' + (stats.daily_rows||0).toLocaleString('en-IN') + ' daily rows · last: ' + (stats.last_sync||'—')
            : st
        );
        document.querySelectorAll('[onclick*="syncDB"]').forEach(b => {
          b.disabled = false;
          if (b.textContent.includes('Force')) b.textContent = '↺ Force Sync';
          else b.textContent = '⬇ Sync DB';
        });
      }
    } catch(e) { clearInterval(_syncPoll); _syncPoll = null; }
  }, 1500);
}

// On page load, fetch sync status to populate DB stats line
async function initSwingSyncStatus() {
  try {
    var d = await fetch('/api/sync/status').then(r => r.json());
    var stats = d.db || {};
    if (stats.symbols) {
      set('swingSyncStatus',
        stats.symbols + ' stocks · ' + (stats.daily_rows||0).toLocaleString('en-IN') + ' daily rows · last: ' + (stats.last_sync||'—'));
    }
  } catch(e) {}
}

/* ── Cache utilities ───────────────────────────── */
async function clearCacheAndRescan() {
  try {
    await fetch('/api/cache/clear', { method: 'POST' });
    const s = el('cacheStatusIntra');
    if (s) { s.textContent = 'cache cleared'; s.style.color = 'var(--yellow)'; }
    setTimeout(() => startScan('intraday'), 300);
  } catch(e) { console.warn('cache clear:', e); }
}

async function refreshCacheStatus() {
  try {
    const d = await fetch('/api/cache/stats').then(r => r.json());
    const s = el('cacheStatusIntra');
    if (s) {
      s.textContent = d.live + ' entries cached';
      s.style.color = d.live > 5 ? 'var(--green)' : 'var(--text3)';
    }
  } catch(e) {}
}

// Poll cache status every 30s when on intraday page
setInterval(() => {
  const pg = el('page-intraday');
  if (pg && pg.classList.contains('active')) refreshCacheStatus();
}, 30000);

/* ── Start ─────────────────────────────────────────── */
init();


/* ═══════════════════════════════════════════════════════════════
   TRADE LOG — Download + List
   ═══════════════════════════════════════════════════════════════ */

async function downloadTodayLog() {
  const btn = el('btnDownloadLog');
  if (btn) { btn.disabled = true; btn.textContent = '⏳ Generating...'; }
  try {
    const res = await fetch('/api/log/download');
    if (!res.ok) {
      const d = await res.json();
      alert(d.error || 'No log file yet. Run a scan first.');
      return;
    }
    const blob = await res.blob();
    const cd   = res.headers.get('Content-Disposition') || '';
    const name = cd.match(/filename="?([^"]+)"?/)?.[1] || 'TradeEdge_log.xlsx';
    const url  = URL.createObjectURL(blob);
    const a    = document.createElement('a');
    a.href = url; a.download = name; a.click();
    URL.revokeObjectURL(url);
  } catch(e) {
    alert('Download failed: ' + e.message);
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '📥 Download Today\'s Log'; }
  }
}

async function loadLogList() {
  try {
    const d = await fetch('/api/log/list').then(r => r.json());
    const files = d.files || [];
    const cont = el('logFileList');
    if (!cont) return;
    if (!files.length) {
      cont.innerHTML = '<div style="color:var(--text3);font-size:12px;padding:8px">No log files yet. Run a scan to create one.</div>';
      return;
    }
    cont.innerHTML = files.map(f =>
      '<div style="display:flex;align-items:center;justify-content:space-between;padding:8px 10px;border-bottom:1px solid var(--border);font-size:12.5px">'
      + '<span>' + f.name + ' <span style="color:var(--text3);font-size:11px">(' + f.size_kb + ' KB)</span></span>'
      + '<a href="/api/log/download/' + encodeURIComponent(f.name) + '" download="' + f.name + '" '
      + 'style="padding:3px 10px;background:var(--accent);color:#fff;border-radius:6px;font-size:11px;text-decoration:none">Download</a>'
      + '</div>'
    ).join('');
  } catch(e) { console.error(e); }
}


/* ═══════════════════════════════════════════════════════════════
   INDEX TREND OPTIONS — Filter + Cards
   ═══════════════════════════════════════════════════════════════ */

var _itFilter = 'all';

function filterIT(f) {
  _itFilter = f;
  document.querySelectorAll('.it-filter-btn').forEach(function(b) {
    var active = b.dataset.f === f;
    b.style.background = active ? 'var(--accent)' : 'transparent';
    b.style.color = active ? '#fff' : (
      b.dataset.f === 'CE' ? 'var(--green)' :
      b.dataset.f === 'PE' ? 'var(--red)'   :
      b.dataset.f === 'A'  ? 'var(--green)' : 'var(--text2)'
    );
  });

  // Update VIX badge on page header
  var vixBadge = el('itVixBadge');
  if (vixBadge && R.indextrend?.length) {
    var first = R.indextrend.find(function(r) { return r.vix; });
    if (first) {
      var vCol = first.vix_regime === 'normal' || first.vix_regime === 'low_vol'
               ? 'var(--green)' : first.vix_regime === 'elevated' ? 'var(--yellow)' : 'var(--red)';
      vixBadge.style.display = 'inline-block';
      vixBadge.style.background = 'var(--surface2)';
      vixBadge.style.color = vCol;
      vixBadge.textContent = 'VIX ' + first.vix + ' (' + (first.vix_regime || '') + ')';
    }
  }

  var results = R.indextrend || [];
  htm('itCards', results.length ? renderITCards(results, f) : EMP('🧭', 'Run Index Trend scan'));
}

function renderITCards(results, filter) {
  filter = filter || _itFilter;
  var filtered = results.filter(function(t) {
    if (t.vix_blocked) return true;          // always show the blocked card
    if (filter === 'all') return true;
    if (filter === 'CE')  return t.signal === 'CE';
    if (filter === 'PE')  return t.signal === 'PE';
    if (filter === 'A')   return t.grade  === 'A';
    return true;
  });
  if (!filtered.length) return EMP('🧭', 'No setups match this filter');
  return filtered.map(renderITCard).join('');
}

function renderITCard(t) {
  // ── VIX blocked state ─────────────────────────────────────
  if (t.vix_blocked) {
    return '<div class="tc" style="border-left:4px solid var(--red);padding:16px">'
      + '<div style="font-size:16px;font-weight:700;margin-bottom:8px;color:var(--red)">⛔ VIX Too High — Options Blocked</div>'
      + '<div style="color:var(--text2);font-size:13px;line-height:1.7">' + (t.message || t.vix_note || '') + '</div>'
      + '<div style="margin-top:10px;padding:8px 12px;background:rgba(239,68,68,0.07);border-radius:8px;font-size:12px;color:var(--text3)">'
      + 'Current VIX: <strong style="color:var(--red)">' + t.vix + '</strong> — '
      + 'Wait for VIX below 25 before buying options. Consider selling strategies instead.'
      + '</div></div>';
  }

  var isCE     = t.signal === 'CE';
  var sigCol   = isCE ? 'var(--green)' : 'var(--red)';
  var sigBg    = isCE ? 'rgba(0,200,100,0.12)' : 'rgba(239,68,68,0.12)';
  var trendArr = isCE ? '↑' : '↓';
  var gradeCol = t.grade === 'A' ? 'var(--green)' : 'var(--yellow)';
  var gradeBg  = t.grade === 'A' ? 'rgba(0,200,100,0.08)' : 'rgba(255,180,0,0.06)';

  // Premium colour
  var premCol  = t.premium_check === 'cheap'     ? 'var(--green)'  :
                 t.premium_check === 'fair'       ? 'var(--accent)' :
                 t.premium_check === 'expensive'  ? 'var(--yellow)' : 'var(--red)';
  var premIcon = (t.premium_check === 'cheap' || t.premium_check === 'fair') ? '✅' :
                 t.premium_check === 'expensive' ? '⚠️' : '❌';

  // Index strength bar
  var strengthBar =
    '<div style="display:flex;align-items:center;gap:8px;margin:10px 0">'
    + '<div style="font-size:10.5px;color:var(--text3);min-width:96px">'
    + (t.index_icon||'📊') + ' ' + (t.index_label||'') + '</div>'
    + '<div style="flex:1;height:5px;background:var(--surface2);border-radius:3px;overflow:hidden">'
    + '<div style="height:100%;width:' + (t.index_strength||0) + '%;background:' + sigCol + ';border-radius:3px"></div></div>'
    + '<div style="font-size:11px;font-weight:700;color:' + sigCol + ';min-width:40px;text-align:right">'
    + trendArr + ' ' + (t.index_strength||0) + '%</div>'
    + '</div>';

  return '<div class="tc ' + (isCE ? 'long' : 'short') + '" style="margin-bottom:14px">'

    // ── Header ──────────────────────────────────────────────
    + '<div class="tc-head">'
    + '<div>'
    + '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">'
    + '<div class="tc-sym">' + t.symbol + '</div>'
    + '<span style="padding:3px 10px;border-radius:12px;background:' + sigBg + ';color:' + sigCol + ';border:1px solid ' + sigCol + '33;font-size:12px;font-weight:700">' + t.signal + '</span>'
    + '<span style="padding:3px 8px;border-radius:10px;background:var(--surface2);color:var(--text3);font-size:11px">'
    + (t.index_icon||'') + ' ' + (t.index_label||'') + '</span>'
    + '</div>'
    + '<div class="tc-meta" style="margin-top:5px;gap:4px;flex-wrap:wrap">'
    + '<span class="badge" style="background:' + gradeBg + ';color:' + gradeCol + ';border:1px solid ' + gradeCol + '44">Grade ' + t.grade + '</span>'
    + '<span class="badge bb">' + (t.setup || '—') + '</span>'
    + '<span class="badge" style="background:var(--surface2);color:var(--text3)">⏱ ' + (t.holding||'Intraday') + '</span>'
    + '</div></div>'
    + '<div style="text-align:right">'
    + '<div class="acc-badge"><div class="acc-score" style="color:' + confColor(t.confidence) + '">' + t.confidence + '%</div><div class="acc-grade">conf</div></div>'
    + '<div style="font-size:10px;color:var(--text3);margin-top:2px">R:R ' + (t.rr_ratio||'—') + '</div>'
    + '</div></div>'

    // ── Index trend bar ──────────────────────────────────────
    + strengthBar

    // ── Option info strip ────────────────────────────────────
    + '<div style="padding:8px 12px;background:var(--surface2);border-radius:8px;margin-bottom:12px;display:flex;flex-wrap:wrap;gap:12px;font-size:11.5px;align-items:center">'
    + '<span>Strike <strong style="color:var(--text)">₹' + fmt(t.strike) + '</strong></span>'
    + '<span>Spot <strong>₹' + fmt(t.spot) + '</strong></span>'
    + '<span>Expiry <strong>' + (t.expiry||'—') + '</strong></span>'
    + (t.option_symbol ? '<span style="color:var(--text3);font-size:10.5px;margin-left:auto">📋 ' + t.option_symbol + '</span>' : '')
    + '</div>'

    // ── Levels ───────────────────────────────────────────────
    + '<div class="tc-levels">'
    + '<div class="lv"><div class="lbl">Entry</div><div class="val v-entry">₹' + fmt(t.entry) + '</div></div>'
    + '<div class="lv"><div class="lbl">Stop Loss</div><div class="val v-sl">₹' + fmt(t.sl) + '</div></div>'
    + '<div class="lv"><div class="lbl">Target 1</div><div class="val v-t1">₹' + fmt(t.target1) + '</div></div>'
    + '<div class="lv"><div class="lbl">Target 2</div><div class="val v-t2">₹' + fmt(t.target2) + '</div></div>'
    + '</div>'

    // ── Stats strip ──────────────────────────────────────────
    + '<div class="tc-stats" style="margin-top:10px;flex-wrap:wrap">'
    + '<span>' + premIcon + ' Premium <strong style="color:' + premCol + '">' + (t.premium_pct||0) + '% of spot</strong></span>'
    + '<span style="color:' + premCol + ';font-size:11px">' + (t.premium_check||'') + '</span>'
    + '<span>VIX <strong>' + (t.vix||'—') + '</strong></span>'
    + (t.stock_rsi  ? '<span>RSI <strong>' + t.stock_rsi  + '</strong></span>' : '')
    + (t.vol_ratio  ? '<span>Vol <strong>' + t.vol_ratio  + '×</strong></span>' : '')
    + (t.option_oi  ? '<span>OI <strong>' + Number(t.option_oi).toLocaleString('en-IN') + '</strong></span>' : '')
    + '</div>'

    // ── Note ─────────────────────────────────────────────────
    + (t.note
        ? '<div style="margin-top:10px;font-size:12px;color:var(--text2);line-height:1.7;'
          + 'padding:8px 10px;background:var(--surface2);border-radius:6px;border-left:3px solid ' + sigCol + '44">'
          + t.note + '</div>'
        : '')

    + '</div>';
}

/* ═══════════════════════════════════════════════════════════════
   BERLIN RULES — Index Analysis + Positional + Intraday
   "The Unbeaten Rules of Trading"
   ═══════════════════════════════════════════════════════════════ */

// ── Filter state ──────────────────────────────────────────────
var _berlinPosFilter   = 'all';
var _berlinIntraFilter = 'all';

// ── Main page renderer ────────────────────────────────────────
function renderBerlinPage() {
  var b = R.berlin || {};
  renderBerlinIndexGrid(b.index_analysis || []);
  renderBerlinPositional(b.positional    || [], _berlinPosFilter);
  renderBerlinIntraday(b.intraday        || [], _berlinIntraFilter);
}

// ── Positional filter ─────────────────────────────────────────
function filterBerlinPos(f) {
  _berlinPosFilter = f;
  document.querySelectorAll('.berlin-pos-filter').forEach(function(b) {
    var active = b.dataset.f === f;
    b.style.background = active ? 'var(--accent)' : 'transparent';
    b.style.color = active ? '#fff' :
      (b.dataset.f === 'LONG'  ? 'var(--green)' :
       b.dataset.f === 'SHORT' ? 'var(--red)'   :
       b.dataset.f === 'A'     ? 'var(--green)' : 'var(--text2)');
  });
  renderBerlinPositional((R.berlin||{}).positional || [], f);
}

// ── Intraday filter ───────────────────────────────────────────
function filterBerlinIntra(f) {
  _berlinIntraFilter = f;
  document.querySelectorAll('.berlin-intra-filter').forEach(function(b) {
    var active = b.dataset.f === f;
    b.style.background = active ? 'var(--accent)' : 'transparent';
    b.style.color = active ? '#fff' :
      (b.dataset.f === 'BULLISH' ? 'var(--green)' :
       b.dataset.f === 'BEARISH' ? 'var(--red)'   :
       b.dataset.f === 'A'       ? 'var(--green)' : 'var(--text2)');
  });
  renderBerlinIntraday((R.berlin||{}).intraday || [], f);
}

// ═════════════════════════════════════════════════════════════
//  SECTION 1 — Index Analysis Grid
// ═════════════════════════════════════════════════════════════

function renderBerlinIndexGrid(indices) {
  var cont = el('berlinIndexGrid');
  if (!cont) return;
  if (!indices || !indices.length) {
    cont.innerHTML = '<div class="empty" style="padding:12px"><div class="empty-icon" style="font-size:22px">📊</div><p style="font-size:12px">Run scan to see index verdicts</p></div>';
    return;
  }
  cont.innerHTML = '<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));gap:10px">'
    + indices.map(renderBerlinIndexCard).join('')
    + '</div>';
}

function renderBerlinIndexCard(ix) {
  var verdictColors = {
    'BULLISH':      {bg:'rgba(0,200,100,0.10)', col:'var(--green)',  border:'rgba(0,200,100,0.30)'},
    'MILD BULLISH': {bg:'rgba(0,200,100,0.06)', col:'#16A34A',       border:'rgba(0,200,100,0.20)'},
    'BEARISH':      {bg:'rgba(239,68,68,0.10)', col:'var(--red)',    border:'rgba(239,68,68,0.30)'},
    'MILD BEARISH': {bg:'rgba(239,68,68,0.06)', col:'#DC2626',       border:'rgba(239,68,68,0.20)'},
    'NEUTRAL':      {bg:'var(--surface2)',       col:'var(--text2)', border:'var(--border)'},
  };
  var vc   = verdictColors[ix.verdict] || verdictColors['NEUTRAL'];
  var vIcon = ix.verdict.includes('BULLISH') ? '↑' : ix.verdict.includes('BEARISH') ? '↓' : '→';

  var dailyCol  = ix.daily_dir  === 'LONG'  ? 'var(--green)' : ix.daily_dir  === 'SHORT' ? 'var(--red)' : 'var(--text3)';
  var weeklyCol = ix.weekly_dir === 'LONG'  ? 'var(--green)' : ix.weekly_dir === 'SHORT' ? 'var(--red)' : 'var(--text3)';
  var hrCol     = ix.hourly_bias === 'bullish' ? 'var(--green)' : ix.hourly_bias === 'bearish' ? 'var(--red)' : 'var(--text3)';

  return '<div style="background:var(--surface);border:1px solid ' + vc.border + ';border-radius:12px;padding:14px;border-left:4px solid ' + vc.col + '">'
    // Header
    + '<div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:10px">'
    + '<div style="display:flex;align-items:center;gap:8px">'
    + '<span style="font-size:18px">' + (ix.icon || '📊') + '</span>'
    + '<div><div style="font-size:13.5px;font-weight:700;color:var(--text)">' + ix.label + '</div>'
    + '<div style="font-size:11px;color:var(--text3)">₹' + fmt(ix.ltp) + '</div></div></div>'
    + '<span style="padding:4px 12px;border-radius:12px;background:' + vc.bg + ';color:' + vc.col
    + ';font-size:12px;font-weight:700;border:1px solid ' + vc.border + '">'
    + vIcon + ' ' + ix.verdict + '</span></div>'

    // Rule rows
    + '<div style="display:flex;flex-direction:column;gap:5px;font-size:11.5px">'
    + '<div style="display:flex;justify-content:space-between;align-items:center">'
    + '<span style="color:var(--text3)">Daily (Rules 1-2)</span>'
    + '<span style="font-weight:600;color:' + dailyCol + '">'
    + (ix.daily_rule ? ix.daily_rule + ' — ' + ix.daily_dir : 'No signal') + '</span></div>'

    + '<div style="display:flex;justify-content:space-between;align-items:center">'
    + '<span style="color:var(--text3)">Weekly (Rules 3-4)</span>'
    + '<span style="font-weight:600;color:' + weeklyCol + '">'
    + (ix.weekly_rule ? ix.weekly_rule + ' — ' + ix.weekly_dir : 'No Friday extreme') + '</span></div>'

    + '<div style="display:flex;justify-content:space-between;align-items:center">'
    + '<span style="color:var(--text3)">Hourly 7 EMA (Rule 6)</span>'
    + '<span style="font-weight:600;color:' + hrCol + '">'
    + (ix.hourly_bias || 'neutral')
    + (ix.ema7_hourly ? ' · ₹' + fmt(ix.ema7_hourly) : '') + '</span></div>'

    // Ideal action based on verdict
    + (ix.ideal_action ? '<div style="margin-top:8px;padding:6px 10px;border-radius:6px;background:' + vc.bg + ';border-left:3px solid ' + vc.col + ';font-size:11.5px;font-weight:600;color:' + vc.col + '">'
    + '💡 ' + ix.ideal_action + '</div>' : '')

    // Active trade levels if available
    + (ix.active_entry ? '<div style="margin-top:8px;padding:6px 8px;background:var(--surface2);border-radius:6px;display:flex;gap:12px;font-size:11px">'
    + '<span>Entry <strong style="color:var(--accent)">₹' + fmt(ix.active_entry) + '</strong></span>'
    + '<span>SL <strong style="color:var(--red)">₹' + fmt(ix.active_sl) + '</strong></span>'
    + '<span>T1 <strong style="color:var(--green)">₹' + fmt(ix.active_t1) + '</strong></span>'
    + '<span style="margin-left:auto;color:var(--text3)">' + (ix.active_rule || '') + '</span></div>' : '')

    + '</div></div>';
}

// ═════════════════════════════════════════════════════════════
//  SECTION 2 — Positional Trades (LONG / SHORT)
// ═════════════════════════════════════════════════════════════

function renderBerlinPositional(results, filter) {
  var cont = el('berlinPositional');
  if (!cont) return;
  var filtered = results.filter(function(t) {
    if (filter === 'LONG')  return t.direction === 'LONG';
    if (filter === 'SHORT') return t.direction === 'SHORT';
    if (filter === 'A')     return t.grade === 'A';
    return true;
  });
  cont.innerHTML = filtered.length
    ? filtered.map(renderBerlinPositionalCard).join('')
    : '<div class="empty" style="padding:12px"><div class="empty-icon" style="font-size:22px">📌</div><p style="font-size:12px">No positional setups match this filter</p></div>';
}

function renderBerlinPositionalCard(t) {
  var isLong   = t.direction === 'LONG';
  var sigCol   = isLong ? 'var(--green)' : 'var(--red)';
  var sigBg    = isLong ? 'rgba(0,200,100,0.10)' : 'rgba(239,68,68,0.10)';
  var gradeCol = t.grade === 'A' ? 'var(--green)' : 'var(--yellow)';
  var gradeBg  = t.grade === 'A' ? 'rgba(0,200,100,0.08)' : 'rgba(255,180,0,0.06)';

  var ruleColors = {'Rule 1':'#2563EB','Rule 2':'#DC2626','Rule 3':'#0D9488','Rule 4':'#7C3AED'};
  var ruleCol  = ruleColors[t.rule] || 'var(--accent)';
  var biasCol  = t.hourly_bias === 'bullish' ? 'var(--green)' : t.hourly_bias === 'bearish' ? 'var(--red)' : 'var(--text3)';

  var tfCol = t.timeframe === 'Weekly' ? '#7C3AED' : '#2563EB';

  return '<div class="tc ' + (isLong ? 'long' : 'short') + '" style="margin-bottom:12px">'
    // Header
    + '<div class="tc-head"><div>'
    + '<div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap">'
    + '<div class="tc-sym">' + t.symbol + '</div>'
    + '<span style="padding:3px 10px;border-radius:10px;background:' + sigBg + ';color:' + sigCol + ';border:1px solid ' + sigCol + '33;font-size:12px;font-weight:700">'
    + (isLong ? '↑ LONG' : '↓ SHORT') + '</span>'
    + '<span style="padding:2px 8px;border-radius:8px;background:' + tfCol + '18;color:' + tfCol + ';font-size:10.5px;font-weight:600">📅 Carry Forward · ' + (t.timeframe || 'Daily') + '</span>'
    + '</div>'
    + '<div class="tc-meta" style="margin-top:5px;gap:5px;flex-wrap:wrap">'
    + '<span style="padding:2px 9px;border-radius:9px;background:' + ruleCol + '18;color:' + ruleCol + ';border:1px solid ' + ruleCol + '33;font-size:11.5px;font-weight:700">' + (t.rule || '') + '</span>'
    + '<span class="badge bb" style="font-size:11px">' + (t.rule_desc || '') + '</span>'
    + '<span style="padding:2px 8px;border-radius:7px;background:' + biasCol.replace('var(--green)','rgba(0,200,100,0.08)').replace('var(--red)','rgba(239,68,68,0.08)').replace('var(--text3)','var(--surface2)') + ';color:' + biasCol + ';font-size:10.5px">⏱ Hourly: ' + (t.hourly_bias || 'neutral') + '</span>'
    + '</div></div>'
    + '<div style="text-align:right">'
    + '<div style="padding:4px 10px;border-radius:8px;border:1.5px solid ' + gradeCol + ';background:' + gradeBg + ';display:inline-block">'
    + '<div style="font-size:17px;font-weight:800;color:' + gradeCol + ';line-height:1">' + t.grade + '</div>'
    + '<div style="font-size:9px;color:var(--text3)">GRADE</div></div>'
    + '<div style="font-size:11px;color:var(--text3);margin-top:3px">' + (t.confidence || '') + '% conf</div>'
    + '</div></div>'
    // Levels
    + '<div class="tc-levels" style="grid-template-columns:repeat(5,1fr);margin-top:10px">'
    + '<div class="lv"><div class="lbl">LTP</div><div class="val">₹' + fmt(t.ltp) + '</div></div>'
    + '<div class="lv"><div class="lbl">Entry</div><div class="val v-entry">₹' + fmt(t.entry) + '</div></div>'
    + '<div class="lv"><div class="lbl">Stop Loss</div><div class="val v-sl">₹' + fmt(t.sl) + '<span style="font-size:9px;color:var(--red);display:block">(' + (t.sl_pct||0) + '%)</span></div></div>'
    + '<div class="lv"><div class="lbl">Target 1</div><div class="val v-t1">₹' + fmt(t.target1) + '</div></div>'
    + '<div class="lv"><div class="lbl">Target 2</div><div class="val v-t2">₹' + fmt(t.target2) + '</div></div>'
    + '</div>'
    // Stats
    + '<div class="tc-stats" style="margin-top:8px;flex-wrap:wrap">'
    + '<span>R:R <strong style="color:var(--accent)">' + (t.rr_ratio || '—') + '</strong></span>'
    + (t.ema7_hourly ? '<span>7 EMA Hourly <strong>₹' + fmt(t.ema7_hourly) + '</strong></span>' : '')
    + (t.day_high    ? '<span>Day H/L <strong>₹' + fmt(t.day_high) + ' / ₹' + fmt(t.day_low) + '</strong></span>' : '')
    + (t.week_high   ? '<span>Week H/L <strong>₹' + fmt(t.week_high) + ' / ₹' + fmt(t.week_low) + '</strong></span>' : '')
    + '</div>'
    // 7 EMA additional check
    + (t.ema7_check ? '<div style="margin-top:6px;padding:5px 10px;border-radius:6px;background:' + (t.grade==='A' ? 'rgba(0,200,100,0.06)' : 'rgba(255,180,0,0.06)') + ';font-size:11px;color:var(--text2)">'
    + t.ema7_check + '</div>' : '')
    // Note
    + (t.note ? '<div style="margin-top:8px;font-size:11.5px;color:var(--text2);line-height:1.65;padding:7px 10px;background:var(--surface2);border-radius:6px;border-left:3px solid ' + ruleCol + '55">' + t.note + '</div>' : '')
    + '</div>';
}

// ═════════════════════════════════════════════════════════════
//  SECTION 3 — Intraday Setups (BULLISH / BEARISH)
// ═════════════════════════════════════════════════════════════

function renderBerlinIntraday(results, filter) {
  var cont = el('berlinIntraday');
  if (!cont) return;
  var filtered = results.filter(function(t) {
    if (filter === 'BULLISH') return t.direction === 'BULLISH';
    if (filter === 'BEARISH') return t.direction === 'BEARISH';
    if (filter === 'A')       return t.grade === 'A';
    return true;
  });
  cont.innerHTML = filtered.length
    ? filtered.map(renderBerlinIntradayCard).join('')
    : '<div class="empty" style="padding:12px"><div class="empty-icon" style="font-size:22px">⚡</div><p style="font-size:12px">No intraday setups match this filter</p></div>';
}

function renderBerlinIntradayCard(t) {
  var isBull   = t.direction === 'BULLISH';
  var sigCol   = isBull ? 'var(--green)' : 'var(--red)';
  var sigBg    = isBull ? 'rgba(0,200,100,0.10)' : 'rgba(239,68,68,0.10)';
  var gradeCol = t.grade === 'A' ? 'var(--green)' : 'var(--yellow)';
  var gradeBg  = t.grade === 'A' ? 'rgba(0,200,100,0.08)' : 'rgba(255,180,0,0.06)';
  var biasCol  = t.hourly_bias === 'bullish' ? 'var(--green)' : t.hourly_bias === 'bearish' ? 'var(--red)' : 'var(--text3)';
  var candleCol = isBull ? 'var(--green)' : 'var(--red)';
  var ruleCol  = '#D97706';

  return '<div class="tc ' + (isBull ? 'long' : 'short') + '" style="margin-bottom:12px">'
    // Header
    + '<div class="tc-head"><div>'
    + '<div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap">'
    + '<div class="tc-sym">' + t.symbol + '</div>'
    + '<span style="padding:3px 10px;border-radius:10px;background:' + sigBg + ';color:' + sigCol + ';border:1px solid ' + sigCol + '33;font-size:12px;font-weight:700">'
    + (isBull ? '↑ BULLISH' : '↓ BEARISH') + '</span>'
    + '<span style="padding:2px 8px;border-radius:8px;background:rgba(217,119,6,0.12);color:#D97706;font-size:10.5px;font-weight:600">⚡ Intraday · 15min</span>'
    + '</div>'
    + '<div class="tc-meta" style="margin-top:5px;gap:5px;flex-wrap:wrap">'
    + '<span style="padding:2px 9px;border-radius:9px;background:rgba(217,119,6,0.12);color:#D97706;border:1px solid rgba(217,119,6,0.3);font-size:11.5px;font-weight:700">Rule 5</span>'
    + '<span class="badge bb" style="font-size:11px">' + (t.rule_desc || '') + '</span>'
    + '<span style="padding:2px 8px;border-radius:7px;background:var(--surface2);color:' + candleCol + ';font-size:10.5px">🕯 ' + (t.candle_type || '7 EMA Touch') + '</span>'
    + (t.candle_body_pct ? '<span style="color:var(--text3);font-size:10.5px">Body ' + t.candle_body_pct + '%</span>' : '')
    + '<span style="padding:2px 8px;border-radius:7px;background:var(--surface2);color:' + biasCol + ';font-size:10.5px">⏱ Hourly: ' + (t.hourly_bias || 'neutral') + '</span>'
    + '</div></div>'
    + '<div style="text-align:right">'
    + '<div style="padding:4px 10px;border-radius:8px;border:1.5px solid ' + gradeCol + ';background:' + gradeBg + ';display:inline-block">'
    + '<div style="font-size:17px;font-weight:800;color:' + gradeCol + ';line-height:1">' + t.grade + '</div>'
    + '<div style="font-size:9px;color:var(--text3)">GRADE</div></div>'
    + '<div style="font-size:11px;color:var(--text3);margin-top:3px">' + (t.confidence || '') + '% conf</div>'
    + '</div></div>'
    // Levels
    + '<div class="tc-levels" style="grid-template-columns:repeat(5,1fr);margin-top:10px">'
    + '<div class="lv"><div class="lbl">LTP</div><div class="val">₹' + fmt(t.ltp) + '</div></div>'
    + '<div class="lv"><div class="lbl">Entry</div><div class="val v-entry">₹' + fmt(t.entry) + '</div></div>'
    + '<div class="lv"><div class="lbl">Stop Loss</div><div class="val v-sl">₹' + fmt(t.sl) + '<span style="font-size:9px;color:var(--red);display:block">(' + (t.sl_pct||0) + '%)</span></div></div>'
    + '<div class="lv"><div class="lbl">Target 1</div><div class="val v-t1">₹' + fmt(t.target1) + '</div></div>'
    + '<div class="lv"><div class="lbl">Target 2</div><div class="val v-t2">₹' + fmt(t.target2) + '</div></div>'
    + '</div>'
    // Stats
    + '<div class="tc-stats" style="margin-top:8px;flex-wrap:wrap">'
    + '<span>R:R <strong style="color:var(--accent)">' + (t.rr_ratio || '—') + '</strong></span>'
    + (t.ema7_15m    ? '<span>7 EMA 15m <strong style="color:#D97706">₹' + fmt(t.ema7_15m) + '</strong></span>' : '')
    + (t.ema7_hourly ? '<span>7 EMA Hourly <strong>₹' + fmt(t.ema7_hourly) + '</strong></span>' : '')
    + '</div>'
    // Note
    + (t.note ? '<div style="margin-top:8px;font-size:11.5px;color:var(--text2);line-height:1.65;padding:7px 10px;background:var(--surface2);border-radius:6px;border-left:3px solid rgba(217,119,6,0.5)">' + t.note + '</div>' : '')
    + '</div>';
}

// Legacy alias — keeps segMap renderBerlinCard call working
var renderBerlinCard = renderBerlinPositionalCard;

/* ═══════════════════════════════════════════════════════════════
   TOP STOCKS FOR TODAY — Dashboard Section
   ═══════════════════════════════════════════════════════════════ */

var _tsLoading = false;

async function loadTopStocks() {
  if (!isAuth || _tsLoading) return;
  _tsLoading = true;

  const btn = el('tsRefreshBtn');
  if (btn) { btn.disabled = true; btn.textContent = '⏳'; }
  htm('topStocksCards', '<div class="empty"><div class="empty-icon"><span class="spinner"></span></div><p>Scanning market for top setups...</p></div>');

  try {
    const d = await fetch('/api/top_stocks').then(r => r.json());

    // Debug: log scan details to console
    console.group('⭐ Top Stocks Scan');
    console.log('Watchlist size:', d.watchlist_count ?? '?');
    console.log('Index:', d.index_direction, 'strength:', d.index_strength);
    console.log('Index note:', d.index_note);
    console.log('Stocks found:', (d.stocks || []).length);
    if (d.log && d.log.length) { console.log('Scan log:'); d.log.forEach(l => console.log(' ', l)); }
    if (d.error) console.warn('Error:', d.error);
    console.groupEnd();

    // Index badge
    var idxBadge = el('tsIndexBadge');
    if (idxBadge && d.index_direction) {
      var idxCol  = d.index_direction === 'uptrend'   ? 'var(--green)' :
                    d.index_direction === 'downtrend'  ? 'var(--red)'   : 'var(--yellow)';
      var idxIcon = d.index_direction === 'uptrend'   ? '↑ Nifty Bullish' :
                    d.index_direction === 'downtrend'  ? '↓ Nifty Bearish' : '→ Nifty Neutral';
      idxBadge.style.display     = 'inline-block';
      idxBadge.style.background  = 'var(--surface2)';
      idxBadge.style.color       = idxCol;
      idxBadge.style.border      = '1px solid ' + idxCol + '44';
      idxBadge.textContent       = idxIcon + (d.index_strength ? ' ' + d.index_strength + '%' : '');
    }

    // Index note
    var noteEl = el('tsIndexNote');
    if (noteEl && d.index_note) {
      noteEl.style.display = 'block';
      noteEl.textContent   = '📊 ' + d.index_note;
    }

    // Generated time
    var gt = el('tsGenTime');
    if (gt && d.generated_at) gt.textContent = 'as of ' + d.generated_at;

    // Error state
    if (d.error && !d.stocks?.length) {
      htm('topStocksCards', '<div class="empty"><div class="empty-icon">⚠️</div><p>' + d.error + '</p></div>');
      return;
    }

    // Render cards
    var stocks = d.stocks || [];
    if (!stocks.length) {
      var emptyMsg = d.error
        ? d.error
        : (d.watchlist_count === 0
            ? 'swing_watchlist is empty — add stocks in Settings ⚙️'
            : 'No setups passed filters right now. Check console (F12) for scan details.');
      htm('topStocksCards', '<div class="empty"><div class="empty-icon">⭐</div><p>' + emptyMsg + '</p></div>');
      return;
    }

    htm('topStocksCards',
      '<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:12px">'
      + stocks.map(renderTopStockCard).join('')
      + '</div>'
    );

  } catch (e) {
    htm('topStocksCards', '<div class="empty"><div class="empty-icon">⚠️</div><p>Could not load top stocks: ' + e.message + '</p></div>');
  } finally {
    _tsLoading = false;
    if (btn) { btn.disabled = false; btn.textContent = '↻ Refresh'; }
  }
}

function renderTopStockCard(t) {
  var isLong   = t.signal === 'LONG';
  var sigCol   = isLong ? 'var(--green)' : 'var(--red)';
  var sigBg    = isLong ? 'rgba(0,200,100,0.08)' : 'rgba(239,68,68,0.08)';
  var arrow    = isLong ? '▲' : '▼';
  var gradeCol = t.grade === 'A' ? 'var(--green)' : 'var(--yellow)';
  var gradeBg  = t.grade === 'A' ? 'rgba(0,200,100,0.08)' : 'rgba(255,180,0,0.06)';
  var idxCol   = t.index_direction === 'uptrend' ? 'var(--green)' :
                 t.index_direction === 'downtrend' ? 'var(--red)' : 'var(--yellow)';

  // Score bar width
  var scorePct = Math.min(100, t.score || 0);
  var scoreCol = scorePct >= 78 ? 'var(--green)' : scorePct >= 65 ? 'var(--yellow)' : 'var(--text3)';

  // Reasons chips
  var reasonChips = (t.reasons || []).slice(0, 3).map(function(r) {
    return '<span style="padding:2px 8px;border-radius:10px;background:var(--surface2);color:var(--text3);font-size:10.5px;white-space:nowrap">' + r + '</span>';
  }).join('');

  return '<div class="tc ' + (isLong ? 'long' : 'short') + '" style="padding:14px 16px">'

    // ── Header row ──────────────────────────────────────────
    + '<div style="display:flex;align-items:flex-start;justify-content:space-between;margin-bottom:10px">'
    + '<div>'
    + '<div style="display:flex;align-items:center;gap:7px">'
    + '<span style="font-size:16px;font-weight:800;color:var(--text)">' + t.symbol + '</span>'
    + '<span style="padding:2px 9px;border-radius:10px;background:' + sigBg + ';color:' + sigCol
      + ';font-size:11.5px;font-weight:700;border:1px solid ' + sigCol + '33">'
      + arrow + ' ' + t.signal + '</span>'
    + '<span style="padding:2px 7px;border-radius:8px;background:var(--surface2);color:' + idxCol
      + ';font-size:10.5px;font-weight:600" title="Index direction">Nifty ' + (t.index_direction || '') + '</span>'
    + '</div>'
    + '<div style="display:flex;gap:5px;margin-top:5px;flex-wrap:wrap">' + reasonChips + '</div>'
    + '</div>'
    // Grade badge
    + '<div style="text-align:center;padding:5px 11px;border-radius:8px;border:1.5px solid '
      + gradeCol + ';background:' + gradeBg + ';min-width:38px">'
    + '<div style="font-size:17px;font-weight:800;color:' + gradeCol + ';line-height:1">' + t.grade + '</div>'
    + '<div style="font-size:9px;color:var(--text3);margin-top:1px">GRADE</div>'
    + '</div></div>'

    // ── Score bar ────────────────────────────────────────────
    + '<div style="display:flex;align-items:center;gap:8px;margin-bottom:10px">'
    + '<div style="flex:1;height:4px;background:var(--surface2);border-radius:2px;overflow:hidden">'
    + '<div style="height:100%;width:' + scorePct + '%;background:' + scoreCol + ';border-radius:2px;transition:width 0.4s"></div></div>'
    + '<span style="font-size:10.5px;font-weight:700;color:' + scoreCol + ';min-width:28px">' + scorePct + '</span>'
    + '</div>'

    // ── LTP ─────────────────────────────────────────────────
    + '<div style="font-size:11px;color:var(--text3);margin-bottom:8px">'
    + 'LTP <strong style="color:var(--text);font-size:13px">₹' + fmt(t.ltp) + '</strong>'
    + ' · Day range <strong>₹' + fmt(t.day_low) + ' – ₹' + fmt(t.day_high) + '</strong>'
    + (t.vol_ratio ? ' · Vol <strong>' + t.vol_ratio + '×</strong>' : '')
    + '</div>'

    // ── 4-level price grid ───────────────────────────────────
    + '<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-bottom:10px">'
    + _tsLevel('Entry',  t.entry,  'v-entry')
    + _tsLevel('SL',     t.sl,     'v-sl')
    + _tsLevel('Target1',t.target1,'v-t1')
    + _tsLevel('Target2',t.target2,'v-t2')
    + '</div>'

    // ── Stats ────────────────────────────────────────────────
    + '<div style="display:flex;gap:12px;flex-wrap:wrap;font-size:11px;color:var(--text3);margin-bottom:10px">'
    + '<span>R:R <strong style="color:var(--accent)">' + (t.rr_ratio || '—') + '</strong></span>'
    + '<span>SL ' + (t.sl_pct || 0) + '%</span>'
    + (t.ema7  ? '<span>EMA7 <strong>₹' + fmt(t.ema7)  + '</strong></span>' : '')
    + (t.ema21 ? '<span>EMA21 <strong>₹' + fmt(t.ema21) + '</strong></span>' : '')
    + (t.atr   ? '<span>ATR <strong>₹' + fmt(t.atr) + '</strong></span>' : '')
    + '</div>'

    // ── Trade logic ──────────────────────────────────────────
    + (t.logic
        ? '<div style="font-size:11.5px;color:var(--text2);line-height:1.65;padding:7px 10px;'
          + 'background:var(--surface2);border-radius:6px;border-left:3px solid ' + sigCol + '44">'
          + t.logic + '</div>'
        : '')

    + '</div>';
}

function _tsLevel(label, val, cls) {
  return '<div style="background:var(--surface2);border-radius:6px;padding:6px 8px;text-align:center">'
    + '<div style="font-size:9.5px;color:var(--text3);margin-bottom:2px">' + label + '</div>'
    + '<div class="' + cls + '" style="font-size:12.5px;font-weight:700">₹' + fmt(val) + '</div>'
    + '</div>';
}