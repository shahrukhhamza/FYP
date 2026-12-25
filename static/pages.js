/* CamGuard AI web app, part 2: camera, Staff Watch, Camera Health, Cases, Playbooks, Setup, zone editor, Simulator, account. */
'use strict';

/* ---------- Camera detail ---------- */
LIVE.add('camera');
PAGES.camera = function (id) {
  const c = camById(id);
  if (!c) return crumb(can('cameras') ? '#setup/cameras' : '#wall', 'Cameras') + `<div class="card">${emptyState('camOff', 'This camera is not connected', 'It may have been removed. Go back to see the cameras that are running.')}</div>`;
  const [t, cls] = camState(c), gs = guardsFor(c.name), incs = S.incidents.filter((i) => i.cam === c.id), evs = S.events.filter((e) => e.cam === c.name), m = c.metrics || {};
  const chk = c.checks || {};
  const checkRow = (k, label, text) => `<div class="item"><span class="dot" style="color:var(--${chk[k] === 'bad' ? 'bad' : chk[k] === 'warn' ? 'warn' : 'ok'})"></span><span class="grow"><span class="t">${label}</span><br><span class="s">${text}</span></span><span class="chip ${chk[k] === 'bad' ? 'bad' : chk[k] === 'warn' ? 'warn' : 'ok'}">${chk[k] === 'bad' ? 'Problem' : chk[k] === 'warn' ? 'Watching' : 'OK'}</span></div>`;
  const side = `<div class="side">
    <div class="card"><div class="card-h"><h2>Integrity checks</h2></div><div class="list">
      ${checkRow('tamper', 'Lens and view', 'Covered, blacked out, blurred, glared or turned away')}
      ${checkRow('frozen', 'Frozen picture', 'The same picture for 3 seconds')}
      ${checkRow('loop', 'Replayed recording', 'Old frames played again in a loop')}
      ${checkRow('time', 'Clock', c.is_file ? 'Not checked for recorded clips' : `Stream time vs real time (${c.drift_s || 0} s)`)}
      ${checkRow('key_areas', 'Key areas', (c.key_areas || []).length ? plural(c.key_areas.length, 'area') + ' must stay visible' : 'None marked yet')}</div></div>
    <div class="card"><div class="card-h"><h2>Covered by</h2>${can('users') ? '<a class="small" href="#setup/people">Assign</a>' : ''}</div><div class="list">${gs.length ? gs.map((g) => `<a class="item" href="#person/${g.id}">${avatar(g.name)}<span class="grow"><span class="t">${esc(g.name)}</span><br><span class="s">${esc(g.title || '')}</span></span><span class="chip ${gStatus(g.status)}">${esc(g.status || '')}</span></a>`).join('') : '<div class="item muted">No guard covers this camera yet.</div>'}</div></div>
    <div class="card"><div class="card-h"><h2>Activity</h2></div><div class="list">${evs.length ? evs.slice(0, 8).map(eventRow).join('') : '<div class="item muted">Nothing unusual.</div>'}</div></div></div>`;
  const main = `<div class="stack"><div class="player">${vid(c.id, { cls: 'contain', over: tileOver(c) })}</div>
    <div class="kv"><div><span>Brightness</span><b>${m.brightness ?? '—'}</b></div><div><span>Contrast</span><b>${m.contrast ?? '—'}</b></div><div><span>Sharpness</span><b>${m.sharpness ?? '—'}</b></div><div><span>Same as normal view</span><b>${m.layout_corr != null ? Math.round(m.layout_corr * 100) + '%' : '—'}</b></div><div><span>Shift</span><b>${m.shift_px ?? '—'} px</b></div></div>
    ${c.role === 'desk' && c.desk ? `<div class="banner ${c.desk.state === 'attentive' ? 'ok' : c.desk.state === 'starting' ? 'info' : 'warn'}">${ic('desk')}<span>Staff Watch desk for <b>${esc(c.operator || 'no operator set')}</b>: ${esc(c.desk.label)} for ${dur(c.desk.for_s)}</span></div>` : ''}
    <div class="card"><div class="card-h"><h2>Alerts from this camera</h2></div><div class="q">${incs.length ? incs.slice(0, 8).map((i) => queueItem(i)).join('') : '<div class="item muted">None so far.</div>'}</div></div></div>`;
  return crumb(can('cameras') ? '#setup/cameras' : '#wall', 'Cameras') + `<div class="top"><div><h1>${esc(c.name)}</h1><div class="sub">${c.role === 'desk' ? 'Desk camera (Staff Watch)' : 'Scene camera'} · ${esc(c.source)}</div></div><span class="chip ${cls}"><span class="d"></span>${esc(t)}</span>
    <div class="acts">${can('cameras') ? `<a class="btn" href="#zones/${esc(c.id)}">${ic('map')}Zones and areas</a>${c.is_file ? '' : `<button class="btn" onclick="cameraAddress('${esc(c.id)}')">Change address</button>`}<button class="btn danger" onclick="removeCamera('${esc(c.id)}')">Remove</button>` : ''}</div></div>
    <div class="split">${main}${side}</div>`;
};
async function cameraAddress(id) {
  const c = S.cams.find((x) => x.id === id);
  dialog(`<h2>Change camera address</h2><p class="lead">Use this when the camera's password or IP address changes, or after restoring a setup file. The saved password is never shown.</p>
    <p class="small muted">Now: ${esc(c.source)}</p><label class="field"><span>New address</span><input name="source" placeholder="rtsp://user:password@192.168.1.20/stream" required autocomplete="off"></label><div class="err" id="dErr"></div>
    <div class="foot"><button type="button" class="btn" onclick="closeDialog()">Cancel</button><button class="btn primary" type="submit">Save address</button></div>`, async (f) => {
    const r = await postJSON(`/api/camera/${id}/config`, { source: f.get('source') }); if (r.error) return r.error;
    toast('Address saved. The camera reconnects in a few seconds.'); await refreshState(); rerender();
  });
}
function addCamera(role) {
  const ops = (window.PEOPLE || []).map((p) => `<option value="${esc(p.full_name)}">${esc(p.full_name)} (${esc(p.username)})</option>`).join('');
  dialog(`<h2>Add a camera</h2><p class="lead">A scene camera watches a place. A desk camera faces a control-room operator for Staff Watch.</p>
    <div class="checks" style="margin-bottom:14px"><label><input type="radio" name="role" value="scene" ${role !== 'desk' ? 'checked' : ''} onchange="$('opF').classList.add('hide')">Scene camera</label><label><input type="radio" name="role" value="desk" ${role === 'desk' ? 'checked' : ''} onchange="$('opF').classList.remove('hide')">Desk camera (Staff Watch)</label></div>
    <label class="field"><span>Name</span><input name="name" placeholder="Hostel main gate" required></label>
    <label class="field ${role === 'desk' ? '' : 'hide'}" id="opF"><span>Operator at this desk</span><input name="operator" list="opsL" placeholder="Name of the person on this desk"><datalist id="opsL">${ops}</datalist><span class="hint">Their screen shows the nudge when Staff Watch sees them asleep, away or on the phone.</span></label>
    <div class="pair"><label class="field"><span>Camera brand (fills in the address)</span><select id="brand" onchange="fillBrand()"><option value="">Other / I have the full address</option>${Object.entries(BRANDS).map(([k, b]) => `<option value="${k}">${esc(b[0])}</option>`).join('')}</select></label>
      <label class="field"><span>Camera IP address</span><input id="bIp" placeholder="192.168.1.20" oninput="fillBrand()"></label></div>
    <div class="pair"><label class="field"><span>Camera user name</span><input id="bUser" placeholder="admin" oninput="fillBrand()"></label><label class="field"><span>Camera password</span><input id="bPw" type="password" autocomplete="off" oninput="fillBrand()"></label></div>
    <label class="field"><span>Video source</span><input name="source" id="srcIn" placeholder="rtsp://user:pass@192.168.1.20/stream, or 0 for a webcam"><span class="hint">Leave empty if you upload a clip below.</span></label>
    <div class="row-flex" style="margin:-4px 0 12px"><button type="button" class="btn small" onclick="testCam()">Test connection</button><span class="small muted" id="tcMsg">Shows one picture from the camera before you add it.</span></div><div id="tcOut"></div>
    <label class="field"><span>Or upload a recorded clip</span><input name="file" type="file" accept="video/*"></label>
    <div class="err" id="dErr"></div>
    <div class="foot"><button type="button" class="btn" onclick="closeDialog()">Cancel</button><button class="btn primary" type="submit">Add camera</button></div>`,
  async (f) => {
    const file = f.get('file'), base = { name: f.get('name'), role: f.get('role'), operator: f.get('operator') || '' };
    const r = file && file.size ? await api('/api/upload', { method: 'POST', body: fd({ ...base, file }) }) : await post('/api/camera', { ...base, source: f.get('source') });
    if (r.error) return r.error; toast('Camera added. It is learning the normal view.'); await refreshState(); rerender();
  });
  if (!window.PEOPLE) api('/api/people').then((p) => { window.PEOPLE = Array.isArray(p) ? p : []; });
}
const BRANDS = {
  hik: ['Hikvision', 'rtsp://{u}:{p}@{ip}:554/Streaming/Channels/101'], hik2: ['Hikvision (low quality stream, lighter)', 'rtsp://{u}:{p}@{ip}:554/Streaming/Channels/102'],
  dahua: ['Dahua / Amcrest', 'rtsp://{u}:{p}@{ip}:554/cam/realmonitor?channel=1&subtype=0'], dahua2: ['Dahua (low quality stream, lighter)', 'rtsp://{u}:{p}@{ip}:554/cam/realmonitor?channel=1&subtype=1'],
  cpplus: ['CP Plus', 'rtsp://{u}:{p}@{ip}:554/cam/realmonitor?channel=1&subtype=0'], tapo: ['TP-Link Tapo', 'rtsp://{u}:{p}@{ip}:554/stream1'],
  reolink: ['Reolink', 'rtsp://{u}:{p}@{ip}:554/h264Preview_01_main'], uniview: ['Uniview', 'rtsp://{u}:{p}@{ip}:554/unicast/c1/s0/live'],
  nvrhik: ['Hikvision recorder, camera 2', 'rtsp://{u}:{p}@{ip}:554/Streaming/Channels/201'], phone: ['Phone app (IP Webcam)', 'http://{ip}:8080/video'], webcam: ['Laptop webcam', '0'],
};
function fillBrand() {
  const b = BRANDS[$('brand').value]; if (!b) return;
  $('srcIn').value = b[1].replace('{u}', encodeURIComponent($('bUser').value || 'admin')).replace('{p}', encodeURIComponent($('bPw').value || '')).replace('{ip}', $('bIp').value.trim() || '192.168.1.20');
}
async function testCam() {
  const src = $('srcIn').value.trim(); if (!src) return toast('Type or choose the camera address first');
  $('tcMsg').textContent = 'Connecting... this can take up to 10 seconds'; $('tcOut').innerHTML = '';
  const r = await post('/api/camera/test', { source: src }); $('tcMsg').textContent = '';
  $('tcOut').innerHTML = r.ok ? `<div class="card pad" style="margin-bottom:12px"><img src="${r.snapshot}" alt="Picture from the camera" style="width:100%;border-radius:8px"><p class="small" style="margin-top:8px"><b>Works.</b> ${r.width}x${r.height}${r.fps ? `, ${r.fps} frames per second` : ''}.</p>${(r.notes || []).map((n) => `<p class="small muted">${esc(n)}</p>`).join('')}</div>` : `<div class="err" style="display:block;margin-bottom:12px">${esc(r.error || 'Could not connect')}</div>`;
}
function removeCamera(id) {
  const c = camById(id);
  confirmDialog('Remove this camera?', `${esc(c ? c.name : 'This camera')} stops being watched. Its past alerts stay in the evidence log.`, 'Remove', async () => {
    await api('/api/camera/' + id, { method: 'DELETE' }); toast('Camera removed'); await refreshState(); location.hash = '#live';
  });
}

/* ---------- Check a file ---------- */
let CHECK = null;
PAGES.check = function () {
  let h = crumb(can('cameras') ? '#setup/cameras' : '#wall', 'Cameras') + `<div class="top"><div><h1>Check a picture or clip</h1><div class="sub">CamGuard says whether the view looks blurred, covered, dark or glared, and looks for a weapon.</div></div></div><div class="split"><div class="stack">`;
  h += `<label class="drop" ondragover="event.preventDefault();this.classList.add('over')" ondragleave="this.classList.remove('over')" ondrop="event.preventDefault();this.classList.remove('over');runCheck(event.dataTransfer.files[0])">${ic('upload')}<b>Drop a photo or video here</b><span class="muted">or choose one from this device</span><input type="file" accept="image/*,video/*" class="hide" onchange="runCheck(this.files[0])"></label>`;
  if (CHECK === 'busy') h += '<div class="skeleton" style="height:240px"></div>';
  else if (CHECK && CHECK.error) h += `<div class="banner bad">${esc(CHECK.error)}</div>`;
  else if (CHECK) {
    const r = CHECK, normal = /^normal/.test(r.verdict || '');
    h += `<div class="card pad"><div class="row-flex" style="margin-bottom:14px"><span class="chip ${normal ? 'ok' : 'warn'}"><span class="d"></span>${esc(cap(r.verdict))}</span><span class="muted small">${esc(r.name || '')}</span></div>
      ${r.image ? `<img src="${r.image}" alt="Checked picture" style="width:100%;border-radius:10px;margin-bottom:14px">` : ''}
      ${r.metrics ? `<div class="kv" style="margin-bottom:14px">${Object.entries(r.metrics).map(([k, v]) => `<div><span>${esc(cap(k))}</span><b>${esc(v)}</b></div>`).join('')}</div>` : ''}
      ${r.weapon ? `<p style="margin-bottom:10px"><b>Weapon check:</b> ${esc(r.weapon)}</p>` : ''}
      ${r.events ? `<div class="list" style="border:1px solid var(--line);border-radius:10px;margin-bottom:12px">${r.events.length ? r.events.map((e) => `<div class="item"><span class="grow t">${esc(cap(e.type))}</span><span class="s">from ${e.first_at_s} s · ${esc(e.level)}</span></div>`).join('') : '<div class="item">No tampering found in this clip.</div>'}</div>` : ''}
      <p class="muted small">${esc(r.note || '')}</p></div>`;
  }
  return h + `</div><div class="side"><div class="card pad"><div class="section-t">What it checks</div><ul class="small" style="margin:0;padding-left:18px;color:var(--ink2);line-height:1.9"><li>Blackout, cover, blur, glare</li><li>Weapon-like objects (possible signal only)</li><li>For clips: when tampering starts</li></ul></div></div></div>`;
};
async function runCheck(file) { if (!file) return; CHECK = 'busy'; rerender(); const r = await api('/api/check', { method: 'POST', body: fd({ file }) }); r.name = file.name; CHECK = r; rerender(); }

