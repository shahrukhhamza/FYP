/* CamGuard AI web app, part 1: core, shell, Command Center, incident detail.
   Plain JavaScript, no build step. Talks to the FastAPI routes in app.py. Part 2 (pages.js) adds the other screens. */
'use strict';
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
let ME = null, PERMS = [], ROLES = {}, S = null, GUARDS = [], STAFF = null;
let lastHtml = '', lastRoute = '', wallCols = +(localStorage.cg_cols || 3), wallFilter = 'all';
const can = (p) => PERMS.includes(p);
const PAGES = {};            // name -> render function (pages.js adds more)
const LIVE = new Set();      // pages that re-render when live data arrives
const ONROUTE = {};          // name -> loader run when the route opens

/* ---------- icons ---------- */
const I = {
  home: '<path d="M3 11 12 4l9 7v9h-6v-6H9v6H3z"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14M12 17h.01"/>',
  updown: '<path d="m7 10 5-5 5 5M7 14l5 5 5-5"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/>',
  live: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
  inbox: '<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.5 5h13l3.5 7v6a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-6z"/>',
  cam: '<rect x="2" y="6" width="14" height="12" rx="2"/><path d="M16 10l6-3v10l-6-3"/>',
  camOff: '<path d="M2 2l20 20"/><path d="M16 16v1a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h2m4 0h4a2 2 0 0 1 2 2v3l6-4v12"/>',
  people: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.8-3.6 3.4-5.5 6.5-5.5s5.7 1.9 6.5 5.5"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18 14.8c1.9.7 3.1 2.4 3.5 5.2"/>',
  chain: '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  alert: '<path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9L2 18a2 2 0 0 0 1.7 3h16.6A2 2 0 0 0 22 18L13.7 3.9a2 2 0 0 0-3.4 0z"/>',
  eyeOff: '<path d="M17.9 17.9A10 10 0 0 1 12 20c-7 0-10-8-10-8a18 18 0 0 1 4.1-5.1M9.9 4.2A9 9 0 0 1 12 4c7 0 10 8 10 8a18 18 0 0 1-2.2 3.2M2 2l20 20"/>',
  eye: '<path d="M2 12s3.5-8 10-8 10 8 10 8-3.5 8-10 8-10-8-10-8z"/><circle cx="12" cy="12" r="3"/>',
  film: '<rect x="2" y="3" width="20" height="18" rx="2"/><path d="M7 3v18M17 3v18M2 8h5M2 16h5M17 8h5M17 16h5"/>',
  check: '<path d="M20 6L9 17l-5-5"/>',
  x: '<path d="M18 6L6 18M6 6l12 12"/>',
  shield: '<path d="M12 3l8 3v6c0 4.5-3.4 8.3-8 9-4.6-.7-8-4.5-8-9V6l8-3z"/><path d="M9 12l2 2 4-4"/>',
  back: '<path d="M15 18l-6-6 6-6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  phone: '<path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1.9.4 1.8.7 2.7a2 2 0 0 1-.5 2.1L8 9.8a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.7.7a2 2 0 0 1 1.7 2z"/>',
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12"/>',
  scan: '<path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2"/><circle cx="12" cy="12" r="3"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21c1-4 4.5-6 8-6s7 2 8 6"/>',
  desk: '<circle cx="12" cy="6" r="3"/><path d="M6 21v-5a6 6 0 0 1 12 0v5M3 21h18"/>',
  pulse: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  flow: '<rect x="3" y="3" width="7" height="6" rx="1.5"/><rect x="14" y="15" width="7" height="6" rx="1.5"/><path d="M6.5 9v3a3 3 0 0 0 3 3h4.5"/>',
  lab: '<path d="M9 3h6M10 3v6L4.5 18.5A1.7 1.7 0 0 0 6 21h12a1.7 1.7 0 0 0 1.5-2.5L14 9V3"/><path d="M7 15h10"/>',
  play: '<path d="M7 4l13 8-13 8z"/>', pause: '<path d="M7 4v16M17 4v16"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  bell: '<path d="M6 8a6 6 0 1 1 12 0c0 7 3 8 3 8H3s3-1 3-8"/><path d="M10.3 21a1.9 1.9 0 0 0 3.4 0"/>',
  siren: '<path d="M7 18v-6a5 5 0 0 1 10 0v6"/><path d="M5 21h14M12 3v2M4.2 6.2l1.4 1.4M19.8 6.2l-1.4 1.4"/>',
  file: '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6M8 13h8M8 17h6"/>',
  map: '<path d="M9 4L3 6v14l6-2 6 2 6-2V4l-6 2z"/><path d="M9 4v14M15 6v14"/>',
};
const ic = (n, cls) => `<svg viewBox="0 0 24 24"${cls ? ` class="${cls}"` : ''} aria-hidden="true">${I[n] || I.alert}</svg>`;

/* ---------- helpers ---------- */
function toast(m) { const t = $('toast'); t.textContent = m; t.classList.add('show'); clearTimeout(toast.h); toast.h = setTimeout(() => t.classList.remove('show'), 4200); }
function fd(o) { const f = new FormData(); for (const k in o) f.append(k, o[k]); return f; }
async function api(u, o = {}) {
  const r = await fetch(u, o);
  if (r.status === 401 && ME) { ME = null; boot(); throw new Error('signed out'); }
  let j = {}; try { j = await r.json(); } catch (e) { /* not json */ }
  if (!r.ok && !j.error) j.error = (typeof j.detail === 'string' ? j.detail : '') || ('Server error ' + r.status);
  return j;
}
const post = (u, o) => api(u, { method: 'POST', body: o instanceof FormData ? o : fd(o || {}) });
const postJSON = (u, o) => api(u, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(o) });
function ago(t) { const s = Math.max(0, Date.now() / 1000 - t); if (s < 45) return 'just now'; if (s < 3600) return Math.round(s / 60) + ' min ago'; if (s < 86400) return Math.round(s / 3600) + ' h ago'; return Math.round(s / 86400) + ' d ago'; }
const hhmm = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false });
const hms = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
const dateTime = (t) => new Date(t * 1000).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false });
const dur = (s) => (s < 60 ? Math.round(s) + ' s' : s < 3600 ? Math.round(s / 60) + ' min' : (s / 3600).toFixed(1) + ' h');
const initials = (n) => String(n || '?').trim().split(/\s+/).slice(0, 2).map((w) => w[0]).join('').toUpperCase();
const hue = (n) => 'c' + ([...String(n)].reduce((a, c) => a + c.charCodeAt(0), 0) % 5);
const avatar = (n, cls = '') => `<span class="av ${hue(n)} ${cls}" aria-hidden="true">${esc(initials(n))}</span>`;
const plural = (n, w, ws) => `${n} ${n === 1 ? w : (ws || w + 's')}`;
const cap = (s) => { s = String(s || ''); return s.charAt(0).toUpperCase() + s.slice(1); };
function theme() { const r = document.documentElement; const t = r.dataset.theme === 'dark' ? 'light' : 'dark'; r.dataset.theme = t; try { localStorage.cg_theme = t; } catch (e) { /* private mode */ } }
function reveal(id, b) { const i = $(id); i.type = i.type === 'password' ? 'text' : 'password'; b.textContent = i.type === 'password' ? 'Show' : 'Hide'; }
function emptyState(icon, title, text, action) { return `<div class="empty"><div class="art">${ic(icon)}</div><b>${title}</b><p>${text}</p>${action || ''}</div>`; }
const crumb = (href, label) => `<a class="crumb" href="${href}">${ic('back')}${esc(label)}</a>`;

/* ---------- meaning of states. Colour code from Chapter 3: red confirmed, amber likely, blue possible ---------- */
const LEVEL = { possible: ['Possible', 'info', 1], likely: ['Likely', 'warn', 2], confirmed: ['Confirmed', 'bad', 3] };
const STATUS = { pending_confirm: ['Not checked yet', 'warn'], confirmed: ['Real incident', 'bad'], rejected: ['Normal activity', 'ok'], escalating: ['Real: backup alerted', 'bad'] };
const KIND = {
  camera_tamper: ['Camera tamper', 'eyeOff'], video_fake: ['Fake or replayed video', 'film'], camera_offline: ['Camera offline', 'camOff'],
  robbery: ['Possible robbery', 'alert'], suspicious: ['Suspicious activity', 'scan'], staff: ['Control-room staff', 'desk'], duress: ['Silent duress', 'siren'], drill: ['Response drill', 'lab'],
};
const lvl = (l) => LEVEL[l] || [cap(l) || 'Signal', 'info', 1];
const kind = (k) => KIND[k] || [cap(String(k || 'Alert').replace(/_/g, ' ')), 'alert'];
const status = (s) => STATUS[s] || [cap(String(s || '').replace(/_/g, ' ')), ''];
const grade = (l) => { const [, c, n] = lvl(l); return `<span class="grade" aria-label="${lvl(l)[0]}">${[1, 2, 3].map((i) => `<i style="${i <= n ? `background:var(--${c})` : ''}"></i>`).join('')}</span>`; };
function camState(c) {
  if (c.state !== 'offline' && c.state !== 'tamper' && activeIncidents().some((i) => i.cam === c.id)) return ['Open alert', 'bad'];
  const map = { ok: 'ok', warn: 'warn', tamper: 'bad', offline: 'bad', connecting: '' };
  return [cap(c.text || c.state), map[c.state] ?? ''];
}
const pending = () => (S ? S.incidents.filter((i) => i.status === 'pending_confirm' && !(i.response && i.response.closed)) : []);
const camById = (id) => (S ? S.cams.find((c) => c.id === id) : null);
const camByName = (n) => (S ? S.cams.find((c) => c.name === n) : null);
const guardsFor = (camName) => GUARDS.filter((g) => (g.cams || []).includes(camName)).sort((a, b) => (a.status === 'On shift' ? -1 : 0) - (b.status === 'On shift' ? -1 : 0));
const gStatus = (s) => (s === 'On shift' ? 'ok' : s === 'On break' ? 'warn' : '');
function eventText(e) {
  let s = String(e.text || '');
  if (e.cam && s.startsWith(e.cam + ': ')) s = s.slice(e.cam.length + 2);
  return cap(s);
}

/* ---------- live video and snapshots: one <img> per slot, kept between renders so streams never restart ---------- */
const media = new Map();
const SRC = { map: (v) => '/sitemap?v=' + v, still: (id) => '/still/' + id + '?t=' + Date.now(), snap: (id) => '/snap/' + id, clip: (id, n) => `/clip/${id}/${n}`, frame: (id) => '/frame/' + id, rclip: (id, n) => `/review-clip/${id}/${n}`, report: (id) => `/api/cases/${id}/report`, page: (p) => '/' + p, ...(window.PV_SRC || {}) };
const FPS_LIVE = 4;
function liveImg(cam) {
  /* Short requests for the newest picture, about 4 per second. An MJPEG stream would hold a connection open per
     camera, and browsers allow only 6 per server, so a big wall would stall. */
  const img = new Image(); img.alt = ''; img.decoding = 'async'; img.dead = false;
  const next = (wait) => { clearTimeout(img.t); img.t = setTimeout(() => { if (!img.dead) img.src = SRC.still(cam); }, wait); };
  img.onload = () => { img.style.visibility = ''; next(document.hidden ? 2000 : 1000 / FPS_LIVE); };
  img.onerror = () => { img.style.visibility = 'hidden'; next(4000); };
  img.src = SRC.still(cam);
  img.kill = () => { img.dead = true; clearTimeout(img.t); img.removeAttribute('src'); };
  return img;
}
function mountMedia(root) {
  const used = new Set(), seen = {};
  root.querySelectorAll('[data-cam],[data-snap]').forEach((box) => {
    const snap = box.dataset.snap, cam = box.dataset.cam;
    const base = snap ? 'snap:' + snap + (box.dataset.v || '') : 'cam:' + cam; seen[base] = (seen[base] || 0) + 1;
    const key = base + '#' + seen[base]; used.add(key);
    let img = media.get(key);
    if (!img) {
      if (snap) { img = new Image(); img.alt = ''; img.onerror = () => img.remove(); img.src = SRC.snap(snap) + (box.dataset.v ? '?v=' + box.dataset.v : ''); img.kill = () => {}; }
      else img = liveImg(cam);
      media.set(key, img);
    }
    box.prepend(img);
  });
  for (const [k, img] of media) if (!used.has(k)) { img.kill(); media.delete(k); }
}
function vid(camId, o = {}) {
  const c = camById(camId), cls = 'vid' + (o.cls ? ' ' + o.cls : '');
  if (!c && !o.snap) return `<div class="${cls}"><div class="ph">${ic('camOff')}${esc(o.missing || 'Not connected')}</div></div>`;
  const attrs = o.snap ? ` data-snap="${o.snap}"${o.v ? ` data-v="${o.v}"` : ''}` : ` data-cam="${esc(c.id)}"`;
  const off = !o.snap && c && c.state === 'offline' ? `<div class="ph">${ic('camOff')}No video</div>` : o.snap ? `<div class="ph">${ic('film')}</div>` : '';
  return `<div class="${cls}"${attrs}>${off}${o.over || ''}</div>`;
}

