/* Gemini Charm v7.3 — Full-Bleed Living Orb + Tier 2 Approve/Cancel + 2-Tab Dock */
const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));

const app = $('#app');
const clockTime = $('#clockTime');
const modelPill = $('#modelPill'), modelLabel = $('#modelLabel');
const camBtn = $('#camBtn'), orbWrap = $('#orbWrap');
const statusEl = $('#status'), msgEl = $('#message'), captionScroll = $('#captionScroll');
const toolChip = $('#toolChip'), toolLabel = $('#toolLabel');
const stageCard = $('#stageCard'), stageSheet = $('#stageSheet'), stageBadge = $('#stageBadge'), stageTitle = $('#stageTitle'), stageBody = $('#stageBody'), stageClose = $('#stageClose');
const confirmOverlay = $('#confirmOverlay'), confirmBadge = $('#confirmBadge'), confirmTitle = $('#confirmTitle'), confirmSub = $('#confirmSub'), confirmDetails = $('#confirmDetails'), confirmApprove = $('#confirmApprove'), confirmCancel = $('#confirmCancel');
const visionBox = $('#visionBox'), visionVideo = $('#visionVideo'), visionSnap = $('#visionSnap');
const talk = $('#talk'), talkLabel = $('#talkLabel'), tasksDot = $('#tasksDot');

const TABS = ['talk', 'tasks'];
let ws = null, ctx = null, workletLoaded = false, stream = null, node = null, camStream = null;
let startAt = 0, held = false, phase = 'off', activeTab = 'talk', activeModel = 'live', camFacing = 'environment';
let timer = null, readyTimer = null, fadeTimer = null, toolTimer = null, retryTimer = null, retryMs = 2000;
let answer = '', savedToken = localStorage.getItem('charm_token') || '';
let audioEnergy = 0, targetEnergy = 0, orbTick = 0, r1FocusIdx = -1, camCloseTimer = null;
let pendingConfirmId = null;

function esc(str) {
  return String(str || '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
}

/* ---------- Live Minimal Clock ---------- */
function tickClock() {
  clockTime.textContent = new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
}
tickClock();
setInterval(tickClock, 15000);

/* ---------- Full-Bleed Volumetric Gemini Orb Engine ---------- */
const canvas = $('#orbCanvas'), c2d = canvas.getContext('2d');
const PALETTES = {
  live:     [[56, 189, 248], [66, 133, 244], [168, 85, 247]],
  hydrogen: [[252, 211, 77], [245, 158, 11], [251, 113, 133]],
  neon:     [[192, 132, 252], [147, 51, 234], [232, 121, 249]],
  offline:  [[71, 85, 105], [51, 65, 85], [30, 41, 59]],
};
const curRGB = PALETTES.live.map(c => c.slice());

function resizeCanvas() {
  const dpr = document.body.classList.contains('native-r1') ? 1 : Math.min(window.devicePixelRatio || 1, 2);
  const w = app.clientWidth || 480;
  const h = app.clientHeight || 640;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
  }
}
resizeCanvas();
window.addEventListener('resize', resizeCanvas);

let orbRaf = null, orbCyRatio = 0.41, lastOrbFrame = 0;
function startOrb() {
  if (!orbRaf && !document.hidden) orbRaf = requestAnimationFrame(renderOrb);
}