/* ---------- Staff Watch (UI9) ---------- */
const DESK_C = { attentive: 'ok', starting: 'info', away: 'warn', asleep: 'bad', phone: 'warn', looking: 'warn' };
PAGES.staff = function () {
  const st = STAFF;
  let h = `<div class="top"><div><h1>Staff Watch</h1><div class="sub">Is the person on each monitoring desk awake, at the desk and watching the screens? A nudge comes first; the administrator is told only if nobody answers.</div></div>
    <div class="acts">${can('cameras') ? `<button class="btn primary" onclick="addCamera('desk')">${ic('plus')}Add desk camera</button>` : ''}</div></div>`;
  if (!st) return h + '<div class="skeleton" style="height:300px"></div>';
  if (!st.desks.length) return h + `<div class="card">${emptyState('desk', st.all ? 'No desk cameras yet' : 'No desk is assigned to you', st.all ? 'Point a camera (a webcam is fine) at an operator\u2019s desk and add it as a desk camera. CamGuard then checks for sleeping, an empty seat and phone use.' : 'Ask the administrator to set you as the operator of a desk camera.', st.all && can('cameras') ? `<button class="btn primary" onclick="addCamera('desk')">${ic('plus')}Add a desk camera</button>` : '')}</div>`;
  const L = st.limits, day = new Date().toISOString().slice(0, 10);
  const rowFor = (d) => st.report.find((r) => r.desk === d.name && r.day === day);
  h += `<div class="desks" style="margin-bottom:var(--gap)">${st.desks.map((d) => {
    const c = DESK_C[d.state] || 'idle', r = rowFor(d), pct = r ? r.attention_pct : null;
    return `<div class="desk ${d.escalated ? 'bad' : d.nudge ? 'warn' : ''}">${vid(d.id, { over: `<div class="ov"><span class="pill live"><span class="d"></span>LIVE</span></div>` })}
      <div class="b"><div class="row-flex">${avatar(d.operator || d.name)}<div class="grow"><b>${esc(d.operator || 'No operator set')}</b><div class="small muted">${esc(d.name)}</div></div><span class="chip ${c}"><span class="d"></span>${esc(d.label)}</span></div>
      <div class="small muted">${d.state === 'starting' ? 'Learning the desk' : `For ${dur(d.for_s)}`}${d.nudge ? ` · <b style="color:var(--warn)">nudged ${ago(d.nudge.t)}</b>` : ''}${d.escalated ? ' · <b style="color:var(--bad)">supervisor told</b>' : ''}</div>
      <div><div class="row-flex small"><span class="grow muted">Attention today</span><b class="tnum">${pct != null ? pct + '%' : '—'}</b></div><div class="meter"><i style="width:${pct || 0}%;background:var(--${pct == null || pct >= 85 ? 'ok' : pct >= 60 ? 'warn' : 'bad'})"></i></div></div>
      ${d.nudge ? `<button class="btn small" onclick="imHere('${esc(d.id)}')">${ic('check')}Mark as answered</button>` : ''}</div></div>`;
  }).join('')}</div>`;
  h += `<div class="split"><div class="tbl-wrap"><table class="tbl c3"><thead><tr><th>Day</th><th>Desk</th><th>Operator</th><th>Attention</th><th>Asleep</th><th>Away</th><th>Phone</th><th>Not facing</th><th>Nudges</th><th>Told supervisor</th></tr></thead><tbody>
    ${st.report.length ? st.report.map((r) => `<tr><td class="tnum">${esc(r.day)}</td><td>${esc(r.desk)}</td><td>${esc(r.operator || '—')}</td><td><b style="color:var(--${r.attention_pct >= 85 ? 'ok' : r.attention_pct >= 60 ? 'warn' : 'bad'})">${r.attention_pct}%</b></td><td class="tnum">${dur(r.asleep)}</td><td class="tnum">${dur(r.away)}</td><td class="tnum">${dur(r.phone)}</td><td class="tnum">${dur(r.looking)}</td><td class="tnum">${r.nudges}</td><td class="tnum">${r.escalations}</td></tr>`).join('') : '<tr><td colspan="10" class="muted">The shift report fills in as desks are watched.</td></tr>'}</tbody></table></div>
    <div class="side"><div class="card pad"><div class="section-t">Limits (${esc(S.profile_label)})</div><div class="kv"><div><span>Eyes closed or head down</span><b>${L.sleep_s} s</b></div><div><span>Away from desk</span><b>${L.away_s} s</b></div><div><span>Phone</span><b>${L.phone_s} s</b></div><div><span>Not facing screens</span><b>${L.look_s} s</b></div><div><span>Time to answer a nudge</span><b>${L.grace_s} s</b></div></div>${can('settings') ? '<a class="small" href="#setup/site" style="display:inline-block;margin-top:10px">Change limits</a>' : ''}</div>
    <div class="card pad"><div class="section-t">Privacy</div><p class="small muted">Desk cameras are used only for attention checks. Clips are saved only when a nudge is not answered, and faces are blurred in the evidence vault.</p></div></div></div>`;
  return h;
};
LIVE.add('staff');

/* ---------- Camera Health (UI2) ---------- */
let HEALTH = null;
ONROUTE.health = () => { HEALTH = null; const load = async () => { if (parts()[0] !== 'health') return; const h = await api('/api/health'); if (Array.isArray(h)) { HEALTH = h; rerender(); } setTimeout(load, 5000); }; load(); };
PAGES.health = function () {
  let h = `<div class="top"><div><h1>Camera Health</h1><div class="sub">Uptime, lens condition and video integrity for every camera over the last 7 days.</div></div></div>`;
  if (!HEALTH) return h + '<div class="skeleton" style="height:300px"></div>';
  if (!HEALTH.length) return h + `<div class="card">${emptyState('pulse', 'No cameras yet', 'Health history starts as soon as a camera is added.')}</div>`;
  const avg = (a) => { const v = a.filter((x) => x != null); return v.length ? (v.reduce((s, x) => s + x, 0) / v.length).toFixed(1) : '—'; };
  const bad = HEALTH.filter((c) => Object.values(c.checks || {}).includes('bad') || c.state === 'offline');
  h += `<div class="stats" style="margin-bottom:var(--gap)"><div class="stat"><div class="l">Average uptime, 24 h</div><div class="n">${avg(HEALTH.map((c) => c.uptime_24h))}%</div></div>
    <div class="stat"><div class="l">Cameras with a problem now</div><div class="n" style="color:${bad.length ? 'var(--bad)' : 'inherit'}">${bad.length}</div></div>
    <div class="stat"><div class="l">Integrity issues, 7 days</div><div class="n">${HEALTH.reduce((s, c) => s + c.issues_7d, 0)}</div></div></div>`;
  const chip = (v, label) => `<span class="chip ${v === 'bad' ? 'bad' : v === 'warn' ? 'warn' : 'ok'}" title="${label}">${v === 'bad' ? ic('x') : ic('check')}${label}</span>`;
  h += `<div class="tbl-wrap"><table class="tbl"><thead><tr><th>Camera</th><th>Now</th><th>Uptime 24 h</th><th>Last 7 days</th><th>Checks</th><th>Issues 7 d</th><th>Last issue</th></tr></thead><tbody>
  ${HEALTH.map((c) => { const [t, cls] = camState(c); const k = c.checks || {}; return `<tr class="click" onclick="location.hash='#camera/${esc(c.id)}'"><td><b>${esc(c.name)}</b><div class="small muted">${c.role === 'desk' ? 'Desk camera' : esc(c.source)}</div></td><td><span class="chip ${cls}"><span class="d"></span>${esc(t)}</span></td>
    <td class="tnum"><b>${c.uptime_24h != null ? c.uptime_24h + '%' : '—'}</b></td>
    <td><div class="bars" title="Daily uptime">${c.days.map((d) => `<i class="${d.uptime == null ? 'n' : d.uptime < 90 ? 'b' : d.uptime < 99 ? 'w' : ''}" style="${d.uptime != null ? `height:${Math.max(4, d.uptime * 0.28)}px` : ''}" title="${d.day}: ${d.uptime ?? 'no data'}%"></i>`).join('')}</div></td>
    <td class="wide"><div class="row-flex" style="gap:4px;flex-wrap:wrap">${chip(k.tamper, 'Lens')}${chip(k.frozen, 'Frozen')}${chip(k.loop, 'Loop')}${chip(k.time, 'Clock')}${(c.key_areas || []).length ? chip(k.key_areas, 'Key areas') : ''}</div></td>
    <td class="tnum">${c.issues_7d}</td><td class="small muted">${c.last_issue ? ago(c.last_issue) : 'Never'}</td></tr>`; }).join('')}</tbody></table></div>`;
  return h;
};

/* ---------- Cases and evidence vault (UI8) ---------- */
let CASES = null, CASE = null, AUDIT = null, auditKind = 'all', auditShow = 80;
ONROUTE.cases = async () => { CASES = null; const c = await api('/api/cases'); CASES = Array.isArray(c) ? c : []; rerender(); };
ONROUTE.log = async () => { AUDIT = null; auditShow = 80; AUDIT = await api('/api/audit'); rerender(); };
ONROUTE.case = async (id) => { CASE = null; CASE = await api('/api/cases/' + id); rerender(); };
const caseTabs = () => '';
PAGES.cases = function () {
  let h = `<div class="top"><div><h1>Cases</h1><div class="sub">Every confirmed alert becomes a case with its clip, timeline, notes and a draft report.</div></div></div>` + caseTabs('cases');
  if (!CASES) return h + '<div class="skeleton" style="height:240px"></div>';
  const inc = S.incidents, real = inc.filter((i) => verdictOf(i) && verdictOf(i)[1] === 'bad').length, norm = inc.filter((i) => verdictOf(i) && verdictOf(i)[1] === 'ok').length;
  h += statStrip([['Cases', CASES.length, `${CASES.filter((c) => c.status === 'open').length} open`, '#B18CFF', 'folder'], ['Real incidents', real, 'confirmed by a person', '#FF5F56', 'siren'], ['Normal activity', norm, 'false alarms closed', '#4ADE80', 'check'], ['Evidence', 'Chained', 'every record hash-linked', '#5AA9FF', 'shield']]);
  if (!CASES.length) return h + `<div class="card">${emptyState('folder', 'No cases yet', 'When someone confirms an alert, its case opens here automatically.')}</div>`;
  return h + `<div class="tbl-wrap"><table class="tbl "><thead><tr><th>Case</th><th>Type</th><th>Grade</th><th>Camera</th><th>Opened</th><th>Notes</th><th>Status</th></tr></thead><tbody>
    ${CASES.map((c) => `<tr class="click" onclick="location.hash='#case/${c.id}'"><td><b>#${c.id} ${esc(c.title)}</b></td><td>${esc(kind(c.kind)[0])}</td><td>${grade(c.level)}</td><td>${esc(c.cam_name)}</td><td class="small muted">${dateTime(c.opened)} by ${esc(c.opened_by)}</td><td class="tnum">${c.notes.length}</td><td><span class="chip ${c.status === 'open' ? 'warn' : 'ok'}">${c.status === 'open' ? 'Open' : 'Closed'}</span></td></tr>`).join('')}</tbody></table></div>`;
};
PAGES.case = function (id) {
  let h = crumb('#cases', 'Cases');
  if (!CASE) return h + '<div class="skeleton" style="height:300px"></div>';
  if (CASE.error) return h + `<div class="card">${emptyState('folder', 'Case not found', esc(CASE.error))}</div>`;
  const c = CASE.case, i = CASE.incident, ok = CASE.chain.ok && !CASE.problems.length;
  h += `<div class="top"><div class="grow"><div class="row-flex"><span class="chip ${c.status === 'open' ? 'warn' : 'ok'}">${c.status === 'open' ? 'Open case' : 'Closed'}</span><span class="chip">${esc(kind(i.kind)[0])}</span></div><h1 style="margin-top:8px">#${i.id} ${esc(i.title)}</h1><div class="sub">${esc(i.cam_name)} · ${dateTime(i.t)} · opened by ${esc(c.opened_by)}</div></div>
    <div class="acts"><a class="btn" href="${SRC.report(i.id)}" target="_blank" rel="noopener">${ic('file')}Draft report</a>${can('decide') ? `<button class="btn" onclick="unmaskDlg(${i.id})">${ic('eye')}${CASE.unmasked ? 'Faces visible' : 'Unmask faces'}</button><button class="btn" onclick="caseStatus(${i.id},'${c.status === 'open' ? 'closed' : 'open'}')">${c.status === 'open' ? 'Close case' : 'Reopen'}</button>` : ''}</div></div>`;
  const main = `<div class="stack">${CASE.clip ? `<div data-clip="${i.id}" data-mask="${CASE.unmasked ? 1 : 0}"></div>` : i.has_snap ? `<div class="player">${vid(null, { snap: i.id, cls: 'contain', v: CASE.unmasked ? 'u' : '' })}</div>` : ''}
    <div class="card pad"><div class="section-t">Summary</div><p class="prose">${esc(i.detail)}</p></div>
    <div class="card pad"><div class="section-t">Investigator notes</div>${c.notes.length ? `<ul class="tl">${c.notes.map((n) => `<li><div class="w">${dateTime(n.t)} · ${esc(n.by)}</div>${esc(n.text)}</li>`).join('')}</ul>` : '<p class="muted small" style="margin-bottom:10px">No notes yet.</p>'}
      ${can('decide') ? `<form onsubmit="addNote(${i.id});return false" class="row-flex" style="margin-top:6px"><input id="noteIn" placeholder="Add a note: what you checked, who you called" class="grow"><button class="btn primary">Add</button></form>` : ''}</div>
    <div class="card"><div class="card-h"><h2>Evidence records</h2><span class="s">${CASE.records.length} linked records</span></div><div class="list">${CASE.records.map((r) => `<div class="item"><span class="time" style="width:64px">${hms(r.t)}</span><span class="chip">${esc(r.kind)}</span><span class="grow small ellip">${esc(summary(r))}</span><span class="mono muted">${esc(r.hash.slice(0, 10))}</span></div>`).join('')}</div></div></div>`;
  const side = `<div class="side"><div class="banner ${ok ? 'ok' : 'bad'}">${ic(ok ? 'shield' : 'alert')}<span>${ok ? 'Integrity passed: the log chain, snapshot and clip are untouched.' : 'Integrity problem: ' + esc(CASE.problems.map((p) => p.problem).join(', ') || 'log chain broken')}</span></div>
    ${CASE.clip ? `<div class="card pad"><div class="section-t">Clip</div><div class="kv"><div><span>Frames</span><b>${CASE.clip.frames}</b></div><div><span>Length</span><b>${(CASE.clip.frames / CASE.clip.fps).toFixed(1)} s</b></div></div><p class="mono muted" style="margin-top:8px;overflow-wrap:anywhere">SHA-256 ${esc(CASE.clip.sha256)}</p></div>` : ''}
    <div class="card pad"><div class="section-t">Privacy</div><p class="small muted">Faces are blurred by default. Unmasking needs a reason, lasts 15 minutes, and is written to the evidence log with your name.</p></div>
    <div class="card pad"><div class="section-t">Timeline</div><ul class="tl">${(i.timeline || []).concat((i.escalation || []).map((x) => ({ t: x.t, what: x.text }))).sort((a, b) => a.t - b.t).map((x) => `<li><div class="w">${hms(x.t)}</div>${esc(x.what)}</li>`).join('')}</ul></div></div>`;
  return h + `<div class="split wide-side">${main}${side}</div>`;
};
async function addNote(id) { const v = $('noteIn').value.trim(); if (!v) return; const r = await post('/api/cases/' + id, { note: v }); if (r.error) return toast(r.error); ONROUTE.case(id); }
async function caseStatus(id, s) { const r = await post('/api/cases/' + id, { status: s }); toast(r.error || (s === 'closed' ? 'Case closed' : 'Case reopened')); ONROUTE.case(id); }
function unmaskDlg(id) {
  dialog(`<h2>Unmask faces</h2><p class="lead">Faces stay visible to you for 15 minutes. Your name and reason go into the evidence log.</p>
    <label class="field"><span>Reason</span><textarea name="reason" placeholder="Police asked to identify the person at the gate at 02:14" required></textarea></label><div class="err" id="dErr"></div>
    <div class="foot"><button type="button" class="btn" onclick="closeDialog()">Cancel</button><button class="btn primary" type="submit">Unmask</button></div>`,
  async (f) => { const r = await post(`/api/incident/${id}/unmask`, { reason: f.get('reason') }); if (r.error) return r.error; toast('Faces visible for 15 minutes (logged)'); players.forEach((p) => p.stop()); players.clear(); media.clear(); ONROUTE.case(id); });
}
function summary(r) {
  const d = r.data || {};
  if (r.kind === 'event') return `${d.cam ? d.cam + ': ' : ''}${eventText(d)}`;
  if (r.kind === 'decision') return `Alert #${d.incident} ${d.decision} by ${d.by}${d.telegram ? ' · ' + d.telegram : ''}`;
  if (r.kind === 'account') return `${cap(d.action || '')}${d.user ? ' · ' + d.user : ''}${d.guard ? ' · ' + d.guard : ''}${d.by ? ' (by ' + d.by + ')' : ''}`;
  if (r.kind === 'incident') return `Alert #${d.id} opened: ${d.title || ''}${d.snapshot_sha256 ? ' · snapshot hashed' : ''}`;
  if (r.kind === 'clip') return `Clip for #${d.incident}: ${d.frames} frames, hash ${String(d.sha256).slice(0, 12)}`;
  if (r.kind === 'escalation') return `#${d.incident} ${d.to ? d.to + (d.via ? ' via ' + d.via : '') + ': ' : ''}${d.result}`;
  if (r.kind === 'police') return `Police alert for #${d.incident} by ${d.confirmed_by} (${d.result})`;
  if (r.kind === 'unmask') return `Faces unmasked on #${d.incident} by ${d.by}: ${d.reason}`;
  if (r.kind === 'case') return `Case #${d.incident} ${d.action} by ${d.by}`;
  if (r.kind === 'config') return `Settings changed by ${d.by}: ${Object.entries(d).filter(([k]) => k !== 'by').map(([k, v]) => k + ' ' + v).join(', ')}`;
  if (r.kind === 'dispatch') return `${d.to} sent to #${d.incident}: ${d.text}`;
  if (r.kind === 'response') return `#${d.incident} ${d.stage === 'acknowledged' ? 'on the way' : d.stage === 'on_scene' ? 'on scene' : String(d.stage || d.action || '').replace(/_/g, ' ')}${d.by ? ' · ' + d.by : ''}`;
  if (r.kind === 'phone') return `${d.guard}'s phone ${d.linked ? 'linked' : 'turned off'}`;
  if (r.kind === 'expired') return `Photos and clips of ${d.incidents.length} old alert${d.incidents.length === 1 ? '' : 's'} deleted after ${d.days} days by ${d.by}`;
  return Object.entries(d).map(([k, v]) => `${cap(k.replace(/_/g, ' '))}: ${v && typeof v === 'object' ? JSON.stringify(v) : v}`).join(' · ');
}
PAGES.log = function () {
  let h = `<div class="top"><div><h1>Evidence log</h1><div class="sub">Every event, decision, clip and sign-in is chained by hash. Changing or deleting one breaks the chain.</div></div></div>` + caseTabs('log');
  if (!AUDIT) return h + '<div class="skeleton" style="height:320px"></div>';
  if (AUDIT.error) return h + `<div class="banner bad">${esc(AUDIT.error)}</div>`;
  const bad = !AUDIT.verify.ok || (AUDIT.file_problems || []).length;
  h += `<div class="banner ${bad ? 'bad' : 'ok'}" style="margin-bottom:var(--gap)">${ic(bad ? 'alert' : 'shield')}<span>${bad ? 'Integrity problem: the log, a snapshot or a clip was changed' + (AUDIT.verify.broken_at != null ? ' at record ' + AUDIT.verify.broken_at : '') : `Chain intact. ${AUDIT.total} records, none edited or removed.`}</span></div>`;
  const kinds = ['all', ...new Set(AUDIT.records.map((r) => r.kind))], recs = AUDIT.records.filter((r) => auditKind === 'all' || r.kind === auditKind);
  h += `<div class="seg" style="margin-bottom:12px">${kinds.map((k) => `<button class="${auditKind === k ? 'on' : ''}" onclick="auditKind='${esc(k)}';rerender()">${k === 'all' ? 'All' : esc(cap(k))}</button>`).join('')}</div>`;
  h += `<div class="tbl-wrap"><table class="tbl log"><thead><tr><th style="width:170px">Time</th><th style="width:110px">Kind</th><th>What happened</th><th style="width:120px">Hash</th></tr></thead><tbody>${recs.slice(0, auditShow).map((r) => `<tr><td class="tnum muted small">${dateTime(r.t)}:${String(new Date(r.t * 1000).getSeconds()).padStart(2, '0')}</td><td><span class="chip">${esc(r.kind)}</span></td><td>${esc(summary(r))}</td><td class="mono muted">${esc(r.hash.slice(0, 12))}</td></tr>`).join('') || '<tr><td colspan="4" class="muted">No records.</td></tr>'}</tbody></table></div>`;
  if (recs.length > auditShow) h += `<div style="text-align:center;margin-top:16px"><button class="btn" onclick="auditShow+=80;rerender()">Show more</button></div>`;
  return h;
};