/* ---------- password strength (same rules as the server) ---------- */
const RULES = [['12 or more characters', (p) => p.length >= 12], ['lowercase letter', (p) => /[a-z]/.test(p)], ['uppercase letter', (p) => /[A-Z]/.test(p)], ['a number', (p) => /\d/.test(p)], ['a symbol', (p) => /[^A-Za-z0-9]/.test(p)], ['no common word', (p) => !/password|passw0rd|qwerty|letmein|admin|welcome|camguard|123456|abc123|iloveyou|pakistan|cust/i.test(p)], ['no 4 repeats in a row', (p) => !/(.)\1{3,}/.test(p)]];
function meter(inp, bar, list, user) {
  const p = $(inp).value, u = user ? ($(user)?.value || '') : '';
  const res = RULES.map((r) => r[1](p)); const noUser = !(u.length >= 3 && p.toLowerCase().includes(u.toLowerCase()));
  const ok = res.filter(Boolean).length + (noUser ? 0 : -1); const pct = Math.max(0, ok) / RULES.length * 100;
  const b = $(bar); b.style.width = pct + '%'; b.style.background = pct < 50 ? 'var(--bad)' : pct < 100 ? 'var(--warn)' : 'var(--ok)';
  $(list).innerHTML = RULES.map((r, i) => `<li class="${res[i] ? 'ok' : ''}">${r[0]}</li>`).join('') + (u.length >= 3 ? `<li class="${noUser ? 'ok' : ''}">not the username</li>` : '');
}
const ruleHtml = () => RULES.map((r) => `<li>${r[0]}</li>`).join('');

/* ---------- sign in ---------- */
async function boot() {
  stopLive();
  const m = await api('/api/me'); ROLES = m.roles || {};
  if (m.user) {
    if (!m.user.perms.includes('view') && m.user.perms.includes('respond') && !/[?&]switch/.test(location.search)) { location.href = SRC.page('staff'); return; }
    if (!m.user.perms.includes('view')) { showAuth(m); return; }
    ME = m.user; PERMS = m.user.perms; $('auth').classList.add('hide'); $('shell').classList.remove('hide');
    await Promise.all([refreshState(), refreshGuards(), refreshStaff()]);
    route(); startLive();
    if (isAdmin() && !m.onboarded) onboard();
  } else {
    showAuth(m);
  }
}
async function showAuth(m) {
  ME = null; $('acctMenu').classList.add('hide'); $('shell').classList.add('hide'); $('auth').classList.remove('hide');
  $('loginBox').classList.toggle('hide', !!m.setup); $('setupBox').classList.toggle('hide', !m.setup);
  if (m.setup) { $('sr').innerHTML = ruleHtml(); return; }
  const acc = await api('/api/accounts'); const list = Array.isArray(acc) ? acc : [];
  $('recent').innerHTML = list.length ? `<div class="recent"><div class="h">Continue as</div>${list.map((a) => `<button type="button" onclick="switchTo(${a.id})">${avatar(a.full_name)}<span class="grow"><b>${esc(a.full_name)}</b><br><span class="small muted">${esc(a.role_label)}</span></span><svg viewBox="0 0 24 24"><path d="M9 6l6 6-6 6"/></svg></button>`).join('')}</div><div class="or"><span>or sign in to another account</span></div>` : '';
}
function toggleRail() { const sh = $('shell'); sh.classList.toggle('slim'); try { localStorage.cg_slim = sh.classList.contains('slim') ? '1' : ''; } catch (e) { /* private */ } }
try { if (localStorage.cg_slim) document.addEventListener('DOMContentLoaded', () => $('shell').classList.add('slim')); } catch (e) { /* private */ }
async function acctMenu(e) {
  e.stopPropagation(); const m = $('acctMenu');
  if (!m.classList.contains('hide')) { m.classList.add('hide'); return; }
  m.innerHTML = '<div class="h">Switch profile</div><div class="skeleton" style="height:44px;margin:4px"></div>'; m.classList.remove('hide');
  const acc = await api('/api/accounts'); const list = Array.isArray(acc) ? acc : [];
  m.innerHTML = `<div class="h">Switch profile</div>${list.map((a) => `<button class="${a.current ? 'cur' : ''}" onclick="switchTo(${a.id})">${avatar(a.full_name)}<span class="grow" style="min-width:0"><span class="ellip" style="display:block">${esc(a.full_name)}</span><span class="small muted">${esc(a.role_label)}</span></span>${a.current ? ic('check') : ''}</button>`).join('')}
    <button onclick="addProfile()">${ic('plus')}Add another profile</button><hr><a href="#account" onclick="$('acctMenu').classList.add('hide')">${ic('user')}My account</a><button onclick="logout()">${ic('back')}Sign out of ${esc(ME.full_name.split(' ')[0])}</button>`;
}
addEventListener('click', (e) => { ['acctMenu', 'moreMenu'].forEach((x) => { const m = $(x); if (m && !m.classList.contains('hide') && !e.target.closest('#' + x)) m.classList.add('hide'); }); });
const closeMenus = () => { $('acctMenu').classList.add('hide'); $('moreMenu').classList.add('hide'); };
addEventListener('hashchange', closeMenus); addEventListener('keydown', (e) => { if (e.key === 'Escape') closeMenus(); });
/* phones: everything that is not one of the four main tabs */
const isPhone = () => matchMedia('(max-width:820px),(max-height:500px) and (max-width:1000px)').matches;
function moreMenu(e) {
  e.stopPropagation(); const m = $('moreMenu'), cur = curApp(), rd = READYNAV;
  const apps = appsList().filter((a) => !['console', 'cameras', 'alerts'].includes(a.k));
  m.innerHTML = `<div class="mrow"><button onclick="closeMenus();acctMenu(event)">${avatar(ME.full_name)}<span class="grow" style="min-width:0"><span class="ellip" style="display:block">${esc(ME.full_name)}</span><small>${esc(ROLES[ME.role] || ME.role)}</small></span><span class="go">Switch</span></button></div>
    <div class="mgrid">${apps.map((a) => `<a href="${a.go}" class="${cur && cur.k === a.k ? 'on' : ''}" onclick="closeMenus()">${ic(a.i)}${a.n}</a>`).join('')}</div>
    <div class="mrow" style="margin:0">${rd && !rd.ready ? `<a href="#setup/golive" onclick="closeMenus()">${ic('check')}<span class="grow">Go-live check</span><small>${rd.done} of ${rd.total} done</small></a>` : ''}<button onclick="theme()">${ic('moon')}Light or dark</button><a href="#account" onclick="closeMenus()">${ic('user')}My account</a><button onclick="closeMenus();logout()">${ic('back')}Sign out</button></div>`;
  $('acctMenu').classList.add('hide'); m.classList.remove('hide'); m.scrollTop = 0;
}
async function switchTo(id) {
  if (ME && ME.id === id) { $('acctMenu').classList.add('hide'); return; }
  const r = await post('/api/switch', { uid: id }); if (r.error) return toast(r.error);
  if (location.search) history.replaceState(null, '', location.pathname);
  location.hash = ''; lastRoute = ''; S = null; STAFF = null; FOCUS = null; $('acctMenu').classList.add('hide'); boot();
}
function addProfile() {
  $('acctMenu').classList.add('hide');
  dialog(`<h2>Add another profile</h2><p class="lead">Sign in once. After that you can switch to this profile with one click from the menu.</p>
    <label class="field"><span>Username</span><input name="username" autocomplete="off" required></label>
    <label class="field"><span>Password</span><input name="password" type="password" autocomplete="off" required></label><div class="err" id="dErr"></div>
    <div class="foot"><button type="button" class="btn" onclick="closeDialog()">Cancel</button><button class="btn primary" type="submit">Sign in and switch</button></div>`,
  async (f) => { const r = await post('/api/login', { username: f.get('username'), password: f.get('password') }); if (r.error) return r.error; location.hash = ''; lastRoute = ''; S = null; STAFF = null; FOCUS = null; setTimeout(boot); });
}
async function login() { $('lerr').textContent = ''; const r = await post('/api/login', { username: $('lu').value, password: $('lp').value }); if (r.error) $('lerr').textContent = r.error; else { $('lp').value = ''; boot(); } }
async function setup() { $('serr').textContent = ''; const r = await post('/api/setup', { username: $('su').value, full_name: $('sn').value, password: $('sp').value }); if (r.error) $('serr').textContent = r.error; else boot(); }
/* ---------- first-run questions: what the site is and how many guards, then the right screens load ---------- */
const WZ = { step: 1, site: '', profile: 'hostel', mode: 'team' };
function onboard() {
  let w = $('wiz'); if (!w) { w = document.createElement('div'); w.id = 'wiz'; w.className = 'wiz'; document.body.appendChild(w); }
  const P = { hostel: ['Hostel', 'Gates, corridors, boundary walls, night entry'], control_room: ['Control room', 'A monitoring centre with operators at desks'], safe_city: ['Safe City', 'Streets and public places'] };
  const dots = `<div class="dots">${[1, 2, 3].map((i) => `<i class="${WZ.step >= i ? 'on' : ''}"></i>`).join('')}</div>`;
  let body;
  if (WZ.step === 1) body = `<h1>Welcome to CamGuard AI</h1><p class="lead">Three quick questions so we set it up the right way. You can change any answer later.</p>
    <label class="field"><span>1. What is the name of this place?</span><input id="wzName" value="${esc(WZ.site)}" placeholder="Girls Hostel Block A"></label>
    <div class="field"><span>2. What kind of place is it?</span><div class="opts">${Object.entries(P).map(([k, v]) => `<label><input type="radio" name="wzp" value="${k}" ${WZ.profile === k ? 'checked' : ''}><span><b>${v[0]}</b><br><span class="small muted">${v[1]}</span></span></label>`).join('')}</div></div>
    <div class="foot"><button class="btn primary" onclick="wzNext()">Next</button></div>`;
  else if (WZ.step === 2) body = `<h1>Who will respond to alerts?</h1><p class="lead">This decides which screens you see. Pick the closest one.</p>
    <div class="opts" style="margin-bottom:14px"><label><input type="radio" name="wzm" value="solo" ${WZ.mode === 'solo' ? 'checked' : ''}><span><b>One guard</b><br><span class="small muted">A small place with a single guard and a few cameras. Simple screens: the alert goes straight to that guard.</span></span></label>
    <label><input type="radio" name="wzm" value="team" ${WZ.mode === 'team' ? 'checked' : ''}><span><b>Several guards and shifts</b><br><span class="small muted">Many cameras, more than one guard, or control-room operators. Adds shifts, who covers which camera, and a back-up if a guard does not answer.</span></span></label></div>
    <div class="foot"><button class="btn" onclick="WZ.step=1;onboard()">Back</button><button class="btn primary" onclick="wzNext()">Next</button></div>`;
  else body = `<h1>${WZ.mode === 'solo' ? 'Add your guard' : 'Add your first guard'}</h1><p class="lead">The guard gets alerts on their phone. You can skip this and do it later in People.</p>
    <div class="pair"><label class="field"><span>Guard name</span><input id="wgN" autocomplete="off"></label><label class="field"><span>Phone number</span><input id="wgP" placeholder="+92 300 1234567" autocomplete="off"></label></div>
    <div class="pair"><label class="field"><span>Phone app user name</span><input id="wgU" autocomplete="off"></label><label class="field"><span>Phone app password</span><input id="wgW" type="password" autocomplete="new-password"><span class="hint">12 or more characters with upper and lower case, a number and a symbol.</span></label></div>
    <div class="err" id="wzErr"></div>
    <div class="foot"><button class="btn" onclick="WZ.step=2;onboard()">Back</button><button class="btn" onclick="wzFinish(false)">Skip for now</button><button class="btn primary" onclick="wzFinish(true)">Finish</button></div>`;
  w.innerHTML = `<div class="box card pad">${dots}${body}</div>`;
}
function wzNext() {
  if (WZ.step === 1) { WZ.site = $('wzName').value.trim(); WZ.profile = (document.querySelector('input[name=wzp]:checked') || {}).value || 'hostel'; if (!WZ.site) return toast('Please type a name for this place'); WZ.step = 2; }
  else { WZ.mode = (document.querySelector('input[name=wzm]:checked') || {}).value || 'team'; WZ.step = 3; }
  onboard();
}
async function wzFinish(withGuard) {
  const err = (m) => { $('wzErr').textContent = m; };
  if (withGuard) {
    const name = $('wgN').value.trim(), user = $('wgU').value.trim(), pw = $('wgW').value;
    if (!name) return err('Type the guard name, or press Skip for now.');
    if (user || pw) {
      const r = await post('/api/users', { full_name: name, username: user, role: 'guard', password: pw }); if (r.error) return err(r.error);
    }
    const g = await post('/api/guards', { name: name, phone: $('wgP').value, username: user, title: 'Security guard', status: 'On shift', step: '1' }); if (g.error) return err(g.error);
  }
  const r = await postJSON('/api/site', { site: WZ.site, profile: WZ.profile, mode: WZ.mode, onboarded: true }); if (r.error) return err(r.error);
  $('wiz').remove(); await refreshState(); await refreshGuards(); lastRoute = ''; location.hash = '#setup/golive'; route(); toast('All set. Follow the checklist on this page.');
}
async function logout() { await post('/api/logout'); location.hash = ''; boot(); }

