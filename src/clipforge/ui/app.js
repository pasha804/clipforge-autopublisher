/* ClipForge Studio v4.0 — Clean Modular Client Controller
 * Zero alert()/confirm(), full keyboard nav, toast notifications, Slide-Over Inspector,
 * Pre-Flight Readiness, Cancel Job, Retry-Failed-Only Queue, & System Diagnostics.
 */

const state = {
  templates: [],
  tmplFilter: 'all',
  selectedTemplate: 'split_stack',
  mode: 'clips',
  clipFilter: 'all',
  queueFilter: 'all',
  clips: [],
  queue: [],
  accounts: [],
  diagnostics: null,
  activeJobId: null,
  jobPoller: null,
  connectPollers: {},
  lastScanId: '',
  lastScanCandidates: [],
  machineId: '',
  licenseActivated: false,
  settingsLoaded: false,
  autoSaveTimer: null,
  inspectorId: null,
  schedClipId: null,
  reschedPostId: null,
  schedMeta: { counts: { overdue: 0, pending: 0, partial: 0, posted: 0 }, launch_at_startup: false, scheduler_running: true },
  activeTab: 'create',
};

function defaultNextHourLocal() {
  const d = new Date(Date.now() + 60 * 60 * 1000);
  d.setMinutes(0, 0, 0);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function parseLocalIso(iso) {
  const m = String(iso || '').match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/);
  if (!m) return null;
  return new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], 0, 0);
}

function fmtSchedTime(iso) {
  const d = parseLocalIso(iso);
  if (!d) return iso || '—';
  const days = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  const mons = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  let h = d.getHours();
  const ap = h >= 12 ? 'PM' : 'AM';
  h = h % 12 || 12;
  const mins = String(d.getMinutes()).padStart(2, '0');
  return `${days[d.getDay()]} ${d.getDate()} ${mons[d.getMonth()]} · ${h}:${mins} ${ap}`;
}

function fmtRelativeTime(iso) {
  const d = parseLocalIso(iso);
  if (!d) return { label: '', overdue: false };
  const diffMin = Math.round((d.getTime() - Date.now()) / 60000);
  if (diffMin < 0) {
    const abs = Math.abs(diffMin);
    const txt = abs < 60 ? `${abs}m ago` : (abs < 1440 ? `${Math.round(abs / 60)}h ago` : `${Math.round(abs / 1440)}d ago`);
    return { label: `OVERDUE · ${txt}`, overdue: true };
  }
  if (diffMin < 60) return { label: `in ${diffMin}m`, overdue: false };
  if (diffMin < 1440) return { label: `in ${Math.floor(diffMin / 60)}h ${diffMin % 60}m`, overdue: false };
  return { label: `in ${Math.round(diffMin / 1440)}d`, overdue: false };
}

function toggleModalCustomDate(selectId, dtId) {
  const mode = document.getElementById(selectId).value;
  const inp = document.getElementById(dtId);
  inp.disabled = mode !== 'custom';
  if (mode === 'custom' && !inp.value) inp.value = defaultNextHourLocal();
}

const TAB_META = {
  create: ['Studio Workbench', 'Pick highlights, caption full videos, or split sequential series'],
  dashboard: ['Library', 'Inspect, edit .SRT captions, re-burn, view upload proofs, or retry failed'],
  scheduler: ['Smart Queue', 'Automated daily drip posting with safe Retry-Failed-Only'],
  accounts: ['Social Accounts', 'Persistent desktop sessions & optional official Meta Graph API'],
  settings: ['Engine & System', 'License, AI failover pool, storage, webhooks & live diagnostics'],
};

const MODE_DESC = {
  clips: 'AI selects top viral moments with +3 backup backfill so you always hit your exact count.',
  full_caption: 'Keeps the full video untouched, burns voice-synced captions + optional song, and saves as an editable Draft.',
  parts: 'Splits the entire video sequentially into exact numbered parts (Part 1/N) snapped cleanly to speech pauses.',
};

function esc(s) {
  return String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function fmtDur(sec) {
  const n = Math.max(0, Math.round(Number(sec || 0)));
  const m = Math.floor(n / 60), s = n % 60;
  return `${m}:${String(s).padStart(2, '0')}`;
}

function toast(msg, kind = 'info', ms = 3600) {
  const stack = document.getElementById('toast-stack');
  if (!stack) return;
  const el = document.createElement('div');
  el.className = `toast ${kind}`;
  const iconName = kind === 'ok' ? 'check' : (kind === 'err' ? 'alert' : (kind === 'warn' ? 'alert' : 'activity'));
  el.innerHTML = `${cfIcon(iconName, 'ico-sm')}<span>${esc(msg)}</span>`;
  stack.appendChild(el);
  setTimeout(() => { el.style.opacity = '0'; setTimeout(() => el.remove(), 220); }, ms);
}

async function api(url, opts = {}) {
  const res = await fetch(url, opts);
  let data = {};
  try { data = await res.json(); } catch (_) {}
  if (!res.ok) {
    if (res.status === 403) loadLicenseStatus(true);
    throw new Error(data.detail || `Request failed (${res.status})`);
  }
  return data;
}

function dismissIntro() {
  const el = document.getElementById('cf-intro');
  if (el && !el.classList.contains('hide')) {
    el.classList.add('hide');
    setTimeout(() => el.remove(), 450);
  }
}

/* ---------- Navigation & Keyboard Shortcuts ---------- */
function switchTab(id) {
  if (!state.licenseActivated && id !== 'settings') {
    openOnboardingWizard();
    return;
  }
  if (state.autoSaveTimer) {
    clearTimeout(state.autoSaveTimer);
    state.autoSaveTimer = null;
    saveSettings(true);
  }
  state.activeTab = id;
  document.querySelectorAll('.tab-pane').forEach((p) => p.classList.remove('active'));
  document.querySelectorAll('.nav-btn').forEach((b) => b.classList.toggle('active', b.dataset.tab === id));
  const pane = document.getElementById('tab-' + id);
  if (pane) pane.classList.add('active');
  const [title, sub] = TAB_META[id] || ['ClipForge', ''];
  document.getElementById('topbar-title').textContent = title;
  document.getElementById('topbar-sub').textContent = sub;

  if (id === 'dashboard') { loadClips(); loadSchedule(); }
  if (id === 'scheduler') loadSchedule();
  if (id === 'accounts') loadAccounts();
  if (id === 'settings') { loadLicenseStatus(false); loadDiagnostics(); }
}

function refreshActiveTab() {
  if (state.activeTab === 'dashboard') loadClips();
  else if (state.activeTab === 'scheduler') loadSchedule();
  else if (state.activeTab === 'accounts') loadAccounts();
  else if (state.activeTab === 'settings') { loadDiagnostics(); loadLicenseStatus(false); }
  else { loadTemplates(); loadDiagnostics(); }
}

document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    closeInspector();
    closeClipSchedModal();
    closeReschedModal();
    if (state.licenseActivated) closeOnboardingWizard();
  }
  if (e.ctrlKey && !e.shiftKey && !e.altKey) {
    const map = { '1': 'create', '2': 'dashboard', '3': 'scheduler', '4': 'accounts', '5': 'settings' };
    if (map[e.key]) { e.preventDefault(); switchTab(map[e.key]); }
  }
});

