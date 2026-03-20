import secrets
import time
from datetime import datetime, timedelta, timezone

from aiohttp import web


LOGIN_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AdminPage</title>
<style>
*{box-sizing:border-box}
body{margin:0;font-family:Segoe UI,Tahoma,sans-serif;background:#0b1220;color:#eef2ff;display:grid;place-items:center;min-height:100vh}
.card{width:min(420px,100%);background:#121b2f;border:1px solid #2a3a5f;border-radius:18px;padding:28px}
input,button{width:100%;padding:14px 16px;border-radius:12px;border:1px solid #334155;font-size:15px}
input{background:#0f172a;color:#eef2ff;margin:0 0 12px;outline:none;transition:border-color .15s ease,box-shadow .15s ease}
input:focus{border-color:#f59e0b;box-shadow:0 0 0 3px rgba(245,158,11,.16)}
button{background:#f59e0b;color:#fff;border:none;font-weight:700;cursor:pointer}
.error{margin-top:12px;background:#451a1a;color:#fecaca;padding:10px 12px;border-radius:12px}
</style></head>
<body><form class="card" method="post" action="/login"><h1>AdminPage</h1><p>Local control panel.</p>
<input id="password" type="password" name="password" placeholder="Enter dashboard password" autocomplete="current-password" required><button type="submit">Open Dashboard</button>{error}</form></body></html>"""


def timeout_until(minutes):
    return datetime.now(timezone.utc) + timedelta(minutes=minutes)


DASHBOARD_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AdminPage</title>
<style>
:root{--bg:#09111d;--panel:#111a2d;--line:#2a3a5f;--text:#edf2ff;--muted:#9aabcb;--accent:#f59e0b;--ok:#22c55e;--danger:#ef4444}
*{box-sizing:border-box}body{margin:0;font-family:Segoe UI,Tahoma,sans-serif;color:var(--text);background:linear-gradient(135deg,#0a1220,#10192d 48%,#0d1628);min-height:100vh}
header{padding:20px 24px;display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
.toolbar,.row{display:flex;gap:10px;flex-wrap:wrap}.wrap{padding:0 24px 24px;display:grid;gap:16px}
.panel,.stat{background:var(--panel);border:1px solid rgba(255,255,255,.08);border-radius:18px;padding:18px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.grid{display:grid;grid-template-columns:1.4fr 1fr;gap:16px} @media(max-width:1100px){.grid{grid-template-columns:1fr}}
table{width:100%;border-collapse:collapse;min-width:760px}th,td{padding:10px;border-bottom:1px solid rgba(255,255,255,.06);text-align:left;vertical-align:top}
th{position:sticky;top:0;background:#18253e;color:var(--muted);font-size:12px;text-transform:uppercase}.table{max-height:520px;overflow:auto;border:1px solid rgba(255,255,255,.06);border-radius:14px}
input,select,button{background:#0f172a;color:var(--text);border:1px solid var(--line);border-radius:12px;padding:10px 12px;font-size:14px}
button{cursor:pointer;font-weight:700}.accent{background:#f59e0b;border:none;color:#fff}.danger{background:rgba(239,68,68,.16);border-color:rgba(239,68,68,.35);color:#fecaca}.ok{background:rgba(34,197,94,.16);border-color:rgba(34,197,94,.35);color:#bbf7d0}
.chip{display:inline-block;padding:5px 9px;border-radius:999px;background:#1d2a44;border:1px solid rgba(255,255,255,.06);font-size:12px}.muted{color:var(--muted)}.notice{display:none;padding:12px;border-radius:12px}.notice.show{display:block}.notice.ok{background:rgba(34,197,94,.14);color:#bbf7d0}.notice.error{background:rgba(239,68,68,.14);color:#fecaca}
.hist{display:grid;gap:8px;max-height:260px;overflow:auto}.item{padding:10px 12px;border-radius:12px;background:rgba(255,255,255,.03);border:1px solid rgba(255,255,255,.06)}
</style></head>
<body><header><div><h1 style="margin:0">AdminPage</h1><div class="muted">Warnings, moderation, whitelist, lockdown, and applications</div></div>
<div class="toolbar"><select id="guild"></select><button class="accent" id="refresh">Refresh</button><form method="post" action="/logout"><button class="danger" type="submit">Logout</button></form></div></header>
<main class="wrap"><div id="notice" class="notice"></div><section id="stats" class="stats"></section>
<section class="panel"><h2 style="margin-top:0">Lockdown</h2><div class="row"><input id="lockReason" placeholder="Reason"><input id="lockDuration" placeholder="30m / 1h"><button id="lockStart" class="accent">Start</button><button id="lockEnd" class="ok">End</button></div></section>
<section class="grid"><section class="panel"><h2 style="margin-top:0">Members</h2><div class="row"><input id="search" placeholder="Search name or user ID"></div><div class="table"><table><thead><tr><th>User</th><th>Warns</th><th>Heat</th><th>Messages</th><th>Whitelist</th><th>Joined</th><th>Actions</th></tr></thead><tbody id="members"></tbody></table></div></section>
<section class="panel"><h2 style="margin-top:0">Selected Member</h2><div id="details" class="muted">Select a member to inspect warnings and heat history.</div></section></section>
<section class="panel"><h2 style="margin-top:0">Applications</h2><div id="apps" class="hist"></div></section>
<section class="panel"><h2 style="margin-top:0">Ghost Activity</h2><div id="ghosts" class="hist"></div></section></main>
<script>
const state={guildId:null,guilds:[],members:[],apps:[],ghosts:[],selected:null};
const esc=(v)=>{const d=document.createElement('div');d.textContent=v??'';return d.innerHTML};
async function api(path,opt={}){const r=await fetch(path,{credentials:'same-origin',headers:{'Content-Type':'application/json'},...opt});const ct=(r.headers.get('content-type')||'').toLowerCase();if(!ct.includes('application/json')){throw new Error('Session expired or unexpected response. Log in again.')} const d=await r.json(); if(!r.ok) throw new Error(d&&d.error?d.error:'Request failed'); return d}
function notice(msg,type='ok'){const el=document.getElementById('notice');el.textContent=msg;el.className=`notice show ${type}`;clearTimeout(notice.t);notice.t=setTimeout(()=>el.className='notice',4000)}
function chip(text,cls=''){return `<span class="chip ${cls}">${esc(text)}</span>`}
function heat(score,bucket){let cls=''; if(bucket==='Warm') cls='ok'; if(bucket==='Hot'||bucket==='Critical') cls='danger'; return chip(`${bucket} · ${score}`,cls)}
async function loadGuilds(){const data=await api('/api/guilds'); state.guilds=data.guilds||[]; const sel=document.getElementById('guild'); sel.innerHTML=''; state.guilds.forEach(g=>{const o=document.createElement('option');o.value=g.id;o.textContent=`${g.name} (${g.member_count})`; sel.appendChild(o)}); if(!state.guildId&&state.guilds.length) state.guildId=state.guilds[0].id; sel.value=state.guildId||''; if(!state.guilds.length) notice('No guilds were returned by the bot yet. Refresh after startup finishes or log in again.','error')}
async function loadOverview(){if(!state.guildId)return; const data=await api(`/api/guilds/${state.guildId}/overview`); state.members=data.members||[]; state.apps=data.applications||[]; state.ghosts=data.ghosts||[]; renderStats(data.stats||{}); renderMembers(); renderApps(); renderGhosts(); if(state.selected) await loadMember(state.selected)}
function renderStats(stats){const items=[['Members',stats.members??0],['Warnings',stats.total_warnings??0],['Whitelisted',stats.whitelist_count??0],['Pending Applications',stats.pending_applications??0],['Ghost Flags',stats.ghost_flags??0],['Lockdown',stats.lockdown_active?'Active':'Inactive']]; document.getElementById('stats').innerHTML=items.map(([k,v])=>`<div class="stat"><div class="muted">${esc(k)}</div><div style="font-size:28px;font-weight:700">${esc(String(v))}</div></div>`).join('')}
function renderMembers(){const q=document.getElementById('search').value.trim().toLowerCase(); const rows=state.members.filter(m=>!q||[m.name,m.display_name,m.id].some(v=>String(v).toLowerCase().includes(q))); document.getElementById('members').innerHTML=rows.map(m=>`<tr><td><strong>${esc(m.display_name)}</strong><br><span class="muted">${esc(m.name)} · ${esc(m.id)}</span></td><td>${esc(String(m.warning_count))}</td><td>${heat(m.heat_score,m.heat_bucket)}</td><td>${esc(String(m.messages_sent))}</td><td>${m.whitelisted?chip('Whitelisted','ok'):chip('No')}</td><td>${esc(m.joined_at||'Unknown')}</td><td><div class="row"><button onclick="pick('${m.id}')">View</button><button class="${m.whitelisted?'':'ok'}" onclick="toggleWl('${m.id}',${m.whitelisted})">${m.whitelisted?'Remove WL':'Add WL'}</button><button onclick="warnUser('${m.id}')">Warn</button><button onclick="timeoutUser('${m.id}')">Timeout</button><button class="danger" onclick="kickUser('${m.id}')">Kick</button><button class="danger" onclick="banUser('${m.id}')">Ban</button></div></td></tr>`).join('')}
function renderApps(){const el=document.getElementById('apps'); if(!state.apps.length){el.innerHTML='<div class=\"muted\">No tracked applications yet.</div>'; return} el.innerHTML=state.apps.map(a=>`<div class="item"><strong>${esc(a.applicant_name)}</strong><div class="muted">${esc(a.character_name)} · Voucher: ${esc(a.voucher_name)} · Created: ${esc(a.created_at)}</div><div style="margin-top:8px">${chip(a.status_label,a.status_label.toLowerCase().includes('deny')?'danger':(a.status_label.toLowerCase().includes('pending')?'ok':''))}</div>${a.reviewable?`<div class="row" style="margin-top:10px"><button class="ok" onclick="reviewApp('${a.id}','approve')">Approve</button><button class="danger" onclick="reviewApp('${a.id}','deny')">Deny</button></div>`:''}</div>`).join('')}
function renderGhosts(){const el=document.getElementById('ghosts'); if(!state.ghosts.length){el.innerHTML='<div class=\"muted\">No ghost activity flags right now.</div>'; return} el.innerHTML=state.ghosts.map(g=>`<div class="item"><strong>${esc(g.display_name)}</strong><div class="muted">${esc(g.name)} · ${esc(g.id)}</div><div style="margin-top:8px">${chip(`No messages ${g.days_since_message}d`,'danger')} ${chip(`Last seen ${g.last_seen}`)} ${chip(`Joined ${g.joined_at}`)}</div></div>`).join('')}
async function loadMember(id){state.selected=id; const data=await api(`/api/guilds/${state.guildId}/members/${id}`); const warns=(data.warnings||[]).map((w,i)=>`<div class="item"><strong>Warning ${i+1}</strong><div>${esc(w.reason||'No reason provided')}</div><div class="muted">By ${esc(w.author||'Unknown')} · ${esc(w.time||'Unknown')}</div></div>`).join('')||'<div class="muted">No warnings recorded.</div>'; const heatHist=(data.heat_history||[]).map(h=>`<div class="item"><strong>${esc(h.action||'Action')} (+${esc(String(h.points||0))})</strong><div>${esc(h.reason||'No reason provided')}</div><div class="muted">By ${esc(h.moderator||'Unknown')} · ${esc(h.time||'Unknown')}</div></div>`).join('')||'<div class="muted">No heat history recorded.</div>'; document.getElementById('details').innerHTML=`<div class="item"><strong>${esc(data.member.display_name)}</strong><div class="muted">${esc(data.member.name)} · ${esc(data.member.id)}</div><div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap">${heat(data.member.heat_score,data.member.heat_bucket)}${data.member.whitelisted?chip('Whitelisted','ok'):chip('Not whitelisted')} ${chip('Warnings · '+data.member.warning_count)} ${chip('Messages · '+data.member.messages_sent)}</div></div><h3>Warnings</h3><div class="hist">${warns}</div><h3>Heat History</h3><div class="hist">${heatHist}</div>`}
async function post(path,payload,msg){await api(path,{method:'POST',body:JSON.stringify(payload||{})}); notice(msg); await loadOverview()}
async function pick(id){try{await loadMember(id)}catch(e){notice(e.message,'error')}}
async function toggleWl(id,on){try{await post(`/api/guilds/${state.guildId}/members/${id}/whitelist`,{action:on?'remove':'add'},on?'Whitelist removed.':'Whitelist added.')}catch(e){notice(e.message,'error')}}
async function warnUser(id){const reason=prompt('Warning reason:'); if(!reason) return; try{await post(`/api/guilds/${state.guildId}/members/${id}/warn`,{reason},'Warning applied.')}catch(e){notice(e.message,'error')}}
async function timeoutUser(id){const minutes=prompt('Timeout minutes:','10'); if(!minutes) return; const reason=prompt('Timeout reason:','No reason provided'); try{await post(`/api/guilds/${state.guildId}/members/${id}/timeout`,{minutes:Number(minutes),reason},'Timeout applied.')}catch(e){notice(e.message,'error')}}
async function kickUser(id){const reason=prompt('Kick reason:','No reason provided'); if(reason===null||!confirm('Kick this member?')) return; try{await post(`/api/guilds/${state.guildId}/members/${id}/kick`,{reason},'Member kicked.')}catch(e){notice(e.message,'error')}}
async function banUser(id){const reason=prompt('Ban reason:','No reason provided'); if(reason===null||!confirm('Ban this member?')) return; try{await post(`/api/guilds/${state.guildId}/members/${id}/ban`,{reason},'Member banned.')}catch(e){notice(e.message,'error')}}
async function reviewApp(id,action){const label=action==='approve'?'approve':'deny'; if(!confirm(`Are you sure you want to ${label} this application?`)) return; try{await post(`/api/guilds/${state.guildId}/applications/${id}/${action}`,{},`Application ${label}d.`)}catch(e){notice(e.message,'error')}}
document.getElementById('guild').addEventListener('change',async e=>{state.guildId=e.target.value;state.selected=null;await loadOverview()});
document.getElementById('search').addEventListener('input',renderMembers);
document.getElementById('refresh').addEventListener('click',loadOverview);
document.getElementById('lockStart').addEventListener('click',async()=>{try{await post(`/api/guilds/${state.guildId}/lockdown/start`,{reason:document.getElementById('lockReason').value.trim(),duration:document.getElementById('lockDuration').value.trim()},'Lockdown started.')}catch(e){notice(e.message,'error')}});
document.getElementById('lockEnd').addEventListener('click',async()=>{if(!confirm('End the active lockdown?')) return; try{await post(`/api/guilds/${state.guildId}/lockdown/end`,{},'Lockdown ended.')}catch(e){notice(e.message,'error')}});
(async()=>{try{await loadGuilds(); await loadOverview()}catch(e){notice(e.message,'error')}})();
</script></body></html>"""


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