/* ---------- live data: Server-Sent Events, with polling as a fallback ---------- */
let RX = Date.now();
const gotData = () => { RX = Date.now(); const b = $('lost'); if (b) b.remove(); };
setInterval(() => {          /* a frozen screen must never look like a quiet night */
  if (!ME || $('lost') || Date.now() - RX < 12000) return;
  const b = document.createElement('div'); b.id = 'lost'; b.className = 'lost'; b.setAttribute('role', 'alert');
  b.textContent = 'No connection to CamGuard. This screen is not up to date. Check that the CamGuard computer is running.'; document.body.prepend(b); chime(2);
}, 2000);
let es = null, pollT = null, tickN = 0, esFails = 0, slowT = null;
function stopLive() { if (es) es.close(); es = null; clearInterval(pollT); pollT = null; }
function startLive() {
  stopLive();
  if (window.EventSource && esFails < 3) {
    es = new EventSource('/api/live');
    es.onmessage = (m) => { try { gotData(); applyState(JSON.parse(m.data)); } catch (e) { /* bad frame */ } };
    es.onerror = () => { esFails++; if (esFails >= 3) { stopLive(); startLive(); } };
  } else pollT = setInterval(async () => { await refreshState(); applyState(S); }, 2000);
  clearInterval(slowT); slowT = setInterval(async () => { if (!ME) return; if (++tickN % 5 === 0) await refreshGuards(); await refreshStaff(); }, 3000);
}
function applyState(s) {
  if (!s || !s.cams) return;
  const before = pending().length; S = s; PERMS = s.perms || PERMS;
  if (pending().length > before) chime();
  nav(); nudgeCheck(); alarmBar();
  if (LIVE.has(parts()[0])) render();
}
async function refreshState() { try { const s = await api('/api/state'); if (s.cams) { S = s; gotData(); PERMS = s.perms || PERMS; } } catch (e) { /* signed out */ } }
async function refreshGuards() { try { const g = await api('/api/guards'); if (Array.isArray(g)) GUARDS = g; } catch (e) { /* signed out */ } }
async function refreshStaff() { try { const s = await api('/api/staffwatch'); if (s.desks) { STAFF = s; nudgeCheck(); if (parts()[0] === 'staff') render(); } } catch (e) { /* signed out */ } }
let audioCtx = null;
function chime(times = 1) {
  try {
    audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
    for (let i = 0; i < times; i++) {
      const o = audioCtx.createOscillator(), g = audioCtx.createGain(), t = audioCtx.currentTime + i * 0.5;
      o.frequency.value = 880; o.connect(g); g.connect(audioCtx.destination);
      g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.25, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.35);
      o.start(t); o.stop(t + 0.4);
    }
  } catch (e) { /* no audio */ }
}

/* ---------- Staff Watch nudge: covers the operator's own screen until they answer ---------- */
let nudgeShown = '';
function myDesk() {
  if (!STAFF || !ME) return null;
  const me = [ME.username, ME.full_name].map((x) => String(x || '').toLowerCase());
  return STAFF.desks.find((d) => d.nudge && me.includes(String(d.operator || '').toLowerCase()));
}
function nudgeCheck() {
  const d = myDesk(), key = d ? d.id + d.nudge.t : '';
  if (key === nudgeShown) return;
  nudgeShown = key;
  $('nudge').innerHTML = d ? `<div class="nudge-cover" role="alertdialog" aria-labelledby="nh"><div class="nudge-box"><div class="art">${ic('bell')}</div>
    <h2 id="nh">Are you there, ${esc(String(ME.full_name).split(' ')[0])}?</h2>
    <p class="muted">Staff Watch saw <b>${esc(d.label.toLowerCase())}</b> at ${esc(d.name)}. Press the button to carry on. If nobody answers, the administrator is told.</p>
    <button class="btn primary big" onclick="imHere('${esc(d.id)}')">${ic('check')}I'm here</button></div></div>` : '';
  if (d) chime(3);
}
async function imHere(id) { await post(`/api/staffwatch/${id}/ack`); nudgeShown = ''; $('nudge').innerHTML = ''; await refreshStaff(); toast('Thanks. Carry on.'); }

/* ---------- navigation ---------- */
/* Three separate views: the admin console, live monitoring (operators; admins can switch to it), and the guard phone app (/staff). */
const MON_NAV = [
  ['live', 'Console', 'live', 'view'], ['wall', 'Cameras', 'cam', 'view'], ['response', 'Alerts', 'siren', 'view'], ['staff', 'Staff Watch', 'desk', 'view'], ['cases', 'Cases', 'folder', 'audit'],
];
const ADMIN_NAV = [
  ['setup/golive', 'Overview', 'shield'], ['setup/cameras', 'Cameras', 'cam'], ['setup/people', 'People', 'people'],
  ['response', 'Alerts', 'siren'], ['setup/site', 'Settings', 'gear'], ['setup/advanced', 'More', 'grid'],
];
const isAdmin = () => !!ME && ME.role === 'admin';
const viewMode = () => (isAdmin() ? 'admin' : 'monitor');
const solo = () => !!S && S.mode === 'solo';
const staffRelevant = () => !!S && (S.profile !== 'hostel' || S.cams.some((c) => c.role === 'desk'));
function setView(v) { location.hash = v === 'admin' ? '#setup/golive' : '#live'; }
const allowed = (p) => (Array.isArray(p) ? p.some(can) : can(p));
const parts = () => (location.hash.slice(1) || 'home').split('/');
const ADMIN_ACTIVE = { zones: 'setup/cameras', camera: 'setup/cameras', person: 'setup/people', health: 'setup/advanced', playbooks: 'setup/advanced', sim: 'setup/advanced', check: 'setup/advanced', staff: 'setup/advanced', cases: 'setup/advanced', case: 'setup/advanced', log: 'setup/advanced', incident: 'response', account: '' };
const ACTIVE = { camera: 'wall', health: 'setup', playbooks: 'setup', sim: 'setup', incident: 'live', check: 'live', person: 'setup', zones: 'setup', case: 'cases', log: 'cases', account: '' };
/* Apps, Odoo style: a home screen of app icons; each app opens on its own with its own small menu. */
function appsList() {
  const n = consoleList().length, staffBad = STAFF ? STAFF.desks.filter((d) => d.nudge).length : 0;
  return [
    { k: 'console', n: 'Console', i: 'live', g: ['#FF8A5B', '#E5484D'], go: '#live', show: can('view'), badge: n, d: 'Live alerts, one at a time', match: ['live', 'incident'], menu: [] },
    { k: 'cameras', n: 'Cameras', i: 'cam', g: ['#62B0FF', '#2F6FDB'], go: can('cameras') ? '#setup/cameras' : '#wall', show: can('view'), d: 'Add cameras, zones, site map, health', match: ['wall', 'camera', 'zones', 'health', 'check', 'setup/cameras'], menu: [can('cameras') ? ['Cameras and zones', '#setup/cameras'] : ['All cameras', '#wall'], ['Health', '#health'], can('check') && ['Check a file', '#check']] },
    { k: 'alerts', n: 'Alerts', i: 'siren', g: ['#FFC94D', '#F08A24'], go: '#response', show: can('view'), d: 'History and response times', match: ['response'], menu: [] },
    { k: 'staff', n: 'Staff Watch', i: 'desk', g: ['#B98CFF', '#7C4DDB'], go: '#staff', show: can('view') && staffRelevant(), badge: staffBad, d: 'Is the control room awake', match: ['staff'], menu: [] },
    { k: 'cases', n: 'Cases', i: 'folder', g: ['#45D6BC', '#13917A'], go: '#cases', show: can('audit'), d: 'Incidents and evidence', match: ['cases', 'case', 'log'], menu: [['Cases', '#cases'], ['Evidence log', '#log']] },
    { k: 'review', n: 'Review', i: 'eye', g: ['#7CC7FF', '#4B5BD6'], go: '#review', show: can('decide'), badge: (S && S.to_review) || 0, d: 'Check the AI and teach it', match: ['review'], menu: [] },
    { k: 'people', n: 'People', i: 'people', g: ['#5BD68F', '#16884A'], go: '#setup/people', show: can('users') || isAdmin(), d: 'Guards and sign-in accounts', match: ['person', 'setup/people'], menu: [] },
    { k: 'drills', n: 'Drills', i: 'lab', g: ['#FF92C6', '#D6457F'], go: '#sim', show: can('view'), d: 'Practise a response', match: ['sim'], menu: [] },
    { k: 'settings', n: 'Settings', i: 'gear', g: ['#A9B4C2', '#5B6878'], go: '#setup/golive', show: isAdmin(), d: 'Go-live check, site, alerts', match: ['setup/golive', 'setup/site', 'setup/advanced', 'playbooks'], menu: [['Go-live check', '#setup/golive'], ['Site and alerts', '#setup/site'], !solo() && ['Playbooks', '#playbooks'], ['Roles and tools', '#setup/advanced']] },
  ].filter((a) => a.show).map((a) => ({ ...a, menu: a.menu.filter(Boolean) }));
}
const routeKey = () => { const p = parts(); return p[0] === 'setup' ? 'setup/' + (p[1] || 'golive') : p[0]; };
const curApp = () => appsList().find((a) => a.match.includes(routeKey()));
/* Sidebar shell: Monitor and Records sections, Settings at the bottom (its sections open inside the sidebar), profile switcher last. */
const LOGO_SVG = '<svg class="mark" viewBox="0 0 40 40" aria-hidden="true"><path d="M20 2.2 35 7.9v11.4c0 9.3-6.3 16.2-15 18.5C11.3 35.5 5 28.6 5 19.3V7.9L20 2.2z" fill="#F5A631"/><circle cx="20" cy="19.6" r="8.6" fill="#0B1118"/><circle cx="20" cy="19.6" r="5" fill="none" stroke="#F5A631" stroke-width="1.6"/><circle cx="20" cy="19.6" r="2.1" fill="#FFD866"/></svg>';
let READYNAV = null, readyNavT = 0;
function readyNav() { if (!isAdmin()) return null; if (Date.now() - readyNavT > 60000) { readyNavT = Date.now(); api('/api/readiness').then((r) => { if (r && r.total) { READYNAV = r; nav(); } }).catch(() => {}); } return READYNAV; }
function sbItem(href, icon, label, on, badge, hot) {
  return `<a href="${href}" aria-label="${label}${badge ? `, ${badge}` : ''}" class="sbi${on ? ' on' : ''}"${on ? ' aria-current="page"' : ''}>${ic(icon)}<span class="l">${label}</span>${badge ? `<span class="cnt${hot ? ' hot' : ''}">${badge}</span>` : ''}</a>`;
}
/* While a finger or the mouse button is down, the page is not re-drawn. A live update in that moment would replace the
   button under the finger and the press would be lost. The waiting update is drawn right after the press. */
let HELD = false, WAITING = null;
const held = (redraw) => { if (HELD) WAITING = redraw; return HELD; };
addEventListener('pointerdown', () => { HELD = true; }, true);
['pointerup', 'pointercancel', 'blur'].forEach((e) => addEventListener(e, () => setTimeout(() => { HELD = false; const f = WAITING; WAITING = null; if (f) f(); }), true));
/* write only when the text really changed (innerHTML never reads back exactly as written). Re-drawing on every update
   swapped the button between mouse down and mouse up, and that click was lost. */