function renderOrb(now = 0) {
  orbRaf = null;
  if (document.hidden) return;
  const minFrameMs = activeTab !== 'talk' ? 100 : (phase === 'ready' || phase === 'off' ? 42 : 0);
  if (minFrameMs && now - lastOrbFrame < minFrameMs) {
    orbRaf = requestAnimationFrame(renderOrb);
    return;
  }
  lastOrbFrame = now;
  resizeCanvas();
  const isTalk = phase === 'talk', isPlay = phase === 'playing', isWait = phase === 'waiting';
  orbTick += isWait ? 0.036 : isTalk ? 0.028 : isPlay ? 0.026 : 0.014;
  audioEnergy += (targetEnergy - audioEnergy) * 0.16;

  const targetPal = PALETTES[activeModel] || PALETTES.live;
  for (let i = 0; i < 3; i++) {
    for (let j = 0; j < 3; j++) {
      curRGB[i][j] += (targetPal[i][j] - curRGB[i][j]) * 0.06;
    }
  }
  const rgba = (idx, a) => `rgba(${Math.round(curRGB[idx][0])},${Math.round(curRGB[idx][1])},${Math.round(curRGB[idx][2])},${a})`;

  const w = canvas.width, h = canvas.height;
  if (activeTab === 'talk' && orbWrap) {
    const ar = app.getBoundingClientRect(), or = orbWrap.getBoundingClientRect();
    if (ar.height > 0 && or.height > 0) {
      const targetCy = ((or.top - ar.top) + or.height * 0.5) / ar.height;
      orbCyRatio += (targetCy - orbCyRatio) * 0.14;
    }
  }
  const cx = w * 0.5, cy = h * orbCyRatio;
  const minDim = Math.min(w, h);

  c2d.globalCompositeOperation = 'source-over';
  c2d.fillStyle = '#04060c';
  c2d.fillRect(0, 0, w, h);

  c2d.globalCompositeOperation = 'lighter';
  const breath = Math.sin(orbTick * 1.1) * 0.08 + audioEnergy * 0.28 + (isPlay ? Math.sin(orbTick * 4.2) * 0.08 : 0);
  const orbitR = minDim * (0.12 + audioEnergy * 0.08);
  const cloudSizes = [0.64, 0.56, 0.50];
  for (let i = 0; i < 3; i++) {
    const ang = orbTick * (0.65 + i * 0.28) + i * 2.1;
    const ox = cx + Math.cos(ang) * orbitR * (i === 0 ? 0.7 : 1.0);
    const oy = cy + Math.sin(ang * 0.85) * orbitR * 0.9;
    const r = minDim * (cloudSizes[i] + breath);
    const g = c2d.createRadialGradient(ox, oy, r * 0.04, ox, oy, r);
    const alphaCore = (isTalk || isPlay ? 0.36 : isWait ? 0.32 : 0.24) + audioEnergy * 0.16;
    g.addColorStop(0, rgba(i, alphaCore));
    g.addColorStop(0.45, rgba(i, alphaCore * 0.36));
    g.addColorStop(1, 'rgba(4,6,12,0)');
    c2d.fillStyle = g;
    c2d.beginPath(); c2d.arc(ox, oy, r, 0, Math.PI * 2); c2d.fill();
  }

  const coreR = minDim * (0.27 + audioEnergy * 0.12 + Math.sin(orbTick * 1.7) * 0.015);
  const coreGrad = c2d.createRadialGradient(cx, cy, coreR * 0.05, cx, cy, coreR * 1.45);
  coreGrad.addColorStop(0, rgba(0, 0.42 + audioEnergy * 0.2));
  coreGrad.addColorStop(0.48, rgba(1, 0.22));
  coreGrad.addColorStop(1, 'rgba(4,6,12,0)');
  c2d.fillStyle = coreGrad;
  c2d.beginPath(); c2d.arc(cx, cy, coreR * 1.45, 0, Math.PI * 2); c2d.fill();

  for (let r = 0; r < 4; r++) {
    c2d.beginPath();
    const speed = isWait ? 2.6 : isTalk ? 2.0 : isPlay ? 1.85 : 0.95;
    const shift = orbTick * speed + r * 1.57;
    const radius = coreR * (0.68 + r * 0.155);
    const amp = minDim * (0.014 + audioEnergy * 0.052 + (isPlay ? 0.016 : 0));
    for (let a = 0; a <= Math.PI * 2 + 0.1; a += 0.1) {
      const w1 = Math.sin(a * 3 + shift) * amp;
      const w2 = Math.cos(a * 5 - shift * 1.25) * (amp * 0.52);
      const x = cx + Math.cos(a) * (radius + w1 + w2);
      const y = cy + Math.sin(a) * (radius + w1 + w2);
      if (a === 0) c2d.moveTo(x, y); else c2d.lineTo(x, y);
    }
    c2d.closePath();
    c2d.strokeStyle = rgba(r % 3, r === 0 ? 0.72 : 0.44 - r * 0.06);
    c2d.lineWidth = (r === 0 ? 2.8 : 1.6) * (w / 480);
    c2d.stroke();
  }

  c2d.globalCompositeOperation = 'source-over';
  orbRaf = requestAnimationFrame(renderOrb);
}
startOrb();