/* ---------- Playbooks (UI5) ---------- */
let PBS = null, PBEDIT = null, DRY = null;
const PB_KINDS = [['robbery', 'Robbery or weapon'], ['duress', 'Silent duress'], ['suspicious', 'Suspicious activity'], ['camera_tamper', 'Camera tamper'], ['video_fake', 'Fake video'], ['camera_offline', 'Camera offline'], ['staff', 'Control-room staff'], ['drill', 'Response drill']];
const CH = [['telegram', 'Telegram'], ['sms', 'SMS'], ['call', 'Call']];
ONROUTE.playbooks = async () => { PBS = null; PBEDIT = null; DRY = null; const p = await api('/api/playbooks'); PBS = Array.isArray(p) ? p : []; PB = PBS; rerender(); };
PAGES.playbooks = function (id) {
  let h = `<div class="top"><div><h1>Playbooks</h1><div class="sub">For each kind of alert: how fast the guard must answer and arrive, what they should do, and who is alerted as backup once it is real.</div></div>
    <div class="acts">${can('playbooks') ? `<button class="btn primary" onclick="editPb()">${ic('plus')}New playbook</button>` : ''}</div></div>`;
  if (!PBS) return h + '<div class="skeleton" style="height:240px"></div>';
  if (PBEDIT) return h + pbEditor();
  return h + `<div class="cols" style="--min:340px">${PBS.map((p) => `<div class="card"><div class="card-h"><h2>${esc(p.name)}</h2>${can('playbooks') ? `<button class="btn small" onclick="editPb('${esc(p.id)}')">Edit</button>` : ''}</div>
    <div class="pad"><div class="row-flex" style="gap:6px;margin-bottom:12px">${(p.applies || []).map((k) => `<span class="chip">${esc((PB_KINDS.find((x) => x[0] === k) || [k, k])[1])}</span>`).join('')}</div>
    <div class="steps">${p.steps.map((s, n) => `<div class="step"><span class="n">${n + 1}</span><div class="grow"><b>${esc(s.who)}</b><div class="small muted">${esc(s.channels.join(' then '))} · waits ${s.ack_seconds} s for "I have it"</div></div></div>`).join('')}</div>
    <p class="small muted" style="margin-top:10px">${p.police && p.police.after_confirm ? 'Police: offered after confirming, never automatic.' : 'Police: not part of this plan.'}</p>
    <div class="section-t" style="margin-top:14px">Guard on site</div><p class="small muted">Answer within <b>${p.ack_s || '—'} s</b> or the next guard is sent · reach the place within <b>${p.ack_s ? p.scene_s : '—'} s</b></p>
    ${(p.actions || []).length ? `<ul class="small" style="margin:8px 0 0;padding-left:18px;color:var(--ink2);line-height:1.7">${p.actions.map((a) => `<li>${esc(a)}</li>`).join('')}</ul>` : ''}</div></div>`).join('')}</div>`;
};
function editPb(id) { const p = PBS.find((x) => x.id === id); PBEDIT = JSON.parse(JSON.stringify(p || { name: 'New playbook', applies: ['suspicious'], steps: [{ who: '', channels: ['telegram', 'call'], ack_seconds: 30 }], police: { after_confirm: true, automatic: false } })); DRY = null; rerender(); }
function pbEditor() {
  const p = PBEDIT, names = [...new Set(GUARDS.map((g) => g.name))];
  return `<div class="split"><div class="card pad"><label class="field"><span>Name</span><input value="${esc(p.name)}" oninput="PBEDIT.name=this.value"></label>
    <fieldset class="field" style="border:0;padding:0;margin-inline:0"><legend>Used for</legend><div class="checks">${PB_KINDS.map(([k, l]) => `<label><input type="checkbox" ${p.applies.includes(k) ? 'checked' : ''} onchange="pbApplies('${k}',this.checked)">${l}</label>`).join('')}</div></fieldset>
    <div class="section-t" style="margin-top:8px">Steps, in order</div><datalist id="whoL">${names.map((n) => `<option>${esc(n)}</option>`).join('')}<option>Shift supervisor</option><option>Security manager</option></datalist>
    <div class="steps">${p.steps.map((s, n) => `<div class="step" style="flex-wrap:wrap"><span class="n">${n + 1}</span><input style="flex:1 1 180px" list="whoL" value="${esc(s.who)}" placeholder="Who" oninput="PBEDIT.steps[${n}].who=this.value">
      <div class="checks">${CH.map(([k, l]) => `<label><input type="checkbox" ${s.channels.includes(k) ? 'checked' : ''} onchange="pbCh(${n},'${k}',this.checked)">${l}</label>`).join('')}</div>
      <label class="row-flex small" style="gap:6px">Wait <input type="number" min="5" max="600" value="${s.ack_seconds}" style="width:80px;height:32px" oninput="PBEDIT.steps[${n}].ack_seconds=+this.value"> s</label>
      <button class="btn small danger" onclick="PBEDIT.steps.splice(${n},1);rerender()" aria-label="Remove step">${ic('x')}</button></div>`).join('')}</div>
    <button class="btn small" style="margin-top:10px" onclick="PBEDIT.steps.push({who:'',channels:['telegram','call'],ack_seconds:30});rerender()">${ic('plus')}Add step</button>
    <div class="section-t" style="margin-top:18px">Guard on site</div><div class="pair"><label class="field"><span>Seconds to answer before the next guard is sent</span><input type="number" min="10" max="1800" value="${p.ack_s || 60}" oninput="PBEDIT.ack_s=+this.value"></label><label class="field"><span>Seconds to reach the place</span><input type="number" min="30" max="3600" value="${p.scene_s || 180}" oninput="PBEDIT.scene_s=+this.value"></label></div>
    <label class="field"><span>What the guard should do (one per line)</span><textarea rows="4" oninput="PBEDIT.actions=this.value.split('\n')">${esc((p.actions || []).join('\n'))}</textarea></label>
    <div class="checks" style="margin-top:16px"><label><input type="checkbox" ${p.police.after_confirm ? 'checked' : ''} onchange="PBEDIT.police.after_confirm=this.checked">Offer "Alert the police" after a person confirms</label><label><input type="checkbox" ${p.police.automatic ? 'checked' : ''} onchange="PBEDIT.police.automatic=this.checked">Call the police automatically</label></div>
    <div class="row-flex" style="margin-top:18px"><button class="btn" onclick="pbDry()">${ic('play')}Dry run</button><span class="grow"></span><button class="btn" onclick="PBEDIT=null;rerender()">Cancel</button><button class="btn primary" onclick="pbSave()">Save</button></div></div>
    <div class="side"><div class="card pad"><div class="section-t">Safety checks on save</div><ul class="small" style="margin:0;padding-left:18px;color:var(--ink2);line-height:1.8"><li>Every step needs a second channel to fall back on</li><li>The police are never called automatically</li><li>The plan needs at least one step</li></ul></div>
    ${DRY ? `<div class="card pad"><div class="section-t">Dry run (nobody is contacted)</div>${DRY.problems.length ? `<div class="banner bad" style="margin-bottom:10px">${ic('alert')}<span>${esc(DRY.problems.join('; '))}</span></div>` : '<div class="banner ok" style="margin-bottom:10px">' + ic('check') + '<span>Safe to save</span></div>'}<ol class="small" style="margin:0;padding-left:18px;line-height:1.8">${DRY.steps.map((s) => `<li>${esc(s)}</li>`).join('')}</ol></div>` : ''}</div></div>`;
}
function pbApplies(k, on) { PBEDIT.applies = on ? [...new Set([...PBEDIT.applies, k])] : PBEDIT.applies.filter((x) => x !== k); }
function pbCh(n, k, on) { const s = PBEDIT.steps[n]; s.channels = on ? [...new Set([...s.channels, k])] : s.channels.filter((x) => x !== k); }
async function pbDry() { DRY = await postJSON('/api/playbooks/dryrun', PBEDIT); rerender(); }
async function pbSave() { const r = await postJSON('/api/playbooks', PBEDIT); if (r.error) { DRY = { problems: r.problems || [r.error], steps: [] }; rerender(); return toast('Not saved: fix the safety problems'); } toast('Playbook saved'); ONROUTE.playbooks(); }