function setHtml(el, html) { if (el._html !== html) { el._html = html; el.innerHTML = html; } }
function nav() {
  if (!ME || held(redraw)) return;
  const n = consoleList().length, app = curApp(), key = '#' + parts().join('/'), k = app ? app.k : parts()[0] === 'home' ? 'home' : '';
  const A = Object.fromEntries(appsList().map((a) => [a.k, a]));
  const it = (ak, label) => A[ak] ? sbItem(A[ak].go, A[ak].i, label || A[ak].n, k === ak, A[ak].badge, ak === 'console') : '';
  const camN = S ? S.cams.length : 0, onDuty = GUARDS.filter((g) => (g.status || 'On shift') === 'On shift').length;
  const rd = readyNav();
  const setSubs = k === 'settings' && A.settings ? `<div class="sbsub">${A.settings.menu.map(([l, r]) => `<a href="${r}" class="${key === r || (key.startsWith(r) && r !== '#setup') ? 'on' : ''}">${l}</a>`).join('')}</div>` : '';
  const sb = `<div class="sbtop"><a class="sblogo" href="#home" aria-label="CamGuard home"><span class="lg">${LOGO_SVG}</span><span><b>CamGuard</b><em>AI</em><small>Security response</small></span></a></div>
    <div class="sbsite"><span class="ws">${esc(initials(S && S.site || 'C'))}</span><span class="grow" style="min-width:0"><b class="ellip">${esc(S && S.site || 'Your site')}</b><small><i></i>${esc((S && S.profile_label) || 'Live')} · ${solo() ? 'one guard' : 'team'}</small></span></div>
    <nav class="sbnav" aria-label="Main">
      <div class="sbsec">Monitor</div>${sbItem('#home', 'home', 'Home', k === 'home')}${it('console')}${A.cameras ? sbItem(A.cameras.go, 'cam', 'Cameras', k === 'cameras', camN || '') : ''}${it('staff')}
      <div class="sbsec">Records</div>${it('alerts', 'Alert history')}${it('cases')}${it('review')}${A.people ? sbItem(A.people.go, 'people', 'People', k === 'people', onDuty || '') : ''}${it('drills')}
    </nav><span class="grow"></span>
    ${rd && !rd.ready && k !== 'settings' ? `<a class="sbready" href="#setup/golive"><span><b>Go-live check</b><em>${rd.done}/${rd.total}</em></span><i><s style="width:${Math.round(100 * rd.done / rd.total)}%"></s></i></a>` : ''}
    ${A.settings ? sbItem(A.settings.go, 'gear', 'Settings', k === 'settings') + setSubs : ''}
    <button class="sbi" onclick="theme()">${ic('moon')}<span class="l">Light or dark</span></button>
    <button class="sbme" id="meBtn" onclick="acctMenu(event)" aria-haspopup="true" aria-label="Switch profile or sign out">${avatar(ME.full_name)}<span class="grow" style="min-width:0"><b class="ellip">${esc(ME.full_name)}</b><small>${esc((ROLES[ME.role] || ME.role))}</small></span>${ic('updown')}</button>`;
  setHtml($('sb'), sb);
  const menu = app && app.menu.length > 1 && k !== 'settings' ? app.menu : [];
  const sel = menu.find((m) => m[1] === key) || menu.find((m) => key.startsWith(m[1])) || menu[0];
  const title = app ? (k === 'settings' && A.settings ? ((A.settings.menu.find((m) => m[1] === key) || A.settings.menu.find((m) => key.startsWith(m[1])) || ['Settings'])[0]) : app.n) : parts()[0] === 'account' ? 'My account' : 'Home';
  const setm = k === 'settings' && A.settings ? A.settings.menu : [];
  const pb = `<a class="mbrand" href="#home" aria-label="CamGuard home">${LOGO_SVG}<span style="min-width:0"><b>CamGuard</b><small>${esc(S && S.site || 'Security response')}</small></span></a><span class="pcr">${esc(S && S.site || 'CamGuard')}</span><span class="psl">/</span><b class="pti">${k === 'settings' ? 'Settings / ' : ''}${esc(title)}</b>
    <nav class="ptabs${setm.length ? ' setm dkh' : ''}" aria-label="Section">${(setm.length ? setm : menu).map(([l, r]) => `<a href="${r}" class="${(setm.length ? key === r || key.startsWith(r) : sel && sel[1] === r) ? 'on' : ''}">${l}</a>`).join('')}</nav><span class="grow"></span>
    ${n ? `<a class="palert" href="#live"><i></i><span>${n}<span class="op"> open</span> alert${n === 1 ? '' : 's'}</span></a>` : '<span class="pok"><i></i>All clear</span>'}
    <a class="pbell${n ? ' hot' : ''}" href="#live" title="Open the console">${ic('bell')}</a><button type="button" class="mav" onclick="acctMenu(event)" aria-haspopup="true" aria-label="Switch profile or sign out">${avatar(ME.full_name)}</button><span class="pclock"><b id="pClock" class="tnum"></b><small>${new Date().toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' })}</small></span>`;
  const fresh = $('pbar')._html !== pb; setHtml($('pbar'), pb);
  if (fresh) { const t = $('pbar').querySelector('.ptabs'), on = t && t.querySelector('.on'); if (on && t.scrollWidth > t.clientWidth) t.scrollLeft = on.offsetLeft - t.offsetLeft - 60; }
  const tabs = [['#home', 'home', 'Home', 'home', 0], ['#live', 'live', 'Console', 'console', n], [A.cameras ? A.cameras.go : '#wall', 'cam', 'Cameras', 'cameras', 0], ['#response', 'siren', 'Alerts', 'alerts', 0]];
  setHtml($('mnav'), tabs.map(([h, i, l, id, b]) => `<a href="${h}" class="${k === id ? 'on' : ''}"${k === id ? ' aria-current="page"' : ''}>${ic(i)}<span>${l}</span>${b ? `<span class="cnt">${b}</span>` : ''}</a>`).join('')
    + `<button type="button" class="${tabs.some((t) => t[3] === k) ? '' : 'on'}" onclick="moreMenu(event)" aria-haspopup="true">${ic('grid')}<span>More</span>${A.staff && A.staff.badge ? `<span class="cnt">${A.staff.badge}</span>` : ''}</button>`);
  document.title = (n ? `(${n}) ` : '') + 'CamGuard AI'; tickClock();
}
function tickClock() { const e = $('pClock'), t = hhmm(Date.now() / 1000); if (e && e.textContent !== t) e.textContent = t; }
setInterval(tickClock, 5000);
async function route() {
  if (!ME) return;
  if (!S) return render();      // still loading: boot() calls this again when the data is here
  const p = parts(), key = p.join('/');
  if (key !== lastRoute) {
    lastRoute = key; lastHtml = '';
    if (ONROUTE[p[0]]) ONROUTE[p[0]](p[1], p[2]);
    const pg = $('page'); pg.style.animation = 'none'; void pg.offsetWidth; pg.style.animation = '';
    window.scrollTo(0, 0);
  }
  nav(); render();
}
addEventListener('hashchange', route);
/* on a phone each table row becomes a card, so every cell carries the name of its column */
function labelTables(root) { root.querySelectorAll('table.tbl').forEach((t) => { const h = [...t.querySelectorAll('thead th')].map((x) => x.textContent.trim()); t.querySelectorAll('tbody tr').forEach((tr) => { if (tr.cells.length === h.length) [...tr.cells].forEach((c, n) => { c.dataset.l = h[n]; }); }); }); }
function redraw() { nav(); render(); }
function render() {
  if (held(redraw)) return;
  const p = parts();
  const fn = PAGES[p[0]] || PAGES.live;
  const html = S ? fn(p[1], p[2]) : '<div class="skeleton" style="height:44px;width:320px"></div>';
  if (html !== lastHtml) {
    const keep = document.activeElement && document.activeElement.id;
    /* keep the reader's place: live updates re-draw the page, so remember every scroll position and put it back */
    const pg = $('page'), y = window.scrollY, keepS = [...pg.querySelectorAll('*')].filter((e) => e instanceof HTMLElement && typeof e.className === 'string' && /^[\w-]/.test(e.className.trim()) && (e.scrollTop > 0 || e.scrollLeft > 0)).map((e) => [e.className, [...pg.querySelectorAll('.' + String(e.className).trim().split(/\s+/)[0])].indexOf(e), e.scrollTop, e.scrollLeft]);
    lastHtml = html; pg.innerHTML = html; labelTables(pg); mountMedia(pg); mountPlayers(pg);
    keepS.forEach(([cls, n, t, l]) => { const c = String(cls).trim().split(/\s+/)[0]; const e = c && pg.querySelectorAll('.' + c)[n]; if (e) { e.scrollTop = t; e.scrollLeft = l; } });
    if (window.scrollY !== y) window.scrollTo(0, y);
    if (keep && $(keep)) $(keep).focus();
  }
}
function rerender() { lastHtml = ''; render(); }

/* ---------- shared pieces ---------- */
function decideButtons(i, big) {
  if (verdictOf(i)) return '';
  if (!can('decide')) return '<span class="small muted">The guard or the control room decides.</span>';
  return `<button class="btn bad${big ? ' big' : ' small'}" onclick="event.preventDefault();askReal(${i.id})">${ic('siren')}Real</button><button class="btn${big ? ' big' : ' small'}" onclick="event.preventDefault();askNormal(${i.id})">${ic('check')}Normal</button>`;
}
function askConfirm(id) { askReal(id); }
async function decide(id, action) {
  const r = await post(`/api/incident/${id}/${action}`);
  toast(r.error || (action === 'reject' ? 'Marked as not real' : 'Confirmed. The backup plan has started'));
  await refreshState(); applyState(S); rerender();
}
function tileOver(c) {
  const [t, cls] = camState(c);
  const role = c.role === 'desk' ? `<span class="pill info">${ic('desk')}${esc(c.operator || 'Desk')}</span>` : '';
  const badge = c.state === 'offline' ? '<span class="pill">NO SIGNAL</span>' : c.state === 'connecting' ? `<span class="pill">${/learning/i.test(c.text || '') ? 'LEARNING' : 'CONNECTING'}</span>` : '<span class="pill live"><span class="d"></span>LIVE</span>';
  return `<div class="ov">${badge}${role}<span class="grow"></span></div><div class="ov b"><span class="pill ${cls}"><span class="d"></span>${esc(t)}</span></div>`;
}
function camTile(c) {
  const alarm = c.state === 'tamper' || c.state === 'offline' || pending().some((i) => i.cam === c.id);
  return `<a class="tile${alarm ? ' alarm' : ''}" href="#camera/${esc(c.id)}">${vid(c.id, { over: tileOver(c) })}<span class="cap"><b class="grow ellip">${esc(c.name)}</b><span class="small muted ellip">${esc(guardsFor(c.name).map((g) => g.name).join(', '))}</span></span></a>`;
}
function eventRow(e) {
  const c = { alert: 'bad', warn: 'warn' }[e.level] || 'idle';
  return `<div class="item" style="align-items:flex-start"><span class="time">${typeof e.t === 'number' ? hhmm(e.t) : esc(String(e.t).slice(0, 5))}</span><span class="dot" style="color:var(--${c});margin-top:6px"></span><span class="grow">${esc(eventText(e))}<br><span class="s">${esc(e.cam)}</span></span></div>`;
}
function queueItem(i, sel) {
  const [kt] = kind(i.kind), c = lvl(i.level)[1], v = verdictOf(i);
  return `<a class="qi${sel ? ' sel' : ''}" href="#incident/${i.id}" style="--lc:var(--${c})">
    ${i.has_snap ? vid(null, { snap: i.id, v: i.clip || 0 }) : `<div class="vid"><div class="ph">${ic(kind(i.kind)[1])}</div></div>`}
    <div style="min-width:0"><div class="t">${esc(i.title)}</div><div class="s">${grade(i.level)} ${lvl(i.level)[0]} · ${esc(kt)} · ${ago(i.t)}</div>
    ${i.response && isActive(i) ? `<div class="s" style="margin-top:3px">${respLine(i)}</div>` : ''}
    ${!v ? `<div class="a">${decideButtons(i)}</div>` : `<div class="s"><span class="chip ${v[1]}">${v[0]}</span>${i.response && i.response.closed ? ' <span class="chip">Closed</span>' : ''}</div>`}</div></a>`;
}