/* ---------- Telemetry & State ---------- */
function setModelState(model, label, pulse = false) {
  activeModel = model || 'live';
  app.dataset.model = activeModel;
  modelPill.className = `model-pill ${activeModel}${pulse ? ' pulsing' : ''}`;
  modelLabel.textContent = label || activeModel.toUpperCase();
}

function setState(st, title, msg) {
  phase = st;
  app.dataset.state = st;
  if (title !== undefined) statusEl.textContent = title;
  if (msg !== undefined) msgEl.textContent = msg;
  if (st === 'ready') { talk.disabled = false; talk.classList.remove('active'); talkLabel.textContent = 'Hold to talk'; targetEnergy = 0.08; window.CharmNative?.onTurnEnded?.(); }
  else if (st === 'talk') { talk.disabled = false; talk.classList.add('active'); talkLabel.textContent = 'Listening… Release to send'; }
  else if (st === 'waiting') { talk.disabled = true; talk.classList.remove('active'); talkLabel.textContent = 'Thinking…'; targetEnergy = 0.38; }
  else if (st === 'playing') { talk.disabled = true; talk.classList.remove('active'); talkLabel.textContent = 'Gemini speaking…'; targetEnergy = 0.62; }
  else if (st === 'connecting') { talk.disabled = true; talk.classList.remove('active'); talkLabel.textContent = 'Connecting…'; targetEnergy = 0.2; }
  else { talk.disabled = false; talk.classList.remove('active'); talkLabel.textContent = 'Tap to reconnect'; targetEnergy = 0; }
}

function showTool(label) {
  clearTimeout(toolTimer);
  toolLabel.textContent = label;
  toolChip.hidden = false;
  toolTimer = setTimeout(() => { toolChip.hidden = true; }, 4500);
}

/* ---------- Tier 2 Approve / Cancel Modal ---------- */
function showConfirmModal(m) {
  pendingConfirmId = m.id;
  confirmBadge.textContent = m.badge || 'TIER 2 · CONFIRM';
  confirmTitle.textContent = m.title || 'Confirm Action?';
  confirmSub.textContent = m.subtitle || '';
  confirmDetails.textContent = m.details || '';
  confirmOverlay.hidden = false;
  $$('.r1-focus').forEach(el => el.classList.remove('r1-focus'));
  confirmApprove.classList.add('r1-focus');
  r1FocusIdx = 0;
  window.CharmNative?.haptic?.('confirm');
}
function resolveConfirm(approved) {
  if (!pendingConfirmId) return;
  const cid = pendingConfirmId;
  pendingConfirmId = null;
  confirmOverlay.hidden = true;
  $$('.r1-focus').forEach(el => el.classList.remove('r1-focus'));
  r1FocusIdx = -1;
  if (ws && ws.readyState === 1) {
    ws.send(JSON.stringify({ type: 'confirm_response', id: cid, approved: !!approved }));
  }
  window.CharmNative?.haptic?.('confirm');
}
confirmApprove.onclick = () => resolveConfirm(true);
confirmCancel.onclick = () => resolveConfirm(false);

/* ---------- Ephemeral Frosted-Glass Stage Overlay ---------- */
function openStageCard(card) {
  const model = card.model || 'live';
  stageSheet.dataset.model = model;
  const badgeMap = { vision: 'HYDROGEN · VISION', search: 'HYDROGEN · WEB', deep_think: 'NEON · THINK', output: 'NEON · DRIVE DOC' };
  stageBadge.textContent = badgeMap[card.kind] || model.toUpperCase();
  stageTitle.textContent = card.title || 'Gemini Charm';
  let html = '';
  if (card.image) html += `<img class="stage-vision-img" src="${card.image}" alt="Captured frame">`;
  if (card.subtitle) html += `<div class="stage-sub">${esc(card.subtitle)}</div>`;
  if (card.body) html += `<pre class="stage-pre">${esc(card.body)}</pre>`;
  if (card.url) html += `<a class="stage-link" href="${esc(card.url)}" target="_blank" rel="noopener">Open in browser ↗</a>`;
  stageBody.innerHTML = html;
  stageBody.scrollTop = 0;
  stageCard.hidden = false;
  r1FocusIdx = -1;
}
function closeStageCard() {
  stageCard.hidden = true;
  r1FocusIdx = -1;
}
stageClose.onclick = closeStageCard;

