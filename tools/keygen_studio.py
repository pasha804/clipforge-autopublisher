#!/usr/bin/env python3
"""Owner-Only ClipForge Seller License KeyGen Studio (Desktop GUI + Buyer CRM Ledger).

Strictly for the software owner — NEVER ship this tool or secret.key to buyers!
"""

import csv
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import secrets
import socket
import sys
import threading
import time
import webbrowser

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel
import uvicorn

# Support both direct repo execution and PyInstaller frozen EXE
if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
else:
    ROOT_DIR = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(ROOT_DIR / "src"))
    APP_DIR = Path(os.environ.get("CLIPFORGE_KEYGEN_DIR", r"E:\location\ClipForge_Seller_KeyGen"))

from clipforge.studio.licensing import (
    generate_license_key,
    get_machine_fingerprint,
    verify_license_key,
)


def _ensure_safe_stdio() -> None:
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def _load_or_create_secret(data_dir: Path) -> str:
    data_dir.mkdir(parents=True, exist_ok=True)
    secret_file = data_dir / "secret.key"
    if secret_file.exists():
        val = secret_file.read_text(encoding="utf-8").strip()
        if len(val) >= 16:
            return val
    new_secret = f"CF-PRIV-{secrets.token_hex(24).upper()}"
    secret_file.write_text(new_secret, encoding="utf-8")
    return new_secret


class IssueKeyPayload(BaseModel):
    customer_name: str
    machine_id: str = "*"
    tier: str = "PRO"
    days_valid: int = 0  # 0 = Lifetime
    price: float = 0.0
    currency: str = "PKR"
    contact: str = ""
    notes: str = ""


class VerifyKeyPayload(BaseModel):
    license_key: str
    machine_id: str = ""