/* ---------- incident response: stages, timers, alarm bar ---------- */
const STAGES = [['detected', 'Detected', 'scan'], ['dispatched', 'Guard alerted', 'bell'], ['acknowledged', 'On the way', 'user'], ['on_scene', 'On scene', 'shield'], ['verdict', 'Verdict', 'check'], ['closed', 'Closed', 'folder']];
const REAL_ACTIONS = ['Person stopped and handed over', 'Person sent away', 'Police called', 'Area secured', 'Camera fixed', 'Operator replaced', 'Other'];
const FALSE_REASONS = ['Resident or staff member', 'Visitor with permission', 'Animal, shadow or light', 'Test or drill', 'Camera glitch', 'Other'];
const isActive = (i) => !!(i.response && !i.response.closed && i.status !== 'rejected');
const activeIncidents = () => (S ? S.incidents.filter(isActive) : []);
const stageIdx = (r) => STAGES.findIndex((s) => s[0] === r.stage);
const mmss = (s) => { s = Math.max(0, Math.round(s)); return s >= 3600 ? Math.floor(s / 3600) + ':' + String(Math.floor(s % 3600 / 60)).padStart(2, '0') + ' h' : Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };
const since = (t) => `<span class="tnum" data-since="${t}">${mmss(Date.now() / 1000 - t)}</span>`;
setInterval(() => document.querySelectorAll('[data-since]').forEach((e) => { e.textContent = mmss(Date.now() / 1000 - +e.dataset.since); }), 1000);
function verdictOf(i) {
  const v = i.response && i.response.verdict;
  if (v) return v.real ? ['Real incident', 'bad'] : ['Normal activity', 'ok'];
  if (i.status === 'rejected') return ['Normal activity', 'ok'];
  if (i.status === 'confirmed' || i.status === 'escalating') return ['Real incident', 'bad'];
  return null;
}
function respLine(i) {
  /* one sentence: who is doing what, and for how long */
  const r = i.response; if (!r) return '';
  const g = r.guard ? esc(r.guard.name) : '', T = r.t || {};
  if (r.closed) return `Closed by ${esc(r.closed.by)}: ${esc(r.closed.action)}`;
  if (r.verdict) return r.verdict.real ? `Real incident. ${g ? g + ' on it' : 'Being handled'} · ${since(T.verdict)}` : `Normal activity: ${esc(r.verdict.reason)}`;
  if (r.stage === 'on_scene') return `${g} on scene · ${since(T.on_scene)}`;
  if (r.stage === 'acknowledged') return `${g} on the way · ${since(T.acknowledged)}`;
  if (r.stage === 'dispatched') return `${g} alerted, no answer yet · ${since(T.dispatched)}`;
  return 'No guard sent yet';
}
function lateText(r) {
  if (!r || !r.overdue) return '';
  if (r.overdue === 'scene') return `${esc(r.guard ? r.guard.name : 'Guard')} is late`;
  return r.escalated ? 'Nobody answered' : r.guard ? 'No answer' : 'No guard on shift';
}
function track(i, mini) {
  const r = i.response; if (!r) return '';
  const cur = stageIdx(r), T = r.t || {}, sc = `--sc:var(--${r.verdict && !r.verdict.real ? 'ok' : lvl(i.level)[1] === 'info' ? 'info' : r.verdict ? 'bad' : 'accent'})`;
  if (mini) return `<div class="mini-track" style="${sc}">${STAGES.map((s, n) => `<i class="${n < cur || r.closed ? 'done' : n === cur ? (r.overdue ? 'late' : 'done') : n === cur + 1 && !r.closed ? 'now' : ''}"></i>`).join('')}</div>`;
  return `<div class="track" style="${sc}">${STAGES.map(([k, l, icn], n) => {
    const skip = n < cur && n > 0 && !T[k];                              // decided from the video: nobody reported this step
    let cls = skip ? 'skip' : n <= cur ? 'done' : n === cur + 1 && !r.closed ? 'now' : '';
    if (cls === 'now' && r.overdue) cls += ' late';
    let lab = l; if (k === 'verdict' && r.verdict) lab = r.verdict.real ? 'Real' : 'Normal';
    const t = T[k], prev = n ? T[STAGES[n - 1][0]] || T.detected : null;
    return `<div class="st ${cls}"><span class="dot2">${skip ? '–' : n <= cur ? ic(icn) : n + 1}</span><span class="lb">${lab}</span><span class="tm">${t ? hms(t) + (prev && n ? ` · +${mmss(t - prev)}` : '') : skip ? 'not reported' : cls.startsWith('now') ? since(T[STAGES[cur][0]] || T.detected) : '&nbsp;'}</span></div>`;
  }).join('')}</div>`;
}
function rcard(i) {
  const r = i.response, c = lvl(i.level)[1], late = lateText(r);
  return `<a class="rcard${late ? ' late' : ''}" href="#incident/${i.id}" style="--lc:var(--${c})">${i.has_snap ? vid(null, { snap: i.id, v: i.clip || 0 }) : `<div class="vid"><div class="ph">${ic(kind(i.kind)[1])}</div></div>`}
    <div style="min-width:0;display:flex;flex-direction:column;gap:6px"><div class="row-flex" style="gap:6px"><span class="chip ${c}" style="height:20px;font-size:11px">${lvl(i.level)[0]}</span>${late ? `<span class="chip bad" style="height:20px;font-size:11px">${ic('alert')}${late}</span>` : ''}<span class="grow"></span><span class="s">${since(i.t)}</span></div>
    <div class="t">${esc(i.title)}</div>${track(i, true)}<div class="who">${r.guard ? avatar(r.guard.name) : ic('alert')}<span class="ellip">${respLine(i)}</span></div></div></a>`;
}
/* the red bar on every page: new threats and missed limits, with a repeating sound until someone looks */
let SEEN = new Set(JSON.parse(sessionStorage.cg_seen || '[]')), alarmT = null;
const alarmKey = (i) => i.id + (i.response && i.response.overdue ? ':' + i.response.overdue : '');
const alarmWorthy = (i) => isActive(i) && (i.kind === 'duress' || i.kind === 'robbery' || i.level !== 'possible' && ['suspicious', 'drill'].includes(i.kind) || (i.response && i.response.overdue));
function seen(i) { SEEN.add(alarmKey(i)); try { sessionStorage.cg_seen = JSON.stringify([...SEEN].slice(-300)); } catch (e) { /* private */ } alarmBar(); }
function alarmBar() {
  const el = $('alarm'); if (!el || !S) return;
  const list = S.incidents.filter((i) => alarmWorthy(i) && !SEEN.has(alarmKey(i)));
  if (!list.length) { el.className = 'alarmbar'; el.innerHTML = ''; clearInterval(alarmT); alarmT = null; return; }
  const i = list[0], r = i.response || {}, late = lateText(r), amber = !!late && i.kind !== 'duress' && i.kind !== 'robbery';
  const html = `<span class="ico">${ic(late ? 'alert' : 'siren')}</span><div class="grow" style="min-width:0"><div class="k">${late ? 'Response late: ' + late : kind(i.kind)[0] + ' · ' + lvl(i.level)[0]}${list.length > 1 ? ` · ${list.length - 1} more` : ''}</div><div class="t ellip">${esc(i.title)}</div><div class="s ellip">${esc(i.cam_name)} · ${respLine(i)}</div></div>
    <a class="btn" href="#incident/${i.id}">Open</a><button class="btn ghost" onclick="seenId(${i.id})">Mute</button>`;
  el.className = 'alarmbar on' + (amber ? ' amber' : '');
  if (el.dataset.k !== alarmKey(i) + list.length) { el.innerHTML = html; el.dataset.k = alarmKey(i) + list.length; }
  else el.querySelector('.s').innerHTML = `${esc(i.cam_name)} · ${respLine(i)}`;
  if (!alarmT) { chime(2); alarmT = setInterval(() => chime(2), 6000); }
}
function seenId(id) { const i = S.incidents.find((x) => x.id === id); if (i) seen(i); }

/* ---------- Command Center (UI1) ---------- */
LIVE.add('live'); LIVE.add('wall');
PAGES.wall = function () {
  const act = activeIncidents(), late = act.filter((i) => i.response.overdue), cams = S.cams, online = cams.filter((c) => c.state !== 'offline').length;
  const issues = cams.filter((c) => c.state !== 'ok' && c.state !== 'connecting');
  const desks = STAFF ? STAFF.desks : [], deskBad = desks.filter((d) => d.state !== 'attentive' && d.state !== 'starting');
  const today = S.incidents.filter((i) => Date.now() / 1000 - i.t < 86400 && i.response);
  const sc = today.filter((i) => i.response.t.on_scene && i.response.t.dispatched).map((i) => i.response.t.on_scene - i.response.t.dispatched);
  const real = today.filter((i) => verdictOf(i) && verdictOf(i)[1] === 'bad').length, normal = today.filter((i) => verdictOf(i) && verdictOf(i)[1] === 'ok').length;
  const shown = wallFilter === 'issues' ? issues : wallFilter === 'desks' ? cams.filter((c) => c.role === 'desk') : cams;
  const onShift = GUARDS.filter((g) => (g.status || 'On shift') === 'On shift');
  let h = `<div class="top"><div><h1>Cameras</h1><div class="sub">Every camera, live. A coloured ring means it needs a look.</div></div>
    <div class="acts">${can('cameras') ? `<button class="btn primary" onclick="addCamera()">${ic('plus')}Add camera</button>` : ''}</div></div>`;
  h += camStats();
  let wall;
  if (!cams.length) wall = `<div class="card">${emptyState('cam', 'No cameras yet', 'Connect a CCTV stream (rtsp://...), a webcam (0) or upload a recorded clip. Each camera learns its normal view in about five seconds. Add a desk camera to turn on Staff Watch.', can('cameras') ? `<button class="btn primary" onclick="addCamera()">${ic('plus')}Add a camera</button>` : '')}</div>`;
  else {
    wall = `<div class="row-flex" style="margin-bottom:10px"><div class="seg" role="group" aria-label="Show">${[['all', 'All ' + cams.length], ['issues', 'Needs a look ' + issues.length], ['desks', 'Desks ' + cams.filter((c) => c.role === 'desk').length]].map(([k, l]) => `<button class="${wallFilter === k ? 'on' : ''}" onclick="wallFilter='${k}';rerender()">${l}</button>`).join('')}</div><span class="grow"></span>
      <div class="seg layout-seg" role="group" aria-label="Layout">${[1, 2, 3, 4].map((n) => `<button class="${wallCols === n ? 'on' : ''}" onclick="setCols(${n})" title="${n} x ${n}">${n}×${n}</button>`).join('')}</div></div>`;
    wall += shown.length ? `<div class="wall" style="--cols:${wallCols}">${shown.map(camTile).join('')}</div>` : `<div class="card">${emptyState('shield', 'Nothing here', 'Every camera in this view looks normal.')}</div>`;
  }
  const pend = pending();
  const queue = `<div class="card"><div class="card-h"><h2>Is it real?</h2><span class="s">${pend.length ? '<span class="kbd">J</span> <span class="kbd">K</span> to move' : ''}</span></div>
    ${pend.length ? `<div class="q">${pend.slice(0, 12).map((i) => queueItem(i)).join('')}</div>` : `<div class="pad row-flex" style="color:var(--ok)">${ic('shield')}<span style="color:var(--ink2)">Nothing waiting. New alerts appear here and in the red bar, with a sound.</span></div>`}</div>`;
  return h + wall;
};