/* ---------- REST API & Tasks Panel ---------- */
async function apiFetch(path, opts = {}) {
  const headers = { 'Content-Type': 'application/json', ...(opts.headers || {}) };
  if (savedToken) headers['Authorization'] = 'Bearer ' + savedToken;
  const res = await fetch(path, { ...opts, headers });
  if (!res.ok) throw new Error(res.status);
  return res.json();
}

async function loadTasks() {
  const box = $('#tasksList');
  try {
    const [wRes, jRes, hRes] = await Promise.allSettled([
      apiFetch('/api/watches'),
      apiFetch('/api/jobs'),
      apiFetch('/api/heartbeat'),
    ]);
    const watches = (wRes.status === 'fulfilled' ? (wRes.value.watches || []) : []).filter(w => w.active);
    const jobs = (jRes.status === 'fulfilled' ? (jRes.value.jobs || []) : []).slice(0, 4);
    const items = (hRes.status === 'fulfilled' ? (hRes.value.items || []) : []).filter(it => !it.done);

    if (!watches.length && !jobs.length && !items.length) {
      box.innerHTML = '<div class="empty">No active watches, jobs, or tasks yet.</div>';
      return;
    }

    const parts = [];
    if (watches.length) {
      parts.push('<div class="task-sec">Active Watches</div>');
      parts.push(...watches.map(w =>
        `<div class="card watch-item" data-wid="${esc(w.id)}">
          <div class="watch-main">
            <div class="watch-title">${esc(w.title)}</div>
            <div class="watch-sub">${esc(w.last_summary || 'Waiting for next 15m poll…')}</div>
          </div>
          <button class="watch-stop" type="button" data-stop="${esc(w.id)}">Stop</button>
        </div>`
      ));
    }
    if (jobs.length) {
      parts.push('<div class="task-sec">Agent Jobs</div>');
      parts.push(...jobs.map((j, idx) =>
        `<div class="card job-item" data-jidx="${idx}">
          <div class="job-head">
            <span class="job-title">${esc(j.title || j.task_id)}</span>
            <span class="job-pill ${esc((j.status || '').toLowerCase())}">${esc((j.status || 'running').toUpperCase())}</span>
          </div>
          <div class="watch-sub">${esc(j.summary || j.goal || '')}</div>
        </div>`
      ));
    }
    if (items.length) {
      parts.push('<div class="task-sec">Heartbeat</div>');
      parts.push(...items.map(it =>
        `<div class="card task-item ${it.done ? 'done' : ''}" data-line="${it.line}">
          <div class="task-box">${it.done ? '✓' : ''}</div>
          <div class="task-text">${esc((it.text || '').replace(/\s*\(outputs\/[^)]+\)\s*$/i, '').trim())}</div>
        </div>`
      ));
    }
    box.innerHTML = parts.join('');

    box.querySelectorAll('.watch-stop').forEach(btn => {
      btn.onclick = async (e) => {
        e.stopPropagation();
        btn.disabled = true;
        await apiFetch('/api/watches/clear', { method: 'POST', body: JSON.stringify({ id: btn.dataset.stop }) });
        loadTasks();
      };
    });
    box.querySelectorAll('.job-item').forEach(el => {
      el.onclick = () => {
        const j = jobs[Number(el.dataset.jidx)];
        if (!j) return;
        openStageCard({
          kind: 'output',
          model: 'neon',
          title: j.title || j.task_id,
          subtitle: j.output_file ? 'Saved to Drive' : (j.status || 'job'),
          body: j.summary || j.goal || 'No summary yet.',
        });
      };
    });
    box.querySelectorAll('.task-item').forEach(el => {
      const cb = el.querySelector('.task-box');
      const selectPill = () => {
        $$('.r1-focus').forEach(x => x.classList.remove('r1-focus'));
        el.classList.add('r1-focus');
        r1FocusIdx = getFocusables().indexOf(el);
        window.CharmNative?.haptic?.('detent');
      };
      el.onclick = () => {
        if (el.dataset.clearing) return;
        if (el.classList.contains('r1-focus')) {
          el.classList.remove('r1-focus');
          r1FocusIdx = -1;
          window.CharmNative?.haptic?.('detent');
        } else {
          selectPill();
        }
      };
      if (cb) {
        cb.onclick = async (e) => {
          e.stopPropagation();
          if (el.dataset.clearing) return;
          if (!el.classList.contains('r1-focus')) {
            selectPill();
            return;
          }
          el.dataset.clearing = '1';
          el.classList.add('done');
          cb.textContent = '✓';
          window.CharmNative?.haptic?.('confirm');
          const lineNum = Number(el.dataset.line);
          const fadeDone = new Promise(r => setTimeout(() => {
            el.classList.add('clearing');
            setTimeout(r, 240);
          }, 120));
          try {
            await Promise.all([
              fadeDone,
              apiFetch('/api/heartbeat/toggle', { method: 'POST', body: JSON.stringify({ line: lineNum }) }),
            ]);
            el.remove();
            r1FocusIdx = -1;
            if (!box.querySelector('.task-item')) loadTasks();
          } catch {
            delete el.dataset.clearing;
            el.classList.remove('done', 'clearing');
            cb.textContent = '';
            showTool('Could not clear task');
          }
        };
      }
    });
  } catch { box.innerHTML = '<div class="empty">Tasks API will appear once synced.</div>'; }
}