class KeyGenLedger:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.ledger_file = self.data_dir / "seller_ledger.json"
        self._lock = threading.Lock()
        self.secret = _load_or_create_secret(self.data_dir)

    def _read(self) -> list[dict]:
        if not self.ledger_file.exists():
            return []
        try:
            data = json.loads(self.ledger_file.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _write(self, items: list[dict]) -> None:
        self.ledger_file.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")

    def list_entries(self) -> list[dict]:
        with self._lock:
            return list(reversed(self._read()))

    def add_entry(self, entry: dict) -> dict:
        with self._lock:
            items = self._read()
            items.append(entry)
            self._write(items)
            return entry

    def toggle_revoke(self, key_str: str) -> dict | None:
        with self._lock:
            items = self._read()
            for it in items:
                if it.get("license_key") == key_str:
                    it["status"] = "revoked" if it.get("status") != "revoked" else "active"
                    self._write(items)
                    return it
            return None

    def revoked_set(self) -> set[str]:
        with self._lock:
            return {it["license_key"] for it in self._read() if it.get("status") == "revoked"}


KEYGEN_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>ClipForge Seller KeyGen Studio — Owner Only</title>
<style>
  :root {
    --bg: #080B10;
    --surface: #111621;
    --surface2: #182030;
    --border: #253045;
    --text: #F8FAFC;
    --muted: #94A3B8;
    --gold: #F59E0B;
    --emerald: #10B981;
    --crimson: #EF4444;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: 'Segoe UI', system-ui, sans-serif; background: var(--bg); color: var(--text); padding: 24px 32px; max-width: 1320px; margin: 0 auto; }
  .header { display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 1px solid var(--border); padding-bottom: 16px; margin-bottom: 22px; flex-wrap: wrap; gap: 12px; }
  .kicker { font-size: 11px; color: var(--gold); font-weight: 800; letter-spacing: 1.4px; text-transform: uppercase; }
  h1 { font-size: 24px; font-weight: 900; margin-top: 4px; }
  .sub { font-size: 13px; color: var(--muted); margin-top: 3px; }
  .secret-badge { font-family: Consolas, monospace; font-size: 11.5px; background: rgba(16,185,129,0.12); border: 1px solid rgba(16,185,129,0.4); color: #34D399; padding: 7px 12px; border-radius: 8px; }
  .kpi-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-bottom: 20px; }
  .kpi { background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 16px; }
  .kpi-label { font-size: 11px; color: var(--muted); text-transform: uppercase; font-weight: 700; letter-spacing: 0.7px; }
  .kpi-val { font-size: 24px; font-weight: 900; margin-top: 6px; color: var(--text); }
  .grid-main { display: grid; grid-template-columns: 1.25fr 0.95fr; gap: 18px; margin-bottom: 20px; }
  .panel { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 20px; margin-bottom: 18px; }
  .panel-title { font-size: 13px; font-weight: 800; letter-spacing: 0.8px; text-transform: uppercase; color: var(--gold); margin-bottom: 14px; }
  .row-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 12px; }
  .row-3 { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 12px; margin-bottom: 12px; }
  label { display: block; font-size: 12px; color: var(--muted); font-weight: 600; margin-bottom: 5px; }
  input, select, textarea { width: 100%; background: var(--bg); border: 1px solid var(--border); color: var(--text); padding: 10px 12px; border-radius: 7px; font-size: 13.5px; font-family: inherit; outline: none; }
  input:focus, select:focus { border-color: var(--gold); }
  .btn { background: var(--gold); color: #090C10; border: none; padding: 10px 18px; border-radius: 7px; font-size: 13px; font-weight: 800; cursor: pointer; display: inline-flex; align-items: center; gap: 6px; }
  .btn:hover { background: #FBBF24; }
  .btn-emerald { background: var(--emerald); color: #052E16; }
  .btn-emerald:hover { background: #34D399; }
  .btn-secondary { background: var(--surface2); color: var(--text); border: 1px solid var(--border); }
  .btn-secondary:hover { border-color: var(--muted); }
  .btn-danger { background: rgba(239,68,68,0.16); color: #FCA5A5; border: 1px solid rgba(239,68,68,0.4); }
  .btn-sm { padding: 6px 10px; font-size: 11.5px; }
  .key-box { margin-top: 14px; background: #05080D; border: 1.5px solid rgba(245,158,11,0.55); border-radius: 10px; padding: 14px; display: none; }
  .key-val { font-family: Consolas, monospace; font-size: 17px; font-weight: 800; color: var(--gold); letter-spacing: 0.8px; word-break: break-all; }
  table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
  th { text-align: left; color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0.6px; padding: 10px 8px; border-bottom: 1px solid var(--border); }
  td { padding: 10px 8px; border-bottom: 1px solid rgba(37,48,69,0.55); vertical-align: middle; }
  .mono { font-family: Consolas, monospace; font-size: 12px; }
  .pill { font-size: 10.5px; font-weight: 800; padding: 3px 8px; border-radius: 99px; text-transform: uppercase; }
  .pill-active { background: rgba(16,185,129,0.15); color: #34D399; border: 1px solid rgba(16,185,129,0.4); }
  .pill-revoked { background: rgba(239,68,68,0.15); color: #F87171; border: 1px solid rgba(239,68,68,0.4); }
  .msg { font-size: 12.5px; margin-top: 10px; min-height: 18px; }
</style>
</head>
<body>
<div class="header">
  <div>
    <div class="kicker">Owner-Only Commercial Vault · Never Share With Buyers</div>
    <h1>ClipForge Seller KeyGen Studio</h1>
    <div class="sub">Generate device-locked CF3 expiry keys, copy WhatsApp buyer delivery messages, and track all license sales.</div>
  </div>
  <div id="secret-badge" class="secret-badge">Loading Private Vault...</div>
</div>

<div class="kpi-grid">
  <div class="kpi"><div class="kpi-label">Total Keys Sold</div><div class="kpi-val" id="kpi-total">0</div></div>
  <div class="kpi"><div class="kpi-label">Active Licenses</div><div class="kpi-val" style="color:#34D399;" id="kpi-active">0</div></div>
  <div class="kpi"><div class="kpi-label">Revoked Keys</div><div class="kpi-val" style="color:#F87171;" id="kpi-revoked">0</div></div>
  <div class="kpi"><div class="kpi-label">Tracked Revenue</div><div class="kpi-val" style="color:var(--gold);" id="kpi-rev">PKR 0</div></div>
</div>

<div class="grid-main">
  <div class="panel" style="margin-bottom:0;">
    <div class="panel-title">1. Issue New Buyer License Key (CF3)</div>
    <div class="row-2">
      <div>
        <label>Buyer Name / Channel</label>
        <input type="text" id="inp-cust" placeholder="e.g. AliKhan or PashaBuyer">
      </div>
      <div>
        <label>Buyer PC Machine-ID (or * for Multi-PC Agency)</label>
        <div style="display:flex; gap:6px;">
          <input type="text" id="inp-machine" placeholder="e.g. A1B2C3D4E5F6 or *">
          <button class="btn btn-secondary btn-sm" onclick="fillLocalMachine()" title="Insert this PC's Machine-ID for local testing">My PC</button>
        </div>
      </div>
    </div>
    <div class="row-3">
      <div>
        <label>License Tier</label>
        <select id="inp-tier" onchange="onTierChange()">
          <option value="PRO">PRO (Single PC)</option>
          <option value="LIFETIME">LIFETIME VIP</option>
          <option value="AGENCY">AGENCY (Multi-PC)</option>
          <option value="TRIAL1D">1-DAY TRIAL / DEMO</option>
          <option value="BETA">BETA / TESTER</option>
        </select>
      </div>
      <div>
        <label>Validity Duration</label>
        <select id="inp-days">
          <option value="1">1 Day (24-Hour Trial / Test)</option>
          <option value="3">3 Days (Short Trial)</option>
          <option value="7">7 Days (1 Week Trial)</option>
          <option value="30">30 Days (Monthly)</option>
          <option value="90">90 Days (Quarterly)</option>
          <option value="180">180 Days (6 Months)</option>
          <option value="365">365 Days (1 Year)</option>
          <option value="0" selected>Lifetime (Never Expires)</option>
        </select>
      </div>
      <div>
        <label>Price Paid</label>
        <div style="display:flex; gap:6px;">
          <input type="number" id="inp-price" value="5000" min="0" step="1">
          <select id="inp-curr" style="width:86px;">
            <option value="PKR">PKR</option>
            <option value="USD">USD</option>
          </select>
        </div>
      </div>
    </div>
    <div class="row-2">
      <div>
        <label>Buyer WhatsApp / Email (Optional)</label>
        <input type="text" id="inp-contact" placeholder="+92 300 ... or buyer@gmail.com">
      </div>
      <div>
        <label>Payment / Order Note</label>
        <input type="text" id="inp-notes" placeholder="JazzCash / SadaPay / Stripe ref">
      </div>
    </div>
    <div style="display:flex; gap:10px; flex-wrap:wrap; align-items:center;">
      <button class="btn" onclick="issueKey()">⚡ Generate Signed CF3 License Key</button>
      <button class="btn btn-secondary" onclick="applyOneDayPreset()" title="Auto-fill 1-Day Trial tier, 1-Day expiry, and 0 price">🕒 1-Day Trial Preset</button>
    </div>

    <div id="issued-box" class="key-box">
      <div style="font-size:11px; color:var(--muted); text-transform:uppercase; font-weight:700; margin-bottom:6px;">Issued License Key</div>
      <div id="issued-key" class="key-val"></div>
      <div id="issued-meta" style="font-size:12px; color:#CBD5E1; margin-top:6px;"></div>
      <div style="display:flex; gap:8px; margin-top:12px; flex-wrap:wrap;">
        <button class="btn btn-emerald btn-sm" onclick="copyLastKey()">Copy Key Only</button>
        <button class="btn btn-secondary btn-sm" onclick="copyWhatsAppMsg()">📋 Copy Ready WhatsApp Buyer Message</button>
      </div>
      <div id="copy-msg" class="msg" style="color:#34D399;"></div>
    </div>
  </div>

  <div class="panel" style="margin-bottom:0;">
    <div class="panel-title">2. Verify / Decode Any License Key</div>
    <div style="margin-bottom:12px;">
      <label>Paste License Key (CF2-... or CF3-...)</label>
      <input type="text" id="ver-key" class="mono" placeholder="CF3-PRO-ALIKHAN-...">
    </div>
    <div style="margin-bottom:12px;">
      <label>Test Against Machine-ID (Optional — leave blank for this PC)</label>
      <input type="text" id="ver-machine" class="mono" placeholder="Leave blank or paste buyer Machine-ID">
    </div>
    <button class="btn btn-secondary" onclick="verifyKey()">🔍 Verify Signature &amp; Expiry</button>
    <div id="ver-result" class="msg"></div>

    <div style="margin-top:24px; padding-top:16px; border-top:1px solid var(--border);">
      <div class="panel-title" style="margin-bottom:8px;">3. Security &amp; Backup</div>
      <p style="font-size:12px; color:var(--muted); line-height:1.55;">
        Your private HMAC signing secret is stored strictly inside <span class="mono" id="vault-path">...</span> and automatically injected when you compile <strong>ClipForgeStudio.exe</strong>. Never upload <span class="mono">secret.key</span> to GitHub.
      </p>
      <div style="display:flex; gap:8px; margin-top:12px; flex-wrap:wrap;">
        <a class="btn btn-secondary btn-sm" href="/api/ledger/export.csv" style="text-decoration:none;">⬇ Export Sales CSV</a>
        <button class="btn btn-secondary btn-sm" onclick="copyRevokedSnippet()">Copy Revoked Keys Snippet</button>
      </div>
      <div id="sec-msg" class="msg"></div>
    </div>
  </div>
</div>

<div class="panel">
  <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px; flex-wrap:wrap; gap:10px;">
    <div class="panel-title" style="margin:0;">Issued Licenses &amp; Buyer Sales Ledger</div>
    <input type="text" id="search-box" placeholder="Search buyer, Machine-ID, or key..." style="max-width:290px;" oninput="renderLedger()">
  </div>
  <div style="overflow-x:auto;">
    <table>
      <thead>
        <tr>
          <th>Date</th><th>Buyer</th><th>Tier / Expiry</th><th>Machine-ID</th><th>Price</th><th>License Key</th><th>Status</th><th>Actions</th>
        </tr>
      </thead>
      <tbody id="ledger-body"></tbody>
    </table>
  </div>
</div>

<script>
let allEntries = [];
let localMachineId = '';
let lastIssued = null;

async function init() {
  const res = await fetch('/api/info');
  const info = await res.json();
  localMachineId = info.local_machine_id;
  document.getElementById('secret-badge').textContent = `Vault Active · Secret: ${info.secret_preview} · PC: ${info.local_machine_id}`;
  document.getElementById('vault-path').textContent = info.vault_dir;
  loadLedger();
}

function fillLocalMachine() {
  document.getElementById('inp-machine').value = localMachineId;
}

function onTierChange() {
  const t = document.getElementById('inp-tier').value;
  if (t === 'TRIAL1D') {
    document.getElementById('inp-days').value = '1';
    document.getElementById('inp-price').value = '0';
  }
}

function applyOneDayPreset() {
  document.getElementById('inp-tier').value = 'TRIAL1D';
  document.getElementById('inp-days').value = '1';
  document.getElementById('inp-price').value = '0';
  if (!document.getElementById('inp-notes').value.trim()) {
    document.getElementById('inp-notes').value = '1-Day Free Trial / Demo';
  }
}

async function issueKey() {
  const payload = {
    customer_name: document.getElementById('inp-cust').value.trim(),
    machine_id: document.getElementById('inp-machine').value.trim() || '*',
    tier: document.getElementById('inp-tier').value,
    days_valid: parseInt(document.getElementById('inp-days').value, 10) || 0,
    price: parseFloat(document.getElementById('inp-price').value) || 0,
    currency: document.getElementById('inp-curr').value,
    contact: document.getElementById('inp-contact').value.trim(),
    notes: document.getElementById('inp-notes').value.trim(),
  };
  if (!payload.customer_name) { alert('Please enter Buyer Name first.'); return; }
  const res = await fetch('/api/keys/issue', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) { alert(data.detail || 'Error issuing key'); return; }
  lastIssued = data.entry;
  document.getElementById('issued-box').style.display = 'block';
  document.getElementById('issued-key').textContent = data.entry.license_key;
  document.getElementById('issued-meta').textContent = `Buyer: ${data.entry.customer_name} · Tier: ${data.entry.tier} · Expiry: ${data.entry.expires_at} · Machine: ${data.entry.machine_id}`;
  document.getElementById('copy-msg').textContent = '';
  loadLedger();
}

function copyLastKey() {
  if (!lastIssued) return;
  navigator.clipboard.writeText(lastIssued.license_key);
  document.getElementById('copy-msg').textContent = '✓ License key copied to clipboard!';
}

function copyWhatsAppMsg() {
  if (!lastIssued) return;
  const e = lastIssued;
  const isTrial = e.tier === 'TRIAL1D' || Number(e.price || 0) === 0;
  const intro = isTrial
    ? `Here is your *ClipForge Studio (${e.tier})* test / trial license key.`
    : `Thank you for purchasing *ClipForge Studio (${e.tier})*.`;
  const msg = `Assalam-o-Alaikum ${e.customer_name}!\n\n${intro}\n\n*Your Personal License Key:*\n\`${e.license_key}\`\n\n*Valid Until:* ${e.expires_at}\n*Device Lock:* ${e.machine_id === '*' ? 'Multi-PC Agency' : e.machine_id}\n\n*How to Activate:*\n1. Open ClipForge Studio\n2. Go to Tab 5 (AI, License & System)\n3. Paste your key and click Activate!\n\nLet me know if you need any help setting up your AI key or accounts.`;
  navigator.clipboard.writeText(msg);
  document.getElementById('copy-msg').textContent = '✓ Ready-to-send WhatsApp delivery message copied!';
}

async function verifyKey() {
  const res = await fetch('/api/keys/verify', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      license_key: document.getElementById('ver-key').value.trim(),
      machine_id: document.getElementById('ver-machine').value.trim(),
    }),
  });
  const data = await res.json();
  const el = document.getElementById('ver-result');
  el.style.color = data.ok ? '#34D399' : '#F87171';
  el.textContent = data.ok
    ? `✓ VALID (${data.info.tier}) · Customer: ${data.info.customer} · Machine: ${data.info.machine} · Expires: ${data.info.expires_at}`
    : `✗ INVALID: ${data.info.reason}`;
}

async function loadLedger() {
  const res = await fetch('/api/ledger');
  const data = await res.json();
  allEntries = data.entries || [];
  document.getElementById('kpi-total').textContent = data.stats.total;
  document.getElementById('kpi-active').textContent = data.stats.active;
  document.getElementById('kpi-revoked').textContent = data.stats.revoked;
  const revParts = [];
  if (data.stats.pkr > 0) revParts.push(`PKR ${data.stats.pkr.toLocaleString()}`);
  if (data.stats.usd > 0) revParts.push(`$${data.stats.usd.toLocaleString()}`);
  document.getElementById('kpi-rev').textContent = revParts.length ? revParts.join(' + ') : 'PKR 0';
  renderLedger();
}

function renderLedger() {
  const q = (document.getElementById('search-box').value || '').toLowerCase();
  const tbody = document.getElementById('ledger-body');
  tbody.innerHTML = '';
  allEntries
    .filter(e => !q || JSON.stringify(e).toLowerCase().includes(q))
    .forEach(e => {
      const tr = document.createElement('tr');
      const isRev = e.status === 'revoked';
      tr.innerHTML = `
        <td style="color:var(--muted);">${e.created_at || ''}</td>
        <td><strong>${e.customer_name}</strong><div style="font-size:11px; color:var(--muted);">${e.contact || ''}</div></td>
        <td><strong>${e.tier}</strong><div style="font-size:11px; color:var(--muted);">${e.expires_at}</div></td>
        <td class="mono">${e.machine_id}</td>
        <td>${e.currency} ${Number(e.price || 0).toLocaleString()}</td>
        <td class="mono" style="color:var(--gold);">${e.license_key}</td>
        <td><span class="pill ${isRev ? 'pill-revoked' : 'pill-active'}">${e.status}</span></td>
        <td>
          <div style="display:flex; gap:6px;">
            <button class="btn btn-secondary btn-sm" onclick="navigator.clipboard.writeText('${e.license_key}')">Copy</button>
            <button class="btn ${isRev ? 'btn-emerald' : 'btn-danger'} btn-sm" onclick="toggleRevoke('${e.license_key}')">${isRev ? 'Restore' : 'Revoke'}</button>
          </div>
        </td>`;
      tbody.appendChild(tr);
    });
}

async function toggleRevoke(keyStr) {
  await fetch('/api/ledger/toggle-revoke', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ license_key: keyStr }),
  });
  loadLedger();
}

async function copyRevokedSnippet() {
  const rev = allEntries.filter(e => e.status === 'revoked').map(e => `    "${e.license_key}",`);
  const snippet = `REVOKED_KEYS: set[str] = {\n${rev.join('\n')}\n}`;
  navigator.clipboard.writeText(snippet);
  const el = document.getElementById('sec-msg');
  el.style.color = '#34D399';
  el.textContent = `✓ Copied REVOKED_KEYS snippet (${rev.length} revoked keys)!`;
}

init();
</script>
</body>
</html>
"""


def create_keygen_app(data_dir: Path | str | None = None) -> FastAPI:
    vault = Path(data_dir) if data_dir else APP_DIR
    ledger = KeyGenLedger(vault)
    app = FastAPI(title="ClipForge Seller KeyGen Studio", version="3.0.0")

    @app.get("/", response_class=HTMLResponse)
    def index():
        return HTMLResponse(KEYGEN_HTML)

    @app.get("/api/info")
    def api_info():
        sec = ledger.secret
        return {
            "vault_dir": str(vault),
            "secret_preview": f"{sec[:10]}...{sec[-4:]}",
            "local_machine_id": get_machine_fingerprint(),
        }

    @app.post("/api/keys/issue")
    def api_issue_key(payload: IssueKeyPayload):
        cust = payload.customer_name.strip()
        if not cust:
            raise HTTPException(status_code=400, detail="Buyer name is required.")
        days = payload.days_valid if payload.days_valid > 0 else None
        key = generate_license_key(
            customer_name=cust,
            machine_id=payload.machine_id.strip() or "*",
            tier=payload.tier.strip() or "PRO",
            secret=ledger.secret,
            days_valid=days,
            version=3,
        )
        ok, info = verify_license_key(key, machine_id=payload.machine_id.strip() or "*", secret=ledger.secret)
        entry = {
            "license_key": key,
            "customer_name": cust,
            "machine_id": payload.machine_id.strip().upper() or "*",
            "tier": info.get("tier", payload.tier.upper()),
            "expires_at": info.get("expires_at", "LIFETIME"),
            "price": payload.price,
            "currency": payload.currency.upper(),
            "contact": payload.contact.strip(),
            "notes": payload.notes.strip(),
            "status": "active",
            "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        }
        ledger.add_entry(entry)
        return {"ok": ok, "entry": entry}

    @app.post("/api/keys/verify")
    def api_verify_key(payload: VerifyKeyPayload):
        mid = payload.machine_id.strip() or get_machine_fingerprint()
        ok, info = verify_license_key(
            payload.license_key,
            machine_id=mid,
            secret=ledger.secret,
            revoked_keys=ledger.revoked_set(),
        )
        return {"ok": ok, "info": info}

    @app.get("/api/ledger")
    def api_ledger():
        entries = ledger.list_entries()
        pkr = sum(float(e.get("price") or 0) for e in entries if e.get("currency") == "PKR" and e.get("status") != "revoked")
        usd = sum(float(e.get("price") or 0) for e in entries if e.get("currency") == "USD" and e.get("status") != "revoked")
        return {
            "entries": entries,
            "stats": {
                "total": len(entries),
                "active": sum(1 for e in entries if e.get("status") != "revoked"),
                "revoked": sum(1 for e in entries if e.get("status") == "revoked"),
                "pkr": round(pkr, 2),
                "usd": round(usd, 2),
            },
        }

    @app.post("/api/ledger/toggle-revoke")
    def api_toggle_revoke(payload: VerifyKeyPayload):
        updated = ledger.toggle_revoke(payload.license_key.strip().upper())
        if not updated:
            raise HTTPException(status_code=404, detail="License key not found in ledger.")
        return {"entry": updated}

    @app.get("/api/ledger/export.csv")
    def api_export_csv():
        entries = ledger.list_entries()
        buf = io.StringIO()
        cols = ["created_at", "customer_name", "tier", "expires_at", "machine_id", "price", "currency", "contact", "notes", "status", "license_key"]
        writer = csv.DictWriter(buf, fieldnames=cols)
        writer.writeheader()
        for e in entries:
            writer.writerow({c: e.get(c, "") for c in cols})
        return PlainTextResponse(
            buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=clipforge_sales_ledger.csv"},
        )

    return app


def _find_free_port(start: int = 19450) -> int:
    for port in range(start, start + 40):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return start


def main() -> None:
    _ensure_safe_stdio()
    port = _find_free_port()
    url = f"http://127.0.0.1:{port}"
    app = create_keygen_app()
    threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_config=None)


if __name__ == "__main__":
    main()