/* ---------- Home: live alert banner, trends, site map, tonight, on duty ---------- */
LIVE.add('home');
function spark(vals, col, w = 88, h = 32) {
  const v = vals.length > 1 ? vals : [0, 0], mx = Math.max(...v), mn = Math.min(...v), n = v.length;
  const xy = v.map((p, i) => [i * w / (n - 1), h - 3 - (mx === mn ? .5 : (p - mn) / (mx - mn)) * (h - 6)]);
  const line = xy.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' '), id = 'sp' + col.replace(/\W/g, '');
  return `<svg class="spark" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true"><defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${col}" stop-opacity=".35"/><stop offset="1" stop-color="${col}" stop-opacity="0"/></linearGradient></defs><polygon points="0,${h} ${line} ${w},${h}" fill="url(#${id})"/><polyline points="${line}" fill="none" stroke="${col}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/><circle cx="${xy[n - 1][0].toFixed(1)}" cy="${xy[n - 1][1].toFixed(1)}" r="3" fill="${col}"/></svg>`;
}
function camStats() {
  const cams = S.cams, online = cams.filter((c) => c.state !== 'offline').length, issues = cams.filter((c) => c.state !== 'ok' && c.state !== 'connecting'), onShift = GUARDS.filter((g) => (g.status || 'On shift') === 'On shift');
  const zn = cams.reduce((a, c) => a + (c.zones || []).length + (c.lines || []).length, 0);
  return cams.length ? statStrip([['Live', `${online} of ${cams.length}`, cams.length - online ? `${cams.length - online} offline` : 'all live', '#4ADE80', 'cam'], ['Needs a look', issues.length, issues.length ? issues.map((c) => c.name).slice(0, 2).join(', ') : 'nothing', issues.length ? '#FF5F56' : '#4ADE80', 'alert'], ['Zones and lines', zn, `on ${cams.filter((c) => (c.zones || []).length + (c.lines || []).length).length} cameras`, '#F5A631', 'map'], ['Guards on duty', onShift.length, `${GUARDS.length} in total`, '#5AA9FF', 'people']]) : '';
}
function statStrip(items) { return `<div class="stats">${items.map(([t, v, note, col, icon]) => `<div class="stat"><span class="si" style="--c:${col}">${ic(icon)}</span><span style="min-width:0"><span class="st">${t}</span><b class="tnum">${v}</b><small class="ellip">${note || ''}</small></span></div>`).join('')}</div>`; }
function kpi(t, v, note, good, vals, col) { return `<div class="kpi"><div class="kh"><span>${t}</span>${note ? `<em class="${good ? 'g' : 'b'}">${note}</em>` : ''}</div><div class="kv"><b class="tnum">${v}</b>${vals ? spark(vals, col) : ''}</div></div>`; }
function homeStats() {
  const now = Date.now() / 1000, inc = S.incidents;
  const buckets = (from, step, n, f) => Array.from({ length: n }, (_, k) => inc.filter((i) => i.t >= from + k * step && i.t < from + (k + 1) * step && (!f || f(i))).length);
  const day = inc.filter((i) => now - i.t < 86400), prevDay = inc.filter((i) => now - i.t >= 86400 && now - i.t < 172800);
  const scene = inc.filter((i) => i.response && i.response.t && i.response.t.on_scene).map((i) => [i.t, i.response.t.on_scene - i.response.t.detected]);
  const avgScene = scene.length ? scene.reduce((a, x) => a + x[1], 0) / scene.length : null;
  const decided = inc.filter((i) => verdictOf(i) && !i.drill && i.kind !== 'drill'), normal = decided.filter((i) => verdictOf(i)[1] === 'ok');
  const fa = decided.length ? Math.round(100 * normal.length / decided.length) : null;
  const online = S.cams.filter((c) => c.state !== 'offline').length;
  return { day: day.length, dayDelta: day.length - prevDay.length, dayVals: buckets(now - 86400, 10800, 8), avgScene, sceneVals: scene.slice(-8).map((x) => x[1]), fa, faVals: [0, 1, 2, 3, 4, 5, 6].map((d) => { const x = decided.filter((i) => i.t < now - (6 - d) * 86400); return x.length ? 100 * x.filter((i) => verdictOf(i)[1] === 'ok').length / x.length : 0; }), online, total: S.cams.length };
}
PAGES.home = function () {
  const list = consoleList(), f = list[0], hr = new Date().getHours(), st = homeStats(), cams = S.cams;
  const hello = hr < 5 ? 'Good night' : hr < 12 ? 'Good morning' : hr < 17 ? 'Good afternoon' : 'Good evening';
  const onShift = GUARDS.filter((g) => (g.status || 'On shift') === 'On shift');
  const jobOf = (g) => list.find((i) => i.response && i.response.guard && i.response.guard.id === g.id);
  let hero;
  if (f) {
    const cam = camById(f.cam), r = f.response;
    hero = `<section class="hero bad"><div class="hm">${f.has_snap ? vid(null, { snap: f.id, v: f.clip || 0 }) : cam ? vid(cam.id) : ''}</div><div class="hs"></div>
      <span class="hlive"><i></i>${f.has_snap ? 'SNAPSHOT' : cam && cam.state === 'offline' ? 'NO SIGNAL' : 'LIVE'} · ${esc(f.cam_name)}</span>
      <div class="hb"><div class="row-flex" style="gap:8px"><span class="chip bad">${verdictOf(f) ? esc(verdictOf(f)[0]) : 'Needs your decision'}</span><span class="small" style="color:#d9b8b5">${since(f.t)} ago</span></div>
      <h2>${esc(shortTitle(f))}</h2><p>${esc(f.cam_name)}${r ? ' · ' + respLine(f) : ''}</p><span class="grow"></span>
      <div class="row-flex" style="gap:10px;flex-wrap:wrap"><a class="btn primary" href="#live" onclick="FOCUS=${f.id}">Open in console</a>${r && r.guard && r.guard.phone ? `<a class="btn glass" href="tel:${esc(r.guard.phone)}">${ic('phone')}Call ${esc(r.guard.name.split(' ')[0])}</a>` : ''}${list.length > 1 ? `<span class="small" style="color:#a99">+${plural(list.length - 1, 'more open alert')}</span>` : ''}</div></div></section>`;
  } else {
    hero = `<section class="hero ok"><div class="hb"><div class="row-flex" style="gap:8px"><span class="chip ok">All clear</span></div><h2>Nothing needs you right now</h2><p>${st.online} of ${st.total} cameras watching · ${plural(onShift.length, 'guard')} on duty. New alerts appear here and in the console, with a sound.</p><span class="grow"></span>
      <div class="row-flex" style="gap:10px"><a class="btn primary" href="#live">Open the console</a><a class="btn glass" href="#sim">Start a drill</a></div></div>
      ${cams.length ? `<div class="hmz">${cams.slice(0, 4).map((c) => `<a href="#camera/${esc(c.id)}">${vid(c.id)}<span>${esc(c.name)}</span></a>`).join('')}</div>` : ''}</section>`;
  }
  const d = st.dayDelta;
  const kpis = kpi('Alerts, last 24 h', st.day, d ? (d < 0 ? '↓ ' : '↑ ') + Math.abs(d) : '', d <= 0, st.dayVals, '#F5A631')
    + kpi('Avg time to scene', st.avgScene == null ? '–' : mmss(st.avgScene), st.avgScene == null ? 'no data yet' : '', true, st.sceneVals.length > 1 ? st.sceneVals : null, '#5AA9FF')
    + kpi('False alarms', st.fa == null ? '–' : st.fa + '%', st.fa == null ? 'none yet' : '', true, st.fa == null ? null : st.faVals, '#B18CFF')
    + kpi('Cameras live', `${st.online}/${st.total}`, st.online === st.total ? 'all live' : `${st.total - st.online} down`, st.online === st.total, null, '#4ADE80').replace('</div></div>', `<span class="kbar"><i style="width:${st.total ? 100 * st.online / st.total : 0}%"></i></span></div></div>`);
  const feed = S.incidents.slice().sort((a, b) => b.t - a.t).slice(0, 5).map((i) => { const v = verdictOf(i), c = v ? (v[1] === 'ok' ? 'ok' : 'bad') : lvl(i.level)[1]; return `<a class="fd" href="#incident/${i.id}"><span class="tm tnum">${hhmm(i.t)}</span><i style="background:var(--${c})"></i><span class="grow" style="min-width:0"><b class="ellip">${esc(shortTitle(i))}</b><small class="ellip">${esc(i.cam_name)} · ${v ? esc(v[0]) : i.response ? respLine(i) : 'Waiting for a decision'}</small></span></a>`; }).join('');
  const guards = (GUARDS.length ? GUARDS.slice(0, 6) : []).map((g) => { const j = jobOf(g), on = (g.status || 'On shift') === 'On shift', c = j ? 'warn' : on ? 'ok' : 'idle'; return `<div class="gr">${avatar(g.name)}<span class="sd" style="background:var(--${c})"></span><span class="grow" style="min-width:0"><b class="ellip">${esc(g.name)}</b><small style="color:var(--${c})">${j ? esc(STAGES[stageIdx(j.response)][1]) + ' · ' + esc(j.cam_name) : esc(g.status || 'On shift')}</small></span>${g.phone ? `<a class="ib" href="tel:${esc(g.phone)}" title="Call ${esc(g.name)}">${ic('phone')}</a>` : ''}</div>`; }).join('') || `<div class="small muted">No guards added yet.${isAdmin() ? ' <a href="#setup/people">Add guards</a>' : ''}</div>`;
  const issues = cams.filter((c) => c.state === 'offline' || c.state === 'tamper' || c.state === 'warn');
  const sys = [['Watching', `${st.online} of ${st.total} cameras`, st.online === st.total], ['Needs a look', issues.length ? issues.map((c) => c.name).join(', ') : 'Nothing', !issues.length], ['Guard app', GUARDS.length ? `${GUARDS.filter((g) => g.username).length} of ${GUARDS.length} guards can sign in` : 'No guards yet', GUARDS.length > 0 && GUARDS.every((g) => g.username)], ['Evidence log', S.log_ok == null ? 'Checking' : S.log_ok ? 'Checked, intact' : 'Changed by someone', S.log_ok !== false]];
  return `<div class="hm2"><div class="hmain">
    <div class="hhead"><div><div class="small muted">${new Date().toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'long' })} · ${esc(S.site || '')}</div><h1>${hello}, ${esc(ME.full_name.split(' ')[0])}</h1></div><span class="grow"></span><a class="btn" href="#sim">Start a drill</a><a class="btn primary" href="#live">Open console</a></div>
    ${hero}<div class="kpis">${kpis}</div>
    <div class="hgrid"><div class="gcard"><div class="gh"><b>Site map</b><span class="grow"></span><span class="lgd"><i style="background:var(--bad)"></i>Alert<i style="background:var(--warn)"></i>Needs a look<i style="background:var(--ok)"></i>Quiet</span></div>${siteMap(f && f.cam, true)}</div>
    <div class="gcard"><div class="gh"><b>Latest activity</b><span class="grow"></span>${can('audit') ? '<a href="#cases" class="small">All cases</a>' : ''}</div>${feed || '<div class="small muted">Nothing has happened yet.</div>'}</div></div></div>
    <aside class="hrail"><div class="sec-t">On duty · ${onShift.length}</div>${guards}<div class="sec-t" style="margin-top:22px">System</div>${sys.map(([k, v, ok]) => `<div class="sy"><span>${k}</span><b style="color:var(--${ok ? 'ok' : 'warn'})" class="ellip">${esc(v)}</b></div>`).join('')}</aside></div>`;
};

/* ---------- Operator console: queue, focused alert, site map (exception-based, after Avigilon FoA, Genetec, Verkada) ---------- */
let FOCUS = null;
const SEV = { confirmed: 0, likely: 1, possible: 2 };
function consoleList() {
  return S.incidents.filter((i) => isActive(i) || (i.status === 'pending_confirm' && !(i.response && i.response.closed)))
    .sort((a, b) => (!!(b.response && b.response.overdue) - !!(a.response && a.response.overdue)) || ((SEV[a.level] ?? 3) - (SEV[b.level] ?? 3)) || b.t - a.t);
}
const shortTitle = (i) => { const t = String(i.title || ''), n = String(i.cam_name || ''); return cap(n && t.startsWith(n + ': ') ? t.slice(n.length + 2) : t.replace(/^DRILL: [^:]+: /, 'Drill: ')); };
function focusInc(id) { FOCUS = id; const i = S.incidents.find((x) => x.id === id); if (i) seen(i); rerender(); }
function ticket(i, sel) {
  const r = i.response, late = lateText(r), c = lvl(i.level)[1];
  return `<button class="tk${sel ? ' sel' : ''}${late ? ' late' : ''}" onclick="focusInc(${i.id})" style="--lc:var(--${c})">
    <span class="sev"></span><span class="grow" style="min-width:0"><span class="tt ellip">${esc(shortTitle(i))}</span><span class="ts ellip">${esc(i.cam_name)} · ${esc(kind(i.kind)[0])}</span>${r ? track(i, true) : ''}</span>
    <span class="tm">${late ? `<span class="chip bad">${esc(late)}</span>` : since(i.t)}</span></button>`;
}
function siteMap(focusCam, small) {
  const m = S.map || {}, pins = m.pins || {};
  if (!m.v) return `<div class="mapph">${ic('map')}<span>No site map yet.</span>${isAdmin() ? '<a href="#setup/cameras">Add a floor plan or site photo</a>' : '<span class="small">An admin can add one.</span>'}</div>`;
  const hot = new Set(consoleList().map((i) => i.cam));
  return `<div class="smap${small ? ' sm' : ''}" style="aspect-ratio:${1 / (m.ratio || 0.6)}"><img src="${SRC.map(m.v)}" alt="Site map">${S.cams.filter((c) => pins[c.id]).map((c) => {
    const [x, y] = pins[c.id], st = hot.has(c.id) ? 'hot' : c.state === 'offline' || c.state === 'tamper' ? 'warn' : 'ok';
    return `<a class="pin ${st}${c.id === focusCam ? ' foc' : ''}" style="left:${x * 100}%;top:${y * 100}%" href="#camera/${esc(c.id)}" title="${esc(c.name)}"><i></i><span>${esc(c.name)}</span></a>`;
  }).join('')}</div>`;
}
let CXF = 'all';
function vstep(i) {
  const r = i.response; if (!r) return '';
  const cur = stageIdx(r), T = r.t || {}, rows = [['detected', 'Detected'], ['dispatched', r.guard ? esc(r.guard.name) + ' alerted' : 'Guard alerted'], ['acknowledged', 'On the way'], ['on_scene', 'On scene, then verdict']];
  return `<ol class="vst">${rows.map(([k, l], n) => { const done = n <= cur && T[k], now = n === cur + 1 && !r.closed; return `<li class="${done ? 'done' : now ? 'now' + (r.overdue ? ' late' : '') : ''}"><span class="b">${done ? ic('check') : ''}</span><span class="grow">${now ? `<b>${l}</b>` : l}</span><span class="t tnum">${done ? (n ? '+' + mmss(T[k] - T.detected) : hms(T[k])) : now ? since(T[STAGES[cur][0]] || T.detected) : ''}</span></li>`; }).join('')}</ol>`;
}
PAGES.live = function () {
  const list = consoleList(), cams = S.cams, online = cams.filter((c) => c.state !== 'offline').length;
  if (!list.find((i) => i.id === FOCUS)) FOCUS = list.length ? list[0].id : null;
  const f = list.find((i) => i.id === FOCUS), k = list.indexOf(f), onShift = GUARDS.filter((g) => (g.status || 'On shift') === 'On shift');
  const hot = new Map(list.map((i) => [i.cam, i]));
  const issues = cams.filter((c) => c.state === 'offline' || c.state === 'tamper' || c.state === 'warn');
  const shown = CXF === 'issues' ? cams.filter((c) => hot.has(c.id) || issues.includes(c)) : cams;
  const cols = Math.min(wallCols, 4);
  const tiles = shown.map((c) => { const i = hot.get(c.id), bad = c.state === 'offline' || c.state === 'tamper';
    return `<a class="cvt${i ? ' hot' : list.length ? ' dim' : ''}${i && i.id === FOCUS ? ' foc' : ''}${bad ? ' bad' : ''}" ${i ? `href="javascript:void 0" onclick="focusInc(${i.id})"` : `href="#camera/${esc(c.id)}"`}>${vid(c.id)}${i ? `<span class="tag">ALERT · ${esc(shortTitle(i))}</span>` : bad ? `<span class="tag w">${esc(camState(c)[0])}</span>` : ''}<span class="nm"><b class="ellip">${esc(c.name)}</b><i style="background:var(--${bad ? 'bad' : c.state === 'warn' ? 'warn' : 'ok'})"></i></span></a>`; }).join('');
  let dr;
  if (f) {
    const r = f.response, v = verdictOf(f), late = lateText(r), [lt, lc] = lvl(f.level), cam = camById(f.cam);
    dr = `<div class="dh"><i class="pd"></i><b>Alert ${k + 1} of ${list.length}</b><span class="grow"></span>${list.length > 1 ? `<button class="ib" onclick="focusInc(${list[(k - 1 + list.length) % list.length].id})" title="Previous (K)">${ic('back')}</button><button class="ib" style="transform:scaleX(-1)" onclick="focusInc(${list[(k + 1) % list.length].id})" title="Next (J)">${ic('back')}</button>` : ''}</div>
      <div class="db"><div class="dmed">${f.has_snap ? vid(null, { snap: f.id, v: f.clip || 0 }) : cam ? vid(cam.id) : `<div class="vid"><div class="ph">${ic(kind(f.kind)[1])}</div></div>`}<span class="rp">${f.has_snap ? 'REPLAY' : cam && cam.state === 'offline' ? 'NO SIGNAL' : 'LIVE'}</span></div>
      <div class="row-flex" style="gap:6px;flex-wrap:wrap"><span class="chip ${lc}">${lt}</span><span class="chip">${esc(kind(f.kind)[0])}</span>${late ? `<span class="chip bad">${esc(late)}</span>` : ''}</div>
      <div><h2 class="dt">${esc(shortTitle(f))}</h2><div class="small muted">${esc(f.cam_name)} · ${hhmm(f.t)} · ${since(f.t)} ago</div></div>
      <p class="dw">${esc(f.detail || 'Raised by the AI checks on this camera.')}</p>
      ${vstep(f)}
      ${r && r.guard ? `<div class="gcrd">${avatar(r.guard.name)}<span class="grow" style="min-width:0"><b class="ellip">${esc(r.guard.name)}</b><small>${respLine(f)}</small></span>${r.guard.phone ? `<a class="btn small" href="tel:${esc(r.guard.phone)}">${ic('phone')}Call</a>` : ''}</div>` : ''}
      <span class="grow"></span>
      ${!v && can('decide') ? `<div class="dch"><button class="btn bad" onclick="askReal(${f.id})">Real incident<small>R</small></button><button class="btn" onclick="askNormal(${f.id})">Normal activity<small>N</small></button></div>`
        : v && v[1] === 'bad' && r && !r.closed && can('decide') ? `<button class="btn primary block" onclick="askClose(${f.id})">${ic('folder')}Close the incident</button>` : ''}
      <a class="small" href="#incident/${f.id}" style="text-align:center">Full details, clip and history</a></div>`;
  } else {
    dr = `<div class="dh"><i class="pd ok"></i><b>All clear</b></div><div class="db"><div class="dclr">${ic('shield')}<h2>Nothing needs you</h2><p class="small muted">${online} of ${cams.length} cameras watching. New alerts slide in here with a sound, most urgent first.</p></div>
      <div class="sec-t">On duty · ${onShift.length}</div>${onShift.slice(0, 6).map((g) => `<div class="gr">${avatar(g.name)}<span class="grow" style="min-width:0"><b class="ellip">${esc(g.name)}</b><small>${esc(g.zone || g.title || 'On shift')}</small></span>${g.phone ? `<a class="ib" href="tel:${esc(g.phone)}">${ic('phone')}</a>` : ''}</div>`).join('') || '<div class="small muted">No guards on shift.</div>'}
      ${issues.length ? `<div class="sec-t" style="margin-top:12px">Needs a look</div>${issues.map((c) => `<a class="gr" href="#camera/${esc(c.id)}">${ic('cam')}<span class="grow ellip">${esc(c.name)}</span><span class="chip warn">${esc(camState(c)[0])}</span></a>`).join('')}` : ''}</div>`;
  }
  const wallH = `<div class="cvh"><b>All cameras</b><span class="muted small">${esc(S.site || '')} · ${cams.length}</span><span class="grow"></span>
    <div class="seg" role="group" aria-label="Show">${[['all', 'All'], ['issues', 'Alerts and issues']].map(([x, l]) => `<button class="${CXF === x ? 'on' : ''}" onclick="CXF='${x}';rerender()">${l}</button>`).join('')}</div>
    <div class="seg" role="group" aria-label="Layout">${[2, 3, 4].map((n) => `<button class="${cols === n ? 'on' : ''}" onclick="setCols(${n})">${n}×${n}</button>`).join('')}</div></div>`;
  const wall = cams.length ? `<div class="cvg" style="--cols:${cols}">${tiles}</div>` : `<div class="cx-empty">${ic('cam')}<b>No cameras yet</b>${isAdmin() ? '<a href="#setup/cameras">Add the first camera</a>' : ''}</div>`;
  const foot = `<footer class="cvf">${list.length ? `<span><i style="background:var(--bad)"></i>${plural(list.length, 'open alert')}</span>${list.filter((i) => i.id !== FOCUS).slice(0, 3).map((i) => `<a href="javascript:void 0" onclick="focusInc(${i.id})">${esc(shortTitle(i))} · ${esc(i.cam_name)} · ${since(i.t)}</a>`).join('')}` : `<span><i style="background:var(--ok)"></i>All clear</span>`}<span class="grow"></span><span>${online} of ${cams.length} cameras live · ${plural(onShift.length, 'guard')} on duty</span>${list.length > 1 ? '<span><span class="kbd">J</span> <span class="kbd">K</span> move · <span class="kbd">R</span> <span class="kbd">N</span> decide</span>' : ''}</footer>`;
  return `<div class="cv"><section class="cvw">${wallH}${wall}</section><aside class="cvd${f ? ' alert' : ''}">${dr}</aside>${foot}</div>`;
};
setInterval(() => { const e = $('cxClock'); if (e) e.textContent = hhmm(Date.now() / 1000); }, 15000);
addEventListener('keydown', (e) => {
  if (!ME || parts()[0] !== 'live' || e.target.closest('input,textarea,select,[contenteditable]') || $('dlg').open || e.metaKey || e.ctrlKey || e.altKey) return;
  const list = consoleList(); if (!list.length) return;
  const k = list.findIndex((i) => i.id === FOCUS);
  if (e.key === 'j' || e.key === 'k') { e.stopImmediatePropagation(); focusInc(list[(k + (e.key === 'j' ? 1 : -1) + list.length) % list.length].id); }
  const f = list[k]; if (!f || verdictOf(f) || !can('decide')) return;
  if (e.key === 'r') { e.stopImmediatePropagation(); askReal(f.id); }
  if (e.key === 'n') { e.stopImmediatePropagation(); askNormal(f.id); }
}, true);
function setCols(n) { wallCols = n; try { localStorage.cg_cols = n; } catch (e) { /* private */ } rerender(); }

