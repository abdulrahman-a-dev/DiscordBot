import secrets
import time
from datetime import datetime, timedelta, timezone

from aiohttp import web


LOGIN_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AdminPage</title>
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,600;12..96,700;12..96,800&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
*{box-sizing:border-box;margin:0;padding:0}
:root{--bg:#000;--panel:#0a0a0a;--border:#1c1c1c;--text:#fff;--muted:#555;--accent:#fff;--green:#22c55e;--red:#ef4444;--amber:#f59e0b}
body{background:var(--bg);color:var(--text);font-family:'JetBrains Mono',monospace;display:grid;place-items:center;min-height:100vh;padding:20px}
body::before{content:'';position:fixed;inset:0;background:radial-gradient(ellipse 60% 40% at 50% 0%,rgba(255,255,255,.03) 0%,transparent 70%);pointer-events:none}
.card{width:min(400px,100%);background:var(--panel);border:1px solid var(--border);border-radius:16px;padding:36px;animation:up .4s ease both}
@keyframes up{from{opacity:0;transform:translateY(16px)}to{opacity:1;transform:none}}
.logo{display:flex;align-items:center;gap:10px;margin-bottom:28px}
.logo-mark{width:32px;height:32px;background:var(--text);border-radius:7px;display:flex;align-items:center;justify-content:center}
.logo-mark svg{width:16px;height:16px}
.logo-name{font-family:'Bricolage Grotesque',sans-serif;font-size:16px;font-weight:700;letter-spacing:-.3px}
h1{font-family:'Bricolage Grotesque',sans-serif;font-size:22px;font-weight:800;letter-spacing:-.5px;margin-bottom:6px}
p{font-size:11.5px;color:var(--muted);margin-bottom:28px;line-height:1.6}
label{display:block;font-size:9.5px;text-transform:uppercase;letter-spacing:.14em;color:var(--muted);margin-bottom:6px}
input{width:100%;padding:12px 14px;border-radius:9px;border:1px solid var(--border);background:#111;color:var(--text);font-family:'JetBrains Mono',monospace;font-size:13px;outline:none;transition:border-color .15s;margin-bottom:20px}
input:focus{border-color:#444}
button{width:100%;padding:13px;border-radius:9px;border:none;background:var(--text);color:var(--bg);font-family:'Bricolage Grotesque',sans-serif;font-size:14px;font-weight:700;cursor:pointer;transition:opacity .15s;letter-spacing:-.2px}
button:hover{opacity:.88}
.error{margin-top:16px;background:rgba(239,68,68,.08);color:#fca5a5;padding:11px 14px;border-radius:9px;border:1px solid rgba(239,68,68,.2);font-size:12px}
.divider{border:none;border-top:1px solid var(--border);margin-bottom:20px}
</style></head>
<body>
<form class="card" method="post" action="/login">
  <div class="logo">
    <div class="logo-mark"><svg viewBox="0 0 24 24" fill="black"><polygon points="14,2 6,14 12,14 10,22 18,10 12,10"/></svg></div>
    <span class="logo-name">AdminPage</span>
  </div>
  <h1>Sign in</h1>
  <p>Local control panel for server moderation.</p>
  <hr class="divider">
  <label for="password">Dashboard Password</label>
  <input id="password" type="password" name="password" placeholder="••••••••••••" autocomplete="current-password" required>
  <button type="submit">Open Dashboard</button>
  {error}
</form>
</body></html>"""


def timeout_until(minutes):
    return datetime.now(timezone.utc) + timedelta(minutes=minutes)


DASHBOARD_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AdminPage</title>
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,600;12..96,700;12..96,800&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
*{box-sizing:border-box;margin:0;padding:0}
:root{
  --bg:#000;--surface:#0a0a0a;--panel:#111;--border:#1c1c1c;--border2:#282828;
  --text:#fff;--muted:#555;--dim:#333;--sub:#888;
  --green:#22c55e;--red:#ef4444;--amber:#f59e0b;--blue:#3b82f6;
  --green-bg:rgba(34,197,94,.08);--red-bg:rgba(239,68,68,.08);--amber-bg:rgba(245,158,11,.08);
  --green-border:rgba(34,197,94,.2);--red-border:rgba(239,68,68,.2);--amber-border:rgba(245,158,11,.2);
}
html,body{height:100%;overflow:hidden}
body{background:var(--bg);color:var(--text);font-family:'JetBrains Mono',monospace;font-size:13px;display:flex;flex-direction:column}

/* ── TOPBAR ── */
header{flex-shrink:0;display:flex;align-items:center;gap:12px;padding:0 24px;height:56px;border-bottom:1px solid var(--border);background:var(--surface)}
.logo{display:flex;align-items:center;gap:9px;margin-right:8px}
.logo-mark{width:26px;height:26px;background:var(--text);border-radius:5px;display:flex;align-items:center;justify-content:center;flex-shrink:0}
.logo-mark svg{width:13px;height:13px}
.logo-name{font-family:'Bricolage Grotesque',sans-serif;font-size:14px;font-weight:700;letter-spacing:-.2px}
.hd{width:1px;height:20px;background:var(--border);margin:0 4px}
.toolbar{display:flex;align-items:center;gap:8px;margin-left:auto}
select#guild{background:var(--panel);color:var(--text);border:1px solid var(--border2);border-radius:8px;padding:7px 10px;font-family:'JetBrains Mono',monospace;font-size:12px;outline:none;cursor:pointer;max-width:220px}
select#guild:focus{border-color:var(--dim)}
button{font-family:'JetBrains Mono',monospace;font-size:12px;border-radius:8px;padding:7px 14px;cursor:pointer;border:1px solid;transition:all .12s;display:inline-flex;align-items:center;gap:6px;font-weight:500;white-space:nowrap}
button svg{width:12px;height:12px;flex-shrink:0}
#refresh{background:none;border-color:var(--border2);color:var(--sub)}
#refresh:hover{border-color:var(--dim);color:var(--text)}
.btn-logout{background:var(--red-bg);border-color:var(--red-border);color:#fca5a5}
.btn-logout:hover{background:rgba(239,68,68,.14)}

/* ── LAYOUT ── */
.layout{flex:1;display:flex;overflow:hidden;min-height:0}

/* ── SIDEBAR ── */
.sidebar{width:220px;flex-shrink:0;background:var(--surface);border-right:1px solid var(--border);display:flex;flex-direction:column;overflow-y:auto;padding:16px 10px}
.sidebar::-webkit-scrollbar{width:3px}.sidebar::-webkit-scrollbar-thumb{background:var(--border2);border-radius:2px}
.snav-label{font-size:9px;text-transform:uppercase;letter-spacing:.16em;color:var(--muted);padding:0 8px;margin:14px 0 4px}
.snav-label:first-child{margin-top:0}
.snav-item{display:flex;align-items:center;gap:8px;padding:8px 10px;border-radius:7px;color:var(--sub);font-size:12px;cursor:pointer;transition:all .12s;border:1px solid transparent;margin-bottom:1px}
.snav-item svg{width:13px;height:13px;flex-shrink:0}
.snav-item:hover{color:var(--text);background:var(--panel)}
.snav-item.active{color:var(--text);background:var(--panel);border-color:var(--border2)}
.sidebar-stats{margin-top:auto;padding-top:14px;border-top:1px solid var(--border)}
.ss-row{display:flex;justify-content:space-between;padding:5px 8px;font-size:11px}
.ss-label{color:var(--muted)}.ss-val{color:var(--sub)}
.ss-val.active{color:var(--green)}

/* ── MAIN CONTENT ── */
.main{flex:1;overflow-y:auto;padding:24px}
.main::-webkit-scrollbar{width:4px}.main::-webkit-scrollbar-thumb{background:var(--border2);border-radius:2px}
.page-header{margin-bottom:20px}
.page-title{font-family:'Bricolage Grotesque',sans-serif;font-size:20px;font-weight:700;letter-spacing:-.4px;margin-bottom:3px}
.page-sub{font-size:11.5px;color:var(--muted)}

/* ── NOTICE ── */
#notice{display:none;padding:11px 14px;border-radius:9px;font-size:12px;margin-bottom:18px;animation:up .2s ease}
#notice.show{display:block}
#notice.ok{background:var(--green-bg);color:#86efac;border:1px solid var(--green-border)}
#notice.error{background:var(--red-bg);color:#fca5a5;border:1px solid var(--red-border)}

/* ── STATS ── */
#stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin-bottom:20px}
.stat{background:var(--panel);border:1px solid var(--border);border-radius:11px;padding:16px 18px;transition:border-color .15s;animation:up .3s ease both}
.stat:hover{border-color:var(--border2)}
.stat:nth-child(1){animation-delay:.04s}.stat:nth-child(2){animation-delay:.08s}.stat:nth-child(3){animation-delay:.12s}.stat:nth-child(4){animation-delay:.16s}.stat:nth-child(5){animation-delay:.20s}.stat:nth-child(6){animation-delay:.24s}
.stat-label{font-size:9.5px;text-transform:uppercase;letter-spacing:.12em;color:var(--muted);margin-bottom:8px}
.stat-val{font-family:'Bricolage Grotesque',sans-serif;font-size:26px;font-weight:800;letter-spacing:-1px;line-height:1}
.stat-val.green{color:var(--green)}.stat-val.red{color:var(--red)}.stat-val.amber{color:var(--amber)}

/* ── PANELS ── */
.panel{background:var(--panel);border:1px solid var(--border);border-radius:12px;padding:20px;margin-bottom:16px;animation:up .3s ease both}
.panel-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:16px}
.panel-title{font-family:'Bricolage Grotesque',sans-serif;font-size:13px;font-weight:600;display:flex;align-items:center;gap:8px;color:var(--text)}
.panel-title svg{width:13px;height:13px;color:var(--sub)}
.badge{font-size:10px;padding:2px 8px;border:1px solid var(--border2);border-radius:20px;color:var(--sub);background:var(--surface)}

/* ── GRID ── */
.grid{display:grid;grid-template-columns:3fr 2fr;gap:14px}
@media(max-width:1100px){.grid{grid-template-columns:1fr}}

/* ── LOCKDOWN ── */
.lock-row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.lock-row input{flex:1;min-width:140px}
#lockStart{background:var(--amber-bg);border-color:var(--amber-border);color:var(--amber)}
#lockStart:hover{background:rgba(245,158,11,.14)}
#lockEnd{background:var(--green-bg);border-color:var(--green-border);color:var(--green)}
#lockEnd:hover{background:rgba(34,197,94,.14)}

/* ── INPUTS ── */
input,select.filter-select{background:var(--surface);color:var(--text);border:1px solid var(--border2);border-radius:8px;padding:9px 12px;font-size:12px;font-family:'JetBrains Mono',monospace;outline:none;transition:border-color .12s}
input:focus,select.filter-select:focus{border-color:var(--dim)}
input::placeholder{color:var(--muted)}
.search-wrap{display:flex;align-items:center;gap:8px;background:var(--surface);border:1px solid var(--border2);border-radius:8px;padding:0 12px;transition:border-color .12s;margin-bottom:14px}
.search-wrap:focus-within{border-color:var(--dim)}
.search-wrap svg{width:12px;height:12px;color:var(--muted);flex-shrink:0}
#search{background:none;border:none;flex:1;padding:9px 0;font-size:12px;color:var(--text);font-family:'JetBrains Mono',monospace;outline:none}

/* ── TABLE ── */
.table-wrap{border:1px solid var(--border);border-radius:10px;overflow:hidden}
.table-scroll{max-height:calc(100vh - 280px);overflow:auto}
.table-scroll::-webkit-scrollbar{width:3px;height:3px}.table-scroll::-webkit-scrollbar-thumb{background:var(--border2);border-radius:2px}
table{width:100%;border-collapse:collapse;font-size:12px;table-layout:fixed}
thead th{position:sticky;top:0;background:#161616;color:var(--muted);font-size:9.5px;text-transform:uppercase;letter-spacing:.12em;font-weight:400;padding:9px 10px;text-align:left;border-bottom:1px solid var(--border);white-space:nowrap;overflow:hidden}
td{padding:9px 10px;border-bottom:1px solid rgba(28,28,28,.8);vertical-align:middle;color:var(--sub);overflow:hidden}
tr:last-child td{border-bottom:none}
tbody tr{transition:background .1s}
tbody tr:hover td{background:rgba(255,255,255,.022)}
.td-main{color:var(--text);font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.td-sub{font-size:10.5px;color:var(--muted);margin-top:2px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}

/* ── CHIPS ── */
.chip{display:inline-flex;align-items:center;gap:5px;padding:3px 9px;border-radius:20px;font-size:10.5px;background:var(--surface);border:1px solid var(--border2);color:var(--sub)}
/* ── HEAT CHIP ── */
.heat-chip{display:inline-flex;align-items:center;gap:5px;padding:3px 9px;border-radius:20px;font-size:10.5px;background:var(--surface);border:1px solid var(--border2);color:var(--sub);white-space:nowrap;max-width:100%}
.heat-dot{width:6px;height:6px;border-radius:50%;flex-shrink:0;background:var(--sub)}
.heat-score{font-family:'JetBrains Mono',monospace;font-size:10px;font-weight:500}
.heat-bucket{font-size:10px;color:var(--muted)}
.heat-chip.warn{background:var(--amber-bg);border-color:var(--amber-border);color:#fde68a}
.heat-chip.warn .heat-dot{background:var(--amber)}
.heat-chip.warn .heat-bucket{color:rgba(253,230,138,.7)}
.heat-chip.danger{background:var(--red-bg);border-color:var(--red-border);color:#fca5a5}
.heat-chip.danger .heat-dot{background:var(--red)}
.heat-chip.danger .heat-bucket{color:rgba(252,165,165,.7)}
/* ── COL WIDTHS ── */
.col-user{width:22%}.col-warns{width:6%;text-align:center}.col-heat{width:14%}
.col-msgs{width:8%;text-align:center}.col-wl{width:9%;text-align:center}
.col-joined{width:11%}.col-actions{width:30%}
/* ── ACT ROW COMPACT ── */
.act-row{display:flex;gap:4px;flex-wrap:nowrap;align-items:center}
.ab{padding:3px 8px;border-radius:5px;font-size:10px;font-family:'JetBrains Mono',monospace;cursor:pointer;border:1px solid;display:inline-flex;align-items:center;transition:all .12s;white-space:nowrap}
.chip.ok{background:var(--green-bg);border-color:var(--green-border);color:#86efac}
.chip.ok::before{content:'';width:5px;height:5px;border-radius:50%;background:var(--green);display:inline-block}
.chip.danger{background:var(--red-bg);border-color:var(--red-border);color:#fca5a5}
.chip.warn{background:var(--amber-bg);border-color:var(--amber-border);color:#fde68a}

/* ── ACTION BUTTONS ── */
/* act-row + ab defined above */
.ab.default{background:rgba(255,255,255,.04);border-color:var(--border2);color:var(--sub)}.ab.default:hover{background:rgba(255,255,255,.08);color:var(--text);border-color:var(--dim)}
.ab.success{background:var(--green-bg);border-color:var(--green-border);color:#86efac}.ab.success:hover{background:rgba(34,197,94,.14)}
.ab.danger{background:var(--red-bg);border-color:var(--red-border);color:#fca5a5}.ab.danger:hover{background:rgba(239,68,68,.14)}
.ab.warn{background:var(--amber-bg);border-color:var(--amber-border);color:#fde68a}.ab.warn:hover{background:rgba(245,158,11,.14)}

/* ── DETAIL PANEL ── */
#details{color:var(--muted);font-size:12px;line-height:1.7}
.detail-card{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:14px 16px;margin-bottom:12px}
.detail-name{font-size:14px;font-weight:600;color:var(--text);font-family:'Bricolage Grotesque',sans-serif;letter-spacing:-.2px;margin-bottom:3px}
.detail-meta{font-size:11px;color:var(--muted);margin-bottom:10px}
.chip-row{display:flex;gap:6px;flex-wrap:wrap}
.section-label{font-size:9.5px;text-transform:uppercase;letter-spacing:.14em;color:var(--muted);margin:16px 0 8px}

/* ── HISTORY ITEMS ── */
.hist{display:flex;flex-direction:column;gap:6px;max-height:260px;overflow:auto}
.hist::-webkit-scrollbar{width:3px}.hist::-webkit-scrollbar-thumb{background:var(--border2);border-radius:2px}
.item{padding:11px 13px;border-radius:9px;background:var(--surface);border:1px solid var(--border);font-size:12px;animation:up .2s ease both}
.item strong{color:var(--text);display:block;margin-bottom:3px}
.item .reason{color:var(--sub);line-height:1.5;margin-top:3px}
.item .meta{color:var(--muted);font-size:11px;margin-top:5px}
.item.pending{border-color:var(--amber-border)}
.item.approved{border-color:var(--green-border)}
.item.denied{border-color:var(--red-border)}
.item-actions{display:flex;gap:6px;margin-top:10px}

/* ── EMPTY STATE ── */
.empty{padding:32px 20px;text-align:center;color:var(--muted);font-size:12px}

/* ── ANIMATIONS ── */
@keyframes up{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
@keyframes spin{to{transform:rotate(360deg)}}
.spinning svg{animation:spin .7s linear infinite}

/* ── SCROLLBAR GLOBAL ── */
::-webkit-scrollbar{width:4px;height:4px}
::-webkit-scrollbar-track{background:transparent}
::-webkit-scrollbar-thumb{background:var(--border2);border-radius:2px}
</style></head>
<body>

<!-- HEADER -->
<header>
  <div class="logo">
    <div class="logo-mark"><svg viewBox="0 0 24 24" fill="black"><polygon points="14,2 6,14 12,14 10,22 18,10 12,10"/></svg></div>
    <span class="logo-name">AdminPage</span>
  </div>
  <div class="hd"></div>
  <span style="font-size:11px;color:var(--muted)">Moderation Control Panel</span>
  <div class="toolbar">
    <select id="guild"></select>
    <button id="refresh">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>
      Refresh
    </button>
    <form method="post" action="/logout" style="display:inline">
      <button type="submit" class="btn-logout">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/></svg>
        Logout
      </button>
    </form>
  </div>
</header>

<!-- BODY -->
<div class="layout">

  <!-- SIDEBAR -->
  <aside class="sidebar">
    <div class="snav-label">Overview</div>
    <div class="snav-item active" onclick="showSection('overview',this)">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/></svg>
      Dashboard
    </div>
    <div class="snav-label">Moderation</div>
    <div class="snav-item" onclick="showSection('members',this)">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>
      Members
    </div>
    <div class="snav-item" onclick="showSection('lockdown-sec',this)">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>
      Lockdown
    </div>
    <div class="snav-label">Applications</div>
    <div class="snav-item" onclick="showSection('apps-sec',this)">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/></svg>
      Applications
    </div>
    <div class="snav-item" onclick="showSection('ghosts-sec',this)">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>
      Ghost Activity
    </div>
    <div class="sidebar-stats" id="sidebar-stats"></div>
  </aside>

  <!-- MAIN -->
  <main class="main" id="main-scroll">
    <div id="notice" class="notice"></div>

    <!-- OVERVIEW -->
    <div id="sec-overview">
      <div class="page-header">
        <div class="page-title">Overview</div>
        <div class="page-sub">Server health at a glance</div>
      </div>
      <section id="stats" class="stats"></section>
    </div>

    <!-- MEMBERS -->
    <div id="sec-members" style="display:none">
      <div class="page-header">
        <div class="page-title">Members</div>
        <div class="page-sub">Manage, warn, and moderate server members</div>
      </div>
      <div class="grid">
        <div class="panel" style="animation-delay:.04s">
          <div class="panel-head">
            <div class="panel-title">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/></svg>
              Member List
            </div>
            <span class="badge" id="member-count">— members</span>
          </div>
          <div class="search-wrap">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
            <input id="search" placeholder="Search name or user ID…">
          </div>
          <div class="table-wrap">
            <div class="table-scroll">
              <table>
                <thead><tr><th class="col-user">User</th><th class="col-warns">Warns</th><th class="col-heat">Heat</th><th class="col-msgs">Msgs</th><th class="col-wl">WL</th><th class="col-joined">Joined</th><th class="col-actions">Actions</th></tr></thead>
                <tbody id="members"></tbody>
              </table>
            </div>
          </div>
        </div>
        <div class="panel" style="animation-delay:.08s">
          <div class="panel-head">
            <div class="panel-title">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="8" r="4"/><path d="M4 20c0-4 3.6-7 8-7s8 3 8 7"/></svg>
              Member Detail
            </div>
          </div>
          <div id="details"><div class="empty">Select a member to inspect warnings and heat history.</div></div>
        </div>
      </div>
    </div>

    <!-- LOCKDOWN -->
    <div id="sec-lockdown-sec" style="display:none">
      <div class="page-header">
        <div class="page-title">Lockdown</div>
        <div class="page-sub">Restrict server access during incidents</div>
      </div>
      <div class="panel" style="animation-delay:.04s">
        <div class="panel-head">
          <div class="panel-title">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>
            Lockdown Controls
          </div>
        </div>
        <div class="lock-row">
          <input id="lockReason" placeholder="Reason for lockdown…" style="flex:2;min-width:200px">
          <input id="lockDuration" placeholder="Duration: 30m / 1h / 2d" style="flex:1;min-width:160px">
          <button id="lockStart">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>
            Start Lockdown
          </button>
          <button id="lockEnd">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="3" y="11" width="18" height="11" rx="2"/><line x1="8" y1="11" x2="8" y2="8"/><path d="M16 11V7a4 4 0 0 0-8 0"/></svg>
            End Lockdown
          </button>
        </div>
      </div>
    </div>

    <!-- APPLICATIONS -->
    <div id="sec-apps-sec" style="display:none">
      <div class="page-header">
        <div class="page-title">Applications</div>
        <div class="page-sub">Review whitelist applications</div>
      </div>
      <div class="panel" style="animation-delay:.04s">
        <div class="panel-head">
          <div class="panel-title">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>
            Pending &amp; Recent
          </div>
          <span class="badge" id="apps-count">—</span>
        </div>
        <div id="apps" class="hist"></div>
      </div>
    </div>

    <!-- GHOSTS -->
    <div id="sec-ghosts-sec" style="display:none">
      <div class="page-header">
        <div class="page-title">Ghost Activity</div>
        <div class="page-sub">Members with no recent message activity</div>
      </div>
      <div class="panel" style="animation-delay:.04s">
        <div class="panel-head">
          <div class="panel-title">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/></svg>
            Inactive Members
          </div>
          <span class="badge" id="ghosts-count">—</span>
        </div>
        <div id="ghosts" class="hist"></div>
      </div>
    </div>

  </main>
</div>

<script>
// ── Section nav ───────────────────────────────────────────────
function showSection(id, navEl) {
  document.querySelectorAll('[id^="sec-"]').forEach(function(s){ s.style.display='none'; });
  document.querySelectorAll('.snav-item').forEach(function(n){ n.classList.remove('active'); });
  var sec = document.getElementById('sec-'+id);
  if (sec) { sec.style.display=''; } else { document.getElementById('sec-overview').style.display=''; }
  if (navEl) navEl.classList.add('active');
}

// ── All original JS (unchanged) ───────────────────────────────
const state={guildId:null,guilds:[],members:[],apps:[],ghosts:[],selected:null};
const esc=(v)=>{const d=document.createElement('div');d.textContent=v??'';return d.innerHTML};
async function api(path,opt={}){const r=await fetch(path,{credentials:'same-origin',headers:{'Content-Type':'application/json'},...opt});const ct=(r.headers.get('content-type')||'').toLowerCase();if(!ct.includes('application/json')){throw new Error('Session expired or unexpected response. Log in again.')} const d=await r.json(); if(!r.ok) throw new Error(d&&d.error?d.error:'Request failed'); return d}
function notice(msg,type='ok'){const el=document.getElementById('notice');el.textContent=msg;el.className=`notice show ${type}`;clearTimeout(notice.t);notice.t=setTimeout(()=>el.className='notice',4000)}
function chip(text,cls=''){return `<span class="chip ${cls}">${esc(text)}</span>`}
function heat(score,bucket){let cls='',dot=''; if(bucket==='Warm'){cls='warn';dot='🟡';} else if(bucket==='Hot'||bucket==='Critical'){cls='danger';dot='🔴';} else {dot='⚪';} return `<span class="heat-chip ${cls}"><span class="heat-dot"></span><span class="heat-score">${score}</span><span class="heat-bucket">${bucket}</span></span>`;}
async function loadGuilds(){const data=await api('/api/guilds'); state.guilds=data.guilds||[]; const sel=document.getElementById('guild'); sel.innerHTML=''; state.guilds.forEach(g=>{const o=document.createElement('option');o.value=g.id;o.textContent=`${g.name} (${g.member_count})`; sel.appendChild(o)}); if(!state.guildId&&state.guilds.length) state.guildId=state.guilds[0].id; sel.value=state.guildId||''; if(!state.guilds.length) notice('No guilds were returned by the bot yet. Refresh after startup finishes or log in again.','error')}
async function loadOverview(){if(!state.guildId)return; const data=await api(`/api/guilds/${state.guildId}/overview`); state.members=data.members||[]; state.apps=data.applications||[]; state.ghosts=data.ghosts||[]; renderStats(data.stats||{}); renderMembers(); renderApps(); renderGhosts(); if(state.selected) await loadMember(state.selected)}
function renderStats(stats){
  const items=[
    ['Members',stats.members??0,''],
    ['Warnings',stats.total_warnings??0,stats.total_warnings>0?'amber':''],
    ['Whitelisted',stats.whitelist_count??0,'green'],
    ['Applications',stats.pending_applications??0,stats.pending_applications>0?'amber':''],
    ['Ghost Flags',stats.ghost_flags??0,stats.ghost_flags>0?'red':''],
    ['Lockdown',stats.lockdown_active?'Active':'Inactive',stats.lockdown_active?'red':'']
  ];
  document.getElementById('stats').innerHTML=items.map(([k,v,c],i)=>`<div class="stat" style="animation-delay:${.04*(i+1)}s"><div class="stat-label">${esc(k)}</div><div class="stat-val ${c}">${esc(String(v))}</div></div>`).join('');
  // sidebar quick stats
  document.getElementById('sidebar-stats').innerHTML=`<div class="ss-row"><span class="ss-label">Members</span><span class="ss-val">${stats.members??0}</span></div><div class="ss-row"><span class="ss-label">Lockdown</span><span class="ss-val ${stats.lockdown_active?'active':''}">${stats.lockdown_active?'Active':'Off'}</span></div><div class="ss-row"><span class="ss-label">Warns</span><span class="ss-val">${stats.total_warnings??0}</span></div>`;
  document.getElementById('member-count').textContent=(stats.members??0)+' members';
  document.getElementById('apps-count').textContent=(stats.pending_applications??0)+' pending';
  document.getElementById('ghosts-count').textContent=(stats.ghost_flags??0)+' flags';
}
function renderMembers(){const q=document.getElementById('search').value.trim().toLowerCase(); const rows=state.members.filter(m=>!q||[m.name,m.display_name,m.id].some(v=>String(v).toLowerCase().includes(q))); document.getElementById('members').innerHTML=rows.map(m=>`<tr><td><div class="td-main">${esc(m.display_name)}</div><div class="td-sub">${esc(m.name)} · ${esc(m.id)}</div></td><td><span style="color:${m.warning_count>0?'var(--amber)':'var(--sub)'}">${esc(String(m.warning_count))}</span></td><td>${heat(m.heat_score,m.heat_bucket)}</td><td style="color:var(--sub)">${esc(String(m.messages_sent))}</td><td>${m.whitelisted?chip('Yes','ok'):chip('No')}</td><td style="color:var(--muted);font-size:11px">${esc((m.joined_at||'Unknown').split(' ')[0])}</td><td><div class="act-row"><button class="ab default" onclick="pick('${m.id}')">View</button><button class="ab ${m.whitelisted?'danger':'success'}" onclick="toggleWl('${m.id}',${m.whitelisted})">${m.whitelisted?'−WL':'+WL'}</button><button class="ab warn" onclick="warnUser('${m.id}')">Warn</button><button class="ab default" onclick="timeoutUser('${m.id}')">Timeout</button><button class="ab danger" onclick="kickUser('${m.id}')">Kick</button><button class="ab danger" onclick="banUser('${m.id}')">Ban</button></div></td></tr>`).join('')}
function renderApps(){const el=document.getElementById('apps'); if(!state.apps.length){el.innerHTML='<div class="empty">No tracked applications yet.</div>'; return} el.innerHTML=state.apps.map((a,i)=>{const sc=a.status_label.toLowerCase(); const cls=sc.includes('deny')?'denied':sc.includes('pending')?'pending':'approved'; return `<div class="item ${cls}" style="animation-delay:${i*.05}s"><strong>${esc(a.applicant_name)}</strong><div class="reason">${esc(a.character_name)} · Voucher: ${esc(a.voucher_name)}</div><div class="meta">Created: ${esc(a.created_at)}</div><div style="margin-top:8px">${chip(a.status_label,cls==='denied'?'danger':cls==='pending'?'warn':'ok')}</div>${a.reviewable?`<div class="item-actions"><button class="ab success" onclick="reviewApp('${a.id}','approve')">Approve</button><button class="ab danger" onclick="reviewApp('${a.id}','deny')">Deny</button></div>`:''}</div>`}).join('')}
function renderGhosts(){const el=document.getElementById('ghosts'); if(!state.ghosts.length){el.innerHTML='<div class="empty">No ghost activity flags right now.</div>'; return} el.innerHTML=state.ghosts.map((g,i)=>`<div class="item" style="animation-delay:${i*.05}s"><strong>${esc(g.display_name)}</strong><div class="reason">${esc(g.name)} · ${esc(g.id)}</div><div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap">${chip(`No messages ${g.days_since_message}d`,'danger')} ${chip(`Last seen ${g.last_seen}`)} ${chip(`Joined ${g.joined_at}`)}</div></div>`).join('')}
async function loadMember(id){state.selected=id; const data=await api(`/api/guilds/${state.guildId}/members/${id}`); const warns=(data.warnings||[]).map((w,i)=>`<div class="item" style="animation-delay:${i*.04}s"><strong>Warning ${i+1}</strong><div class="reason">${esc(w.reason||'No reason provided')}</div><div class="meta">By ${esc(w.author||'Unknown')} · ${esc(w.time||'Unknown')}</div></div>`).join('')||'<div class="empty">No warnings recorded.</div>'; const heatHist=(data.heat_history||[]).map((h,i)=>`<div class="item" style="animation-delay:${i*.04}s"><strong>${esc(h.action||'Action')} <span style="color:var(--amber)">+${esc(String(h.points||0))}</span></strong><div class="reason">${esc(h.reason||'No reason provided')}</div><div class="meta">By ${esc(h.moderator||'Unknown')} · ${esc(h.time||'Unknown')}</div></div>`).join('')||'<div class="empty">No heat history.</div>'; document.getElementById('details').innerHTML=`<div class="detail-card"><div class="detail-name">${esc(data.member.display_name)}</div><div class="detail-meta">${esc(data.member.name)} · ${esc(data.member.id)}</div><div class="chip-row">${heat(data.member.heat_score,data.member.heat_bucket)}${data.member.whitelisted?chip('Whitelisted','ok'):chip('Not whitelisted')} ${chip('Warns · '+data.member.warning_count)} ${chip('Messages · '+data.member.messages_sent)}</div></div><div class="section-label">Warnings</div><div class="hist">${warns}</div><div class="section-label">Heat History</div><div class="hist">${heatHist}</div>`}
async function post(path,payload,msg){await api(path,{method:'POST',body:JSON.stringify(payload||{})}); notice(msg); await loadOverview()}
async function pick(id){try{showSection('members',document.querySelector('.snav-item:nth-child(4)'));await loadMember(id)}catch(e){notice(e.message,'error')}}
async function toggleWl(id,on){try{await post(`/api/guilds/${state.guildId}/members/${id}/whitelist`,{action:on?'remove':'add'},on?'Whitelist removed.':'Whitelist added.')}catch(e){notice(e.message,'error')}}
async function warnUser(id){const reason=prompt('Warning reason:'); if(!reason) return; try{await post(`/api/guilds/${state.guildId}/members/${id}/warn`,{reason},'Warning applied.')}catch(e){notice(e.message,'error')}}
async function timeoutUser(id){const minutes=prompt('Timeout minutes:','10'); if(!minutes) return; const reason=prompt('Timeout reason:','No reason provided'); try{await post(`/api/guilds/${state.guildId}/members/${id}/timeout`,{minutes:Number(minutes),reason},'Timeout applied.')}catch(e){notice(e.message,'error')}}
async function kickUser(id){const reason=prompt('Kick reason:','No reason provided'); if(reason===null||!confirm('Kick this member?')) return; try{await post(`/api/guilds/${state.guildId}/members/${id}/kick`,{reason},'Member kicked.')}catch(e){notice(e.message,'error')}}
async function banUser(id){const reason=prompt('Ban reason:','No reason provided'); if(reason===null||!confirm('Ban this member?')) return; try{await post(`/api/guilds/${state.guildId}/members/${id}/ban`,{reason},'Member banned.')}catch(e){notice(e.message,'error')}}
async function reviewApp(id,action){const label=action==='approve'?'approve':'deny'; if(!confirm(`Are you sure you want to ${label} this application?`)) return; try{await post(`/api/guilds/${state.guildId}/applications/${id}/${action}`,{},`Application ${label}d.`)}catch(e){notice(e.message,'error')}}
document.getElementById('guild').addEventListener('change',async e=>{state.guildId=e.target.value;state.selected=null;await loadOverview()});
document.getElementById('search').addEventListener('input',renderMembers);
document.getElementById('refresh').addEventListener('click',async function(){this.classList.add('spinning');await loadOverview();this.classList.remove('spinning')});
document.getElementById('lockStart').addEventListener('click',async()=>{try{await post(`/api/guilds/${state.guildId}/lockdown/start`,{reason:document.getElementById('lockReason').value.trim(),duration:document.getElementById('lockDuration').value.trim()},'Lockdown started.')}catch(e){notice(e.message,'error')}});
document.getElementById('lockEnd').addEventListener('click',async()=>{if(!confirm('End the active lockdown?')) return; try{await post(`/api/guilds/${state.guildId}/lockdown/end`,{},'Lockdown ended.')}catch(e){notice(e.message,'error')}});
(async()=>{try{await loadGuilds(); await loadOverview()}catch(e){notice(e.message,'error')}})();
</script>
</body></html>"""


class AdminWebServer:
    def __init__(
        self,
        bot,
        *,
        enabled,
        host,
        port,
        password,
        get_guild_data,
        save_data,
        send_log,
        add_user_to_whitelist,
        remove_user_from_whitelist,
        apply_lockdown_whitelist_override,
        get_message_count,
        add_mod_heat_action,
        get_mod_heat_bucket,
        start_lockdown,
        end_lockdown,
        parse_duration_to_seconds,
        application_manager,
        get_ghost_activity_flags,
        recent_ban_actions,
        recent_kick_actions,
        now_timestamp,
    ):
        self.bot = bot
        self.enabled = enabled
        self.host = host
        self.port = port
        self.password = password
        self.get_guild_data = get_guild_data
        self.save_data = save_data
        self.send_log = send_log
        self.add_user_to_whitelist = add_user_to_whitelist
        self.remove_user_from_whitelist = remove_user_from_whitelist
        self.apply_lockdown_whitelist_override = apply_lockdown_whitelist_override
        self.get_message_count = get_message_count
        self.add_mod_heat_action = add_mod_heat_action
        self.get_mod_heat_bucket = get_mod_heat_bucket
        self.start_lockdown = start_lockdown
        self.end_lockdown = end_lockdown
        self.parse_duration_to_seconds = parse_duration_to_seconds
        self.application_manager = application_manager
        self.get_ghost_activity_flags = get_ghost_activity_flags
        self.recent_ban_actions = recent_ban_actions
        self.recent_kick_actions = recent_kick_actions
        self.now_timestamp = now_timestamp
        self.cookie_name = "nambot_admin_session"
        self.sessions = {}
        self.started = False
        self.runner = None
        self.site = None

    async def start(self):
        if self.started or not self.enabled:
            return
        if not self.password:
            print("[admin-web] ADMIN_WEB_ENABLED is true but ADMIN_WEB_PASSWORD is empty. Skipping startup.", flush=True)
            return

        @web.middleware
        async def auth_middleware(request, handler):
            if request.path in {"/login", "/logout"}:
                return await handler(request)
            if not self.is_authenticated(request):
                if request.path.startswith("/api/"):
                    return self.json_error("Unauthorized", 401)
                raise web.HTTPFound("/login")
            return await handler(request)

        app = web.Application(middlewares=[auth_middleware])
        app.add_routes(
            [
                web.get("/", self.handle_index),
                web.get("/login", self.handle_login_page),
                web.post("/login", self.handle_login),
                web.post("/logout", self.handle_logout),
                web.get("/api/guilds", self.handle_guilds),
                web.get("/api/guilds/{guild_id}/overview", self.handle_overview),
                web.get("/api/guilds/{guild_id}/members/{user_id}", self.handle_member_details),
                web.post("/api/guilds/{guild_id}/applications/{application_id}/{action}", self.handle_application_review),
                web.post("/api/guilds/{guild_id}/members/{user_id}/warn", self.handle_warn),
                web.post("/api/guilds/{guild_id}/members/{user_id}/timeout", self.handle_timeout),
                web.post("/api/guilds/{guild_id}/members/{user_id}/kick", self.handle_kick),
                web.post("/api/guilds/{guild_id}/members/{user_id}/ban", self.handle_ban),
                web.post("/api/guilds/{guild_id}/members/{user_id}/whitelist", self.handle_whitelist),
                web.post("/api/guilds/{guild_id}/lockdown/start", self.handle_lockdown_start),
                web.post("/api/guilds/{guild_id}/lockdown/end", self.handle_lockdown_end),
            ]
        )
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        self.site = web.TCPSite(self.runner, self.host, self.port)
        await self.site.start()
        self.started = True
        print(f"[admin-web] Running at http://{self.host}:{self.port}", flush=True)

    async def stop(self):
        if not self.started:
            return
        if self.site:
            await self.site.stop()
        if self.runner:
            await self.runner.cleanup()
        self.site = None
        self.runner = None
        self.sessions.clear()
        self.started = False

    def cleanup_sessions(self):
        cutoff = time.time() - (12 * 60 * 60)
        for token, payload in list(self.sessions.items()):
            if payload["created_at"] < cutoff:
                self.sessions.pop(token, None)

    def is_authenticated(self, request):
        self.cleanup_sessions()
        token = request.cookies.get(self.cookie_name)
        return bool(token and token in self.sessions)

    def actor_label(self, request):
        token = request.cookies.get(self.cookie_name)
        session = self.sessions.get(token, {})
        return f"Web Admin ({session.get('ip') or request.remote or 'local'})"

    def json_error(self, message, status=400):
        return web.json_response({"error": message}, status=status)

    def login_response(self, error=""):
        block = f'<div class="error">{error}</div>' if error else ""
        return web.Response(text=LOGIN_HTML.replace("{error}", block), content_type="text/html")

    async def list_guilds(self):
        guilds = list(self.bot.guilds)
        if guilds:
            return guilds

        fetched = []
        try:
            async for guild in self.bot.fetch_guilds(limit=None):
                fetched.append(guild)
        except Exception as exc:
            print(f"[admin-web] Failed to fetch guild list from API: {exc}", flush=True)
            return []

        print(f"[admin-web] Guild cache was empty, fetched {len(fetched)} guild(s) from API", flush=True)
        return fetched

    async def get_guild(self, guild_id):
        guild_id = int(guild_id)
        guild = self.bot.get_guild(guild_id)
        if guild:
            return guild
        try:
            guild = await self.bot.fetch_guild(guild_id)
        except Exception as exc:
            raise web.HTTPNotFound(text=f"Guild not found: {exc}")
        return guild

    async def get_member(self, guild, user_id):
        member = guild.get_member(int(user_id))
        if member:
            return member
        try:
            return await guild.fetch_member(int(user_id))
        except Exception as exc:
            raise web.HTTPNotFound(text=f"Member not found: {exc}")

    def heat_snapshot(self, g_data, user_id):
        uid = str(user_id)
        heat_data = g_data.get("mod_heat", {}).get(uid, {})
        score = int(heat_data.get("score", 0))
        if not heat_data.get("seeded_from_warns", False):
            score += len(g_data.get("warns", {}).get(uid, [])) * 10
        return score, self.get_mod_heat_bucket(score)

    def serialize_member(self, g_data, member):
        score, bucket = self.heat_snapshot(g_data, member.id)
        uid = str(member.id)
        return {
            "id": str(member.id),
            "name": str(member),
            "display_name": member.display_name,
            "warning_count": len(g_data.get("warns", {}).get(uid, [])),
            "heat_score": score,
            "heat_bucket": bucket,
            "messages_sent": self.get_message_count(g_data, member.id),
            "whitelisted": uid in g_data.get("whitelist", []),
            "joined_at": member.joined_at.strftime("%Y-%m-%d %H:%M") if member.joined_at else "Unknown",
        }

    def serialize_application(self, guild, application):
        applicant = guild.get_member(int(application.get("applicant_id", 0)))
        voucher = guild.get_member(int(application.get("voucher_id", 0)))
        return {
            "id": application.get("id"),
            "applicant_name": applicant.display_name if applicant else f"User {application.get('applicant_id')}",
            "voucher_name": voucher.display_name if voucher else f"User {application.get('voucher_id')}",
            "character_name": application.get("character_name", "n/a"),
            "status_label": self.application_manager.get_status_label(application),
            "created_at": datetime.fromtimestamp(application.get("created_at", self.now_timestamp())).strftime("%Y-%m-%d %H:%M"),
            "reviewable": application.get("status") in self.application_manager.ACTIVE_STATUSES,
        }

    def serialize_ghost(self, flag):
        member = flag["member"]
        return {
            "id": str(member.id),
            "name": str(member),
            "display_name": member.display_name,
            "last_seen": datetime.fromtimestamp(flag["last_seen_ts"]).strftime("%Y-%m-%d %H:%M"),
            "days_since_message": flag["days_since_message"],
            "joined_at": member.joined_at.strftime("%Y-%m-%d") if member.joined_at else "Unknown",
        }

    async def read_json(self, request):
        try:
            return await request.json()
        except Exception:
            return {}

    async def handle_index(self, request):
        return web.Response(text=DASHBOARD_HTML, content_type="text/html")

    async def handle_login_page(self, request):
        if self.is_authenticated(request):
            raise web.HTTPFound("/")
        return self.login_response()

    async def handle_login(self, request):
        form = await request.post()
        if form.get("password", "") != self.password:
            return self.login_response("Incorrect password.")
        token = secrets.token_urlsafe(32)
        self.sessions[token] = {"created_at": time.time(), "ip": request.remote or "local"}
        response = web.HTTPFound("/")
        response.set_cookie(self.cookie_name, token, httponly=True, samesite="Lax", path="/", max_age=12 * 60 * 60)
        return response

    async def handle_logout(self, request):
        token = request.cookies.get(self.cookie_name)
        if token:
            self.sessions.pop(token, None)
        response = web.HTTPFound("/login")
        response.del_cookie(self.cookie_name, path="/")
        return response

    async def handle_guilds(self, request):
        guilds = await self.list_guilds()
        return web.json_response(
            {
                "guilds": [
                    {"id": str(guild.id), "name": guild.name, "member_count": guild.member_count or len(guild.members)}
                    for guild in sorted(guilds, key=lambda item: item.name.casefold())
                ]
            }
        )

    async def handle_overview(self, request):
        guild = await self.get_guild(request.match_info["guild_id"])
        g_data = self.get_guild_data(guild.id)
        member_cache = list(getattr(guild, "members", []))
        if member_cache:
            members = [self.serialize_member(g_data, member) for member in member_cache if not member.bot]
        else:
            fetched_members = []
            try:
                async for member in guild.fetch_members(limit=None):
                    if not member.bot:
                        fetched_members.append(self.serialize_member(g_data, member))
            except Exception as exc:
                print(f"[admin-web] Failed to fetch members for guild {guild.id}: {exc}", flush=True)
            members = fetched_members
        members.sort(key=lambda item: (item["warning_count"], item["heat_score"], item["display_name"].casefold()), reverse=True)
        apps = [
            self.serialize_application(guild, application)
            for application in sorted(
                g_data.get("whitelist_applications", {}).values(),
                key=lambda item: float(item.get("created_at", 0)),
                reverse=True,
            )[:25]
        ]
        ghosts = [self.serialize_ghost(flag) for flag in self.get_ghost_activity_flags(guild, g_data)]
        return web.json_response(
            {
                "stats": {
                    "members": len(members),
                    "total_warnings": sum(len(items) for items in g_data.get("warns", {}).values()),
                    "whitelist_count": len(g_data.get("whitelist", [])),
                    "pending_applications": sum(
                        1
                        for application in g_data.get("whitelist_applications", {}).values()
                        if application.get("status") in self.application_manager.ACTIVE_STATUSES
                    ),
                    "vouch_links": len(g_data.get("vouch_links", {})),
                    "ghost_flags": len(ghosts),
                    "lockdown_active": bool(g_data.get("lockdown_state", {}).get("active")),
                },
                "members": members,
                "applications": apps,
                "ghosts": ghosts,
            }
        )

    async def handle_member_details(self, request):
        guild = await self.get_guild(request.match_info["guild_id"])
        member = await self.get_member(guild, request.match_info["user_id"])
        g_data = self.get_guild_data(guild.id)
        uid = str(member.id)
        score, bucket = self.heat_snapshot(g_data, member.id)
        return web.json_response(
            {
                "member": {
                    "id": str(member.id),
                    "name": str(member),
                    "display_name": member.display_name,
                    "warning_count": len(g_data.get("warns", {}).get(uid, [])),
                    "messages_sent": self.get_message_count(g_data, member.id),
                    "whitelisted": uid in g_data.get("whitelist", []),
                    "heat_score": score,
                    "heat_bucket": bucket,
                },
                "warnings": g_data.get("warns", {}).get(uid, [])[-20:][::-1],
                "heat_history": g_data.get("mod_heat", {}).get(uid, {}).get("history", [])[-20:][::-1],
            }
        )

    async def handle_application_review(self, request):
        guild = await self.get_guild(request.match_info["guild_id"])
        action = request.match_info["action"].strip().lower()
        if action not in {"approve", "deny"}:
            return self.json_error("Action must be approve or deny.")
        success, message = await self.application_manager.handle_review_action_from_web(
            guild,
            request.match_info["application_id"],
            action,
            self.actor_label(request),
        )
        if not success:
            return self.json_error(message)
        return web.json_response({"ok": True, "message": message})

    async def handle_warn(self, request):
        guild = await self.get_guild(request.match_info["guild_id"])
        member = await self.get_member(guild, request.match_info["user_id"])
        payload = await self.read_json(request)
        reason = (payload.get("reason") or "").strip()
        if not reason:
            return self.json_error("Reason is required.")
        actor = self.actor_label(request)
        g_data = self.get_guild_data(guild.id)
        self.application_manager.append_warning_entry(g_data, member.id, actor, reason)
        self.save_data()
        self.add_mod_heat_action(guild.id, member.id, "Warning", 10, actor, reason)
        await self.application_manager.mirror_penalty_to_voucher(guild, member.id, "Warning", 10, actor, reason)
        await self.send_log(guild, f"{member} warned by {actor}. Reason: {reason}")
        if len(g_data.get("warns", {}).get(str(member.id), [])) % 3 == 0:
            try:
                await member.timeout(timeout_until(10), reason="Reached 3 warnings threshold")
                self.add_mod_heat_action(guild.id, member.id, "Mute/Timeout", 20, "Auto-Mod", "Reached 3 warnings threshold")
                await self.application_manager.mirror_penalty_to_voucher(guild, member.id, "Mute/Timeout", 20, "Auto-Mod", "Reached 3 warnings threshold", timeout_minutes=10)
                await self.send_log(guild, f"{member} timed out automatically for 3 warnings.")
            except Exception as exc:
                await self.send_log(guild, f"Auto-timeout failed for {member}: {exc}")
        return web.json_response({"ok": True})

    async def handle_timeout(self, request):
        guild = await self.get_guild(request.match_info["guild_id"])
        member = await self.get_member(guild, request.match_info["user_id"])
        payload = await self.read_json(request)
        try:
            minutes = int(payload.get("minutes", 0))
        except Exception:
            minutes = 0
        if minutes <= 0:
            return self.json_error("Minutes must be greater than 0.")
        reason = (payload.get("reason") or "No reason provided").strip() or "No reason provided"
        actor = self.actor_label(request)
        await member.timeout(timeout_until(minutes), reason=reason)
        self.add_mod_heat_action(guild.id, member.id, "Mute/Timeout", 20, actor, reason)
        await self.application_manager.mirror_penalty_to_voucher(guild, member.id, "Mute/Timeout", 20, actor, reason, timeout_minutes=minutes)
        await self.send_log(guild, f"{member} timed out by {actor} for {minutes}m. Reason: {reason}")
        return web.json_response({"ok": True})

    async def handle_kick(self, request):
        guild = await self.get_guild(request.match_info["guild_id"])
        member = await self.get_member(guild, request.match_info["user_id"])
        payload = await self.read_json(request)
        reason = (payload.get("reason") or "No reason provided").strip() or "No reason provided"
        actor = self.actor_label(request)
        self.recent_kick_actions[f"{guild.id}:{member.id}"] = self.now_timestamp()
        await member.kick(reason=reason)
        self.add_mod_heat_action(guild.id, member.id, "Kick", 30, actor, reason)
        await self.application_manager.mirror_penalty_to_voucher(guild, member.id, "Kick", 30, actor, reason)
        await self.send_log(guild, f"{member} kicked by {actor}. Reason: {reason}")
        return web.json_response({"ok": True})

    async def handle_ban(self, request):
        guild = await self.get_guild(request.match_info["guild_id"])
        member = await self.get_member(guild, request.match_info["user_id"])
        payload = await self.read_json(request)
        reason = (payload.get("reason") or "No reason provided").strip() or "No reason provided"
        actor = self.actor_label(request)
        self.recent_ban_actions[f"{guild.id}:{member.id}"] = self.now_timestamp()
        await member.ban(reason=reason)
        self.add_mod_heat_action(guild.id, member.id, "Ban", 40, actor, reason)
        await self.application_manager.mirror_penalty_to_voucher(guild, member.id, "Ban", 40, actor, reason)
        await self.send_log(guild, f"{member} banned by {actor}. Reason: {reason}")
        return web.json_response({"ok": True})

    async def handle_whitelist(self, request):
        guild = await self.get_guild(request.match_info["guild_id"])
        member = await self.get_member(guild, request.match_info["user_id"])
        payload = await self.read_json(request)
        action = (payload.get("action") or "").strip().lower()
        g_data = self.get_guild_data(guild.id)
        actor = self.actor_label(request)
        if action == "add":
            if not self.add_user_to_whitelist(g_data, member.id):
                return self.json_error("Member is already whitelisted.")
            await self.apply_lockdown_whitelist_override(guild, g_data, member, add_override=True)
            self.save_data()
            await self.send_log(guild, f"WHITELIST ADD | User: {member} | By: {actor} | Time: {datetime.now()}")
            return web.json_response({"ok": True})
        if action == "remove":
            if not self.remove_user_from_whitelist(g_data, member.id):
                return self.json_error("Member is not whitelisted.")
            await self.apply_lockdown_whitelist_override(guild, g_data, member, add_override=False)
            self.save_data()
            await self.send_log(guild, f"WHITELIST REMOVE | User: {member} | By: {actor} | Time: {datetime.now()}")
            return web.json_response({"ok": True})
        return self.json_error("Action must be add or remove.")

    async def handle_lockdown_start(self, request):
        guild = await self.get_guild(request.match_info["guild_id"])
        payload = await self.read_json(request)
        reason = (payload.get("reason") or "").strip() or None
        duration = (payload.get("duration") or "").strip()
        duration_seconds = None
        if duration:
            duration_seconds = self.parse_duration_to_seconds(duration)
            if duration_seconds is None:
                return self.json_error("Invalid duration format. Use values like 30m, 1h, 2d.")
        success, message = await self.start_lockdown(guild, self.actor_label(request), reason=reason, duration_seconds=duration_seconds)
        if not success:
            return self.json_error(message)
        return web.json_response({"ok": True, "message": message})

    async def handle_lockdown_end(self, request):
        guild = await self.get_guild(request.match_info["guild_id"])
        success, message = await self.end_lockdown(guild, actor_label=self.actor_label(request))
        if not success:
            return self.json_error(message)
        return web.json_response({"ok": True, "message": message})