/* ---------- Mode Switcher & Templates ---------- */
function setStudioMode(mode) {
  state.mode = mode;
  ['clips', 'full', 'parts'].forEach((m) => {
    const btn = document.getElementById('mode-btn-' + m);
    if (!btn) return;
    btn.classList.toggle('active', (m === 'clips' && mode === 'clips') || (m === 'full' && mode === 'full_caption') || (m === 'parts' && mode === 'parts'));
  });
  document.getElementById('mode-desc').textContent = MODE_DESC[mode] || '';
  document.getElementById('box-clip-count').classList.toggle('hidden', mode !== 'clips');
  document.getElementById('box-parts-ctrl').classList.toggle('hidden', mode !== 'parts');
  document.getElementById('box-drip-rate').classList.toggle('hidden', mode === 'full_caption');
  document.getElementById('box-auto-opts').classList.toggle('hidden', mode === 'full_caption');
  document.getElementById('btn-scan').classList.toggle('hidden', mode !== 'clips');
  document.getElementById('dock-mode-lbl').textContent = mode === 'full_caption' ? 'Full Caption Draft' : (mode === 'parts' ? 'Parts Split' : 'Viral Clips');
  document.getElementById('btn-start').innerHTML = cfIcon('zap', 'ico-sm') + ' ' + (
    mode === 'full_caption' ? 'Caption & Save Draft' : (mode === 'parts' ? 'Split & Auto-Schedule' : 'Start Auto-Pilot')
  );
  updatePreflight();
}

async function loadTemplates() {
  const data = await api('/api/templates');
  state.templates = data.templates || [];
  renderTemplates();
}

function filterTemplates(kind, btn) {
  state.tmplFilter = kind;
  btn.parentElement.querySelectorAll('.seg-btn').forEach((b) => b.classList.remove('active'));
  btn.classList.add('active');
  renderTemplates();
}

function renderTemplates() {
  const grid = document.getElementById('template-grid');
  const list = state.templates.filter((t) => {
    if (state.tmplFilter === 'all') return true;
    const b = String(t.badge || '').toLowerCase();
    return b === state.tmplFilter;
  });
  grid.innerHTML = list.map((t) => {
    const sel = t.id === state.selectedTemplate;
    return `
      <div class="tmpl-card ${sel ? 'selected' : ''}" data-tid="${esc(t.id)}" onclick="selectTemplate('${esc(t.id)}')">
        <div class="tmpl-img-wrap">
          <img src="${esc(t.preview_url)}" alt="${esc(t.name)}" loading="lazy">
          <div class="tmpl-check">${cfIcon('check', 'ico-sm')}</div>
        </div>
        <div class="tmpl-meta">
          <div class="tmpl-name">${esc(t.name)}</div>
          <div class="tmpl-tag">${esc(t.tagline)}</div>
        </div>
      </div>`;
  }).join('');
  const cur = state.templates.find((t) => t.id === state.selectedTemplate);
  if (cur) {
    document.getElementById('tmpl-selected-name').textContent = cur.name;
    document.getElementById('dock-tmpl-lbl').textContent = cur.name;
  }
}

function selectTemplate(id) {
  state.selectedTemplate = id;
  renderTemplates();
}

/* ---------- Drag & Drop Media Uploads ---------- */
function setupDropzones() {
  const dz = document.getElementById('video-dropzone');
  if (!dz) return;
  ['dragenter', 'dragover'].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add('dragover'); }));
  ['dragleave', 'drop'].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove('dragover'); }));
  dz.addEventListener('drop', (e) => {
    const f = e.dataTransfer?.files?.[0];
    if (f) uploadFileToInput(f, 'inp-url', 'inp-video-msg');
  });
}

async function uploadFileToInput(file, inputId, msgId) {
  const msgEl = msgId ? document.getElementById(msgId) : null;
  if (msgEl) msgEl.textContent = `Uploading ${file.name}…`;
  const fd = new FormData();
  fd.append('file', file);
  try {
    const data = await api('/api/media/upload', { method: 'POST', body: fd });
    document.getElementById(inputId).value = data.path;
    if (msgEl) msgEl.textContent = `Ready: ${data.filename}`;
    toast(`Uploaded ${data.filename}`, 'ok');
  } catch (err) {
    if (msgEl) msgEl.textContent = err.message;
    toast(err.message, 'err');
  }
}

function uploadSourceVideo(input) {
  if (input.files?.[0]) uploadFileToInput(input.files[0], 'inp-url', 'inp-video-msg');
}
function uploadBgMusic(input) {
  if (input.files?.[0]) uploadFileToInput(input.files[0], 'inp-music-path', '');
}

/* ---------- Pre-Flight Readiness & System Diagnostics ---------- */
function updatePreflight() {
  const strip = document.getElementById('preflight-strip');
  if (!strip) return;
  const d = state.diagnostics;
  if (!d) { strip.innerHTML = '<span class="pf-pill">Checking engine…</span>'; return; }
  const pills = [];
  pills.push(`<span class="pf-pill ${d.ffmpeg ? 'ok' : 'warn'}">${d.ffmpeg ? 'FFmpeg OK' : 'FFmpeg Missing'}</span>`);
  pills.push(`<span class="pf-pill ${d.whisper_offline ? 'ok' : 'warn'}">${d.whisper_offline ? 'Whisper Offline' : 'Whisper Online'}</span>`);
  pills.push(`<span class="pf-pill ${d.ai_keys_configured > 0 ? 'ok' : 'warn'}">${d.ai_keys_configured > 0 ? `AI Keys: ${d.ai_keys_configured}` : 'No AI Key'}</span>`);
  pills.push(`<span class="pf-pill ${d.disk_free_gb >= 2 ? 'ok' : 'warn'}">${d.disk_free_gb} GB Free</span>`);
  if (state.mode === 'full_caption') {
    pills.push('<span class="pf-pill warn">TikTok max 10 min · saves Draft</span>');
  }
  strip.innerHTML = pills.join('');
}

async function loadDiagnostics() {
  try {
    const d = await api('/api/system/diagnostics');
    state.diagnostics = d;
    document.getElementById('brand-ver').textContent = `Studio v${d.version}`;
    // Rail live dots
    const setDot = (dotId, lblId, ok, txt) => {
      const dot = document.getElementById(dotId);
      const lbl = document.getElementById(lblId);
      if (dot) dot.className = `dot ${ok ? 'ok' : 'warn'}`;
      if (lbl) lbl.textContent = txt;
    };
    setDot('dot-ai', 'foot-ai', d.ai_keys_configured > 0, d.ai_keys_configured > 0 ? `${d.ai_provider}` : 'No Key');
    setDot('dot-whisper', 'foot-whisper', d.whisper_offline, d.whisper_offline ? 'Offline' : 'Online');
    setDot('dot-yt', 'foot-yt', !!d.accounts?.youtube, d.accounts?.youtube ? 'Connected' : 'Off');
    setDot('dot-tt', 'foot-tt', !!d.accounts?.tiktok, d.accounts?.tiktok ? 'Connected' : 'Off');

    const grid = document.getElementById('diag-grid');
    if (grid) {
      const tile = (k, v, cls = '') => `<div class="diag-tile"><div class="diag-k">${esc(k)}</div><div class="diag-v ${cls}">${esc(v)}</div></div>`;
      grid.innerHTML = [
        tile('Version', `v${d.version}`, 'ok'),
        tile('FFmpeg / Probe', d.ffmpeg && d.ffprobe ? 'Ready' : 'Missing', d.ffmpeg && d.ffprobe ? 'ok' : 'err'),
        tile('yt-dlp', d.yt_dlp ? 'Ready' : 'Missing', d.yt_dlp ? 'ok' : 'err'),
        tile('Whisper Tiny', d.whisper_offline ? 'Bundled Offline' : 'Not Bundled', d.whisper_offline ? 'ok' : 'err'),
        tile('Silero VAD ONNX', d.vad_onnx ? 'Bundled' : 'Missing', d.vad_onnx ? 'ok' : 'err'),
        tile('Disk Free', `${d.disk_free_gb} GB`, d.disk_free_gb >= 2 ? 'ok' : 'err'),
        tile('AI Keys Pool', `${d.ai_keys_configured} active`, d.ai_keys_configured > 0 ? 'ok' : 'err'),
        tile('Clips / Queue', `${d.clips_count} / ${d.queue_count}`),
      ].join('');
    }
    updatePreflight();
  } catch (_) {}
}