/* ---------- Incident detail: response tracker, verdict, guard, checklist, replay (UI3) ---------- */
LIVE.add('incident');
let PB = null, OLD = null;          // OLD: a finished alert, fetched in full when its page is opened
let OLDJOB = '';
async function loadOld(id) { if (OLDJOB === id) return; OLDJOB = id; OLD = await api('/api/incident/' + id); OLDJOB = ''; rerender(); }      // also when an alert is closed while its page is open
ONROUTE.incident = async (id) => { const i = S && S.incidents.find((x) => String(x.id) === id); if (i) seen(i); if (!i || i.slim) await loadOld(id); if (!PB) { const p = await api('/api/playbooks'); PB = Array.isArray(p) ? p : []; rerender(); } };
PAGES.incident = function (id) {
  let i = S.incidents.find((x) => String(x.id) === id);
  if (!i || i.slim) { if (OLD && String(OLD.id) === id) i = OLD; else if (!OLD || !OLD.error) { loadOld(id); return crumb('#response', 'Alerts') + '<div class="skeleton" style="height:320px"></div>'; } }
  if (!i) return crumb('#live', 'Home') + `<div class="card">${emptyState('inbox', 'Alert not found', 'There is no alert with this number.')}</div>`;
  if (!SEEN.has(alarmKey(i))) setTimeout(() => seen(i));
  const [lt, lc] = lvl(i.level), [kt, ki] = kind(i.kind), cam = camById(i.cam), r = i.response, v = verdictOf(i), late = lateText(r);
  const pend = pending(), idx = pend.findIndex((x) => x.id === i.id);
  const nav2 = pend.length > 1 && idx >= 0 ? `<span class="small muted">${idx + 1} of ${pend.length} waiting</span>` : '';
  const pb = (PB || []).find((p) => p.name === i.playbook) || (PB || []).find((p) => (p.applies || []).includes(i.kind));
  const stChip = r && r.closed ? '<span class="chip">Closed</span>' : v ? `<span class="chip ${v[1]}">${v[0]}</span>` : '<span class="chip warn">Not checked yet</span>';
  let h = crumb('#live', 'Home') + `<div class="top"><div class="grow" style="min-width:0"><div class="row-flex"><span class="chip ${lc}"><span class="d"></span>${lt}</span><span class="chip">${ic(ki)}${esc(kt)}</span>${stChip}${late ? `<span class="chip bad">${ic('alert')}${late}</span>` : ''}${i.drill ? '<span class="chip info">Drill</span>' : ''}${nav2}</div>
    <h1 style="margin-top:8px">${esc(i.title)}</h1><div class="sub">#${i.id} · ${esc(i.cam_name)} · ${dateTime(i.t)} (${ago(i.t)})</div></div></div>`;
  const player = i.clip ? `<div data-clip="${i.id}" data-frames="${i.clip}"></div>` : i.has_snap ? `<div class="player">${vid(null, { snap: i.id, cls: 'contain' })}<div class="bar">${ic('film')}<span>Saving the clip: 5 seconds before and after...</span></div></div>` : cam ? `<div class="player">${vid(cam.id, { cls: 'contain', over: tileOver(cam) })}</div>` : `<div class="card">${emptyState(ki, 'No picture for this alert', 'It came from the staff app or a camera that was offline.')}</div>`;
  const tl = (i.timeline || []).map((x) => ({ t: x.t, w: x.what, c: /Real|Confirmed|Police|No answer|Nobody/.test(x.what) ? 'bad' : /Normal|not real|closed/i.test(x.what) ? 'ok' : /sent|on the way|on scene/.test(x.what) ? 'info' : 'warn' }))
    .concat((i.escalation || []).map((x) => ({ t: x.t, w: x.text, c: /acknowledged/i.test(x.text) ? 'ok' : 'idle' }))).sort((a, b) => a.t - b.t);
  const trackCard = r ? `<div class="card pad"><div class="row-flex" style="margin-bottom:14px"><div class="section-t" style="margin:0">Response</div><span class="grow"></span><span class="small muted">${respLine(i)}</span></div>${track(i)}
    ${r.brief && !r.closed ? `<div class="banner info" style="margin-top:14px;font-weight:500">${ic('shield')}<span><b>Told the guard:</b> ${esc(r.brief)}</span></div>` : ''}</div>` : '';
  const main = `<div class="stack">${trackCard}${player}
    <div class="card pad"><div class="section-t">What the system saw</div><p class="prose" style="font-size:15px">${esc(i.detail)}</p>
    ${(i.evidence || []).length ? `<div class="list" style="margin-top:12px;border:1px solid var(--line);border-radius:10px">${i.evidence.map((e) => `<div class="item"><span class="grow">${esc(cap(e.kind.replace(/_/g, ' ')))} on ${esc((camById(e.cam) || {}).name || e.cam)}</span><span class="s">weight ${e.weight}</span></div>`).join('')}</div>` : ''}</div>
    <div class="card pad"><div class="section-t">Timeline</div>${tl.length ? `<ul class="tl">${tl.map((x) => `<li style="--lc:var(--${x.c})"><div class="w">${hms(x.t)}</div>${esc(x.w)}</li>`).join('')}</ul>` : '<p class="muted">Nothing yet.</p>'}</div></div>`;
  /* verdict card */
  let verdict;
  if (r && r.closed) verdict = `<div class="banner ${v && v[1] === 'bad' ? 'bad' : 'ok'}">${ic('check')}<span>${v ? v[0] : 'Closed'}. Closed by ${esc(r.closed.by)} at ${hhmm(r.closed.t)}: ${esc(r.closed.action)}</span></div>${r.closed.note ? `<p class="small muted" style="margin-top:8px">${esc(r.closed.note)}</p>` : ''}`;
  else if (!v) verdict = can('decide') ? `<div class="big-choice"><button class="btn bad" onclick="askReal(${i.id})">${ic('siren')}Real incident<small>Backup and the plan start</small></button><button class="btn" onclick="askNormal(${i.id})">${ic('check')}Normal activity<small>Guard stands down</small></button></div>
      <p class="small muted" style="margin-top:10px">${r && r.guard ? `${esc(r.guard.name)} can also answer from the scene on their phone. ` : ''}<span class="dk">Keys: <span class="kbd">R</span> real · <span class="kbd">N</span> normal · <span class="kbd">J</span>/<span class="kbd">K</span> next</span></p>`
    : `<p class="small muted">${r && r.guard ? esc(r.guard.name) + ' answers from the scene, or the control room decides from the video.' : 'The control room decides.'}</p>`;
  else verdict = `<div class="banner ${v[1]}">${ic(v[1] === 'bad' ? 'siren' : 'check')}<span>${v[0]}${r && r.verdict ? `, said ${esc(r.verdict.by)} at ${hhmm(r.verdict.t)}` : i.by ? ` · ${esc(i.by)}` : ''}</span></div>
      ${r && r.verdict && r.verdict.note ? `<p class="small muted" style="margin-top:8px">${esc(r.verdict.note)}</p>` : ''}
      ${v[1] === 'bad' && r && !r.closed && can('decide') ? `<button class="btn primary block" style="margin-top:12px" onclick="askClose(${i.id})">${ic('check')}Under control: close incident</button>` : ''}`;
  const after = (i.status === 'confirmed' || i.status === 'escalating') ? `<div class="row-flex" style="margin-top:12px">${can('decide') ? (i.police ? `<span class="chip bad">${ic('siren')}Police alerted</span>` : `<button class="btn small danger" onclick="policeAlert(${i.id})">${ic('siren')}Alert the police</button>`) : ''}
      ${can('audit') ? `<a class="btn small" href="#case/${i.id}">${ic('folder')}Open case</a>` : ''}</div>` : '';
  /* guard card */
  const g = r && r.guard, gp = g ? GUARDS.find((x) => x.id === g.id) || g : null, avail = GUARDS.filter((x) => (x.status || 'On shift') !== 'Off shift' && !(g && x.id === g.id));
  const guardCard = r ? `<div class="card pad"><div class="section-t">Guard</div>
    ${g ? `<div class="row-flex">${avatar(g.name)}<div class="grow" style="min-width:0"><b>${esc(g.name)}</b><div class="small muted">${respLine(i)}</div></div>${gp.phone ? `<a class="btn small" href="tel:${esc(String(gp.phone).replace(/\s/g, ''))}">${ic('phone')}Call</a>` : ''}</div>` : `<div class="banner warn">${ic('alert')}<span>No guard sent. Send one now.</span></div>`}
    ${(r.log || []).filter((x) => /^No answer/.test(x.text)).map((x) => `<p class="small" style="color:var(--bad);margin-top:8px">${esc(x.text)}</p>`).join('')}
    ${!r.closed && can('dispatch') && avail.length ? `<div class="row-flex" style="margin-top:12px"><select id="sendG" aria-label="Guard to send" style="flex:1">${avail.map((x) => `<option value="${esc(x.id)}">${esc(x.name)}${(x.cams || []).includes(i.cam_name) ? ' (covers this camera)' : ''}${x.status && x.status !== 'On shift' ? ' · ' + esc(x.status) : ''}</option>`).join('')}</select><button class="btn small" onclick="sendGuard(${i.id})">${ic('bell')}${g ? 'Send another' : 'Send'}</button></div>` : ''}
    ${!r.closed && g && can('dispatch') && r.stage !== 'on_scene' && r.stage !== 'verdict' ? `<div class="row-flex small" style="margin-top:10px;gap:6px"><span class="muted">Heard on the radio?</span>${r.stage === 'dispatched' ? `<button class="btn small" onclick="setStage(${i.id},'acknowledged')">On the way</button>` : ''}<button class="btn small" onclick="setStage(${i.id},'on_scene')">On scene</button></div>` : ''}</div>` : '';
  const checklist = r && r.checklist && r.checklist.length ? `<div class="card pad"><div class="section-t">What to do</div><div class="chk">${r.checklist.map((c, n) => `<label class="${c.done ? 'done' : ''}"><input type="checkbox" ${c.done ? 'checked' : ''} ${r.closed || !can('dispatch') ? 'disabled' : ''} onchange="tick(${i.id},${n},this.checked)"><span>${esc(c.text)}${c.done && c.by ? ` <span class="small muted">· ${esc(c.by)}</span>` : ''}</span></label>`).join('')}</div></div>` : '';
  const steps = pb && v && v[1] === 'bad' ? pb.steps.map((s, n) => {
    const log = (i.escalation || []).filter((x) => x.text.startsWith(s.who));
    const done = log.some((x) => /delivered|duplicate/.test(x.text));
    return `<div class="step ${done ? 'done' : i.status === 'escalating' && !done ? 'now' : ''}"><span class="n">${n + 1}</span><div class="grow"><b>${esc(s.who)}</b><div class="small muted">${esc(s.channels.join(' then '))} · waits ${s.ack_seconds} s</div></div>${done ? `<span class="chip ok">${ic('check')}Sent</span>` : ''}</div>`;
  }).join('') : '';
  const side = `<div class="side">
    <div class="card pad"><div class="section-t">Is it real?</div>${verdict}${after}</div>
    ${guardCard}${checklist}
    ${steps ? `<div class="card pad"><div class="section-t">Backup: ${esc(pb.name)}</div><div class="steps">${steps}</div>${pb.police && pb.police.after_confirm ? '<p class="small muted" style="margin-top:8px">Police: only by a person, after it is real.</p>' : ''}</div>` : ''}
    <div class="card pad"><div class="section-t">How sure</div><div class="row-flex">${grade(i.level)}<b style="color:var(--${lc})">${lt}</b></div><p class="small muted" style="margin-top:6px">${{ possible: 'One weak signal. Look before acting.', likely: 'Strong signal or two signals agree.', confirmed: 'Several independent signals agree, or a person raised it.' }[i.level] || ''}</p></div>
    ${cam ? `<div class="card"><div class="card-h"><h2>Live now</h2><a class="small" href="#camera/${esc(cam.id)}">Open camera</a></div><div style="padding:12px">${vid(cam.id, { over: tileOver(cam) })}</div></div>` : ''}
  </div>`;
  return h + `<div class="split wide-side"><div style="min-width:0">${main}</div>${side}</div>`;
};
async function sendGuard(id) { const r = await post(`/api/incident/${id}/dispatch`, { guard: $('sendG').value }); toast(r.error || r.result); await refreshState(); rerender(); }
async function setStage(id, stage) { const r = await post(`/api/incident/${id}/stage`, { stage }); toast(r.error || (stage === 'on_scene' ? 'Marked on scene' : 'Marked on the way')); await refreshState(); rerender(); }
async function tick(id, n, done) { const r = await post(`/api/incident/${id}/check`, { idx: n, done: done ? 1 : 0 }); if (r.error) toast(r.error); await refreshState(); rerender(); }
const radios = (name, list, first) => `<div class="opts">${list.map((x, n) => `<label><input type="radio" name="${name}" value="${esc(x)}" ${n === 0 && first ? 'checked' : ''} required>${esc(x)}</label>`).join('')}</div>`;
function askReal(id) {
  const i = S.incidents.find((x) => x.id === id); if (!i) return;
  dialog(`<h2>Real incident?</h2><p class="lead">${esc(i.title)}. The backup plan starts at once: the people in the plan are alerted. A case is opened. The police are only contacted if you choose to.</p>
    <label class="field"><span>What do you see? (optional)</span><input name="note" placeholder="Two men climbing the east wall"></label>
    <div class="foot"><button type="button" class="btn" onclick="closeDialog()">Cancel</button><button class="btn bad" type="submit">${ic('siren')}Yes, it is real</button></div>`,
  async (f) => { const r = await post(`/api/incident/${id}/verdict`, { real: 1, note: f.get('note') || '' }); if (r.error) return r.error; toast(r.result); await refreshState(); applyState(S); rerender(); });
}
function askNormal(id) {
  const i = S.incidents.find((x) => x.id === id); if (!i) return;
  dialog(`<h2>Normal activity</h2><p class="lead">${esc(i.title)}. The guard is told to stand down and the alert is closed. The reason is kept, so false alarms can be tuned out.</p>
    <fieldset class="field" style="border:0;padding:0;margin-inline:0"><legend>Why was it normal?</legend>${radios('reason', FALSE_REASONS)}</fieldset>
    <label class="field"><span>Note (optional)</span><input name="note"></label><div class="err" id="dErr"></div>
    <div class="foot"><button type="button" class="btn" onclick="closeDialog()">Cancel</button><button class="btn primary" type="submit">${ic('check')}Close as normal</button></div>`,
  async (f) => { if (!f.get('reason')) return 'Pick a reason'; const r = await post(`/api/incident/${id}/verdict`, { real: 0, reason: f.get('reason'), note: f.get('note') || '' }); if (r.error) return r.error; toast(r.result); await refreshState(); applyState(S); rerender(); });
}
function askClose(id) {
  dialog(`<h2>Situation under control?</h2><p class="lead">Closing ends the response and writes what was done to the case and the evidence log.</p>
    <fieldset class="field" style="border:0;padding:0;margin-inline:0"><legend>What was done</legend>${radios('action', REAL_ACTIONS)}</fieldset>
    <label class="field"><span>Note (optional)</span><input name="note" placeholder="Handed over to police at 02:40"></label><div class="err" id="dErr"></div>
    <div class="foot"><button type="button" class="btn" onclick="closeDialog()">Cancel</button><button class="btn primary" type="submit">${ic('check')}Close incident</button></div>`,
  async (f) => { if (!f.get('action')) return 'Pick what was done'; const r = await post(`/api/incident/${id}/close`, { action: f.get('action'), note: f.get('note') || '' }); if (r.error) return r.error; toast('Incident closed'); await refreshState(); rerender(); });
}
async function ackInc(id) { const r = await post('/api/ack/' + id); toast(r.error || 'Acknowledged. The next person will not be called.'); await refreshState(); rerender(); }
function policeAlert(id) {
  dialog(`<h2>Alert the police?</h2><p class="lead">The police get the site, time, a summary and the clip. In this build the call is simulated and written to the evidence log.</p><div class="foot"><button type="button" class="btn" onclick="closeDialog()">Cancel</button><button class="btn bad" type="submit">${ic('siren')}Alert the police</button></div>`,
    async () => { const r = await post('/api/police/' + id); toast(r.error || r.result); await refreshState(); rerender(); });
}
addEventListener('keydown', (e) => {
  if (!ME || e.target.closest('input,textarea,select,[contenteditable]') || $('dlg').open || e.metaKey || e.ctrlKey || e.altKey) return;
  const p = parts(), pend = pending(); if (!pend.length && !['r', 'n'].includes(e.key)) return;
  const cur = p[0] === 'incident' ? pend.findIndex((x) => String(x.id) === p[1]) : -1;
  if (e.key === 'j' || e.key === 'k') { const n = pend[(cur + (e.key === 'j' ? 1 : -1) + pend.length) % pend.length] || pend[0]; location.hash = '#incident/' + n.id; }
  if (p[0] === 'incident' && can('decide')) {
    const i = S.incidents.find((x) => String(x.id) === p[1]);          // the same keys as in the console
    if (i && !verdictOf(i) && e.key === 'r') askReal(i.id);
    if (i && !verdictOf(i) && e.key === 'n') askNormal(i.id);
  }
});