function switchTab(name) {
  if (!TABS.includes(name)) return;
  activeTab = name;
  app.dataset.tab = name;
  closeStageCard();
  r1FocusIdx = -1;
  $$('.tab').forEach(t => t.classList.toggle('active', t.dataset.tab === name));
  $$('.panel').forEach(p => p.classList.toggle('active', p.id === 'panel-' + name));
  if (name === 'tasks') { if (tasksDot) tasksDot.hidden = true; loadTasks(); }
}
$$('.tab').forEach(t => { t.onclick = () => switchTab(t.dataset.tab); });
$('#refreshTasks').onclick = loadTasks;

/* ---------- Audio & WebSocket ---------- */
async function ensureAudio() {
  if (!ctx) { ctx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 16000 }); startAt = 0; workletLoaded = false; }
  if (ctx.state === 'suspended') await ctx.resume();
  if (!workletLoaded) { await ctx.audioWorklet.addModule('/mic.js'); workletLoaded = true; }
}
function stopMic() { stream?.getTracks().forEach(t => t.stop()); stream = null; }
function scheduleReconnect() {
  clearTimeout(retryTimer);
  if (document.hidden) return;
  retryTimer = setTimeout(() => { retryMs = Math.min(retryMs * 1.5, 10000); connect(); }, retryMs);
}
function disconnect(reason = 'Reconnecting…') {
  held = false; window.CharmNative?.onPttEnded?.(); window.CharmNative?.onTurnEnded?.(); clearTimeout(timer); clearTimeout(readyTimer); clearTimeout(fadeTimer);
  stopMic(); node?.disconnect(); node = null;
  confirmOverlay.hidden = true; pendingConfirmId = null;
  if (ws?.readyState === 1) { try { ws.send('{"type":"sleep"}'); } catch {} }
  ws?.close(); ws = null;
  setModelState('offline', 'OFFLINE', false);
  setState('off', 'OFFLINE', reason);
  scheduleReconnect();
}
function play(pcm) {
  if (!ctx) return;
  if (ctx.state === 'suspended') ctx.resume().catch(() => {});
  const buf = ctx.createBuffer(1, pcm.length, 24000);
  buf.copyToChannel(Float32Array.from(pcm, x => x / 32768), 0);
  const src = ctx.createBufferSource(); src.buffer = buf; src.connect(ctx.destination);
  startAt = Math.max(ctx.currentTime, startAt);
  src.start(startAt); startAt += buf.duration;
  setState('playing', 'SPEAKING');
}

function handleDeviceAction(payload) {
  showTool(payload.label || payload.action || 'Running action');
  if (window.CharmNative && typeof window.CharmNative.handleAction === 'function') {
    window.CharmNative.handleAction(JSON.stringify(payload));
    return;
  }
  if (payload.url) {
    openStageCard({ kind: 'search', model: 'live', title: payload.title || payload.action, body: payload.label || '', url: payload.url });
  }
}