function copyDiagnostics() {
  if (!state.diagnostics) return;
  navigator.clipboard.writeText(JSON.stringify(state.diagnostics, null, 2));
  toast('Diagnostics JSON copied to clipboard', 'ok');
}

/* ---------- License & Onboarding Wizard ---------- */
async function loadLicenseStatus(forceOpen = false) {
  const lic = await api('/api/license/status');
  state.machineId = lic.machine_id;
  state.licenseActivated = !!lic.activated;
  document.getElementById('set-machine-id').textContent = lic.machine_id;
  document.getElementById('wiz-machine-id').textContent = lic.machine_id;

  const pill = document.getElementById('sidebar-lic-pill');
  const txt = document.getElementById('sidebar-lic-text');
  const st = document.getElementById('set-lic-status');
  if (lic.activated) {
    pill.className = 'lic-chip active';
    txt.textContent = `${lic.tier} · ${lic.customer || 'Active'}`;
    st.textContent = `Active (${lic.tier}) · Expires: ${lic.expires_at || 'LIFETIME'}`;
    st.style.color = '#86efac';
    document.getElementById('wiz-close-btn').classList.remove('hidden');
  } else {
    pill.className = 'lic-chip trial';
    txt.textContent = 'License Required';
    st.textContent = 'Locked — activate a CF3 license key to unlock studio.';
    st.style.color = '#fcd34d';
    document.getElementById('wiz-close-btn').classList.add('hidden');
    if (forceOpen) openOnboardingWizard();
  }
}

function copyMachineId() {
  navigator.clipboard.writeText(state.machineId || '');
  toast('Machine-ID copied', 'ok');
}

function openOnboardingWizard() {
  document.getElementById('onboarding-modal').classList.add('open');
  goWizardStep(state.licenseActivated ? 2 : 1);
}
function closeOnboardingWizard() {
  document.getElementById('onboarding-modal').classList.remove('open');
}
function goWizardStep(n) {
  [1, 2, 3, 4].forEach((i) => {
    document.getElementById('wiz-pane-' + i).classList.toggle('hidden', i !== n);
    const st = document.getElementById('wstep-' + i);
    st.className = 'wiz-step' + (i === n ? ' active' : (i < n ? ' done' : ''));
  });
  if (n === 3) loadAccounts();
}

async function activateLicenseFrom(src) {
  const input = document.getElementById(src === 'wiz' ? 'wiz-license-key' : 'set-license-key');
  const msg = document.getElementById(src === 'wiz' ? 'wiz-lic-msg' : 'set-lic-msg');
  try {
    await api('/api/license/activate', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ license_key: input.value.trim() }),
    });
    msg.textContent = 'License activated.';
    msg.style.color = '#86efac';
    toast('License unlocked successfully', 'ok');
    await loadLicenseStatus(false);
    if (src === 'wiz') goWizardStep(2);
  } catch (err) {
    msg.textContent = err.message;
    msg.style.color = '#fca5a5';
    toast(err.message, 'err');
  }
}

async function finishOnboarding() {
  await api('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...collectSettings(), onboarding_completed: true }) }).catch(() => {});
  closeOnboardingWizard();
  switchTab('create');
}

/* ---------- Settings & Multi-Key AI Pool ---------- */
function addKeyRow(containerId, entry = {}) {
  const box = document.getElementById(containerId);
  if (!box) return;
  const row = document.createElement('div');
  row.className = 'key-row';
  row.innerHTML = `
    <select class="kr-prov">
      <option value="openrouter" ${entry.provider === 'openrouter' ? 'selected' : ''}>OpenRouter</option>
      <option value="gemini" ${entry.provider === 'gemini' ? 'selected' : ''}>Gemini</option>
      <option value="groq" ${entry.provider === 'groq' ? 'selected' : ''}>Groq</option>
    </select>
    <input type="password" class="kr-key mono" placeholder="API key…" value="${esc(entry.api_key || '')}">
    <input type="text" class="kr-label" placeholder="Label (e.g. OR #2)" value="${esc(entry.label || '')}">
    <button class="btn btn-ghost btn-sm" onclick="this.parentElement.remove(); scheduleAutoSaveSettings(200);">${cfIcon('x', 'ico-sm')}</button>`;
  box.appendChild(row);
}

function readKeyRows(containerId) {
  return Array.from(document.querySelectorAll(`#${containerId} .key-row`)).map((r) => ({
    provider: r.querySelector('.kr-prov').value,
    api_key: r.querySelector('.kr-key').value.trim(),
    label: r.querySelector('.kr-label').value.trim(),
  })).filter((k) => k.api_key);
}

function collectSettings() {
  const slotsRaw = document.getElementById('set-daily-slots').value || '17:00, 19:00';
  return {
    ai_provider: document.getElementById('set-ai-provider').value,
    ai_model: document.getElementById('set-ai-model').value.trim(),
    gemini_api_key: document.getElementById('set-gemini-key').value.trim(),
    groq_api_key: document.getElementById('set-groq-key').value.trim(),
    openrouter_api_key: document.getElementById('set-openrouter-key').value.trim(),
    ai_keys: readKeyRows('set-keys-pool'),
    storage_dir: document.getElementById('set-storage-dir').value.trim(),
    daily_slots: slotsRaw.split(',').map((s) => s.trim()).filter(Boolean),
    posts_per_day: parseInt(document.getElementById('inp-posts-per-day').value, 10) || 2,
    caption_language_mode: document.getElementById('inp-lang-mode').value,
    browser_channel: document.getElementById('set-browser').value,
    remote_selectors_url: document.getElementById('set-remote-sel').value.trim(),
    webhook_url: document.getElementById('set-webhook-url').value.trim(),
    meta_page_id: document.getElementById('set-meta-page-id').value.trim(),
    meta_ig_user_id: document.getElementById('set-meta-ig-id').value.trim(),
    meta_access_token: document.getElementById('set-meta-token').value.trim(),
    silent_background_uploads: document.getElementById('set-silent-uploads').checked,
    exact_voice_sync: document.getElementById('set-exact-sync').checked,
    roman_urdu_captions: document.getElementById('set-roman-urdu').checked,
    launch_at_startup: document.getElementById('set-startup').checked,
  };
}

async function loadSettings() {
  const s = await api('/api/settings');
  document.getElementById('set-ai-provider').value = s.ai_provider || 'gemini';
  document.getElementById('set-ai-model').value = s.ai_model || '';
  document.getElementById('set-gemini-key').value = s.gemini_api_key || '';
  document.getElementById('set-groq-key').value = s.groq_api_key || '';
  document.getElementById('set-openrouter-key').value = s.openrouter_api_key || '';
  document.getElementById('set-storage-dir').value = s.storage_dir || '';
  document.getElementById('dash-storage-hint').textContent = s.storage_dir || '';
  document.getElementById('set-daily-slots').value = (s.daily_slots || ['17:00', '19:00']).join(', ');
  document.getElementById('sched-slots-hint').textContent = `Slots: ${(s.daily_slots || ['17:00', '19:00']).join(', ')}`;
  document.getElementById('set-browser').value = s.browser_channel || 'auto';
  document.getElementById('set-remote-sel').value = s.remote_selectors_url || '';
  document.getElementById('set-webhook-url').value = s.webhook_url || '';
  document.getElementById('set-meta-page-id').value = s.meta_page_id || '';
  document.getElementById('set-meta-ig-id').value = s.meta_ig_user_id || '';
  document.getElementById('set-meta-token').value = s.meta_access_token || '';
  document.getElementById('set-silent-uploads').checked = s.silent_background_uploads !== false;
  document.getElementById('set-exact-sync').checked = s.exact_voice_sync !== false;
  document.getElementById('set-roman-urdu').checked = s.roman_urdu_captions !== false;
  document.getElementById('set-startup').checked = !!s.launch_at_startup;
  if (s.posts_per_day) document.getElementById('inp-posts-per-day').value = String(s.posts_per_day);
  if (s.caption_language_mode) document.getElementById('inp-lang-mode').value = s.caption_language_mode;

  const pool = document.getElementById('set-keys-pool');
  pool.innerHTML = '';
  (s.ai_keys || []).forEach((k) => addKeyRow('set-keys-pool', k));
  const wpool = document.getElementById('wiz-keys-pool');
  wpool.innerHTML = '';
  (s.ai_keys || []).length ? (s.ai_keys || []).forEach((k) => addKeyRow('wiz-keys-pool', k)) : addKeyRow('wiz-keys-pool', { provider: 'openrouter' });
  state.settingsLoaded = true;
}

function scheduleAutoSaveSettings(delayMs = 400) {
  if (!state.settingsLoaded) return;
  if (state.autoSaveTimer) clearTimeout(state.autoSaveTimer);
  state.autoSaveTimer = setTimeout(() => saveSettings(true), delayMs);
}

async function saveSettings(silent = false) {
  try {
    await api('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(collectSettings()) });
    if (!silent) {
      document.getElementById('settings-save-msg').textContent = 'Saved.';
      document.getElementById('settings-save-msg').style.color = '#86efac';
      toast('Settings saved', 'ok');
    }
    loadDiagnostics();
  } catch (err) {
    if (!silent) toast(err.message, 'err');
  }
}

async function saveWizardAIKeys() {
  const keys = readKeyRows('wiz-keys-pool');
  if (!keys.length) {
    document.getElementById('wiz-ai-msg').textContent = 'Add at least one API key.';
    document.getElementById('wiz-ai-msg').style.color = '#fcd34d';
    return;
  }
  const first = keys[0];
  const body = { ...collectSettings(), ai_provider: first.provider, ai_keys: keys };
  if (first.provider === 'openrouter') body.openrouter_api_key = first.api_key;
  if (first.provider === 'gemini') body.gemini_api_key = first.api_key;
  if (first.provider === 'groq') body.groq_api_key = first.api_key;
  await api('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  await loadSettings();
  goWizardStep(3);
}

async function testActiveAIKey() {
  const prov = document.getElementById('set-ai-provider').value;
  const key = document.getElementById(`set-${prov}-key`).value.trim();
  const model = document.getElementById('set-ai-model').value.trim();
  const msg = document.getElementById('ai-test-msg');
  msg.textContent = 'Testing…';
  try {
    const r = await api('/api/settings/test-ai', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ provider: prov, api_key: key, model }) });
    msg.textContent = r.message;
    msg.style.color = r.ok ? '#86efac' : '#fca5a5';
    toast(r.message, r.ok ? 'ok' : 'err');
  } catch (err) {
    msg.textContent = err.message;
    toast(err.message, 'err');
  }
}