/* ---------- clip player: frames saved around the alert, scrubbable, kept between renders ---------- */
const players = new Map();
function mountPlayers(root) {
  const used = new Set();
  root.querySelectorAll('[data-clip]').forEach((box) => {
    const id = box.dataset.clip, key = id + ':' + (box.dataset.mask || ''); used.add(key);
    let p = players.get(key);
    if (!p) { p = makePlayer(id); players.set(key, p); }
    box.replaceWith(p.el);
  });
  for (const [k, p] of players) if (!used.has(k)) { p.stop(); players.delete(k); }
}
function makePlayer(id) {
  const own = /^[um]/.test(id), pic = own ? SRC.rclip : SRC.clip;      // clips of the Review page are kept apart from alert clips
  const el = document.createElement('div'); el.className = 'player';
  el.innerHTML = `<div class="vid contain"><img alt="Incident clip"><div class="ov"><span class="pill">${ic('film')}Clip · faces blurred</span></div></div><div class="bar"><button aria-label="Play or pause">${ic('pause')}</button><span class="tc tnum">0.0 s</span><div class="scrub"><div class="tr"></div><div class="fill"></div><div class="mk"></div></div></div>`;
  const img = el.querySelector('img'), btn = el.querySelector('button'), tc = el.querySelector('.tc'), fill = el.querySelector('.fill'), mk = el.querySelector('.mk'), sc = el.querySelector('.scrub'), pill = el.querySelector('.pill');
  let meta = null, n = 0, playing = true, t = null; const cache = [];
  const show = () => { if (!meta) return; img.src = cache[n] ? cache[n].src : pic(id, n); const tt = meta.t[n] || 0; tc.textContent = (tt >= 0 ? '+' : '') + tt.toFixed(1) + ' s'; fill.style.width = (100 * n / Math.max(1, meta.frames - 1)) + '%'; };
  const loop = () => { if (playing && meta) { n = (n + 1) % meta.frames; show(); } };
  api((own ? '/api/review/clip/' : '/api/clip/') + id).then((m) => {
    if (m.error) { tc.textContent = m.error; return; }
    meta = m; const zero = m.t.findIndex((x) => x >= 0); mk.style.left = (100 * Math.max(0, zero) / Math.max(1, m.frames - 1)) + '%'; if (own) mk.style.display = 'none';      // nothing was detected in these
    if (m.unmasked) pill.innerHTML = ic('eye') + 'Clip · faces visible (logged)';
    for (let i = 0; i < m.frames; i++) { const im = new Image(); im.src = pic(id, i); cache.push(im); }
    show(); t = setInterval(loop, 1000 / (m.fps || 5));
  });
  btn.onclick = () => { playing = !playing; btn.innerHTML = ic(playing ? 'pause' : 'play'); };
  sc.onclick = (e) => { if (!meta) return; const r = sc.getBoundingClientRect(); n = Math.round((e.clientX - r.left) / r.width * (meta.frames - 1)); playing = false; btn.innerHTML = ic('play'); show(); };
  return { el, stop: () => clearInterval(t) };
}

/* ---------- dialogs ---------- */
function dialog(html, onSubmit) {
  const d = $('dlg'), f = $('dlgForm'); f.innerHTML = html;
  f.onsubmit = async (e) => {
    e.preventDefault(); const btn = f.querySelector('[type=submit]'); if (btn) btn.disabled = true;
    try { const err = await onSubmit(new FormData(f)); if (err) { const el = $('dErr'); if (el) el.textContent = err; else toast(err); } else d.close(); } finally { if (btn) btn.disabled = false; }
  };
  if (isPhone()) { f.tabIndex = -1; f.autofocus = true; d.showModal(); f.focus(); f.scrollTop = 0; return; }      // no keyboard jumping up over the form
  d.showModal(); const first = f.querySelector('input:not([type=hidden]),select,textarea'); if (first) first.focus();
}
function closeDialog() { $('dlg').close(); }
function confirmDialog(title, text, okLabel, fn) {
  dialog(`<h2>${title}</h2><p class="lead">${text}</p><div class="foot"><button type="button" class="btn" onclick="closeDialog()">Cancel</button><button class="btn bad" type="submit">${okLabel}</button></div>`, async () => { await fn(); });
}