function connect() {
  clearTimeout(retryTimer);
  if (ws && ws.readyState <= 1) return;
  setModelState('connecting', 'CONNECTING', true);
  setState('connecting', 'CONNECTING', 'Linking to Gemini Cloud…');
  try {
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const protocols = savedToken ? ['charm', 'bearer.' + savedToken] : ['charm'];
    const devTz = encodeURIComponent(Intl.DateTimeFormat().resolvedOptions().timeZone || 'America/Los_Angeles');
    const socket = new WebSocket(`${proto}//${location.host}/ws?tz=${devTz}`, protocols);
    ws = socket; ws.binaryType = 'arraybuffer';
    socket.onclose = e => { if (ws === socket) disconnect(e.reason || 'Reconnecting…'); };
    socket.onmessage = e => {
      if (ws !== socket) return;
      if (typeof e.data !== 'string') return play(new Int16Array(e.data));
      const m = JSON.parse(e.data);
      if (m.type === 'ready') {
        retryMs = 2000;
        setModelState('live', 'LIVE', false);
        setState('ready', 'READY', 'Hold the side key to speak.');
        if (pendingPtt) { pendingPtt = false; press(); }
      }
      if (m.type === 'model_state') setModelState(m.model, m.label, !!m.pulse);
      if (m.type === 'stage_card') openStageCard(m);
      if (m.type === 'confirm_action') showConfirmModal(m);
      if (m.type === 'confirm_dismiss') { confirmOverlay.hidden = true; pendingConfirmId = null; }
      if (m.type === 'state_dirty') {
        if (activeTab === 'tasks') loadTasks();
        else if (tasksDot) tasksDot.hidden = false;
      }
      if (m.type === 'charm') {
        answer += m.text;
        msgEl.textContent = answer;
        captionScroll.scrollTop = captionScroll.scrollHeight;
      }
      if (m.type === 'tool') showTool(`${m.name || 'Tool'}${m.query ? ': ' + m.query : ''}`);
      if (m.type === 'device_action') {
        if (m.action === 'capture_vision') { showTool(m.label || 'Capturing view…'); window.charmCaptureVision(); }
        else if (window.CharmNative && CharmNative.handleAction && ['play_youtube', 'play_youtube_music', 'open_browser', 'set_volume'].includes(m.action)) {
          showTool(m.label || m.action);
          CharmNative.handleAction(JSON.stringify(m));
        } else {
          handleDeviceAction(m);
        }
      }
      if (m.type === 'empty_turn') setState('ready', 'READY', 'Didn’t catch that — try again.');
      if (m.type === 'done') {
        const waitMs = ctx ? Math.max(0, startAt - ctx.currentTime) * 1000 + 80 : 80;
        clearTimeout(readyTimer); clearTimeout(fadeTimer);
        readyTimer = setTimeout(() => {
          if (ws !== socket) return;
          setState('ready', 'READY');
          fadeTimer = setTimeout(() => {
            if (ws === socket && phase === 'ready') msgEl.textContent = 'Hold the side key to speak.';
          }, 12000);
        }, waitMs);
      }
    };
  } catch { disconnect('Could not reach Gemini Cloud. Retrying…'); }
}

let pendingPtt = false, sleepTimer = null;
async function press() {
  if (!confirmOverlay.hidden) return;
  if (phase === 'off' || phase === 'connecting' || !ws || ws.readyState !== 1) {
    pendingPtt = true;
    if (phase === 'off') connect();
    return;
  }
  if (phase !== 'ready') return;
  if (activeTab !== 'talk') switchTab('talk');
  clearTimeout(readyTimer); clearTimeout(fadeTimer);
  closeStageCard();
  held = true; phase = 'permission'; const socket = ws; window.CharmNative?.onPttStarted?.();
  setState('permission', 'OPENING MIC');
  try {
    await ensureAudio();
    const audio = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 }, video: false });
    if (socket !== ws || !held) { audio.getTracks().forEach(t => t.stop()); if (socket === ws) setState('ready', 'READY'); return; }
    stream = audio; answer = '';
    const processor = new AudioWorkletNode(ctx, 'mic'); node = processor;
    processor.port.onmessage = ({ data }) => {
      if (ws !== socket || node !== processor) return;
      if (data === null) { processor.disconnect(); node = null; if (ws.readyState === 1) ws.send('{"type":"activityEnd"}'); return; }
      if (ws.readyState === 1) ws.send(data);
      const samples = new Int16Array(data); let peak = 0;
      for (let i = 0; i < samples.length; i += 8) { const v = Math.abs(samples[i]); if (v > peak) peak = v; }
      targetEnergy = Math.min(1, peak / 2800);
    };
    ws.send('{"type":"activityStart"}');
    ctx.createMediaStreamSource(stream).connect(node).connect(ctx.destination);
    setState('talk', 'LISTENING', 'Release when finished.');
    timer = setTimeout(release, 59000);
  } catch { if (socket === ws) disconnect('Microphone unavailable.'); }
}
function release() {
  pendingPtt = false;
  held = false;
  window.CharmNative?.onPttEnded?.();
  if (phase !== 'talk') return;
  clearTimeout(timer);
  setState('waiting', 'THINKING', '');
  node?.port.postMessage('flush');
  stopMic();
}