/* ---------- Response report: how fast guards answered and arrived, real vs normal ---------- */
let RESP = null, respDays = 7, respT = null;
ONROUTE.response = () => { RESP = null; const load = async () => { if (parts()[0] !== 'response') return; const r = await api('/api/responses?days=' + respDays); if (r.metrics) { RESP = r; rerender(); } clearTimeout(respT); respT = setTimeout(load, 5000); }; load(); };
PAGES.response = function () {
  let h = `<div class="top"><div><h1>Alerts</h1><div class="sub">Every alert sends a guard automatically. Here you see how fast they came and whether each alert was real or normal.</div></div>
    <div class="acts"><div class="seg" role="group" aria-label="Period">${[[1, 'Today'], [7, '7 days'], [30, '30 days']].map(([d, l]) => `<button class="${respDays === d ? 'on' : ''}" onclick="respDays=${d};ONROUTE.response()">${l}</button>`).join('')}</div>${can('dispatch') ? `<a class="btn" href="#sim">${ic('lab')}Run a drill</a>` : ''}</div></div>`;
  if (!RESP) return h + '<div class="skeleton" style="height:260px"></div>';
  const m = RESP.metrics, t = (x) => (x == null ? '—' : mmss(x));
  h += `<div class="stats" style="margin-bottom:var(--gap)">
    <div class="stat"><div class="l">Alerts handled</div><div class="n">${m.total}</div><div class="s">${m.open} still open${m.drills ? ` · ${plural(m.drills, 'drill')}` : ''}</div></div>
    <div class="stat"><div class="l">Real incidents</div><div class="n" style="color:var(--bad)">${m.real}</div><div class="s">${m.false} normal activity${m.decided ? ` · ${Math.round(100 * m.false / m.decided)}% false alarms` : ''}</div></div>
    <div class="stat"><div class="l">Guard sent after</div><div class="n">${t(m.avg_dispatch)}</div><div class="s">from detection (automatic)</div></div>
    <div class="stat"><div class="l">Guard answered in</div><div class="n">${t(m.avg_ack)}</div><div class="s">average</div></div>
    <div class="stat"><div class="l">Reached the scene in</div><div class="n">${t(m.avg_scene)}</div><div class="s">${m.on_time_pct == null ? 'no arrivals yet' : m.on_time_pct + '% within the limit'}</div></div>
    <div class="stat"><div class="l">Closed in</div><div class="n">${t(m.avg_close)}</div><div class="s">detection to closed</div></div></div>`;
  const maxR = Math.max(1, ...m.reasons.map((x) => x[1]));
  const side = `<div class="side">
    <div class="card pad"><div class="section-t">Why alarms were normal</div>${m.reasons.length ? `<div class="stack" style="gap:12px">${m.reasons.map(([k, n]) => `<div class="hbar"><span>${esc(k)}</span><b class="tnum" style="text-align:right">${n}</b><div class="b"><i style="width:${100 * n / maxR}%"></i></div></div>`).join('')}</div><p class="small muted" style="margin-top:12px">If one camera keeps giving the same reason, change its zones or limits.</p>` : '<p class="small muted">No false alarms in this period.</p>'}</div>
    <div class="card"><div class="card-h"><h2>Guards</h2></div>${m.guards.length ? `<div class="tbl-wrap" style="border:0;box-shadow:none"><table class="tbl tight c4"><thead><tr><th>Guard</th><th>Sent</th><th>Answer</th><th>To scene</th><th>Missed</th></tr></thead><tbody>${m.guards.map((g) => `<tr><td><b>${esc(g.name)}</b></td><td class="tnum">${g.sent}</td><td class="tnum">${t(g.avg_ack)}</td><td class="tnum">${t(g.avg_scene)}</td><td class="tnum" style="color:${g.missed ? 'var(--bad)' : 'inherit'}">${g.missed}</td></tr>`).join('')}</tbody></table></div>` : '<p class="pad small muted">No guard has been sent yet.</p>'}</div></div>`;
  const rel = (r, k, from) => (r.t[k] && r.t[from] ? `<span class="tnum">${mmss(r.t[k] - r.t[from])}</span>` : '<span class="muted">—</span>');
  const rows = RESP.incidents.map((i) => { const r = i.response, v = verdictOf(i); return `<tr onclick="location.hash='#incident/${i.id}'" style="cursor:pointer"><td class="tnum">${dateTime(i.t)}</td><td class="lead" style="min-width:120px"><b>${esc(i.title)}</b>${i.drill ? ' <span class="chip info">Drill</span>' : ''}<div style="margin-top:6px;max-width:220px">${track(i, true)}</div></td><td>${r.guard ? esc(r.guard.name) : '<span class="muted">none</span>'}</td>
    <td>${rel(r, 'acknowledged', 'dispatched')}</td><td>${rel(r, 'on_scene', 'dispatched')}</td><td>${v ? `<span class="chip ${v[1]}">${v[0]}</span>` : '<span class="chip warn">Open</span>'}${r.verdict && !r.verdict.real ? `<div class="small muted">${esc(r.verdict.reason)}</div>` : ''}</td><td>${r.closed ? `<span class="small">${esc(r.closed.action)}</span><div class="small muted">${mmss(r.t.closed - r.t.detected)}</div>` : r.overdue ? `<span class="chip bad">${lateText(r)}</span>` : '<span class="muted small">open</span>'}</td></tr>`; }).join('');
  return h + `<div class="split"><div class="tbl-wrap">${rows ? `<table class="tbl c3"><thead><tr><th>When</th><th>What</th><th>Guard</th><th>Answered</th><th>On scene</th><th>Verdict</th><th>Closed</th></tr></thead><tbody>${rows}</tbody></table>` : emptyState('siren', 'No alerts in this period', 'When the system raises an alert, the nearest guard is sent and the times appear here. Run a drill to try it.')}</div>${side}</div>`;
};