async function testAllPoolKeys() {
  const msg = document.getElementById('ai-test-msg');
  msg.textContent = 'Testing pool…';
  try {
    await saveSettings(true);
    const r = await api('/api/ai/keys/test-all', { method: 'POST' });
    const okCount = (r.results || []).filter((x) => x.ok).length;
    msg.textContent = `${okCount}/${(r.results || []).length} keys healthy`;
    msg.style.color = okCount > 0 ? '#86efac' : '#fca5a5';
    toast(msg.textContent, okCount > 0 ? 'ok' : 'warn');
  } catch (err) {
    toast(err.message, 'err');
  }
}

async function discoverFreeModels() {
  const prov = document.getElementById('set-ai-provider').value;
  const key = document.getElementById(`set-${prov}-key`).value.trim();
  const box = document.getElementById('ai-models-chips');
  box.innerHTML = '<span class="muted">Discovering…</span>';
  try {
    const r = await api('/api/ai/models', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ provider: prov, api_key: key }) });
    box.innerHTML = (r.models || []).slice(0, 10).map((m) => `<span class="pill" style="cursor:pointer;" onclick="document.getElementById('set-ai-model').value='${esc(m)}';scheduleAutoSaveSettings(0);">${esc(m)}</span>`).join('');
  } catch (err) {
    box.innerHTML = `<span class="muted">${esc(err.message)}</span>`;
  }
}

async function testMetaGraphToken() {
  const msg = document.getElementById('meta-test-msg');
  msg.textContent = 'Verifying…';
  try {
    const r = await api('/api/settings/test-meta', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        access_token: document.getElementById('set-meta-token').value.trim(),
        page_id: document.getElementById('set-meta-page-id').value.trim(),
        ig_user_id: document.getElementById('set-meta-ig-id').value.trim(),
      }),
    });
    msg.textContent = r.message;
    msg.style.color = r.ok ? '#86efac' : '#fca5a5';
    toast(r.message, r.ok ? 'ok' : 'err');
  } catch (err) {
    msg.textContent = err.message;
    toast(err.message, 'err');
  }
}

/* ---------- Accounts ---------- */
async function loadAccounts() {
  const data = await api('/api/accounts');
  state.accounts = data.accounts || [];
  const renderCard = (a) => `
    <div class="acc-card">
      <div class="acc-top">
        <div>
          <div class="acc-name">${esc(a.name)}</div>
          <div class="acc-state ${a.connected ? 'on' : ''}">${a.connected ? 'Connected' : 'Not connected'} ${a.verified_at ? '· ' + esc(a.verified_at) : ''}</div>
          <div id="acc-msg-${esc(a.id)}" class="muted" style="font-size:11px; margin-top:4px;"></div>
        </div>
        <span class="dot ${a.connected ? 'ok' : ''}"></span>
      </div>
      <div class="acc-btns">
        <button class="btn ${a.connected ? 'btn-secondary' : 'btn-primary'} btn-sm" onclick="connectAcc('${esc(a.id)}', false)">${a.connected ? 'Re-Login' : 'Connect'}</button>
        ${a.connected ? `<button class="btn btn-ghost btn-sm" onclick="verifyAcc('${esc(a.id)}')">Verify</button>` : ''}
        <button class="btn btn-ghost btn-sm" onclick="connectAcc('${esc(a.id)}', true)">Reset</button>
        ${a.connected ? `<button class="btn btn-danger btn-sm" onclick="disconnectAcc('${esc(a.id)}')">Logout</button>` : ''}
      </div>
    </div>`;
  document.getElementById('accounts-grid').innerHTML = state.accounts.map(renderCard).join('');
  const wiz = document.getElementById('wiz-accounts-list');
  if (wiz) wiz.innerHTML = state.accounts.map(renderCard).join('');
  loadDiagnostics();
}