/* ---------- Camera & Vision ---------- */
let camBusy = false;
async function toggleCamera() {
  if (camBusy) return;
  clearTimeout(camCloseTimer);
  camBusy = true;
  try {
    if (camStream) {
      camStream.getTracks().forEach(t => t.stop()); camStream = null;
      visionVideo.srcObject = null; visionBox.classList.remove('active'); camBtn.classList.remove('active');
      return;
    }
    camStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: camFacing, width: { ideal: 640 } }, audio: false });
    visionVideo.srcObject = camStream; visionBox.classList.add('active'); camBtn.classList.add('active');
  } catch { showTool('Camera unavailable'); }
  finally { camBusy = false; }
}
visionSnap.onclick = e => {
  e.stopPropagation();
  if (!camStream || !ws || ws.readyState !== 1) return;
  const c = document.createElement('canvas');
  c.width = 640; c.height = Math.round((visionVideo.videoHeight / (visionVideo.videoWidth || 1)) * 640) || 480;
  c.getContext('2d').drawImage(visionVideo, 0, 0, c.width, c.height);
  ws.send(JSON.stringify({ type: 'vision_jpeg', data: c.toDataURL('image/jpeg', 0.82).split(',')[1] }));
  showTool('Sent vision frame');
};
camBtn.onclick = toggleCamera;
visionVideo.onclick = async e => {
  e.stopPropagation();
  if (camBusy) return;
  camBusy = true;
  try {
    camFacing = (camFacing === 'environment') ? 'user' : 'environment';
    showTool(camFacing === 'user' ? 'Selfie camera' : 'Forward camera');
    if (camStream) {
      camStream.getTracks().forEach(t => t.stop()); camStream = null;
      visionVideo.srcObject = null;
      camStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: camFacing, width: { ideal: 640 } }, audio: false });
      visionVideo.srcObject = camStream;
      visionBox.classList.add('active'); camBtn.classList.add('active');
    }
  } catch {
    visionBox.classList.remove('active'); camBtn.classList.remove('active');
    showTool('Camera unavailable');
  } finally { camBusy = false; }
};

window.charmCaptureVision = async () => {
  if (!ws || ws.readyState !== 1 || camBusy) return;
  clearTimeout(camCloseTimer);
  camBusy = true;
  try {
    const wasOpen = !!camStream;
    if (!wasOpen) {
      showTool('Rotating camera… hold steady');
      try {
        camStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: camFacing, width: { ideal: 640 } }, audio: false });
        visionVideo.srcObject = camStream; visionBox.classList.add('active'); camBtn.classList.add('active');
      } catch { showTool('Camera unavailable'); return; }
      await new Promise(r => {
        const chk = () => { if (visionVideo.readyState >= 2 && visionVideo.videoWidth > 0) r(); else setTimeout(chk, 100); };
        chk(); setTimeout(r, 2500);
      });
      await new Promise(r => setTimeout(r, 1500));
    }
    const c = document.createElement('canvas');
    c.width = 640; c.height = Math.round((visionVideo.videoHeight / (visionVideo.videoWidth || 1)) * 640) || 480;
    c.getContext('2d').drawImage(visionVideo, 0, 0, c.width, c.height);
    window.CharmNative?.haptic?.('shutter');
    ws.send(JSON.stringify({ type: 'vision_jpeg', data: c.toDataURL('image/jpeg', 0.82).split(',')[1] }));
    showTool('Captured view');
    if (!wasOpen) camCloseTimer = setTimeout(() => { if (camStream) toggleCamera(); }, 4000);
  } finally {
    camBusy = false;
  }
};