/* ---------- Setup (UI4) ---------- */
let SITE = null, USERS = null, KEEP = null, KLINK = '';
ONROUTE.setup = async (tab) => {
  SITE = null; USERS = null; READY = null;
  const [s, u] = await Promise.all([api('/api/site'), can('users') ? api('/api/users') : Promise.resolve([])]);
  if (can('settings')) await loadKeep();
  SITE = s; USERS = Array.isArray(u) ? u : []; rerender();
};
const SETUP_TABS = [['golive', 'Get started', 'view'], ['cameras', 'Cameras', 'view'], ['people', 'People', 'view'], ['site', 'Site and alerts', 'view'], ['advanced', 'More', 'view']];
PAGES.setup = function (tab) {
  const tabs = SETUP_TABS.filter((t) => can(t[2])); tab = tabs.find((t) => t[0] === tab) ? tab : 'golive';
  const adminV = viewMode() === 'admin';
  const TT = { golive: ['Go-live check', 'Check this list until everything is ticked. Then the system is ready to protect your place.'], cameras: ['Cameras', 'Add each camera, then draw its zones so the system knows what to watch for.'], people: [solo() ? 'Your guard' : 'People', solo() ? 'The guard who gets every alert on their phone.' : 'The guards who respond, which cameras they cover, and who can sign in.'], site: ['Settings', 'Your place, how alerts are sent, and Telegram.'], advanced: ['Roles and tools', 'What each role can do, and extra tools.'] }[tab] || ['Setup', ''];
  let h = `<div class="top"><div><h1>${TT[0]}</h1><div class="sub">${TT[1]}</div></div><div class="acts">${tab === 'golive' && isAdmin() ? `<a class="btn primary" href="#live">${ic('live')}Open the console</a>` : tab === 'cameras' && can('cameras') ? `<button class="btn primary" onclick="addCamera()">${ic('plus')}Add camera</button>` : tab === 'people' && can('users') ? `<button class="btn" onclick="addAccount()">${ic('plus')}Add sign-in account</button><button class="btn primary" onclick="editGuard()">${ic('plus')}Add guard</button>` : ''}</div></div>`;
  if (false) h += `<nav class="tabs">${tabs.map(([k, l]) => `<a href="#setup/${k}" class="${tab === k ? 'on' : ''}">${l}</a>`).join('')}</nav>`;
  if (!SITE) return h + '<div class="skeleton" style="height:260px"></div>';
  return h + ({ golive: setupGolive, cameras: setupCams, people: setupPeopleAll, site: setupSiteAll, advanced: setupMore }[tab])();
};
let READY = null;
function setupGolive() {
  if (!READY) { api('/api/readiness').then((r) => { READY = r; rerender(); }); return '<div class="skeleton" style="height:260px"></div>'; }
  const r = READY, pct = Math.round(100 * r.done / r.total);
  return `<div class="split"><div class="card pad"><div class="row-flex" style="margin-bottom:6px"><h2 style="font-size:17px;font-weight:800;flex:1">${r.ready ? 'Ready to go live' : `${r.missing} thing${r.missing === 1 ? '' : 's'} left before going live`}</h2><span class="chip ${r.ready ? 'ok' : 'warn'}">${r.done} of ${r.total} done</span></div>
    <div class="pmeter" style="margin-bottom:10px"><i style="width:${pct}%;background:var(--ok,#1a9a5b)"></i></div><div class="list golive" style="border:1px solid var(--line);border-radius:10px">${r.items.map((i) => `<${i.fix ? `a href="${i.fix}"` : 'div'} class="item">${ic(i.ok ? 'check' : 'alert')}<span class="grow"><span class="t">${esc(i.title)}</span><br><span class="s">${i.ok ? (i.level === 'want' ? 'Good' : 'Done') : esc(i.detail) + (i.level === 'want' ? ' (recommended)' : '')}</span></span>${i.ok ? '' : `<span class="chip ${i.level === 'want' ? '' : 'warn'}">${i.level === 'want' ? 'Recommended' : 'Needed'}</span>`}</${i.fix ? 'a' : 'div'}>`).join('')}</div>
    <div class="row-flex" style="margin-top:12px"><button class="btn small" onclick="READY=null;rerender()">Check again</button></div></div>
    <div class="side"><div class="card pad"><div class="section-t">Move or back up this setup</div><p class="small muted" style="margin-bottom:10px">One file holds the cameras, zones, guards and limits. It has no video and no passwords. Use it to set up a second laptop or to restore after a problem.</p>
      <div class="row-flex" style="gap:8px;flex-wrap:wrap">${can('settings') ? `<a class="btn small" href="/api/config/export" download>Download setup</a><label class="btn small" style="cursor:pointer">Restore from file<input type="file" accept=".json" class="hide" onchange="importSetup(this.files[0])"></label>` : ''}</div></div>
      <div class="card pad" style="margin-top:12px"><div class="section-t">On the day the cameras arrive</div><ol class="small" style="margin:0;padding-left:18px;color:var(--ink2);line-height:1.9"><li>Open the Cameras app, then Manage and zones, then Add camera.</li><li>Pick the brand, type the camera IP, user name and password.</li><li>Press Test connection and check the picture.</li><li>Add it, then Edit zones: draw the gate line, restricted and after-hours areas.</li><li>Add the guards, then come back here until everything is ticked.</li></ol></div></div></div>`;
}
async function importSetup(file) {
  if (!file) return; let j; try { j = JSON.parse(await file.text()); } catch (e) { return toast('That file could not be read'); }
  const r = await postJSON('/api/config/import', j); if (r.error) return toast(r.error);
  toast(`Setup restored. ${r.cameras_added} camera${r.cameras_added === 1 ? '' : 's'} added.${r.need_password ? ' Open each camera and use Change address to type its password.' : ''}`); SITE = null; READY = null; await refreshState(); location.reload();
}
const sec = (t, sub) => `<div style="margin:26px 0 10px"><h2 style="font-size:17px;font-weight:800">${t}</h2>${sub ? `<div class="small muted">${sub}</div>` : ''}</div>`;
function setupPeopleAll() {
  const on = GUARDS.filter((g) => (g.status || 'On shift') === 'On shift').length, covered = new Set(GUARDS.flatMap((g) => g.cams || [])).size;
  return statStrip([['On shift', on, `of ${GUARDS.length} guards`, '#4ADE80', 'people'], ['Cameras covered', `${covered} of ${S.cams.length}`, covered < S.cams.length ? 'some have no guard' : 'every camera has a guard', covered < S.cams.length ? '#F5A631' : '#4ADE80', 'cam'], ['Sign-in accounts', USERS ? USERS.length : '…', 'people who can open the app', '#5AA9FF', 'user'], ['Phones linked', GUARDS.filter((g) => g.username).length, 'guards with the phone app', '#B18CFF', 'phone']]) + sec(solo() ? 'Guard' : 'Guards', solo() ? 'Every alert goes to this guard.' : 'The people who get sent when something happens. Each guard covers some cameras.').replace('margin:26px 0 10px', 'margin:4px 0 10px') + setupPeople() +
    (can('users') ? sec('Sign-in accounts', 'Who can open this app. Give each guard an account so they can use the phone app.') + setupAccounts() : '');
}
function setupSiteAll() {
  return setupSite() + (can('settings') ? sec('Alerts to a phone (Telegram)', 'Rings the guard\u2019s own phone, even when it is locked. Free, and needs internet on this computer.') + setupAlerts() + sec('Running and privacy', 'Know when the system stops, and do not keep videos longer than you need.') + upkeepCards() : '');
}
function setupMore() {
  const t = [['staff', 'desk', 'Staff Watch', 'See whether the control-room operators are awake and at their desks.', staffRelevant()], ['cases', 'folder', 'Cases and evidence', 'Confirmed incidents, saved clips and the tamper-proof log.', can('audit')], ['health', 'pulse', 'Camera health', 'Uptime and lens condition of each camera over the last week.', true], ['playbooks', 'flow', 'Playbooks', 'Who is alerted, in what order, for each kind of alert.', !solo()], ['sim', 'lab', 'Practice drills', 'Run a fake alert and watch the guard respond.', true], ['check', 'scan', 'Check a photo or video', 'Find out if a file was edited or faked.', can('check')]].filter((x) => x[4]);
  return `<div class="cols" style="--min:260px">${t.map(([k, i, n, d]) => `<a class="card pad" href="#${k}" style="display:block"><div class="row-flex" style="margin-bottom:6px">${ic(i)}<b>${n}</b></div><div class="small muted">${d}</div></a>`).join('')}</div>${solo() ? '' : sec('What each role can do') + setupRoles()}`;
}
function setupSite() {
  const s = SITE, ed = can('settings') ? '' : 'disabled';
  const num = (grp, k, label) => `<label class="field"><span>${label}</span><input type="number" min="1" ${ed} value="${s[grp][k]}" data-g="${grp}" data-k="${k}"></label>`;
  return `<form class="split" onsubmit="saveSite();return false"><div class="stack"><div class="card pad"><label class="field"><span>Site name</span><input id="siteN" ${ed} value="${esc(s.site)}"></label>
    <fieldset class="field" style="border:0;padding:0;margin-inline:0"><legend>What this site is</legend><div class="cols" style="--min:200px">${Object.entries(s.profiles).map(([k, p]) => `<label class="profile-card"><span class="row-flex"><input type="radio" name="prof" value="${k}" ${s.profile === k ? 'checked' : ''} ${ed}><b>${esc(p.label)}</b></span><span class="small muted">${esc(p.text)}</span></label>`).join('')}</div><span class="hint">The profile sets the starting limits below. Change any of them for your site.</span></fieldset>
    <label class="checks" style="margin:4px 0 14px"><label><input type="checkbox" id="autoD" ${s.auto_dispatch !== false ? 'checked' : ''} ${ed}>Send the nearest guard automatically the moment an alert is raised</label></label>
    <label class="field"><span>Duty officer phone</span><input id="dutyP" ${ed} value="${esc(s.duty_phone)}" placeholder="+92 300 1234567"><span class="hint">The owner page calls this number.</span></label></div>
    <details class="card pad"><summary style="cursor:pointer;font-weight:700">Fine-tune the limits (optional, the defaults are fine)</summary><div class="section-t" style="margin-top:12px">Staff Watch limits (seconds)</div><div class="cols" style="--min:160px">${num('staff', 'sleep_s', 'Eyes closed or head down')}${num('staff', 'away_s', 'Away from desk')}${num('staff', 'phone_s', 'Phone in hand')}${num('staff', 'look_s', 'Not facing screens')}${num('staff', 'grace_s', 'Time to answer a nudge')}</div>
    <div class="section-t" style="margin-top:14px">Suspicious activity limits (seconds)</div><div class="cols" style="--min:160px">${num('scene', 'loiter_s', 'Loitering')}${num('scene', 'unattended_s', 'Unattended bag')}</div></details>
    ${can('settings') ? '<div><button class="btn primary">Save site settings</button></div>' : ''}</div>
    <div class="side"><div class="card pad"><div class="section-t">Phone pages</div><p class="small muted" style="margin-bottom:10px">Open these on a phone and add them to the home screen.</p><div class="list" style="border:1px solid var(--line);border-radius:10px"><a class="item" href="${SRC.page('staff')}" target="_blank">${ic('siren')}<span class="grow"><span class="t">Guard app</span><br><span class="s">Guards sign in with a guard account: alert, on my way, on scene, real or normal, silent duress</span></span></a><a class="item" href="${SRC.page('owner')}" target="_blank">${ic('user')}<span class="grow"><span class="t">Duty officer view</span><br><span class="s">Status at a glance, open alerts, one-tap call</span></span></a></div></div></div></form>`;
}
async function saveSite() {
  const body = { auto_dispatch: $('autoD').checked, site: $('siteN').value, duty_phone: $('dutyP').value, profile: (document.querySelector('input[name=prof]:checked') || {}).value, staff: {}, scene: {} };
  document.querySelectorAll('[data-g]').forEach((i) => { body[i.dataset.g][i.dataset.k] = i.value; });
  const r = await postJSON('/api/site', body); if (r.error) return toast(r.error); SITE = r; toast('Site settings saved'); await refreshState(); rerender();
}
let PIN_CAM = '';
function mapEditor() {
  const m = S.map || {}, ed = can('settings');
  const opts = S.cams.map((c) => `<option value="${esc(c.id)}" ${PIN_CAM === c.id ? 'selected' : ''}>${esc(c.name)}${(m.pins || {})[c.id] ? '' : ' (not placed)'}</option>`).join('');
  return `<div class="card pad" style="margin-top:var(--gap)"><div class="row-flex" style="margin-bottom:10px;flex-wrap:wrap;gap:8px"><div class="grow"><h2 style="font-size:17px;font-weight:800">Site map</h2><div class="small muted">Upload a floor plan or a photo of the site, then place each camera on it. Alerts light up on this map in the console.</div></div>
    ${ed ? `<label class="btn small" style="cursor:pointer">${ic('upload')}${m.v ? 'Replace picture' : 'Upload a picture'}<input type="file" accept="image/*" class="hide" onchange="uploadMap(this.files[0])"></label>` : ''}</div>
    ${m.v ? `${ed && S.cams.length ? `<div class="row-flex" style="gap:8px;margin-bottom:10px"><span class="small">Place:</span><select style="width:auto;min-width:220px" onchange="PIN_CAM=this.value">${'<option value="">Choose a camera</option>' + opts}</select><span class="small muted">then tap the map where it is.</span></div>` : ''}
      <div style="max-width:900px">${siteMap(PIN_CAM, false).replace('class="smap', `onclick="placePin(event)" class="smap${ed ? ' edit' : ''}`)}</div>` : `<div class="mapph" style="border:1px dashed var(--line2);border-radius:12px">${ic('map')}<span>No picture yet. A simple drawing of the building, or a screenshot from Google Maps, is enough.</span></div>`}</div>`;
}
async function uploadMap(file) { if (!file) return; const r = await api('/api/map', { method: 'POST', body: fd({ file }) }); if (r.error) return toast(r.error); toast('Site map saved. Now place the cameras on it.'); await refreshState(); rerender(); }
async function placePin(e) {
  if (!PIN_CAM || !can('settings')) { if (can('settings')) toast('Choose a camera first, then click on the map'); return; }
  e.preventDefault(); const b = e.currentTarget.getBoundingClientRect();
  const pins = { ...(S.map.pins || {}), [PIN_CAM]: [(e.clientX - b.left) / b.width, (e.clientY - b.top) / b.height] };
  const r = await postJSON('/api/map/pins', { pins }); if (r.error) return toast(r.error);
  S.map.pins = r.pins; const n = S.cams.find((c) => !r.pins[c.id]); PIN_CAM = n ? n.id : ''; rerender();
}
function setupCams() {
  return camStats() + camCards() + mapEditor();
}
/* camera cards: the picture first, with its state, zones and who covers it; click to draw zones */
function camCards() {
  if (!S.cams.length) return setupCamsTable();
  const hot = new Set(consoleList().map((i) => i.cam));
  return `<div class="ccards">${S.cams.map((c) => { const [t, cls] = camState(c), bad = c.state === 'offline' || c.state === 'tamper', zn = (c.zones || []).length + (c.lines || []).length, g = guardsFor(c.name);
    return `<a class="ccard${bad ? ' bad' : ''}${hot.has(c.id) ? ' hot' : ''}" href="${can('cameras') ? '#zones/' + esc(c.id) : '#camera/' + esc(c.id)}">${vid(c.id)}
      <span class="tl ${bad ? 'b' : ''}"><i></i>${bad ? esc(t).toUpperCase() : c.state === 'connecting' ? (/learning/i.test(c.text || '') ? 'LEARNING' : 'CONNECTING') : 'LIVE'}</span><span class="tr">${c.role === 'desk' ? 'Desk watch' : zn ? plural(zn, 'zone') : 'No zones yet'}</span>
      <span class="bt"><b class="ellip">${esc(c.name)}</b><small class="ellip">${c.role === 'desk' ? esc(c.operator || 'Desk') : g.length ? 'Covered by ' + esc(g.map((x) => x.name).join(', ')) : 'No guard covers this camera'} · <span class="${cls === 'ok' ? '' : 'w'}">${esc(t)}</span></small></span></a>`; }).join('')}</div>
    <div class="row-flex" style="margin:4px 0 6px"><span class="small muted">Choose a camera to draw its zones. <a href="javascript:void 0" onclick="CAMTBL=!CAMTBL;rerender()">${CAMTBL ? 'Hide' : 'Show'} the detail table</a></span></div>${CAMTBL ? setupCamsTable() : ''}`;
}
let CAMTBL = false;
function setupCamsTable() {
  if (!S.cams.length) return `<div class="card">${emptyState('cam', 'No cameras yet', 'Add scene cameras for gates, corridors and streets, and desk cameras for Staff Watch.', can('cameras') ? `<button class="btn primary" onclick="addCamera()">${ic('plus')}Add a camera</button>` : '')}</div>`;
  const ZT = { restricted: 'Restricted', curfew: 'After hours', loiter: 'Loitering', entry: 'Entry', desk: 'Desk area' };
  return `<div class="tbl-wrap"><table class="tbl"><thead><tr><th>Camera</th><th>Kind</th><th>Zones and lines</th><th>Key areas</th><th>Status</th><th></th></tr></thead><tbody>${S.cams.map((c) => { const [t, cls] = camState(c); return `<tr><td><a href="#camera/${esc(c.id)}"><b>${esc(c.name)}</b></a><div class="small muted ellip" style="max-width:280px">${esc(c.source)}</div></td><td>${c.role === 'desk' ? `<span class="chip info">${ic('desk')}Desk · ${esc(c.operator || 'no operator')}</span>` : '<span class="chip">Scene</span>'}</td>
    <td>${(c.zones || []).length + (c.lines || []).length ? (c.zones || []).map((z) => `<span class="chip" style="margin:2px">${esc(ZT[z.type] || z.type)}: ${esc(z.name)}</span>`).join('') + (c.lines || []).map((l) => `<span class="chip" style="margin:2px">Wall: ${esc(l.name)}</span>`).join('') : '<span class="muted small">None</span>'}</td><td class="tnum">${(c.key_areas || []).length}</td><td><span class="chip ${cls}"><span class="d"></span>${esc(t)}</span></td>
    <td>${can('cameras') ? `<a class="btn small" href="#zones/${esc(c.id)}">${ic('map')}Edit zones</a>` : ''}</td></tr>`; }).join('')}</tbody></table></div>`;
}
function setupPeople() {
  if (!GUARDS.length) return `<div class="card">${emptyState('people', 'No guards yet', 'Add the people who protect this site and the cameras they cover. Their alerts and activity gather on their profile, and playbooks can alert them in order.', can('users') ? `<button class="btn primary" onclick="editGuard()">${ic('plus')}Add the first guard</button>` : '')}</div>`;
  return `<div class="tbl-wrap"><table class="tbl"><thead><tr><th>Name</th><th>Area</th><th>Shift</th><th>Status</th><th>Cameras</th></tr></thead><tbody>
  ${GUARDS.map((g) => `<tr class="click" onclick="location.hash='#person/${g.id}'"><td><div class="row-flex">${avatar(g.name)}<span><b>${esc(g.name)}</b><br><span class="small muted">${esc(g.title || '')}</span></span></div></td><td>${esc(g.zone || '—')}</td><td class="tnum">${esc(g.shift || '—')}</td><td><span class="chip ${gStatus(g.status)}"><span class="d"></span>${esc(g.status || 'Unknown')}</span></td><td class="tnum">${(g.cams || []).length}</td></tr>`).join('')}</tbody></table></div>`;
}
function setupAccounts() {
  if (!USERS) return '<div class="skeleton" style="height:200px"></div>';
  const opts = (r) => Object.entries(ROLES).filter(([k]) => !solo() || k === 'admin' || k === 'guard' || k === r).map(([k, v]) => `<option value="${k}" ${k === r ? 'selected' : ''}>${esc(v)}</option>`).join('');
  return `<div class="tbl-wrap"><table class="tbl"><thead><tr><th>Person</th><th>Role</th><th>Last sign-in</th><th>Status</th><th></th></tr></thead><tbody>
    ${USERS.map((u) => `<tr><td><div class="row-flex">${avatar(u.full_name)}<span><b>${esc(u.full_name)}</b><br><span class="small muted">${esc(u.username)}${u.id === ME.id ? ' · you' : ''}</span></span></div></td>
      <td><select aria-label="Role of ${esc(u.full_name)}" onchange="setUser(${u.id},{role:this.value})">${opts(u.role)}</select></td><td class="muted small">${u.last_login ? ago(u.last_login) : 'Never'}</td>
      <td>${u.active ? '<span class="chip ok">Active</span>' : '<span class="chip">Disabled</span>'}</td>
      <td><div class="row-flex" style="justify-content:flex-end;gap:6px"><button class="btn small" onclick="setUser(${u.id},{active:'${u.active ? 0 : 1}'})">${u.active ? 'Disable' : 'Enable'}</button><button class="btn small" onclick="resetPw(${u.id})">Reset password</button>${u.id !== ME.id ? `<button class="btn small danger" onclick="deleteUser(${u.id})">Delete</button>` : ''}</div></td></tr>`).join('')}</tbody></table></div>`;
}
function upkeepCards() {
  const k = KEEP; if (!k) return '';
  const watch = `<div class="card pad"><div class="row-flex" style="margin-bottom:6px"><h2 style="font-size:17px;font-weight:800;flex:1">Warn me if CamGuard stops</h2><span class="chip ${k.watch ? (k.watch_ok ? 'ok' : 'bad') : ''}"><span class="d"></span>${k.watch ? (k.watch_ok ? 'Watching' : 'Not reaching it') : 'Not set up'}</span></div>
    <p class="muted" style="margin-bottom:14px">A computer that is off cannot send a warning. So CamGuard calls a free outside service every minute, and that service warns you when the calls stop.</p>${k.watch && !k.watch_ok ? `<div class="banner bad" style="margin-bottom:14px">${esc(k.watch_error || 'Checking...')}</div>` : ''}
    ${k.watch ? '<button class="btn danger" type="button" onclick="setWatch(1)">Turn off</button>' : `<form onsubmit="setWatch();return false"><label class="field"><span>Ping address</span><input id="wurl" autocomplete="off" placeholder="https://hc-ping.com/..."></label><button class="btn primary" type="submit">Test and save</button></form>
    <ol class="small" style="margin:14px 0 0;padding-left:18px;color:var(--ink2);line-height:1.9"><li>Make a free account at healthchecks.io.</li><li>Add a check. Set the period to 1 minute and the grace time to 5 minutes.</li><li>Choose how it should reach you, for example by email.</li><li>Copy its ping address and paste it here.</li></ol>`}
    ${k.bot ? `<div class="row-flex" style="margin-top:16px;border-top:1px solid var(--line);padding-top:14px"><span class="grow small">${k.phone ? 'Your Telegram is told how long CamGuard was off when it starts again.' : 'Also tell my Telegram how long it was off when it starts again.'}</span>${k.phone ? '<button class="btn small" type="button" onclick="ownerPhone(1)">Turn off</button>' : KLINK ? `<a class="btn small primary" href="${esc(KLINK)}" target="_blank" rel="noopener">Open Telegram</a>` : '<button class="btn small" type="button" onclick="ownerPhone()">Turn on</button>'}</div>` : ''}</div>`;
  const keep = `<form class="card pad" onsubmit="saveKeep();return false"><h2 style="font-size:17px;font-weight:800;margin-bottom:6px">Delete old videos</h2><p class="muted" style="margin-bottom:14px">Photos and clips of alerts older than this are deleted for good. Anything in a case is kept, and so is the written record of every alert.</p>
    <label class="field"><span>Keep for how many days</span><input id="kdays" type="number" min="0" max="3650" value="${k.keep_days || ''}" placeholder="Keep everything"><span class="hint">30 is common. Leave empty to keep everything. ${k.with_media} alert${k.with_media === 1 ? ' has' : 's have'} a photo or clip now.</span></label><button class="btn primary" type="submit">Save</button></form>`;
  return `<div class="cols" style="--min:340px">${watch}${keep}</div>`;
}
async function loadKeep() { const k = await api('/api/upkeep'); KEEP = k && !k.error ? k : null; if (KEEP && KEEP.phone) KLINK = ''; }
async function setWatch(off) { const r = await post('/api/upkeep/watch', off ? { off: 1 } : { url: $('wurl').value }); if (r.error) return toast(r.error); toast(off ? 'Turned off' : 'It works. CamGuard now calls it every minute.'); await loadKeep(); rerender(); }
async function ownerPhone(off) {
  const r = await post('/api/upkeep/phone', off ? { off: 1 } : {}); if (r.error) return toast(r.error); KLINK = r.link || ''; await loadKeep(); rerender();
  for (let n = 0; KLINK && n < 60; n++) { await new Promise((d) => setTimeout(d, 3000)); await loadKeep(); if (KEEP && KEEP.phone) { toast('This phone is linked'); rerender(); } }
}
async function saveKeep() {
  const days = parseInt($('kdays').value, 10) || 0, c = await api('/api/upkeep?days=' + days);
  const save = async () => { const r = await postJSON('/api/site', { keep_days: days }); if (r.error) return toast(r.error); SITE = r; await loadKeep(); toast(days ? `Saved. Videos are kept for ${days} day${days === 1 ? '' : 's'}.` : 'Saved. Nothing is deleted.'); rerender(); };
  if (!days || !c.would_delete) return save();
  dialog(`<h2>Delete old videos?</h2><p class="lead">The photos and clips of ${c.would_delete} alert${c.would_delete === 1 ? '' : 's'} are older than ${days} day${days === 1 ? '' : 's'}. They will be deleted now and cannot be brought back.</p><div class="foot"><button class="btn" type="button" onclick="closeDialog()">Cancel</button><button class="btn danger" type="submit">Delete and save</button></div>`, async () => { closeDialog(); await save(); });
}
function setupAlerts() {
  return `<div class="split"><form class="card pad" onsubmit="saveTg();return false"><div class="row-flex" style="margin-bottom:6px"><h2 style="font-size:17px;font-weight:800;flex:1">Telegram</h2><span class="chip ${S.telegram_bot ? 'ok' : ''}"><span class="d"></span>${S.telegram_bot ? 'Connected' : 'Not set up'}</span></div>
    <p class="muted" style="margin-bottom:16px">Rings each guard\u2019s own phone, even when it is locked, as soon as they are sent to an alert. Photos have faces blurred. The group chat is optional and gets a copy.</p>
    <label class="field"><span>Bot token</span><input id="tok" type="password" autocomplete="off" placeholder="${S.telegram_bot ? 'Saved. Leave empty to keep it.' : '123456:ABC...'}"></label><label class="field"><span>Group chat id (optional)</span><input id="chat" placeholder="${S.telegram ? 'Saved. Leave empty to keep it.' : '-1001234567890'}"></label>
    <div class="row-flex"><button class="btn primary" type="submit">Save</button><button class="btn" type="button" onclick="testTg()">Send a test</button>${S.telegram_bot ? '<button class="btn danger" type="button" onclick="offTg()">Disconnect</button>' : ''}</div></form>
    <div class="side"><div class="card pad"><div class="section-t">How to set it up</div><ol class="small" style="margin:0;padding-left:18px;color:var(--ink2);line-height:1.9"><li>In Telegram, open @BotFather and create a bot.</li><li>Copy the token it gives you.</li><li>Paste the token here and press Save.</li><li>Each guard opens their guard page, taps Me, then Turn on.</li><li>If you want a group copy, add the bot to the group and paste its chat id too.</li></ol><p class="small muted" style="margin-top:10px">SMS and phone calls are simulated in this build and written to the evidence log.</p></div></div></div>`;
}
function setupRoles() {
  const rows = [['Administrator', 'Runs the system: site, accounts, alert delivery, cameras, zones, guards, playbooks, Staff Watch for every desk, plus everything an operator does'], ['Control-room operator', 'Watches the cameras, confirms or rejects alerts, sends guards, alerts the police, opens cases and reads the evidence log. Answers their own Staff Watch nudges'], ['Security guard', 'Phone app only: gets the alert, presses On my way and I\u2019m there, then says Real or Normal from the scene']];
  return `<div class="tbl-wrap"><table class="tbl text"><thead><tr><th style="width:34%">Role</th><th>Can do</th></tr></thead><tbody>${rows.map((r) => `<tr><td><b>${r[0]}</b></td><td class="muted">${r[1]}</td></tr>`).join('')}</tbody></table></div>`;
}
async function reloadUsers() { USERS = await api('/api/users'); if (!Array.isArray(USERS)) USERS = []; rerender(); }
async function setUser(id, o) { const r = await post('/api/users/' + id, o); toast(r.error || 'Saved'); reloadUsers(); }
function addAccount() {
  const opts = Object.entries(ROLES).filter(([k]) => !solo() || k === 'admin' || k === 'guard').map(([k, v]) => `<option value="${k}" ${k === (solo() ? 'guard' : 'operator') ? 'selected' : ''}>${esc(v)}</option>`).join('');
  dialog(`<h2>Add an account</h2><p class="lead">They sign in with this username and change the password afterwards.</p>
    <label class="field"><span>Full name</span><input name="full_name" required></label>
    <div class="pair"><label class="field"><span>Username</span><input name="username" id="au" oninput="meter('ap','am','arl','au')" required></label><label class="field"><span>Role</span><select name="role">${opts}</select></label></div>
    <label class="field"><span>Temporary password</span><span class="pw"><input name="password" id="ap" type="password" autocomplete="new-password" oninput="meter('ap','am','arl','au')"><button type="button" class="link" onclick="reveal('ap',this)">Show</button></span></label>
    <div class="pmeter"><i id="am"></i></div><ul class="rules" id="arl">${ruleHtml()}</ul><div class="err" id="dErr"></div>
    <div class="foot"><button type="button" class="btn" onclick="closeDialog()">Cancel</button><button class="btn primary" type="submit">Create account</button></div>`,
  async (f) => { const r = await post('/api/users', f); if (r.error) return r.error; toast('Account created'); reloadUsers(); });
}
function resetPw(id) {
  dialog(`<h2>Reset password</h2><p class="lead">Give the person this temporary password. They should change it after signing in.</p>
    <label class="field"><span>New password</span><span class="pw"><input name="new_password" id="rp" type="password" autocomplete="new-password" oninput="meter('rp','rm','rl',null)"><button type="button" class="link" onclick="reveal('rp',this)">Show</button></span></label>
    <div class="pmeter"><i id="rm"></i></div><ul class="rules" id="rl">${ruleHtml()}</ul><div class="err" id="dErr"></div>
    <div class="foot"><button type="button" class="btn" onclick="closeDialog()">Cancel</button><button class="btn primary" type="submit">Reset</button></div>`,
  async (f) => { const r = await post('/api/users/' + id, f); if (r.error) return r.error; toast('Password reset'); });
}
function deleteUser(id) {
  const u = USERS.find((x) => x.id === id);
  confirmDialog(`Delete ${esc(u.full_name)}?`, 'They can no longer sign in. Their past actions stay in the evidence log.', 'Delete', async () => { const r = await api('/api/users/' + id, { method: 'DELETE' }); toast(r.error || 'Deleted'); reloadUsers(); });
}
async function saveTg() { const r = await post('/api/telegram', { token: $('tok').value, chat: $('chat').value }); toast(r.error || 'Saved'); await refreshState(); rerender(); }
async function offTg() { await post('/api/telegram', { off: 1 }); toast('Telegram disconnected'); await refreshState(); rerender(); }
async function testTg() { toast('Sending a test...'); const r = await post('/api/telegram/test'); toast(r.result || r.error); }