async function connectAcc(plat, reset) {
  try {
    const r = await api(`/api/accounts/connect/${plat}?reset=${reset ? 'true' : 'false'}`, { method: 'POST' });
    const msg = document.getElementById('acc-msg-' + plat);
    if (msg) msg.textContent = r.message;
    toast(`Browser opened for ${plat}`, 'info');
    if (state.connectPollers[plat]) clearInterval(state.connectPollers[plat]);
    state.connectPollers[plat] = setInterval(async () => {
      const st = await api(`/api/accounts/connect-status/${plat}`).catch(() => null);
      if (!st) return;
      const el = document.getElementById('acc-msg-' + plat);
      if (el) el.textContent = st.detail || st.state;
      if (['connected', 'incomplete', 'error'].includes(st.state)) {
        clearInterval(state.connectPollers[plat]);
        loadAccounts();
        toast(st.detail || st.state, st.state === 'connected' ? 'ok' : 'warn');
      }
    }, 2000);
  } catch (err) {
    toast(err.message, 'err');
  }
}

async function verifyAcc(plat) {
  try {
    const r = await api(`/api/accounts/verify/${plat}`, { method: 'POST' });
    toast(r.message, r.ok ? 'ok' : 'warn');
    loadAccounts();
  } catch (err) { toast(err.message, 'err'); }
}

async function verifyAllAccounts() {
  const connected = (state.accounts || []).filter((a) => a.connected);
  if (!connected.length) { toast('No connected accounts to verify yet', 'warn'); return; }
  toast(`Verifying ${connected.length} connected session(s)…`, 'info');
  for (const a of connected) {
    try {
      const r = await api(`/api/accounts/verify/${a.id}`, { method: 'POST' });
      toast(`${a.name}: ${r.ok ? 'Session Live' : 'Expired — click Re-Login'}`, r.ok ? 'ok' : 'err', 4500);
    } catch (err) {
      toast(`${a.name}: ${err.message}`, 'err', 4500);
    }
  }
  loadAccounts();
}

async function disconnectAcc(plat) {
  await api(`/api/accounts/disconnect/${plat}`, { method: 'POST' });
  toast(`Disconnected ${plat}`, 'info');
  loadAccounts();
}

/* ---------- Scan, Start, Poll & Cancel Pipeline ---------- */
async function scanViralMoments() {
  const url = document.getElementById('inp-url').value.trim();
  if (!url) { toast('Paste a YouTube URL or upload a video first', 'warn'); return; }
  const btn = document.getElementById('btn-scan');
  btn.disabled = true;
  btn.innerHTML = `${cfIcon('search', 'ico-sm')} Scanning…`;
  try {
    const r = await api('/api/analyze', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        source_url: url, clip_count: 6,
        streamer: document.getElementById('inp-streamer').value.trim() || 'Creator',
        game: document.getElementById('inp-game').value.trim() || 'Highlights',
        category: document.getElementById('inp-category').value,
      }),
    });
    state.lastScanId = r.scan_id;
    state.lastScanCandidates = r.candidates || [];
    document.getElementById('scan-meta').textContent = `${r.video_title} · Engine: ${r.engine}`;
    document.getElementById('scan-candidates').innerHTML = state.lastScanCandidates.map((c, i) => `
      <label class="cand-row">
        <input type="checkbox" class="cand-chk" value="${i}" ${i < 3 ? 'checked' : ''} style="margin-top:3px;">
        <span class="cand-score">${esc(c.viral_score)}</span>
        <div style="flex:1;">
          <div style="font-size:12.5px; font-weight:600;">${esc(c.hook)}</div>
          <div class="muted mono" style="font-size:11px;">${esc(c.start_hms)} -> ${esc(c.end_hms)}</div>
        </div>
      </label>`).join('');
    document.getElementById('scan-panel').classList.remove('hidden');
  } catch (err) {
    toast(err.message, 'err');
  } finally {
    btn.disabled = false;
    btn.innerHTML = `${cfIcon('search', 'ico-sm')} Scan Moments`;
  }
}

async function startPipeline(useScanned) {
  const url = document.getElementById('inp-url').value.trim();
  if (!url) { toast('Paste a YouTube URL or upload a local video first', 'warn'); return; }
  let picked = null;
  if (useScanned) {
    picked = Array.from(document.querySelectorAll('.cand-chk:checked')).map((el) => state.lastScanCandidates[parseInt(el.value, 10)]).filter(Boolean);
    if (!picked.length) { toast('Select at least one viral moment', 'warn'); return; }
  }
  const btn = document.getElementById('btn-start');
  btn.disabled = true;
  document.getElementById('job-panel').classList.remove('hidden');
  document.getElementById('btn-cancel-job').classList.remove('hidden');
  document.getElementById('job-fallback-warn').classList.add('hidden');
  document.getElementById('job-logs').textContent = 'Launching pipeline…';
  document.getElementById('job-bar').style.width = '5%';

  try {
    const r = await api('/api/jobs', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        source_url: url,
        template_id: state.selectedTemplate,
        clip_count: parseInt(document.getElementById('inp-count').value, 10) || 3,
        streamer: document.getElementById('inp-streamer').value.trim() || 'Creator',
        game: document.getElementById('inp-game').value.trim() || 'Highlights',
        category: document.getElementById('inp-category').value,
        preset_name: document.getElementById('inp-preset').value,
        auto_upload_first: document.getElementById('inp-autoupload').checked,
        auto_schedule_rest: document.getElementById('inp-autosched-rest').checked,
        trim_silence: document.getElementById('inp-trim-silence').checked,
        selected_plans: picked,
        scan_id: useScanned ? state.lastScanId : '',
        mode: state.mode,
        part_count: state.mode === 'parts' ? parseInt(document.getElementById('inp-part-count').value, 10) : 0,
        caption_language_mode: document.getElementById('inp-lang-mode').value,
        bg_music_path: document.getElementById('inp-music-path').value.trim(),
        bg_music_volume: (parseFloat(document.getElementById('inp-music-vol').value) || 12) / 100.0,
        mute_original_audio: document.getElementById('inp-mute-orig').checked,
        posts_per_day: parseInt(document.getElementById('inp-posts-per-day').value, 10) || 2,
        save_as_draft: state.mode === 'full_caption',
      }),
    });
    state.activeJobId = r.job_id;
    if (state.jobPoller) clearInterval(state.jobPoller);
    state.jobPoller = setInterval(pollJob, 900);
  } catch (err) {
    btn.disabled = false;
    document.getElementById('btn-cancel-job').classList.add('hidden');
    document.getElementById('job-stage').textContent = 'Error';
    document.getElementById('job-logs').textContent = err.message;
    toast(err.message, 'err');
  }
}

async function cancelActiveJob() {
  if (!state.activeJobId) return;
  try {
    await api(`/api/jobs/${state.activeJobId}/cancel`, { method: 'POST' });
    toast('Cancel signal sent — stopping safely…', 'warn');
  } catch (err) { toast(err.message, 'err'); }
}

function updateStepper(stageText, pct) {
  const s = String(stageText || '').toLowerCase();
  const idx = s.includes('publish') || s.includes('upload') || pct >= 94 ? 5
    : s.includes('render') ? 4
    : s.includes('ai') || s.includes('seo') || s.includes('roman') ? 3
    : s.includes('transcrib') || s.includes('caption') ? 2 : 1;
  for (let i = 1; i <= 5; i++) {
    const el = document.getElementById('st-' + i);
    if (!el) continue;
    el.className = 'step-seg' + (pct >= 100 || i < idx ? ' done' : (i === idx ? ' active' : ''));
  }
}