/* ---------- R1 Hardware Wheel & Side-Button Hooks ---------- */
window.charmPTT = pressed => { if (pressed) press(); else release(); };
function getFocusables() {
  if (!confirmOverlay.hidden) return [confirmApprove, confirmCancel];
  if (!stageCard.hidden) return Array.from(stageCard.querySelectorAll('#stageClose, a[href]')).filter(el => el.offsetParent !== null);
  const panel = $(`#panel-${activeTab}`);
  const items = [
    ...(panel ? panel.querySelectorAll('button:not([hidden]):not(#talk), .task-item, .job-item') : []),
    ...$$('.tab'),
  ];
  return items.filter(el => el.offsetParent !== null);
}
window.charmWheel = delta => {
  if (!confirmOverlay.hidden && confirmDetails.scrollHeight > confirmDetails.clientHeight + 8) {
    // Allow wheel to flip directly between Approve and Cancel
  } else if (!stageCard.hidden && stageBody.scrollHeight > stageBody.clientHeight + 8) {
    const prev = stageBody.scrollTop;
    stageBody.scrollTop += (delta > 0 ? 72 : -72);
    if (stageBody.scrollTop !== prev) return;
  }
  const items = getFocusables();
  if (!items.length) {
    switchTab(TABS[(TABS.indexOf(activeTab) + (delta > 0 ? 1 : -1) + TABS.length) % TABS.length]);
    return;
  }
  $$('.r1-focus').forEach(el => el.classList.remove('r1-focus'));
  r1FocusIdx = (r1FocusIdx + (delta > 0 ? 1 : -1) + items.length) % items.length;
  const target = items[r1FocusIdx];
  target.classList.add('r1-focus');
  target.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
};
window.charmSelect = () => {
  const cur = $('.r1-focus');
  if (cur) { if (cur.classList.contains('task-item')) { (cur.querySelector('.task-box') || cur).click(); } else { cur.click(); window.CharmNative?.haptic?.('confirm'); } }
  else if (!stageCard.hidden) { closeStageCard(); window.CharmNative?.haptic?.('confirm'); }
};
window.charmWake = () => { if (!ws || ws.readyState > 1) connect(); };

/* ---------- Desktop & Lifecycle Events ---------- */
modelPill.onclick = () => {
  retryMs = 2000;
  if (ws && ws.readyState <= 1) disconnect('Reconnecting…');
  connect();
};
orbWrap.onclick = () => { if (phase === 'off') connect(); };
talk.onpointerdown = e => { if (e.button === 0) { talk.setPointerCapture(e.pointerId); press(); } };
talk.onpointerup = talk.onpointercancel = talk.onlostpointercapture = release;
talk.oncontextmenu = e => e.preventDefault();
onkeydown = e => {
  if (e.code === 'Space' && ws) { e.preventDefault(); if (!e.repeat) press(); }
  if (e.code === 'ArrowUp') { e.preventDefault(); window.charmWheel(-1); }
  if (e.code === 'ArrowDown') { e.preventDefault(); window.charmWheel(1); }
  if (e.code === 'Enter') { const cur = $('.r1-focus'); if (cur) { e.preventDefault(); window.charmSelect(); } }
};
onkeyup = e => { if (e.code === 'Space') release(); };
onblur = release;
document.addEventListener('visibilitychange', () => {
  if (document.hidden) {
    clearTimeout(sleepTimer);
    sleepTimer = setTimeout(() => {
      if (document.hidden && ws && ws.readyState <= 1) disconnect('Sleeping…');
    }, 60000);
  } else {
    clearTimeout(sleepTimer);
    startOrb();
    window.charmWake();
  }
});

/* ---------- Boot ---------- */
const params = new URLSearchParams(location.search);
const nativeTok = window.CharmNative && CharmNative.getToken ? CharmNative.getToken() : '';
if (nativeTok) { savedToken = nativeTok.trim(); localStorage.setItem('charm_token', savedToken); }
if (params.get('token')) { savedToken = params.get('token').trim(); localStorage.setItem('charm_token', savedToken); history.replaceState({}, '', location.pathname); }
if (window.CharmNative) document.body.classList.add('native-r1');
connect();