/* ---------- Guards ---------- */
const STEP = { '1': 'First to be alerted', '2': 'Second, if step 1 does not answer', '3': 'Last step', watcher: 'Watches, is not alerted' };
LIVE.add('person');
PAGES.person = function (id) {
  const g = GUARDS.find((x) => x.id === id);
  if (!g) return crumb('#setup/people', 'Guards') + `<div class="card">${emptyState('user', 'Guard not found', 'This profile may have been deleted.')}</div>`;
  const cams = g.cams || [], incs = S.incidents.filter((i) => cams.includes(i.cam_name)), waiting = incs.filter((i) => i.status === 'pending_confirm');
  return crumb('#setup/people', 'Guards') + `<div class="top">${avatar(g.name, 'lg')}<div class="grow"><h1>${esc(g.name)}</h1><div class="sub">${esc([g.title, g.zone, g.shift].filter(Boolean).join(' · '))}</div></div><span class="chip ${gStatus(g.status)}"><span class="d"></span>${esc(g.status || 'Status not set')}</span>
    <div class="acts">${g.phone ? `<a class="btn sun" href="tel:${esc(g.phone.replace(/\s/g, ''))}">${ic('phone')}Call</a>` : ''}${can('users') ? `<button class="btn" onclick="editGuard('${g.id}')">Edit</button><button class="btn danger" onclick="deleteGuard('${g.id}')">Delete</button>` : ''}</div></div>
    <div class="split"><div class="stack"><div class="stats"><div class="stat"><div class="l">Cameras covered</div><div class="n">${cams.length}</div></div><div class="stat"><div class="l">Alerts on their cameras</div><div class="n">${incs.length}</div></div><div class="stat"><div class="l">Waiting now</div><div class="n" style="color:${waiting.length ? 'var(--warn)' : 'inherit'}">${waiting.length}</div></div></div>
    ${cams.length ? `<div class="wall" style="--cols:${Math.min(3, cams.length)}">${cams.map((n) => { const c = camByName(n); return c ? camTile(c) : `<div class="tile">${vid(null, { missing: 'Not connected now' })}<span class="cap"><b>${esc(n)}</b></span></div>`; }).join('')}</div>` : `<div class="card">${emptyState('cam', 'No cameras assigned', 'Edit this guard to choose the cameras they cover.')}</div>`}
    <div class="card"><div class="card-h"><h2>Their alerts</h2></div><div class="q">${incs.length ? incs.slice(0, 8).map((i) => queueItem(i)).join('') : '<div class="item muted">No alerts on their cameras.</div>'}</div></div></div>
    <div class="side"><div class="card pad"><div class="section-t">Contact</div><div class="kv"><div><span>Phone</span><b>${esc(g.phone || '—')}</b></div><div><span>Radio</span><b>${esc(g.radio || '—')}</b></div><div><span>Shift</span><b>${esc(g.shift || '—')}</b></div><div><span>Alert order</span><b>${esc(STEP[g.step] || 'Not set')}</b></div></div>${g.notes ? `<p class="small muted" style="margin-top:10px">${esc(g.notes)}</p>` : ''}</div></div></div>`;
};
function editGuard(id) {
  const g = GUARDS.find((x) => x.id === id) || { cams: [] };
  const names = [...new Set([...S.cams.map((c) => c.name), ...(g.cams || [])])];
  const opt = (v, cur) => `<option ${v === cur ? 'selected' : ''}>${v}</option>`;
  dialog(`<h2>${id ? 'Edit ' + esc(g.name) : 'Add a guard'}</h2><p class="lead">Only what is needed to reach them and know what they cover.</p>
    <label class="field"><span>Full name</span><input name="name" value="${esc(g.name || '')}" required></label>
    <div class="pair"><label class="field"><span>Job title</span><input name="title" list="titles" value="${esc(g.title || '')}" placeholder="Security guard"></label><label class="field"><span>Status</span><select name="status">${['On shift', 'On break', 'Off shift'].map((v) => opt(v, g.status || 'On shift')).join('')}</select></label></div>
    <label class="field"><span>Guard app account</span><input name="username" value="${esc(g.username || '')}" placeholder="username of their Security guard account"><span class="hint">Alerts sent to this guard appear in the guard app for this account. Create it in Setup, Accounts with the role "Security guard".</span></label>
    <datalist id="titles"><option>Security guard</option><option>Hostel warden</option><option>Control-room operator</option><option>Shift supervisor</option></datalist>
    <div class="pair"><label class="field"><span>Area</span><input name="zone" value="${esc(g.zone || '')}" placeholder="Block A gate"></label><label class="field"><span>Shift</span><input name="shift" value="${esc(g.shift || '')}" placeholder="22:00 – 06:00"></label></div>
    <div class="pair"><label class="field"><span>Phone</span><input name="phone" type="tel" value="${esc(g.phone || '')}" placeholder="+92 300 1234567"></label><label class="field"><span>Radio</span><input name="radio" value="${esc(g.radio || '')}" placeholder="Channel 2"></label></div>
    <label class="field"><span>Alert order</span><select name="step"><option value="">Not set</option>${Object.entries(STEP).map(([k, v]) => `<option value="${k}" ${g.step === k ? 'selected' : ''}>${v}</option>`).join('')}</select></label>
    <fieldset class="field" style="border:0;padding:0;margin-inline:0"><legend>Cameras they cover</legend>${names.length ? `<div class="checks">${names.map((n) => `<label><input type="checkbox" name="cam" value="${esc(n)}" ${(g.cams || []).includes(n) ? 'checked' : ''}>${esc(n)}</label>`).join('')}</div>` : '<span class="hint">Add cameras first, then assign them here.</span>'}</fieldset>
    <label class="field"><span>Notes</span><input name="notes" value="${esc(g.notes || '')}"></label><div class="err" id="dErr"></div>
    <div class="foot"><button type="button" class="btn" onclick="closeDialog()">Cancel</button><button class="btn primary" type="submit">${id ? 'Save' : 'Add guard'}</button></div>`,
  async (f) => {
    const body = fd({ id: id || '', cams: f.getAll('cam').join('\n') });
    for (const k of ['name', 'title', 'status', 'zone', 'shift', 'phone', 'radio', 'step', 'notes', 'username']) body.append(k, f.get(k) || '');
    const r = await post('/api/guards', body); if (r.error) return r.error;
    await refreshGuards(); toast(id ? 'Saved' : 'Guard added'); location.hash = '#person/' + r.id; rerender();
  });
}
function deleteGuard(id) {
  const g = GUARDS.find((x) => x.id === id);
  confirmDialog(`Delete ${esc(g.name)}?`, 'Their profile is removed. Alerts and the evidence log are not changed.', 'Delete', async () => { const r = await api('/api/guards/' + id, { method: 'DELETE' }); toast(r.error || 'Deleted'); await refreshGuards(); location.hash = '#setup/people'; });
}

/* ---------- Zone editor (UI4) ---------- */
const ZTOOLS = { restricted: ['Restricted', '#E5484D', 'Anyone inside is reported'], curfew: ['After hours', '#F08C2B', 'Anyone inside during set hours'], loiter: ['Loitering', '#F2B705', 'Someone staying too long'], entry: ['Entry', '#2F9E8F', 'Two people entering together'], desk: ['Desk area', '#46A758', 'Where the operator sits (desk cameras)'], key: ['Key area', '#8E7CF0', 'Must always stay visible'], boundary: ['Wall top', '#E5484D', 'A line; climbing over it is reported'] };
let Z = null;
ONROUTE.zones = (id) => { const c = camById(id); Z = c ? { id, tool: c.role === 'desk' ? 'desk' : 'restricted', draft: [], shapes: [...(c.zones || []).map((z) => ({ ...z })), ...(c.key_areas || []).map((z) => ({ ...z, type: 'key' })), ...(c.lines || []).map((z) => ({ ...z }))], name: c.name, role: c.role, operator: c.operator, v: Date.now() } : null; rerender(); };
PAGES.zones = function (id) {
  const c = camById(id);
  if (!c || !Z) return crumb('#setup/cameras', 'Cameras') + `<div class="card">${emptyState('camOff', 'Camera not found', 'It may have been removed.')}</div>`;
  const shape = (s, i) => { const [, col] = ZTOOLS[s.type]; const pts = s.pts.map((p) => p.join(',')).join(' ');
    return s.type === 'boundary' ? `<polyline points="${pts}" fill="none" stroke="${col}" stroke-width=".008"/>` : `<polygon points="${pts}" fill="${col}33" stroke="${col}" stroke-width=".004"/><text x="${s.pts[0][0] + .01}" y="${s.pts[0][1] + .035}" font-size=".03" fill="#fff" font-weight="700" font-family="Manrope,sans-serif" stroke="none">${esc(s.name || ZTOOLS[s.type][0])}</text>`; };
  const draft = Z.draft.length ? `<polyline points="${Z.draft.map((p) => p.join(',')).join(' ')}" fill="none" stroke="#fff" stroke-dasharray=".01 .006" stroke-width=".004"/>${Z.draft.map((p) => `<circle cx="${p[0]}" cy="${p[1]}" r=".007" fill="#fff"/>`).join('')}` : '';
  const need = Z.tool === 'boundary' ? 2 : 3;
  return crumb('#setup/cameras', 'Cameras') + `<div class="top"><div><h1>Zones and areas: ${esc(c.name)}</h1><div class="sub">Pick a kind, tap or click points on the picture, then press Finish. Zones are kept in picture proportions, so a resolution change does not move them.</div></div><div class="acts"><button class="btn" onclick="ONROUTE.zones('${esc(id)}')">Discard changes</button><button class="btn primary" onclick="saveZones()">Save</button></div></div>
  <div class="split"><div class="stack"><div class="tools">${Object.entries(ZTOOLS).filter(([k]) => (c.role === 'desk' ? ['desk', 'key'] : Object.keys(ZTOOLS).filter((x) => x !== 'desk')).includes(k)).map(([k, [l, col]]) => `<button class="${Z.tool === k ? 'on' : ''}" onclick="Z.tool='${k}';Z.draft=[];rerender()"><span class="sw" style="background:${col}"></span>${l}</button>`).join('')}</div>
    <div class="editor" id="zEd"><img src="${SRC.frame(id)}?v=${Z.v}" alt="Camera still" onerror="this.style.display='none'"><svg viewBox="0 0 1 1" preserveAspectRatio="none" onclick="zClick(event)">${Z.shapes.map(shape).join('')}${draft}</svg></div>
    <div class="row-flex"><span class="small muted grow">${ZTOOLS[Z.tool][2]}. ${Z.draft.length ? `${Z.draft.length} point${Z.draft.length > 1 ? 's' : ''} placed.` : `Mark at least ${need} points.`}</span><button class="btn small" onclick="Z.draft.pop();rerender()" ${Z.draft.length ? '' : 'disabled'}>Undo point</button><button class="btn small primary" onclick="zFinish()" ${Z.draft.length >= need ? '' : 'disabled'}>Finish shape</button><button class="btn small" onclick="Z.v=Date.now();rerender()">New still</button></div></div>
  <div class="side"><div class="card pad"><div class="section-t">Camera</div><div class="checks" style="margin-bottom:12px"><label><input type="radio" name="zr" ${Z.role !== 'desk' ? 'checked' : ''} onchange="Z.role='scene';rerender()">Scene</label><label><input type="radio" name="zr" ${Z.role === 'desk' ? 'checked' : ''} onchange="Z.role='desk';rerender()">Desk (Staff Watch)</label></div>
    ${Z.role === 'desk' ? `<label class="field"><span>Operator at this desk</span><input value="${esc(Z.operator || '')}" oninput="Z.operator=this.value" placeholder="Full name or username"></label>` : ''}</div>
    <div class="card"><div class="card-h"><h2>Shapes</h2><span class="s">${Z.shapes.length}</span></div><div class="list">${Z.shapes.length ? Z.shapes.map((s, i) => `<div class="item" style="flex-wrap:wrap"><span class="sw" style="width:11px;height:11px;border-radius:3px;background:${ZTOOLS[s.type][1]}"></span><input value="${esc(s.name || '')}" placeholder="${ZTOOLS[s.type][0]}" oninput="Z.shapes[${i}].name=this.value" style="flex:1 1 120px;height:32px">
      ${s.type === 'curfew' ? `<input type="time" value="${esc(s.start || '22:00')}" onchange="Z.shapes[${i}].start=this.value" style="width:110px;height:32px"><span class="small muted">to</span><input type="time" value="${esc(s.end || '06:00')}" onchange="Z.shapes[${i}].end=this.value" style="width:110px;height:32px">` : ''}
      ${s.type === 'loiter' ? `<input type="number" min="5" value="${s.seconds || ''}" placeholder="${SITE ? SITE.scene.loiter_s : 60} s" onchange="Z.shapes[${i}].seconds=+this.value" style="width:90px;height:32px" title="Seconds before it counts">` : ''}
      <button class="btn small danger" onclick="Z.shapes.splice(${i},1);rerender()" aria-label="Delete">${ic('x')}</button></div>`).join('') : '<div class="item muted small">No shapes yet.</div>'}</div></div></div></div>`;
};
function zClick(e) {
  const r = e.currentTarget.getBoundingClientRect(), x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
  Z.draft.push([+x.toFixed(4), +y.toFixed(4)]);
  if (Z.tool === 'boundary' && Z.draft.length === 2) return zFinish();
  rerender();
}
function zFinish() {
  const need = Z.tool === 'boundary' ? 2 : 3; if (Z.draft.length < need) return;
  const s = { id: Math.random().toString(36).slice(2, 8), type: Z.tool, name: '', pts: Z.draft };
  if (Z.tool === 'curfew') { s.start = '22:00'; s.end = '06:00'; }
  Z.shapes.push(s); Z.draft = []; rerender();
}
async function saveZones() {
  const body = { role: Z.role, operator: Z.operator || '', zones: Z.shapes.filter((s) => !['key', 'boundary'].includes(s.type)), key_areas: Z.shapes.filter((s) => s.type === 'key'), lines: Z.shapes.filter((s) => s.type === 'boundary') };
  const r = await postJSON(`/api/camera/${Z.id}/config`, body); if (r.error) return toast(r.error);
  toast('Saved. The camera uses the new zones now.'); await refreshState(); ONROUTE.zones(Z.id);
}