async function pollJob() {
  if (!state.activeJobId) return;
  try {
    const job = await api(`/api/jobs/${state.activeJobId}`);
    document.getElementById('job-stage').textContent = `${job.stage} · ${job.progress}%`;
    document.getElementById('job-bar').style.width = job.progress + '%';
    document.getElementById('job-live-status').textContent = job.live_status || '';
    updateStepper(job.stage, job.progress);
    if (job.fallback_reason) {
      const wb = document.getElementById('job-fallback-warn');
      wb.classList.remove('hidden');
      wb.textContent = `AI Fallback Active: ${job.fallback_reason}`;
    }
    const logEl = document.getElementById('job-logs');
    logEl.textContent = (job.logs || []).join('\n');
    logEl.scrollTop = logEl.scrollHeight;

    if (['completed', 'failed', 'cancelled'].includes(job.status)) {
      clearInterval(state.jobPoller);
      document.getElementById('btn-start').disabled = false;
      document.getElementById('btn-cancel-job').classList.add('hidden');
      await Promise.all([loadClips(), loadSchedule()]);
      if (job.status === 'completed') {
        toast('Job completed', 'ok');
        setTimeout(() => switchTab('dashboard'), 700);
      } else if (job.status === 'failed') {
        toast(job.error || 'Pipeline failed', 'err', 5500);
      } else {
        toast('Job cancelled', 'warn');
      }
    }
  } catch (_) {}
}

/* ---------- Tab 2: Uniform Library & Slide-Over Inspector ---------- */
function setClipFilter(f, btn) {
  state.clipFilter = f;
  document.querySelectorAll('#tab-dashboard .seg-btn').forEach((b) => {
    b.classList.toggle('active', b === btn || b.dataset.cfilter === f);
  });
  renderClips();
}

function jumpClipFilter(f) {
  state.clipFilter = f;
  document.querySelectorAll('#tab-dashboard .seg-btn').forEach((b) => {
    b.classList.toggle('active', b.dataset.cfilter === f);
  });
  renderClips();
}

async function loadClips() {
  const data = await api('/api/clips');
  state.clips = data.clips || [];
  document.getElementById('clip-badge').textContent = state.clips.length;
  renderClips();
}

function renderClips() {
  const kpiBox = document.getElementById('lib-kpis');
  if (kpiBox) {
    const total = state.clips.length;
    const drafts = state.clips.filter((c) => c.is_draft && !c.uploaded).length;
    const sched = state.clips.filter((c) => !!c.next_scheduled_at).length;
    const uploaded = state.clips.filter((c) => !!c.uploaded).length;
    const failed = state.clips.filter((c) => Object.values(c.uploads || {}).some((u) => u.status === 'failed')).length;
    kpiBox.innerHTML = `
      <div class="kpi-tile" onclick="jumpClipFilter('all')"><div class="kpi-label">Total Clips</div><div class="kpi-val">${total}</div></div>
      <div class="kpi-tile accent" onclick="jumpClipFilter('scheduled')"><div class="kpi-label">Scheduled</div><div class="kpi-val">${sched}</div></div>
      <div class="kpi-tile" onclick="jumpClipFilter('drafts')"><div class="kpi-label">Drafts</div><div class="kpi-val">${drafts}</div></div>
      <div class="kpi-tile ok" onclick="jumpClipFilter('uploaded')"><div class="kpi-label">Uploaded</div><div class="kpi-val">${uploaded}</div></div>
      <div class="kpi-tile err" onclick="jumpClipFilter('failed')"><div class="kpi-label">Needs Retry</div><div class="kpi-val">${failed}</div></div>`;
  }

  const grid = document.getElementById('clips-grid');
  const list = state.clips.filter((c) => {
    if (state.clipFilter === 'drafts') return c.is_draft && !c.uploaded;
    if (state.clipFilter === 'scheduled') return !!c.next_scheduled_at;
    if (state.clipFilter === 'parts') return c.mode === 'parts' || !!c.part_label;
    if (state.clipFilter === 'uploaded') return !!c.uploaded;
    if (state.clipFilter === 'failed') return Object.values(c.uploads || {}).some((u) => u.status === 'failed');
    return true;
  });
  if (!list.length) {
    grid.innerHTML = `<div class="empty">${cfIcon('film', 'ico-lg')}<h3>No items match this filter</h3><p>Create viral clips, caption a full video, or split parts from the Workbench.</p></div>`;
    return;
  }
  grid.innerHTML = list.map((c) => {
    const up = c.uploads || {};
    const hasFailed = Object.values(up).some((u) => u.status === 'failed');
    const kind = c.part_label ? c.part_label : (c.is_draft ? 'Draft' : (c.mode === 'full_caption' ? 'Full' : 'Clip'));
    const pills = ['youtube', 'tiktok', 'instagram', 'facebook'].map((p) => {
      const info = up[p];
      if (!info) return '';
      const short = { youtube: 'YT', tiktok: 'TT', instagram: 'IG', facebook: 'FB' }[p];
      return `<span class="pill ${info.status === 'uploaded' ? 'ok' : 'fail'}" title="${esc(info.message || '')}">${short}: ${info.status === 'uploaded' ? 'OK' : 'Fail'}</span>`;
    }).join('') || '<span class="pill">Local</span>';
    const schedPill = c.next_scheduled_at
      ? `<div class="lib-sched-pill">${cfIcon('clock', 'ico-sm')} ${esc(fmtSchedTime(c.next_scheduled_at))}</div>`
      : '';
    return `
      <div class="lib-card">
        <div class="lib-thumb" onclick="openInspector('${esc(c.id)}','preview')">
          <img src="${esc(c.thumbnail_url)}" alt="" loading="lazy">
          <div class="lib-play-overlay"><div class="lib-play-btn">${cfIcon('play', 'ico-lg')}</div></div>
          <span class="lib-kind">${esc(kind)}</span>
          <span class="lib-dur">${fmtDur(c.duration_sec)}</span>
        </div>
        <div class="lib-body">
          <div class="lib-title">${esc(c.title || c.youtube_title)}</div>
          <div class="lib-meta"><span>${esc(c.template_name || c.template_id)}</span><span class="mono">${esc((c.ai_engine_used || '').split(' ')[0])}</span></div>
          <div class="plat-pills">${pills}</div>
          ${schedPill}
          <div class="lib-actions">
            <button class="btn btn-secondary btn-sm" onclick="openInspector('${esc(c.id)}','captions')">${cfIcon('edit', 'ico-sm')} Inspect</button>
            <button class="btn btn-ghost btn-sm" onclick="openClipSchedModal('${esc(c.id)}')">${cfIcon('clock', 'ico-sm')} Schedule</button>
            ${hasFailed
              ? `<button class="btn btn-ok btn-sm" onclick="retryFailedClip('${esc(c.id)}')">Retry Failed</button>`
              : `<button class="btn btn-primary btn-sm" onclick="publishClip('${esc(c.id)}',['youtube','tiktok'])">Publish</button>`}
          </div>
        </div>
      </div>`;
  }).join('');
}

