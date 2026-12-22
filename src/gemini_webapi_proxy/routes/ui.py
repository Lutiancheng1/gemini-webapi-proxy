"""Built-in self-contained Admin Console & All-in-One Multimodal Playground.

Served at ``GET /admin/ui`` (and ``GET /`` redirects to ``/admin/ui``).
Zero external CDN dependencies — works completely offline/behind proxies.
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, RedirectResponse

from gemini_webapi_proxy import __version__

router = APIRouter(tags=["ui"])

_CONSOLE_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Gemini WebAPI Proxy — All-in-One Console</title>
  <style>
    :root {
      --bg: #0b0d12;
      --surface: #131722;
      --surface-2: #1a2030;
      --border: #273046;
      --text: #e6ecf8;
      --muted: #8b97b1;
      --accent: #5b8cff;
      --accent-2: #7c5cff;
      --ok: #2ecc71;
      --warn: #f39c12;
      --err: #e74c3c;
      --radius: 10px;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }
    header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      padding: 14px 24px;
      background: var(--surface);
      border-bottom: 1px solid var(--border);
      position: sticky;
      top: 0;
      z-index: 20;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 10px;
      font-weight: 700;
      font-size: 16px;
    }
    .badge {
      font-size: 11px;
      padding: 2px 8px;
      border-radius: 999px;
      background: rgba(91, 140, 255, 0.16);
      color: #9bb8ff;
      border: 1px solid rgba(91, 140, 255, 0.35);
    }
    .api-key-box {
      display: flex;
      align-items: center;
      gap: 8px;
    }
    .api-key-box input {
      width: 220px;
      padding: 6px 10px;
      font-size: 13px;
    }
    nav.tabs {
      display: flex;
      gap: 6px;
      padding: 10px 24px;
      background: var(--surface);
      border-bottom: 1px solid var(--border);
      overflow-x: auto;
    }
    nav.tabs button {
      background: transparent;
      color: var(--muted);
      border: 1px solid transparent;
      padding: 8px 14px;
      border-radius: 8px;
      cursor: pointer;
      font-weight: 500;
      white-space: nowrap;
    }
    nav.tabs button:hover { color: var(--text); background: var(--surface-2); }
    nav.tabs button.active {
      color: #fff;
      background: rgba(91, 140, 255, 0.18);
      border-color: rgba(91, 140, 255, 0.45);
    }
    main {
      max-width: 1200px;
      margin: 22px auto;
      padding: 0 20px 60px;
    }
    section.panel { display: none; }
    section.panel.active { display: block; }
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 18px;
      margin-bottom: 18px;
    }
    .card h2 { margin: 0 0 12px; font-size: 16px; }
    .card h3 { margin: 14px 0 8px; font-size: 14px; color: var(--muted); }
    .grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; }
    .grid-3 { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; }
    label { display: block; font-size: 12px; color: var(--muted); margin-bottom: 4px; }
    input, select, textarea {
      width: 100%;
      background: var(--surface-2);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 9px 11px;
      font-size: 13px;
      font-family: inherit;
    }
    textarea { min-height: 90px; resize: vertical; }
    button.btn {
      background: var(--accent);
      color: #fff;
      border: none;
      border-radius: 8px;
      padding: 9px 16px;
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
    }
    button.btn:hover { filter: brightness(1.08); }
    button.btn:disabled { opacity: 0.5; cursor: not-allowed; }
    button.btn-sec {
      background: var(--surface-2);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 7px 12px;
      font-size: 12px;
      cursor: pointer;
    }
    button.btn-danger {
      background: rgba(231, 76, 60, 0.16);
      color: #ff9c92;
      border: 1px solid rgba(231, 76, 60, 0.4);
      border-radius: 8px;
      padding: 6px 10px;
      font-size: 12px;
      cursor: pointer;
    }
    .row { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
    .pill {
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 600;
    }
    .pill.ok { background: rgba(46, 204, 113, 0.16); color: #67e59d; }
    .pill.warn { background: rgba(243, 156, 18, 0.16); color: #f8c471; }
    .pill.err { background: rgba(231, 76, 60, 0.18); color: #ff9c92; }
    table { width: 100%; border-collapse: collapse; font-size: 13px; }
    th, td {
      text-align: left;
      padding: 9px 10px;
      border-bottom: 1px solid var(--border);
    }
    th { color: var(--muted); font-weight: 600; font-size: 12px; }
    pre.out {
      background: #080a0f;
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 12px;
      white-space: pre-wrap;
      word-break: break-word;
      font-size: 13px;
      max-height: 460px;
      overflow: auto;
    }
    .media-box { margin-top: 14px; }
    .media-box img, .media-box video {
      max-width: 100%;
      max-height: 460px;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: #000;
    }
    .media-box audio { width: 100%; margin-top: 8px; }
    .muted { color: var(--muted); font-size: 12px; }
    .status-line { font-size: 13px; color: #9bb8ff; margin-top: 8px; }
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <span>Gemini WebAPI Proxy</span>
      <span class="badge">v__VERSION__</span>
      <span id="healthBadge" class="pill warn">Checking...</span>
    </div>
    <div class="api-key-box">
      <input id="apiKeyInput" type="password" placeholder="Optional API Key (Bearer)" />
      <button class="btn-sec" onclick="saveApiKey()">Save Key</button>
    </div>
  </header>

  <nav class="tabs">
    <button class="active" data-tab="accounts">Accounts &amp; Pool</button>
    <button data-tab="chat">Chat / Search / Canvas</button>
    <button data-tab="image">Image Studio</button>
    <button data-tab="video">Video Studio (Veo)</button>
    <button data-tab="music">Music Studio (Lyria)</button>
    <button data-tab="research">Deep Research</button>
    <button data-tab="sessions">Chats &amp; Skills</button>
  </nav>

  <main>
    <!-- 1. Accounts -->
    <section id="tab-accounts" class="panel active">
      <div class="card">
        <div class="row" style="justify-content:space-between;">
          <h2>Multi-Account Cookie Pool</h2>
          <button class="btn-sec" onclick="loadAccounts()">Refresh</button>
        </div>
        <div id="poolSummary" class="muted" style="margin-bottom:10px;">Loading...</div>
        <div style="overflow-x:auto;">
          <table>
            <thead>
              <tr>
                <th>Account ID</th>
                <th>Label</th>
                <th>Status</th>
                <th>Priority</th>
                <th>Credits</th>
                <th>OK / Fail</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody id="accountsBody"></tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <h2>Add / Update Account</h2>
        <div class="grid-3">
          <div><label>Account ID</label><input id="accId" placeholder="acc-2" /></div>
          <div><label>Label</label><input id="accLabel" placeholder="Google Ultra #2" /></div>
          <div><label>Auth User (/u/N)</label><input id="accAuthUser" type="number" value="0" min="0" /></div>
          <div><label>Priority</label><input id="accPriority" type="number" value="100" min="0" max="1000" /></div>
          <div><label>Custom Proxy (optional)</label><input id="accProxy" placeholder="http://127.0.0.1:7890" /></div>
        </div>
        <div style="margin-top:10px;">
          <label>Full Cookie Header (must include __Secure-1PSID)</label>
          <textarea id="accCookies" placeholder="Paste full browser Cookie header..."></textarea>
        </div>
        <div class="row" style="margin-top:10px;">
          <button class="btn" onclick="upsertAccount()">Validate &amp; Save Account</button>
          <span id="accMsg" class="muted"></span>
        </div>
      </div>
    </section>

    <!-- 2. Chat -->
    <section id="tab-chat" class="panel">
      <div class="card">
        <h2>Chat / Thinking / Search / Canvas</h2>
        <div class="grid-3">
          <div><label>Model</label><select id="chatModel"></select></div>
          <div>
            <label>Tool</label>
            <select id="chatTool">
              <option value="">Auto / None</option>
              <option value="search">Google Search</option>
              <option value="canvas">Canvas</option>
            </select>
          </div>
          <div>
            <label>Reasoning Effort</label>
            <select id="chatEffort">
              <option value="">Default</option>
              <option value="low">low</option>
              <option value="medium">medium</option>
              <option value="high">high</option>
            </select>
          </div>
        </div>
        <div style="margin-top:10px;">
          <label>Prompt</label>
          <textarea id="chatPrompt" placeholder="Ask Gemini anything..."></textarea>
        </div>
        <div class="row" style="margin-top:10px;">
          <label style="display:flex;align-items:center;gap:6px;margin:0;color:var(--text);">
            <input id="chatStream" type="checkbox" checked style="width:auto;" /> Stream SSE
          </label>
          <button class="btn" id="chatSendBtn" onclick="sendChat()">Send</button>
          <span id="chatStatus" class="muted"></span>
        </div>
        <h3>Thinking</h3>
        <pre id="chatThoughts" class="out" style="max-height:160px;color:#b4c0dc;"></pre>
        <h3>Response</h3>
        <pre id="chatOut" class="out"></pre>
      </div>
    </section>

    <!-- 3. Image -->
    <section id="tab-image" class="panel">
      <div class="card">
        <h2>Image Studio (Generate / Edit / GIF)</h2>
        <div class="grid-3">
          <div>
            <label>Model</label>
            <select id="imgModel">
              <option value="gemini-2.5-flash-image">gemini-2.5-flash-image</option>
              <option value="gemini-2.5-pro-image">gemini-2.5-pro-image</option>
              <option value="gemini-auto">gemini-auto</option>
            </select>
          </div>
          <div>
            <label>Aspect Ratio</label>
            <select id="imgAspect">
              <option value="1:1">1:1</option>
              <option value="16:9">16:9</option>
              <option value="9:16">9:16</option>
              <option value="4:3">4:3</option>
              <option value="3:4">3:4</option>
            </select>
          </div>
          <div>
            <label>Format</label>
            <select id="imgFormat">
              <option value="image">Image (PNG/JPG)</option>
              <option value="gif">Animated GIF</option>
            </select>
          </div>
        </div>
        <div style="margin-top:10px;">
          <label>Optional Reference Image (for Edit / Image-to-Image)</label>
          <input id="imgFile" type="file" accept="image/*" />
        </div>
        <div style="margin-top:10px;">
          <label>Prompt</label>
          <textarea id="imgPrompt" placeholder="Describe the image to generate or edit..."></textarea>
        </div>
        <div class="row" style="margin-top:10px;">
          <button class="btn" id="imgBtn" onclick="generateImage()">Generate Image</button>
          <span id="imgStatus" class="status-line"></span>
        </div>
        <div id="imgResult" class="media-box"></div>
      </div>
    </section>

    <!-- 4. Video -->
    <section id="tab-video" class="panel">
      <div class="card">
        <h2>Video Studio (Veo — Text-to-Video &amp; Image-to-Video)</h2>
        <div class="grid-3">
          <div>
            <label>Aspect Ratio</label>
            <select id="vidAspect">
              <option value="16:9">16:9 (Landscape)</option>
              <option value="9:16">9:16 (Portrait)</option>
            </select>
          </div>
          <div>
            <label>Format</label>
            <select id="vidFormat">
              <option value="video">MP4 Video</option>
              <option value="gif">GIF</option>
            </select>
          </div>
          <div>
            <label>Optional Reference Image (I2V)</label>
            <input id="vidFile" type="file" accept="image/*" />
          </div>
        </div>
        <div style="margin-top:10px;">
          <label>Prompt</label>
          <textarea id="vidPrompt" placeholder="A serene ocean wave rolling onto a golden beach at sunset, cinematic 4k"></textarea>
        </div>
        <div class="row" style="margin-top:10px;">
          <button class="btn" id="vidBtn" onclick="generateVideo()">Create Video</button>
          <span id="vidStatus" class="status-line"></span>
        </div>
        <div id="vidResult" class="media-box"></div>
      </div>
    </section>

    <!-- 5. Music -->
    <section id="tab-music" class="panel">
      <div class="card">
        <h2>Music Studio (Lyria)</h2>
        <div class="grid-3">
          <div>
            <label>Duration</label>
            <select id="musDuration">
              <option value="short">short</option>
              <option value="standard">standard</option>
            </select>
          </div>
          <div>
            <label>Vocals</label>
            <select id="musVocals">
              <option value="instrumental">instrumental</option>
              <option value="lyrics">lyrics</option>
              <option value="custom">custom</option>
            </select>
          </div>
          <div>
            <label>Genre</label>
            <select id="musGenre">
              <option value="">Auto</option>
              <option value="lofi">lofi</option>
              <option value="cinematic">cinematic</option>
              <option value="electronic">electronic</option>
              <option value="pop">pop</option>
              <option value="rock">rock</option>
              <option value="jazz_blues">jazz_blues</option>
              <option value="classical">classical</option>
              <option value="ambient">ambient</option>
              <option value="hip_hop">hip_hop</option>
              <option value="kpop">kpop</option>
              <option value="acoustic">acoustic</option>
            </select>
          </div>
        </div>
        <div style="margin-top:10px;">
          <label>Prompt</label>
          <textarea id="musPrompt" placeholder="A calm midnight lofi hip-hop beat for coding"></textarea>
        </div>
        <div class="row" style="margin-top:10px;">
          <button class="btn" id="musBtn" onclick="generateMusic()">Create Music</button>
          <span id="musStatus" class="status-line"></span>
        </div>
        <div id="musResult" class="media-box"></div>
      </div>
    </section>

    <!-- 6. Research -->
    <section id="tab-research" class="panel">
      <div class="card">
        <h2>Deep Research</h2>
        <label>Research Topic</label>
        <textarea id="resPrompt" placeholder="Deep dive into WebGPU vs CUDA for local LLM inference in 2026"></textarea>
        <div class="row" style="margin-top:10px;">
          <button class="btn" id="resBtn" onclick="startResearch()">Launch Deep Research</button>
          <span id="resStatus" class="status-line"></span>
        </div>
        <h3>Report</h3>
        <pre id="resOut" class="out"></pre>
      </div>
    </section>

    <!-- 7. Sessions & Skills -->
    <section id="tab-sessions" class="panel">
      <div class="grid-2">
        <div class="card">
          <div class="row" style="justify-content:space-between;">
            <h2>Gemini Chats</h2>
            <button class="btn-sec" onclick="loadChats()">Refresh</button>
          </div>
          <div id="chatsList" class="muted">Click Refresh to load...</div>
        </div>
        <div class="card">
          <div class="row" style="justify-content:space-between;">
            <h2>Skills (Gems)</h2>
            <button class="btn-sec" onclick="loadSkills()">Refresh</button>
          </div>
          <div id="skillsList" class="muted">Click Refresh to load...</div>
        </div>
      </div>
    </section>
  </main>

  <script>
    const keyInput = document.getElementById("apiKeyInput");
    keyInput.value = localStorage.getItem("gop_api_key") || "";
    function saveApiKey() {
      localStorage.setItem("gop_api_key", keyInput.value.trim());
      loadAll();
    }
    function authHeaders(extra = {}) {
      const k = (localStorage.getItem("gop_api_key") || "").trim();
      return k ? { ...extra, Authorization: "Bearer " + k } : { ...extra };
    }
    async function apiFetch(url, opts = {}) {
      opts.headers = authHeaders(opts.headers || {});
      const r = await fetch(url, opts);
      const ct = r.headers.get("content-type") || "";
      const data = ct.includes("application/json") ? await r.json() : await r.text();
      if (!r.ok) {
        const msg = (data && data.error && data.error.message) || (typeof data === "string" ? data : JSON.stringify(data));
        throw new Error("HTTP " + r.status + ": " + msg);
      }
      return data;
    }

    // Tab switching
    document.querySelectorAll("nav.tabs button").forEach(btn => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("nav.tabs button").forEach(b => b.classList.remove("active"));
        document.querySelectorAll("section.panel").forEach(p => p.classList.remove("active"));
        btn.classList.add("active");
        document.getElementById("tab-" + btn.dataset.tab).classList.add("active");
      });
    });

    async function checkHealth() {
      const el = document.getElementById("healthBadge");
      try {
        await fetch("/health");
        const r = await fetch("/ready");
        if (r.ok) { el.textContent = "Ready"; el.className = "pill ok"; }
        else { el.textContent = "Warming / Needs Cookie"; el.className = "pill warn"; }
      } catch {
        el.textContent = "Offline"; el.className = "pill err";
      }
    }

    async function loadModels() {
      try {
        const data = await apiFetch("/openai/v1/models");
        const sel = document.getElementById("chatModel");
        sel.innerHTML = "";
        (data.data || []).forEach(m => {
          const opt = document.createElement("option");
          opt.value = m.id;
          opt.textContent = m.id;
          sel.appendChild(opt);
        });
      } catch (e) { console.warn(e); }
    }

    async function loadAccounts() {
      try {
        const data = await apiFetch("/admin/accounts");
        document.getElementById("poolSummary").textContent =
          `Strategy: ${data.strategy} | Total: ${data.total_accounts} | Enabled: ${data.enabled_accounts} | Available: ${data.available_accounts} | Cooldown: ${data.cooling_down_accounts}`;
        const tbody = document.getElementById("accountsBody");
        tbody.innerHTML = "";
        (data.accounts || []).forEach(a => {
          const tr = document.createElement("tr");
          const cls = a.status === "ready" ? "ok" : (a.status === "cooling_down" ? "warn" : "err");
          tr.innerHTML = `
            <td><code>${a.account_id}</code></td>
            <td>${a.label || "-"}</td>
            <td><span class="pill ${cls}">${a.status}</span></td>
            <td>${a.priority}</td>
            <td>${a.remaining_credits || "-"}</td>
            <td>${a.success_count} / ${a.failure_count}</td>
            <td class="row">
              <button class="btn-sec" onclick="probeAcc('${a.account_id}')">Probe</button>
              <button class="btn-sec" onclick="resetCooldown('${a.account_id}')">Reset</button>
              <button class="btn-danger" onclick="delAcc('${a.account_id}')">Delete</button>
            </td>`;
          tbody.appendChild(tr);
        });
      } catch (e) {
        document.getElementById("poolSummary").textContent = "Error: " + e.message;
      }
    }

    async function upsertAccount() {
      const msg = document.getElementById("accMsg");
      msg.textContent = "Validating cookies...";
      try {
        await apiFetch("/admin/accounts", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            account_id: document.getElementById("accId").value.trim(),
            label: document.getElementById("accLabel").value.trim() || null,
            auth_user: Number(document.getElementById("accAuthUser").value || 0),
            priority: Number(document.getElementById("accPriority").value || 100),
            proxy: document.getElementById("accProxy").value.trim() || null,
            cookies: document.getElementById("accCookies").value.trim(),
            validate: true,
            persist: true
          })
        });
        msg.textContent = "Saved!";
        document.getElementById("accCookies").value = "";
        loadAccounts();
      } catch (e) { msg.textContent = "Failed: " + e.message; }
    }
    async function probeAcc(id) {
      await apiFetch(`/admin/accounts/${encodeURIComponent(id)}/probe`, { method: "POST" });
      loadAccounts();
    }
    async function resetCooldown(id) {
      await apiFetch(`/admin/accounts/${encodeURIComponent(id)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reset_cooldown: true })
      });
      loadAccounts();
    }
    async function delAcc(id) {
      if (!confirm("Delete account " + id + "?")) return;
      await apiFetch(`/admin/accounts/${encodeURIComponent(id)}`, { method: "DELETE" });
      loadAccounts();
    }

    async function sendChat() {
      const btn = document.getElementById("chatSendBtn");
      const out = document.getElementById("chatOut");
      const th = document.getElementById("chatThoughts");
      const st = document.getElementById("chatStatus");
      out.textContent = ""; th.textContent = ""; st.textContent = "Running...";
      btn.disabled = true;
      const body = {
        model: document.getElementById("chatModel").value || "gemini-hydrogen",
        messages: [{ role: "user", content: document.getElementById("chatPrompt").value }],
        stream: document.getElementById("chatStream").checked
      };
      const eff = document.getElementById("chatEffort").value;
      if (eff) body.reasoning_effort = eff;
      const tool = document.getElementById("chatTool").value;
      if (tool) body.extra_body = { tool };
      try {
        if (!body.stream) {
          const data = await apiFetch("/openai/v1/chat/completions", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body)
          });
          const msg = data.choices[0].message;
          th.textContent = msg.reasoning_content || "";
          out.textContent = msg.content || "";
        } else {
          const resp = await fetch("/openai/v1/chat/completions", {
            method: "POST",
            headers: authHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify(body)
          });
          const reader = resp.body.getReader();
          const dec = new TextDecoder();
          let buf = "";
          while (true) {
            const { value, done } = await reader.read();
            if (done) break;
            buf += dec.decode(value, { stream: true });
            const lines = buf.split("\\n");
            buf = lines.pop();
            for (const line of lines) {
              if (!line.startsWith("data: ")) continue;
              const payload = line.slice(6).trim();
              if (payload === "[DONE]") continue;
              try {
                const j = JSON.parse(payload);
                if (j.error) { out.textContent += "\\n[Error] " + j.error.message; continue; }
                const d = j.choices?.[0]?.delta || {};
                if (d.reasoning_content) th.textContent += d.reasoning_content;
                if (d.content) out.textContent += d.content;
              } catch {}
            }
          }
        }
        st.textContent = "Done";
      } catch (e) { st.textContent = "Error: " + e.message; }
      btn.disabled = false;
    }

    async function generateImage() {
      const btn = document.getElementById("imgBtn");
      const st = document.getElementById("imgStatus");
      const box = document.getElementById("imgResult");
      btn.disabled = true; st.textContent = "Generating image (20-45s)..."; box.innerHTML = "";
      try {
        const fileInput = document.getElementById("imgFile");
        let data;
        if (fileInput.files && fileInput.files[0]) {
          const fd = new FormData();
          fd.append("image", fileInput.files[0]);
          fd.append("prompt", document.getElementById("imgPrompt").value);
          fd.append("model", document.getElementById("imgModel").value);
          fd.append("aspect_ratio", document.getElementById("imgAspect").value);
          fd.append("output_format", document.getElementById("imgFormat").value);
          data = await apiFetch("/openai/v1/images/edits", { method: "POST", body: fd });
        } else {
          data = await apiFetch("/openai/v1/images/generations", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              model: document.getElementById("imgModel").value,
              prompt: document.getElementById("imgPrompt").value,
              aspect_ratio: document.getElementById("imgAspect").value,
              output_format: document.getElementById("imgFormat").value,
              response_format: "b64_json"
            })
          });
        }
        const b64 = data.data?.[0]?.b64_json;
        if (b64) {
          const mime = document.getElementById("imgFormat").value === "gif" ? "image/gif" : "image/png";
          box.innerHTML = `<img src="data:${mime};base64,${b64}" />`;
          st.textContent = "Completed!";
        }
      } catch (e) { st.textContent = "Error: " + e.message; }
      btn.disabled = false;
    }

    async function generateVideo() {
      const btn = document.getElementById("vidBtn");
      const st = document.getElementById("vidStatus");
      const box = document.getElementById("vidResult");
      btn.disabled = true; st.textContent = "Submitting Veo video job..."; box.innerHTML = "";
      try {
        const fileInput = document.getElementById("vidFile");
        let job;
        if (fileInput.files && fileInput.files[0]) {
          const fd = new FormData();
          fd.append("input_reference", fileInput.files[0]);
          fd.append("prompt", document.getElementById("vidPrompt").value);
          fd.append("aspect_ratio", document.getElementById("vidAspect").value);
          fd.append("format", document.getElementById("vidFormat").value);
          job = await apiFetch("/openai/v1/videos", { method: "POST", body: fd });
        } else {
          job = await apiFetch("/openai/v1/videos", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              prompt: document.getElementById("vidPrompt").value,
              aspect_ratio: document.getElementById("vidAspect").value,
              format: document.getElementById("vidFormat").value
            })
          });
        }
        st.textContent = `Job ${job.id}: ${job.status}...`;
        while (job.status === "queued" || job.status === "in_progress") {
          await new Promise(r => setTimeout(r, 4000));
          job = await apiFetch(`/openai/v1/videos/${job.id}`);
          st.textContent = `Job ${job.id}: ${job.status} (${job.progress}%)`;
        }
        if (job.status === "failed") throw new Error(job.error?.message || "Failed");
        st.textContent = `Completed! (${Math.round((job.file_size_bytes || 0)/1024)} KB)`;
        if (job.format === "gif") {
          box.innerHTML = `<img src="${job.content_url}" />`;
        } else {
          box.innerHTML = `<video controls autoplay loop src="${job.content_url}"></video>
            <div style="margin-top:8px;"><a class="btn-sec" href="${job.content_url}" download>Download Video</a></div>`;
        }
      } catch (e) { st.textContent = "Error: " + e.message; }
      btn.disabled = false;
    }

    async function generateMusic() {
      const btn = document.getElementById("musBtn");
      const st = document.getElementById("musStatus");
      const box = document.getElementById("musResult");
      btn.disabled = true; st.textContent = "Submitting Lyria music job..."; box.innerHTML = "";
      try {
        let job = await apiFetch("/openai/v1/audio/music", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            prompt: document.getElementById("musPrompt").value,
            duration: document.getElementById("musDuration").value,
            vocals: document.getElementById("musVocals").value,
            genre: document.getElementById("musGenre").value || null
          })
        });
        st.textContent = `Job ${job.id}: ${job.status}...`;
        while (job.status === "queued" || job.status === "in_progress") {
          await new Promise(r => setTimeout(r, 4000));
          job = await apiFetch(`/openai/v1/audio/music/${job.id}`);
          st.textContent = `Job ${job.id}: ${job.status} (${job.progress}%)`;
        }
        if (job.status === "failed") throw new Error(job.error?.message || "Failed");
        st.textContent = "Completed!";
        let html = "";
        if (job.audio_url) html += `<audio controls src="${job.audio_url}"></audio>`;
        if (job.video_url) html += `<div style="margin-top:10px;"><video controls src="${job.video_url}"></video></div>`;
        box.innerHTML = html;
      } catch (e) { st.textContent = "Error: " + e.message; }
      btn.disabled = false;
    }

    async function startResearch() {
      const btn = document.getElementById("resBtn");
      const st = document.getElementById("resStatus");
      const out = document.getElementById("resOut");
      btn.disabled = true; st.textContent = "Starting Deep Research..."; out.textContent = "";
      try {
        let job = await apiFetch("/openai/v1/research", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ prompt: document.getElementById("resPrompt").value, auto_confirm: true })
        });
        while (["queued", "planning", "in_progress"].includes(job.status)) {
          st.textContent = `Job ${job.id}: ${job.status}...`;
          await new Promise(r => setTimeout(r, 6000));
          job = await apiFetch(`/openai/v1/research/${job.id}`);
        }
        if (job.status === "failed") throw new Error(job.error?.message || "Failed");
        st.textContent = "Completed!";
        let text = job.report || "";
        if (job.citations && job.citations.length) {
          text += "\\n\\n---\\nSources:\\n" + job.citations.map(c => `[${c.id}] ${c.title || ""} ${c.url || ""}`).join("\\n");
        }
        out.textContent = text;
      } catch (e) { st.textContent = "Error: " + e.message; }
      btn.disabled = false;
    }

    async function loadChats() {
      const el = document.getElementById("chatsList");
      el.textContent = "Loading...";
      try {
        const d = await apiFetch("/openai/v1/chats");
        el.innerHTML = (d.data || []).slice(0, 20).map(c =>
          `<div class="row" style="justify-content:space-between;padding:6px 0;border-bottom:1px solid var(--border);">
            <span>${c.title || c.cid}</span>
            <code class="muted">${c.cid}</code>
          </div>`
        ).join("") || "No chats found.";
      } catch (e) { el.textContent = "Error: " + e.message; }
    }

    async function loadSkills() {
      const el = document.getElementById("skillsList");
      el.textContent = "Loading...";
      try {
        const d = await apiFetch("/openai/v1/skills");
        el.innerHTML = (d.data || []).map(s =>
          `<div class="row" style="justify-content:space-between;padding:6px 0;border-bottom:1px solid var(--border);">
            <span><strong>${s.name}</strong> <span class="muted">${s.description || ""}</span></span>
            <span class="pill ${s.enabled ? "ok" : "warn"}">${s.enabled ? "on" : "off"}</span>
          </div>`
        ).join("") || "No skills configured.";
      } catch (e) { el.textContent = "Error: " + e.message; }
    }

    function loadAll() { checkHealth(); loadModels(); loadAccounts(); }
    loadAll();
  </script>
</body>
</html>
""".replace("__VERSION__", __version__)


@router.get("/", include_in_schema=False)
async def root_redirect() -> RedirectResponse:
    return RedirectResponse(url="/admin/ui")


@router.get("/admin/ui", response_class=HTMLResponse, include_in_schema=False)
async def admin_ui() -> HTMLResponse:
    return HTMLResponse(content=_CONSOLE_HTML)