/* ---------- Simulator and benchmark (UI10) ---------- */
let SIM = null, simT = null;
let ACC = null;
ONROUTE.sim = () => { SIM = null; if (!ACC) api('/api/accuracy').then((r) => { ACC = r; rerender(); }); const load = async () => { if (parts()[0] !== 'sim') return; SIM = await api('/api/sim'); rerender(); clearTimeout(simT); if (SIM.running) simT = setTimeout(load, 1200); }; load(); };
PAGES.sim = function () {
  let h = `<div class="top"><div><h1>Drills and accuracy</h1><div class="sub">Show the system working, practise a response, and see how often each detection is right.</div></div>
    <div class="acts">${can('settings') ? `<button class="btn primary" onclick="simRun()" ${SIM && SIM.running ? 'disabled' : ''}>${ic('play')}${SIM && SIM.running ? 'Running...' : 'Run benchmark'}</button>` : ''}</div></div>`;
  h += simDemo() + fightAccuracy();
  if (!SIM) return h + '<div class="skeleton" style="height:260px"></div>';
  if (SIM.running) h += `<div class="card pad" style="margin-bottom:var(--gap)"><div class="row-flex small"><span class="grow">Running scenarios...</span><b>${Math.round(SIM.progress * 100)}%</b></div><div class="meter" style="margin-top:8px"><i style="width:${SIM.progress * 100}%;background:var(--accent)"></i></div></div>`;
  if (SIM.error) h += `<div class="banner bad" style="margin-bottom:var(--gap)">${esc(SIM.error)}</div>`;
  const L = SIM.last;
  if (!L) h += `<div class="card">${emptyState('lab', 'No benchmark yet', 'Runs on the recorded clips added as cameras (or the bundled sample clips). Takes about half a minute.')}</div>`;
  else {
    const s = L.summary;
    h += `<div class="section-t" style="margin:22px 0 10px">Camera tampering and faults</div><div class="stats" style="margin-bottom:var(--gap)"><div class="stat"><div class="l">CamGuard caught</div><div class="n" style="color:var(--ok)">${s.camguard_recall}%</div><div class="s">of injected faults</div></div><div class="stat"><div class="l">Baseline caught</div><div class="n">${s.baseline_recall}%</div><div class="s">one-frame rules, no learning</div></div>
      <div class="stat"><div class="l">False alarms</div><div class="n">${s.camguard_false}</div><div class="s">baseline ${s.baseline_false}</div></div><div class="stat"><div class="l">Cameras per CPU core</div><div class="n">${s.load.cameras_at_5fps}</div><div class="s">${s.load.ms_per_frame} ms per frame at 5 fps</div></div></div>
      <div class="split"><div class="tbl-wrap"><table class="tbl c3"><thead><tr><th>Scenario</th><th>Trials</th><th>CamGuard</th><th>Baseline</th><th>Time to alarm</th><th>False alarms</th></tr></thead><tbody>${L.rows.map((r) => `<tr><td><b>${esc(r.name)}</b></td><td class="tnum">${r.trials}</td>
        <td>${r.fault ? `<span class="chip ${r.camguard_caught === r.trials ? 'ok' : 'warn'}">${r.camguard_caught}/${r.trials}</span>` : '<span class="muted">—</span>'}</td><td>${r.fault ? `<span class="chip ${r.baseline_caught === r.trials ? 'ok' : r.baseline_caught ? 'warn' : 'bad'}">${r.baseline_caught}/${r.trials}</span>` : '<span class="muted">—</span>'}</td>
        <td class="tnum">${r.latency_s != null ? r.latency_s + ' s' : '—'}</td><td class="tnum">${r.camguard_false}${r.baseline_false ? ` <span class="muted small">(baseline ${r.baseline_false})</span>` : ''}</td></tr>`).join('')}</tbody></table></div>
      <div class="side"><div class="card pad"><div class="section-t">About this run</div><p class="small muted">${dateTime(L.t)} · seed ${L.seed} · ${s.frames_per_trial} frames per trial at 5 fps. Normal video and heavy noise must not raise any alarm. ${esc(s.load.note)}</p></div>${simFaults()}</div></div>`;
  }
  if (!L) h += `<div style="margin-top:var(--gap)">${simFaults()}</div>`;
  return h;
};
function simFaults() {
  return `${S.cams.length && can('dispatch') ? `<div class="card pad" style="margin-bottom:var(--gap)"><div class="section-t">Response drill</div><p class="small muted" style="margin-bottom:10px">Raises a test alert on a camera. The nearest guard gets it on their phone like a real one, and the times are measured on the Response page.</p>
    <div class="row-flex"><select id="drillCam" aria-label="Camera for the drill" style="flex:1">${S.cams.filter((c) => c.role !== 'desk').map((c) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join('')}</select><button class="btn primary" onclick="simDrill()">${ic('siren')}Start drill</button></div></div>` : ''}<div class="card pad"><div class="section-t">Fault injection on a live camera</div><p class="small muted" style="margin-bottom:10px">Cuts the video for 8 seconds. The camera must go offline and raise an alert within about 3 seconds.</p>
    ${S.cams.length && can('settings') ? `<div class="row-flex"><select id="faultCam" aria-label="Camera to cut" style="flex:1">${S.cams.map((c) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join('')}</select><button class="btn" onclick="simFault()">Cut video</button></div>` : '<p class="small muted">Needs a camera and an administrator.</p>'}</div>`;
}
function simDemo() {
  if (!can('dispatch')) return '';
  const c = S.cams.find((x) => x.demo);
  return `<div class="card pad" style="margin-bottom:var(--gap)"><div class="row-flex" style="gap:16px;flex-wrap:wrap"><div style="flex:1;min-width:240px"><div class="section-t">Show a demo</div>
    <p class="small muted" style="margin:0">${c ? 'The demo camera is playing. When the fight starts, the alert opens in the console and the guard on shift is called.' : 'Plays a recorded CCTV fight as a camera. The system detects it by itself, raises the alert and calls the guard on shift. Have the guard page open on a phone first.'}</p></div>
    ${c ? `<a class="btn primary" href="#live">Open the console</a><button class="btn" onclick="demoRun(0)">Stop the demo</button>` : `<button class="btn primary" onclick="demoRun(1)">${ic('play')}Start the demo</button>`}</div></div>`;
}
async function demoRun(on) { const r = await post('/api/sim/demo', { on }); if (r.error) return toast(r.error); await refreshState(); if (on) location.hash = '#live'; else rerender(); }
function fightAccuracy() {
  const m = ACC && ACC.fight; if (!m) return '';
  const pc = (x) => x == null ? '—' : Math.round(x * 100) + '%', full = m.test_surv, w = m.test_rlvs, app = ACC.app, t = app ? { ...app, recall: app.tp / (app.tp + app.fn), false_alarm_rate: app.fp / (app.fp + app.tn) } : full;   // the headline is what this app achieves, not the training score
  const row = (n, r) => r ? `<tr><td><b>${n}</b></td><td class="tnum">${r.clips}</td><td class="tnum">${pc(r.accuracy)}</td><td class="tnum">${r.tp} of ${r.tp + r.fn}</td><td class="tnum">${r.fp} of ${r.fp + r.tn}</td></tr>` : '';
  return `<div class="section-t" style="margin:22px 0 10px">Fight detection</div>${ACC.loaded ? '' : '<div class="banner bad" style="margin-bottom:var(--gap)">The fight model file is not loaded, so the older arm-movement rule is running. These results are for the model.</div>'}
    <div class="stats" style="margin-bottom:var(--gap)"><div class="stat"><div class="l">Right on CCTV clips</div><div class="n">${pc(t.accuracy)}</div><div class="s">${t.clips} clips it never saw in training</div></div><div class="stat"><div class="l">Fights found</div><div class="n">${pc(t.recall)}</div><div class="s">${t.tp} of ${t.tp + t.fn}</div></div><div class="stat"><div class="l">False alarms</div><div class="n">${pc(t.false_alarm_rate)}</div><div class="s">${t.fp} of ${t.fp + t.tn} normal clips</div></div><div class="stat"><div class="l">Trained on</div><div class="n">${(m.counts.train).toLocaleString()}</div><div class="s">video clips</div></div></div>
    <div class="tbl-wrap" style="margin-bottom:var(--gap)"><table class="tbl c4"><thead><tr><th>Test clips</th><th>Clips</th><th>Right</th><th>Fights found</th><th>False alarms</th></tr></thead><tbody>${row('CCTV cameras, as this app watches (5 pictures a second)', app)}${row('CCTV cameras, full video', full)}${row('Phone and web videos', w)}</tbody></table></div>
    <p class="small muted" style="margin:0 0 var(--gap)">Each result is for one two-second clip. Our own cameras can give different numbers, so test on site clips before relying on it. A person always checks before action is taken.</p>`;
}
async function simDrill() { const r = await post('/api/sim/drill', { cam: $('drillCam').value }); if (r.error) return toast(r.error); toast('Drill started. The guard has been alerted.'); await refreshState(); location.hash = '#incident/' + r.id; }
async function simRun() { const r = await post('/api/sim/run', { trials: 5 }); if (r.error) return toast(r.error); toast('Benchmark started'); ONROUTE.sim(); }
async function simFault() { const id = $('faultCam').value; const r = await post('/api/sim/fault/' + id, { kind: 'offline' }); toast(r.error || 'Video cut for 8 seconds. Watch the console.'); }

/* ---------- Review: people check the AI, and their answers train the next model ---------- */
let REV = null, revT = null, revKey = null;
const REV_DET = { fight: 'Fight', weapon: 'Weapon', robbery: 'Possible robbery', camera_tamper: 'Camera tamper', video_fake: 'Fake video', camera_offline: 'Camera offline', staff: 'Staff Watch', climb: 'Climbing', restricted: 'Restricted area', loiter: 'Loitering', unattended: 'Unattended bag', tailgate: 'Tailgating' };
ONROUTE.review = () => { REV = null; revKey = null; const load = async () => { if (parts()[0] !== 'review') return; const r = await api('/api/review'); if (r.counts) { REV = r; rerender(); } clearTimeout(revT); revT = setTimeout(load, r.model && r.model.test && r.model.test.state === 'testing' ? 1500 : 6000); }; load(); };
const revReload = () => { clearTimeout(revT); return api('/api/review').then((r) => { if (r.counts) { REV = r; rerender(); } revT = setTimeout(() => { if (parts()[0] === 'review') revReload(); }, 6000); }); };
const revChip = (a) => `<span class="chip ${a === 'normal' ? 'ok' : a === 'unclear' ? '' : 'bad'}">${esc(REV.answers[a] || a)}</span>`;
const revClip = (i) => (i.has_clip ? `<div data-clip="${esc(i.src === 'alert' ? i.key.slice(1) : i.key)}"></div>` : `<div class="banner">${i.ready ? 'This clip was deleted.' : 'The clip is being saved.'}</div>`);
PAGES.review = function () {
  const tab = parts()[1] || 'check';
  let h = `<div class="top"><div><h1>Review</h1><div class="sub">The AI finds, a person decides, and those answers train the next version.</div></div>
    <div class="acts"><button class="btn primary" onclick="revMissed()">${ic('plus')}Report a missed event</button></div></div>`;
  if (!REV) return h + '<div class="skeleton" style="height:260px"></div>';
  const c = REV.counts, tr = c.train, te = c.test, sc = Object.values(REV.score), real = sc.reduce((a, x) => a + x.real, 0), all = real + sc.reduce((a, x) => a + x.normal, 0);
  h += `<div class="stats" style="margin-bottom:var(--gap)">
    <div class="stat"><div class="l">Waiting for a person</div><div class="n">${c.waiting}</div><div class="s">moments the AI was unsure about</div></div>
    <div class="stat"><div class="l">Alerts that were real</div><div class="n">${all ? Math.round(100 * real / all) + '%' : '—'}</div><div class="s">${all ? `${real} of ${all} decided by your team` : 'no alerts decided yet'}</div></div>
    <div class="stat"><div class="l">Ready for training</div><div class="n">${tr.fight + tr.weapon + tr.normal}</div><div class="s">${plural(tr.fight, 'fight')}, ${plural(tr.weapon, 'weapon')}, ${tr.normal} normal</div></div>
    <div class="stat"><div class="l">Kept for testing</div><div class="n">${te.fight + te.normal}</div><div class="s">${plural(te.fight, 'fight')}, ${te.normal} normal, never trained on</div></div></div>`;
  const tabs = [['check', 'To check'], ['done', 'Checked'], ['score', 'How often it was right']]; if (REV.model) tabs.push(['model', 'New model']);
  h += `<div class="seg" role="group" aria-label="Section" style="margin-bottom:var(--gap)">${tabs.map(([k, l]) => `<button class="${tab === k ? 'on' : ''}" onclick="location.hash='#review/${k}'">${l}${k === 'check' && c.waiting ? ` (${c.waiting})` : ''}</button>`).join('')}</div>`;
  return h + ({ done: revDone, score: revScore, model: revModel }[tab] || revCheck)();
};
function revCheck() {
  const w = REV.waiting, i = w.find((x) => x.key === revKey) || w[0]; revKey = i ? i.key : null;
  const keep = `<div class="card pad"><div class="section-t">Moments the AI is unsure about</div><p class="small muted" style="margin-bottom:10px">When this is on, ten seconds are saved each time the AI almost raised a fight or weapon alert. These clips teach it the most. They show people, so tell staff and residents, and set how long videos are kept in Settings.</p>
    ${can('settings') ? `<button class="btn${REV.save_unsure ? '' : ' primary'}" onclick="revUnsure(${REV.save_unsure ? 0 : 1})">${REV.save_unsure ? 'Turn off' : 'Turn on'}</button>` : `<b class="small">${REV.save_unsure ? 'On' : 'Off. An administrator can turn it on.'}</b>`}</div>`;
  if (!i) return `<div class="split"><div class="card">${emptyState('check', 'Nothing to check', REV.save_unsure ? 'New moments appear here when the AI is unsure. Fight and weapon alerts your team decides are added by themselves.' : 'Fight and weapon alerts your team decides are used by themselves. Turn on unsure moments to teach the AI more.')}</div><div class="side">${keep}</div></div>`;
  return `<div class="split"><div class="card pad"><div class="row-flex" style="margin-bottom:12px"><b class="grow">${esc(i.cam_name)}</b><span class="muted small">${dateTime(i.t)}</span></div>${revClip(i)}
    <p style="margin:14px 0 10px"><b>What does this clip show?</b> <span class="muted small">The AI was ${esc(i.ai)}.</span></p>
    <div class="row-flex" style="flex-wrap:wrap;gap:8px">${Object.entries(REV.answers).map(([k, l]) => `<button class="btn" onclick="revAnswer('${esc(i.key)}','${k}')">${esc(l)}</button>`).join('')}</div>
    ${can('settings') ? `<button class="btn small danger" style="margin-top:14px" onclick="revDelete('${esc(i.key)}')">Delete this clip</button>` : ''}</div>
    <div class="side">${keep}${w.length > 1 ? `<div class="card"><div class="card-h"><h2>Next</h2></div><div class="list">${w.filter((x) => x !== i).slice(0, 8).map((x) => `<a class="item" href="#review/check" onclick="revKey='${esc(x.key)}';rerender();return false"><span class="grow t">${esc(x.cam_name)}</span><span class="s">${REV_DET[x.det] || esc(x.det)} · ${ago(x.t)}</span></a>`).join('')}</div></div>` : ''}</div></div>`;
}
function revDone() {
  if (!REV.done.length) return `<div class="card">${emptyState('eye', 'Nothing checked yet', 'Fight and weapon alerts that your team marks real or normal are listed here, with the missed events you report.')}</div>`;
  const from = { alert: 'Alert', unsure: 'AI was unsure', missed: 'AI missed it' };
  return `<div class="tbl-wrap"><table class="tbl c3"><thead><tr><th>When</th><th>Camera</th><th>From</th><th>A person said</th><th>Used for</th><th></th></tr></thead><tbody>${REV.done.map((i) => `<tr><td class="tnum">${dateTime(i.t)}</td><td class="lead"><b>${esc(i.cam_name)}</b>${i.note ? `<div class="small muted">${esc(i.note)}</div>` : ''}</td><td>${from[i.src]}</td>
    <td>${revChip(i.answer)}<div class="small muted">${esc(i.by)}</div></td><td class="small">${!i.ready ? 'Being saved' : !i.has_clip ? 'Clip deleted' : i.answer === 'other' || i.answer === 'unclear' ? 'Not used' : i.part === 'test' ? 'Testing' : i.exported ? 'Training (downloaded)' : 'Training'}</td><td><button class="btn small" onclick="revOpen('${esc(i.key)}')">Look again</button></td></tr>`).join('')}</tbody></table></div>`;
}
function revScore() {
  const rows = Object.entries(REV.score).sort((a, b) => b[1].real + b[1].normal - a[1].real - a[1].normal);
  if (!rows.length) return `<div class="card">${emptyState('eye', 'No alerts decided yet', 'When your team marks alerts real or normal, this shows how often each detection was right on your own cameras. Drills are not counted.')}</div>`;
  return `<div class="tbl-wrap"><table class="tbl"><thead><tr><th>Detection</th><th>Alerts decided</th><th>Real</th><th>Normal activity</th><th>Right</th></tr></thead><tbody>${rows.map(([k, r]) => `<tr><td><b>${esc(REV_DET[k] || cap(k.replace(/_/g, ' ')))}</b></td><td class="tnum">${r.real + r.normal}</td><td class="tnum">${r.real}</td><td class="tnum">${r.normal}</td><td class="tnum">${Math.round(100 * r.real / (r.real + r.normal))}%</td></tr>`).join('')}</tbody></table></div>
    <p class="small muted" style="margin-top:12px">From alerts on this site only. It shows false alarms, not what the AI missed. Report missed events so they are not lost.</p>`;
}
function revModel() {
  const m = REV.model, t = m.test, c = REV.counts.train, enough = m.have.fight >= m.need && m.have.normal >= m.need;
  const line = (n, r) => `<tr><td><b>${n}</b></td><td class="tnum">${r.tp} of ${r.tp + r.fn}</td><td class="tnum">${r.fp} of ${r.fp + r.tn}</td></tr>`;
  const table = (x) => `<div class="tbl-wrap" style="margin:12px 0"><table class="tbl"><thead><tr><th>Fight model</th><th>Fights found</th><th>False alarms</th></tr></thead><tbody>${line('Running now', x.old)}${line('New', x.new)}</tbody></table></div>`;
  const step = (n, title, body) => `<div class="card pad"><div class="section-t">${n}. ${title}</div>${body}</div>`;
  return `<div class="stack">
    ${step(1, 'Download the training clips', `<p class="small muted" style="margin-bottom:10px">${c.fight + c.weapon + c.normal} answered clips with their labels. Faces are visible in them, so keep the file private. The download is written to the evidence log.</p><button class="btn" onclick="revExport()" ${c.fight + c.weapon + c.normal ? '' : 'disabled'}>${ic('file')}Download</button>`)}
    ${step(2, 'Train', '<p class="small muted">Run the training notebook with these clips added to the public ones. The steps are in READ_ME.txt inside the download.</p>')}
    ${step(3, 'Test the new fight model', `<p class="small muted" style="margin-bottom:10px">Both models watch the clips that were kept back: ${m.have.fight} of at least ${m.need} fights and ${m.have.normal} of at least ${m.need} normal clips. ${enough ? 'More clips give a fairer test.' : 'Check more clips to unlock the test.'}</p>
      ${t && t.state === 'testing' ? `<div class="meter"><i style="width:${Math.round(t.progress * 100)}%;background:var(--accent)"></i></div><p class="small muted" style="margin-top:8px">Testing ${Math.round(t.progress * 100)}%</p>` : `<label class="btn" ${enough ? '' : 'aria-disabled="true" style="opacity:.5;pointer-events:none"'}>${ic('upload')}Choose fight.pt<input type="file" accept=".pt" class="hide" ${enough ? '' : 'disabled'} onchange="revUpload(this.files[0])"></label>`}
      ${t && t.state === 'failed' ? `<div class="banner bad" style="margin-top:12px">The test stopped (${esc(t.error)}). Upload the file again.</div>` : ''}${t && t.state === 'done' ? table(t) : ''}`)}
    ${step(4, 'Approve', t && t.state === 'done' ? (t.better ? `<p class="small" style="margin-bottom:10px">The new model is better on your clips. It replaces the running one only when you approve it.</p><button class="btn primary" onclick="revApprove()">${ic('check')}Approve and put it live</button>` : '<p class="small">The new model is not better on your clips, so it cannot go live. Collect more answers and train again.</p>') : '<p class="small muted">A new model goes live only when it finds at least as many fights with no more false alarms, improves one of the two, and an administrator approves it.</p>')}
    <div class="card pad"><div class="section-t">Running now</div><p class="small">${!m.loaded ? 'No fight model is loaded.' : m.custom ? 'A model approved on this site.' : 'The model that came with CamGuard.'}</p>${m.custom ? '<button class="btn small" style="margin-top:8px" onclick="revBack()">Go back to the model before</button>' : ''}
      ${m.log.length ? `<div class="list" style="margin-top:12px">${m.log.map((x) => `<div class="item"><span class="grow t">${esc(x.what)}</span><span class="s">${esc(x.by)} · ${dateTime(x.t)}</span></div>`).join('')}</div>` : ''}</div></div>`;
}
async function revAnswer(key, a) { const r = await post('/api/review/item/' + key, { answer: a }); if (r.error) return toast(r.error); toast('Saved: ' + REV.answers[a]); revKey = null; await revReload(); }
function revOpen(key) {
  const i = REV.done.find((x) => x.key === key); if (!i) return;
  dialog(`<h2>${esc(i.cam_name)}</h2><p class="lead">${dateTime(i.t)}. The answer here is only for training. It does not change the alert.</p><div id="revPl">${revClip(i)}</div>
    <fieldset class="field" style="border:0;padding:0;margin-inline:0;margin-top:14px"><legend>What does this clip show?</legend>${Object.entries(REV.answers).map(([k, l]) => `<label class="row-flex small" style="gap:8px;padding:6px 0"><input type="radio" name="answer" value="${k}" ${k === i.answer ? 'checked' : ''}>${esc(l)}</label>`).join('')}</fieldset>
    <div class="foot">${can('settings') && i.src !== 'alert' ? `<button type="button" class="btn danger" onclick="closeDialog();revDelete('${esc(i.key)}')">Delete clip</button>` : ''}<button type="button" class="btn" onclick="closeDialog()">Cancel</button><button class="btn primary" type="submit">Save</button></div>`,
  async (f) => { const r = await post('/api/review/item/' + key, { answer: f.get('answer') }); if (r.error) return r.error; toast('Saved'); await revReload(); });
  const box = $('revPl').querySelector('[data-clip]'); if (box) { const p = makePlayer(box.dataset.clip); box.replaceWith(p.el); $('dlg').addEventListener('close', () => p.stop(), { once: true }); }
}
function revMissed() {
  const cs = S.cams.filter((c) => !c.demo && c.state !== 'offline'); if (!cs.length) return toast('Add a camera first');
  dialog(`<h2>What did the AI miss?</h2><p class="lead">Do this right after it happened: only the last ${REV ? REV.back_s : 30} seconds of video can be saved. This does not send a guard.</p>
    <label class="field"><span>Camera</span><select name="cam">${cs.map((c) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join('')}</select></label>
    <label class="field"><span>What happened</span><select name="what"><option value="fight">A fight</option><option value="weapon">A weapon</option><option value="other">Something else</option></select></label>
    <label class="field"><span>How much to save</span><select name="seconds"><option value="10">Last 10 seconds</option><option value="20" selected>Last 20 seconds</option><option value="30">Last 30 seconds</option></select></label>
    <label class="field"><span>Note (optional)</span><input name="note" maxlength="300"></label><div class="err" id="dErr"></div>
    <div class="foot"><button type="button" class="btn" onclick="closeDialog()">Cancel</button><button class="btn primary" type="submit">Save the clip</button></div>`,
  async (f) => { const r = await post('/api/review/missed', f); if (r.error) return r.error; toast('Saved. The next model can learn from it.'); await revReload(); });
}
async function revUnsure(on) { const r = await post('/api/review/settings', { save_unsure: on }); if (r.error) return toast(r.error); toast(on ? 'Unsure moments are saved from now on' : 'Turned off'); await revReload(); }
function revDelete(key) { confirmDialog('Delete this clip?', 'The video and its answer are removed from this computer. This cannot be undone.', 'Delete', async () => { const r = await api('/api/review/item/' + key, { method: 'DELETE' }); toast(r.error || 'Deleted'); await revReload(); }); }
function revExport() { confirmDialog('Download clips with visible faces?', 'The file is for training only. Keep it private and delete it afterwards.', 'Download', async () => { location.href = '/api/review/export'; }); }
async function revUpload(file) { if (!file) return; toast('Uploading...'); const r = await post('/api/models/fight', { file }); if (r.error) toast(r.error); await revReload(); if (!r.error) ONROUTE.review(); }
function revApprove() { confirmDialog('Put the new model live?', 'All cameras use it from now on. You can go back at any time.', 'Approve', async () => { const r = await post('/api/models/fight/approve'); toast(r.error || 'The new model is live'); await revReload(); }); }
function revBack() { confirmDialog('Go back?', 'All cameras use the earlier fight model again.', 'Go back', async () => { const r = await post('/api/models/fight/back'); toast(r.error || 'The earlier model is running'); await revReload(); }); }

/* ---------- My account ---------- */
const PERM_TEXT = { view: 'watch cameras', cameras: 'manage cameras and zones', check: 'check files', decide: 'confirm alerts and alert the police', audit: 'read cases and the evidence log', settings: 'change site settings', users: 'manage accounts and guards', playbooks: 'edit playbooks', staff: 'see every Staff Watch desk' };
PAGES.account = function () {
  return `<div class="top">${avatar(ME.full_name, 'lg')}<div class="grow"><h1>${esc(ME.full_name)}</h1><div class="sub">${esc(ME.username)} · ${esc(ME.role_label)}</div></div><div class="acts"><button class="btn" onclick="logout()">Sign out</button></div></div>
  <div class="banner info" style="margin-bottom:var(--gap)"><span>You can ${PERMS.map((p) => PERM_TEXT[p]).filter(Boolean).join(', ')}.</span></div>
  <div class="cols" style="--min:340px"><form class="card pad" onsubmit="changePw();return false"><div class="section-t">Change password</div>
    <label class="field"><span>Current password</span><input id="op" type="password" autocomplete="current-password"></label>
    <label class="field"><span>New password</span><span class="pw"><input id="np" type="password" autocomplete="new-password" oninput="meter('np','nm','nr',null)"><button type="button" class="link" onclick="reveal('np',this)">Show</button></span></label>
    <div class="pmeter"><i id="nm"></i></div><ul class="rules" id="nr">${ruleHtml()}</ul><div class="err" id="perr"></div><button class="btn primary" type="submit">Change password</button></form>
  <div class="card pad"><div class="section-t">Appearance</div><p class="muted" style="margin-bottom:14px">Dark mode is easier on the eyes in a control room at night.</p><button class="btn" onclick="theme()">${ic('moon')}Switch light or dark</button></div></div>`;
};
async function changePw() { const r = await post('/api/password', { old: $('op').value, new: $('np').value }); if (r.error) $('perr').textContent = r.error; else { toast('Password changed'); $('op').value = $('np').value = ''; $('perr').textContent = ''; } }

boot();

/* Health, Playbooks and Simulator live under Setup > More: give them a way back. */
['health', 'playbooks', 'sim', 'check', 'staff', 'cases'].forEach((k) => { const f = PAGES[k]; if (f) PAGES[k] = (...a) => f(...a); });