async function openInspector(clipId, tab = 'preview') {
  const c = state.clips.find((x) => x.id === clipId);
  if (!c) return;
  state.inspectorId = clipId;
  document.getElementById('ins-title').textContent = c.title || c.youtube_title || clipId;
  document.getElementById('ins-meta').textContent = `${fmtDur(c.duration_sec)} · ${c.template_name || c.template_id} · ${c.ai_engine_used || ''}`;
  document.getElementById('ins-video').src = c.video_url;
  const up = c.uploads || {};
  document.getElementById('ins-plat-details').innerHTML = Object.entries(up).map(([p, info]) => `
    <div class="alert-banner ${info.status === 'uploaded' ? '' : 'err'}" style="${info.status === 'uploaded' ? 'background:var(--ok-soft);border:1px solid var(--ok-border);color:#86efac;' : ''}">
      <strong>${esc(p.toUpperCase())}:</strong> ${esc(info.status === 'uploaded' ? 'Uploaded' : (info.message || 'Failed'))}
    </div>`).join('') || '<p class="muted" style="font-size:12px;">Not uploaded yet.</p>';

  document.getElementById('inspector-bg').classList.add('open');
  switchDrawerTab(tab);

  try {
    const d = await api(`/api/clips/${clipId}/draft`);
    document.getElementById('ins-srt').value = d.srt_text || '';
    document.getElementById('ins-yt-title').value = d.clip?.youtube_title || '';
    document.getElementById('ins-yt-desc').value = d.clip?.youtube_description || '';
    document.getElementById('ins-tt-cap').value = d.clip?.tiktok_caption || '';
  } catch (err) { toast(err.message, 'err'); }

  try {
    const pr = await api(`/api/clips/${clipId}/proofs`);
    const list = pr.proofs || [];
    document.getElementById('ins-proofs-list').innerHTML = list.length
      ? list.map((x) => `<div class="proof-card"><img src="${esc(x.url)}" alt="${esc(x.name)}"><div>${esc(x.name)}</div></div>`).join('')
      : '<p class="muted" style="font-size:12px;">No proof or error screenshots saved for this clip yet.</p>';
  } catch (_) {}
}

function closeInspector() {
  document.getElementById('inspector-bg').classList.remove('open');
  const v = document.getElementById('ins-video');
  if (v) { v.pause(); v.src = ''; }
}

function switchDrawerTab(name) {
  document.querySelectorAll('.dtab').forEach((b) => b.classList.toggle('active', b.dataset.dtab === name));
  ['preview', 'captions', 'seo', 'proofs'].forEach((t) => document.getElementById('dpane-' + t).classList.toggle('hidden', t !== name));
}

async function saveInspectorDraft(reburn) {
  if (!state.inspectorId) return;
  const btn = document.getElementById(reburn ? 'ins-reburn-btn' : 'ins-save-btn');
  btn.disabled = true;
  try {
    await api(`/api/clips/${state.inspectorId}/update-draft`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        youtube_title: document.getElementById('ins-yt-title').value.trim(),
        youtube_description: document.getElementById('ins-yt-desc').value,
        tiktok_caption: document.getElementById('ins-tt-cap').value,
        instagram_caption: document.getElementById('ins-tt-cap').value,
        srt_text: document.getElementById('ins-srt').value,
        reburn,
      }),
    });
    toast(reburn ? 'Draft saved & video re-burned' : 'Draft saved', 'ok');
    loadClips();
    if (reburn) {
      const v = document.getElementById('ins-video');
      v.src = `/api/clips/${state.inspectorId}/video?t=${Date.now()}`;
    }
  } catch (err) { toast(err.message, 'err'); }
  finally { btn.disabled = false; }
}

async function deleteCurrentClip() {
  if (!state.inspectorId) return;
  try {
    await api(`/api/clips/${state.inspectorId}`, { method: 'DELETE' });
    toast('Removed clip from library', 'info');
    closeInspector();
    loadClips();
  } catch (err) { toast(err.message, 'err'); }
}

async function publishClip(clipId, platforms) {
  toast(`Publishing ${clipId} to ${platforms.join(', ')}…`, 'info');
  try {
    await api(`/api/clips/${clipId}/publish`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ platforms }) });
    toast('Publish attempt finished — check statuses', 'ok');
    loadClips();
  } catch (err) { toast(err.message, 'err'); loadClips(); }
}

async function retryFailedClip(clipId) {
  toast('Retrying failed platforms only…', 'info');
  try {
    const r = await api(`/api/clips/${clipId}/retry-failed`, { method: 'POST' });
    toast(`Retried: ${(r.retried || []).join(', ') || 'none'}`, 'ok');
    loadClips();
  } catch (err) { toast(err.message, 'err'); loadClips(); }
}

/* ---------- Schedule Modal & Tab 3 Smart Queue ---------- */
function openClipSchedModal(clipId) {
  if (!clipId) return;
  state.schedClipId = clipId;
  document.getElementById('csm-msg').textContent = '';
  const dtInp = document.getElementById('csm-dt');
  if (dtInp && !dtInp.value) dtInp.value = defaultNextHourLocal();
  const c = state.clips.find((x) => x.id === clipId);
  const ex = document.getElementById('csm-existing');
  if (ex) {
    if (c && c.next_scheduled_at) {
      ex.textContent = `Already scheduled for ${fmtSchedTime(c.next_scheduled_at)}. Scheduling again adds a new slot.`;
      ex.classList.remove('hidden');
    } else {
      ex.classList.add('hidden');
    }
  }
  document.getElementById('clip-sched-modal').classList.add('open');
}
function closeClipSchedModal() { document.getElementById('clip-sched-modal').classList.remove('open'); }
async function confirmClipSchedule() {
  const plats = Array.from(document.querySelectorAll('.csm-plat:checked')).map((el) => el.value);
  try {
    const r = await api(`/api/clips/${state.schedClipId}/schedule`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ platforms: plats, schedule_mode: document.getElementById('csm-mode').value, scheduled_at: document.getElementById('csm-dt').value }),
    });
    toast(`Scheduled for ${fmtSchedTime(r.post.scheduled_at)}`, 'ok');
    closeClipSchedModal();
    await Promise.all([loadSchedule(), loadClips()]);
  } catch (err) {
    document.getElementById('csm-msg').textContent = err.message;
    toast(err.message, 'err');
  }
}

function openReschedModal(postId) {
  const p = state.queue.find((x) => x.id === postId);
  if (!p) return;
  state.reschedPostId = postId;
  document.getElementById('rsm-media').textContent = `${p.media_name || p.id} · currently ${fmtSchedTime(p.scheduled_at)}`;
  document.getElementById('rsm-dt').value = (p.scheduled_at || '').slice(0, 16) || defaultNextHourLocal();
  document.getElementById('rsm-msg').textContent = '';
  const curPlats = new Set(p.platforms || []);
  document.querySelectorAll('.rsm-plat').forEach((el) => { el.checked = curPlats.has(el.value); });
  document.getElementById('resched-modal').classList.add('open');
}
function closeReschedModal() { document.getElementById('resched-modal').classList.remove('open'); }
async function confirmReschedule() {
  if (!state.reschedPostId) return;
  const dt = document.getElementById('rsm-dt').value;
  const plats = Array.from(document.querySelectorAll('.rsm-plat:checked')).map((el) => el.value);
  try {
    const r = await api(`/api/schedule/${state.reschedPostId}`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ scheduled_at: dt, platforms: plats }),
    });
    toast(`Rescheduled to ${fmtSchedTime(r.post.scheduled_at)}`, 'ok');
    closeReschedModal();
    await Promise.all([loadSchedule(), loadClips()]);
  } catch (err) {
    document.getElementById('rsm-msg').textContent = err.message;
    toast(err.message, 'err');
  }
}

function toggleCustomDate() {
  toggleModalCustomDate('sched-mode', 'sched-datetime');
}

async function enableStartupTrayQuick() {
  const cb = document.getElementById('set-startup');
  if (cb) cb.checked = true;
  await saveSettings(true);
  toast('Startup System Tray enabled so scheduled posts run after reboot', 'ok');
  loadSchedule();
}

async function uploadScheduledMedia() {
  const f = document.getElementById('sched-file-input').files?.[0];
  if (!f) return;
  const fd = new FormData();
  fd.append('file', f);
  try {
    const r = await api('/api/schedule/upload-media', { method: 'POST', body: fd });
    document.getElementById('sched-media-path').value = r.media_path;
    document.getElementById('sched-upload-status').textContent = `Uploaded ${r.filename}`;
    toast('Media ready for queue', 'ok');
  } catch (err) { toast(err.message, 'err'); }
}

async function createScheduledPost() {
  const plats = Array.from(document.querySelectorAll('.sched-plat:checked')).map((el) => el.value);
  try {
    const r = await api('/api/schedule', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        media_path: document.getElementById('sched-media-path').value.trim(),
        caption: document.getElementById('sched-caption').value.trim(),
        platforms: plats,
        schedule_mode: document.getElementById('sched-mode').value,
        scheduled_at: document.getElementById('sched-datetime').value,
      }),
    });
    toast(`Added to queue for ${r.post.scheduled_at}`, 'ok');
    document.getElementById('sched-caption').value = '';
    loadSchedule();
  } catch (err) { toast(err.message, 'err'); }
}

function setQueueFilter(f, btn) {
  state.queueFilter = f;
  btn.parentElement.querySelectorAll('.seg-btn').forEach((b) => b.classList.remove('active'));
  btn.classList.add('active');
  renderSchedule();
}

async function loadSchedule() {
  const data = await api('/api/schedule');
  state.queue = data.posts || [];
  state.schedMeta = {
    counts: data.counts || { overdue: 0, pending: 0, partial: 0, posted: 0 },
    launch_at_startup: !!data.launch_at_startup,
    scheduler_running: data.scheduler_running !== false,
  };
  document.getElementById('sched-badge').textContent = state.queue.filter((p) => p.status === 'pending').length;
  renderSchedule();
}

function renderSchedule() {
  const healthEl = document.getElementById('sched-health-bar');
  if (healthEl) {
    const running = state.schedMeta.scheduler_running;
    const startup = state.schedMeta.launch_at_startup;
    healthEl.innerHTML = `
      <div class="sched-health-left">
        <span class="pulse-dot ${running ? '' : 'off'}"></span>
        <strong>${running ? 'Auto-Scheduler Active' : 'Auto-Scheduler Paused'}</strong>
        <span class="muted">Checks queue every 25s · Keep app open (or minimized in tray) for exact-time posts.</span>
      </div>
      <div>
        ${startup
          ? '<span class="pill ok">Startup Tray ON</span>'
          : '<button class="btn btn-secondary btn-sm" onclick="enableStartupTrayQuick()">Enable Startup Tray</button>'}
      </div>`;
  }

  const kpiEl = document.getElementById('sched-kpis');
  if (kpiEl) {
    const c = state.schedMeta.counts || { overdue: 0, pending: 0, partial: 0, posted: 0 };
    kpiEl.innerHTML = `
      <div class="kpi-tile accent" onclick="setQueueFilterKey('pending')"><div class="kpi-label">Pending</div><div class="kpi-val">${c.pending}</div></div>
      <div class="kpi-tile warn" onclick="setQueueFilterKey('pending')"><div class="kpi-label">Overdue</div><div class="kpi-val">${c.overdue}</div></div>
      <div class="kpi-tile err" onclick="setQueueFilterKey('partial')"><div class="kpi-label">Partial / Failed</div><div class="kpi-val">${c.partial}</div></div>
      <div class="kpi-tile ok" onclick="setQueueFilterKey('posted')"><div class="kpi-label">Posted</div><div class="kpi-val">${c.posted}</div></div>`;
  }

  const box = document.getElementById('sched-list');
  const list = state.queue.filter((p) => {
    if (state.queueFilter === 'pending') return p.status === 'pending';
    if (state.queueFilter === 'partial') return p.status === 'partial' || p.status === 'failed';
    if (state.queueFilter === 'posted') return p.status === 'posted';
    return true;
  });
  if (!list.length) {
    box.innerHTML = `<div class="empty">${cfIcon('clock', 'ico-lg')}<h3>Queue is empty</h3><p>Scheduled clips and sequential parts will appear here.</p></div>`;
    return;
  }
  box.innerHTML = list.map((p) => {
    const res = p.results || {};
    const rel = p.status === 'pending' ? fmtRelativeTime(p.scheduled_at) : { label: '', overdue: false };
    const pills = (p.platforms || []).map((pl) => {
      const info = res[pl];
      if (!info) return `<span class="pill">${esc(pl.toUpperCase())}: Pending</span>`;
      const ok = info.status === 'posted';
      return `<span class="pill ${ok ? 'ok' : 'fail'}" title="${esc(info.detail || '')}">${esc(pl.toUpperCase())}: ${ok ? 'Posted' : 'Failed'}</span>`;
    }).join('');
    const hasPartial = p.status === 'partial' || p.status === 'failed';
    const proofBtn = p.clip_id
      ? `<button class="btn btn-ghost btn-sm" onclick="openInspector('${esc(p.clip_id)}','proofs')">Proofs</button>`
      : '';
    return `
      <div class="q-row ${rel.overdue ? 'overdue' : ''}">
        <div class="q-main">
          <div class="q-head">
            <div class="q-time-box">
              ${cfIcon('clock', 'ico-sm')}
              <span class="q-time">${esc(fmtSchedTime(p.scheduled_at))}</span>
              ${rel.label ? `<span class="q-rel ${rel.overdue ? 'overdue' : ''}">${esc(rel.label)}</span>` : ''}
            </div>
            <span class="pill ${p.status === 'posted' ? 'ok' : (hasPartial ? 'warn' : '')}">${esc(p.status.toUpperCase())}</span>
            <span class="muted mono" style="font-size:11px;">${esc(p.media_name || '')}</span>
          </div>
          <div class="q-cap">${esc(p.caption || '')}</div>
          <div class="plat-pills">${pills}</div>
          ${p.last_error ? `<div style="font-size:11px; color:#fca5a5; margin-top:6px;">${esc(p.last_error)}</div>` : ''}
        </div>
        <div class="q-actions">
          ${p.status !== 'posted' ? `<button class="btn btn-ghost btn-sm" onclick="openReschedModal('${esc(p.id)}')">Edit Time</button>` : ''}
          ${proofBtn}
          ${hasPartial
            ? `<button class="btn btn-ok btn-sm" onclick="retryFailedQueue('${esc(p.id)}')">Retry Failed Only</button>`
            : `<button class="btn btn-secondary btn-sm" onclick="runQueueNow('${esc(p.id)}')">Post Now</button>`}
          <button class="btn btn-danger btn-sm" onclick="deleteQueueItem('${esc(p.id)}')">${cfIcon('trash', 'ico-sm')}</button>
        </div>
      </div>`;
  }).join('');
}

function setQueueFilterKey(f) {
  state.queueFilter = f;
  renderSchedule();
}

async function runQueueNow(id) {
  await api(`/api/schedule/${id}/run-now`, { method: 'POST' });
  toast('Started publishing scheduled post…', 'info');
  setTimeout(() => { loadSchedule(); loadClips(); }, 2500);
}
async function retryFailedQueue(id) {
  await api(`/api/schedule/${id}/retry-failed`, { method: 'POST' });
  toast('Retrying ONLY failed platforms (no duplicates)…', 'ok');
  setTimeout(() => { loadSchedule(); loadClips(); }, 2500);
}
async function deleteQueueItem(id) {
  await api(`/api/schedule/${id}`, { method: 'DELETE' });
  toast('Removed from queue', 'info');
  await Promise.all([loadSchedule(), loadClips()]);
}

/* ---------- Boot ---------- */
window.addEventListener('DOMContentLoaded', async () => {
  hydrateIcons(document);
  setupDropzones();
  setTimeout(dismissIntro, 1150);
  try {
    await Promise.all([loadTemplates(), loadSettings(), loadLicenseStatus(true)]);
    await Promise.all([loadClips(), loadSchedule(), loadAccounts(), loadDiagnostics()]);
  } catch (err) {
    toast(err.message, 'err');
  }
});
