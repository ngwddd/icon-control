"""Unified loopback Live Preview v3 Control Dashboard for all background backends.

Features (v1.5.2):
  - Binds strictly to 127.0.0.1 on an ephemeral port (0).
  - Authenticates every frame/state/control request with a session Bearer token
    passed via URL fragment (#<token>) and immediately stripped from location.
  - Displays live frames from bg_window, cdp_browser, or remote_seat,
    animated virtual AI cursor (cyan click / orange typing), live intent bar,
    Human Handoff banner (for login/CAPTCHA), one-click Pause/Resume & Emergency Stop,
    one-click persistent CDP browser launch, client MCP config generator, and
    a 30-entry action timeline.
"""
from __future__ import annotations

from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import secrets
import threading
import time
from typing import Any

_HTML = """<!doctype html><html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<script>try{document.querySelector('meta[name="color-scheme"]').content=localStorage.getItem("ic-color-scheme")??"light dark";}catch(_){}</script>
<title>Icon Control v1.5.3 · Background Control Center</title>
<style>
  :root {
    color-scheme: light dark;
    --bg: light-dark(#f4f7fb, #060913);
    --bg-elev: light-dark(#ffffff, #0c1222);
    --bg-soft: light-dark(#eef3f9, #111a2e);
    --bg-code: light-dark(#f8fafc, #070c18);
    --border: light-dark(#d8e1ee, #1e2a42);
    --border-strong: light-dark(#b7c5da, #314364);
    --text: light-dark(#0f172a, #f1f5f9);
    --text-muted: light-dark(#475569, #94a3b8);
    --text-faint: light-dark(#64748b, #64748b);
    --accent: light-dark(#0284c7, #38bdf8);
    --accent-bg: light-dark(rgba(2, 132, 199, .10), rgba(56, 189, 248, .14));
    --ok: light-dark(#059669, #34d399);
    --ok-bg: light-dark(#ecfdf5, rgba(16, 185, 129, .16));
    --warn: light-dark(#b45309, #fbbf24);
    --warn-bg: light-dark(#fffbeb, rgba(245, 158, 11, .16));
    --danger: light-dark(#dc2626, #f87171);
    --danger-bg: light-dark(#fef2f2, rgba(239, 68, 68, .18));
    --dot: light-dark(rgba(100, 116, 139, .16), rgba(148, 163, 184, .12));
    --shadow: light-dark(0 12px 30px rgba(15, 23, 42, .08), 0 18px 44px rgba(2, 6, 23, .62));
    --scrollbar-thumb: light-dark(#94a3b8, #334155);
    --scrollbar-track: light-dark(#e2e8f0, #0b1120);
  }
  :root:has(> head > meta[name="color-scheme"][content="dark"]) { color-scheme: dark; }
  :root:has(> head > meta[name="color-scheme"][content="light"]) { color-scheme: light; }

  *, *::before, *::after { box-sizing: border-box; }
  [hidden] { display: none !important; }
  body {
    margin: 0;
    min-block-size: 100dvb;
    background:
      radial-gradient(680px 320px at 8% -5%, light-dark(rgba(14,165,233,.14), rgba(14,165,233,.16)), transparent 65%),
      radial-gradient(640px 340px at 94% 105%, light-dark(rgba(99,102,241,.12), rgba(99,102,241,.16)), transparent 65%),
      var(--bg);
    color: var(--text);
    font-family: ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    line-height: 1.45;
  }

  .visually-hidden:where(:not(:focus-within, :active)) {
    position: absolute !important;
    clip-path: inset(50%) !important;
    overflow: hidden !important;
    inline-size: 1px !important;
    block-size: 1px !important;
    margin: -1px !important;
    padding: 0 !important;
    border: 0 !important;
    white-space: nowrap !important;
  }

  header {
    position: sticky;
    inset-block-start: 0;
    z-index: 20;
    display: flex;
    justify-content: space-between;
    align-items: safe center;
    flex-wrap: wrap;
    gap: 12px;
    padding-block: 11px;
    padding-inline: 20px;
    background: light-dark(rgba(255, 255, 255, .86), rgba(10, 16, 32, .84));
    backdrop-filter: blur(14px);
    border-block-end: 1px solid var(--border);
  }
  .brand { display: flex; align-items: center; gap: 10px; min-inline-size: 0; }
  .logo-box {
    inline-size: 34px; block-size: 34px; border-radius: 10px; display: grid; place-items: center; flex: none;
    background: linear-gradient(135deg, #0ea5e9, #6366f1);
    box-shadow: 0 4px 14px rgba(14, 165, 233, .28);
  }
  .brand h1 { margin: 0; font-size: 15px; font-weight: 800; letter-spacing: -.02em; }
  .ver {
    font-family: ui-monospace, "Cascadia Code", Consolas, monospace;
    font-size: 11px; font-weight: 700; padding: 2px 7px; border-radius: 999px;
    background: var(--bg-soft); border: 1px solid var(--border); color: var(--text-muted);
  }
  .badge {
    display: inline-flex; align-items: center; gap: 6px;
    padding: 3px 10px; border-radius: 999px; font-size: 11.5px; font-weight: 700;
    font-family: ui-monospace, "Cascadia Code", Consolas, monospace;
    background: var(--accent-bg); color: var(--accent); border: 1px solid color-mix(in srgb, var(--accent) 35%, transparent);
  }
  .badge::before { content: ""; inline-size: 6px; block-size: 6px; border-radius: 50%; background: currentColor; }
  .badge.paused { background: var(--warn-bg); color: var(--warn); border-color: color-mix(in srgb, var(--warn) 45%, transparent); }
  .badge.stopped { background: var(--danger-bg); color: var(--danger); border-color: color-mix(in srgb, var(--danger) 45%, transparent); }

  .controls { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  button, select {
    border: 1px solid var(--border-strong);
    background: var(--bg-elev);
    color: var(--text);
    padding: 6px 12px;
    border-radius: 8px;
    cursor: pointer;
    font-size: 12.5px;
    font-weight: 600;
    font-family: inherit;
    transition: background-color 140ms ease, border-color 140ms ease, transform 100ms ease;
  }
  button:hover, select:hover { background: var(--bg-soft); border-color: var(--accent); }
  button:active { transform: translateY(1px); }
  button:focus-visible, select:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
  button.warn { border-color: color-mix(in srgb, var(--warn) 65%, var(--border)); color: var(--warn); background: var(--warn-bg); }
  button.ok { border-color: color-mix(in srgb, var(--ok) 65%, var(--border)); color: var(--ok); background: var(--ok-bg); }
  button.danger { border-color: color-mix(in srgb, var(--danger) 65%, var(--border)); color: var(--danger); background: var(--danger-bg); }
  button.ghost { padding-inline: 10px; font-family: ui-monospace, Consolas, monospace; font-size: 11.5px; }

  #handoff {
    display: none;
    background: linear-gradient(90deg, light-dark(#fff7ed, #431407), light-dark(#ffedd5, #7c2d12));
    border-block-end: 1px solid #f97316;
    padding: 10px 20px;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    font-size: 13px;
    font-weight: 600;
  }
  #handoff.active { display: flex; }

  main {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 372px;
    gap: 16px;
    padding: 16px 20px 24px;
    align-items: start;
    max-inline-size: 1680px;
    margin-inline: auto;
  }
  @media (max-width: 1020px) { main { grid-template-columns: 1fr; } }

  .stage-card {
    background: var(--bg-elev);
    border: 1px solid var(--border);
    border-radius: 14px;
    box-shadow: var(--shadow);
    overflow: clip;
    min-inline-size: 0;
  }
  .stage-bar {
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    padding: 10px 14px;
    background: var(--bg-soft);
    border-block-end: 1px solid var(--border);
  }
  .dots { display: inline-flex; gap: 6px; flex: none; }
  .dots i { inline-size: 9px; block-size: 9px; border-radius: 50%; background: var(--border-strong); display: block; }
  #meta {
    font-size: 12.5px; color: var(--text-muted); font-family: ui-monospace, "Cascadia Code", Consolas, monospace;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 1 1 auto; min-inline-size: 0;
  }
  .live-pill {
    flex: none; font-size: 10.5px; font-weight: 700; letter-spacing: .06em; padding: 2px 8px; border-radius: 999px;
    background: var(--ok-bg); color: var(--ok); font-family: ui-monospace, Consolas, monospace;
  }

  .stage-wrap {
    min-block-size: min(68dvb, 560px);
    display: grid;
    place-items: center;
    padding: 16px;
    background-image: radial-gradient(var(--dot) 1px, transparent 1px);
    background-size: 20px 20px;
  }
  .stage { position: relative; display: inline-block; max-inline-size: 100%; }
  #frame {
    max-inline-size: 100%;
    max-block-size: calc(100dvb - 185px);
    border-radius: 10px;
    border: 1px solid var(--border-strong);
    box-shadow: var(--shadow);
    display: block;
  }
  .empty-stage {
    text-align: center; padding: 36px 24px; max-inline-size: 460px; color: var(--text-muted);
  }
  .empty-stage strong { display: block; font-size: 15px; color: var(--text); margin-block-end: 6px; }
  .empty-stage p { margin: 0; font-size: 13px; }
  .empty-stage code {
    display: inline-block; margin-block-start: 12px; padding: 6px 10px; border-radius: 8px;
    background: var(--bg-code); border: 1px solid var(--border); color: var(--accent);
    font-family: ui-monospace, Consolas, monospace; font-size: 12px;
  }

  #cursor {
    position: absolute; inline-size: 24px; block-size: 24px; border-radius: 50%; pointer-events: none;
    transform: translate(-50%, -50%);
    border: 2.5px solid #38bdf8;
    background: rgba(56, 189, 248, .18);
    box-shadow: 0 0 0 6px rgba(56, 189, 248, .14), 0 0 18px #38bdf8;
    display: none;
    transition: left 120ms ease, top 120ms ease;
  }
  #cursor.type {
    border-color: #fb923c;
    background: rgba(251, 146, 60, .2);
    box-shadow: 0 0 0 6px rgba(251, 146, 60, .14), 0 0 18px #fb923c;
  }
  @media (prefers-reduced-motion: reduce) {
    #cursor, button, select { transition: none; }
  }

  aside { display: flex; flex-direction: column; gap: 14px; min-inline-size: 0; }
  .card {
    background: var(--bg-elev);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 14px;
    box-shadow: var(--shadow);
  }
  .card-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-block-end: 10px; }
  .card h2 {
    margin: 0; font-size: 12px; font-weight: 800; color: var(--text-muted);
    text-transform: uppercase; letter-spacing: .07em;
  }
  .count-chip {
    font-size: 11px; font-family: ui-monospace, Consolas, monospace; color: var(--text-faint);
    padding: 1px 7px; border-radius: 999px; background: var(--bg-soft); border: 1px solid var(--border);
  }
  .cfg-row { display: grid; grid-template-columns: 1fr auto auto; gap: 6px; align-items: center; }
  .cfg-row select { min-inline-size: 0; inline-size: 100%; }

  .scroller {
    scrollbar-color: var(--scrollbar-thumb) var(--scrollbar-track);
    scrollbar-width: thin;
    scrollbar-gutter: stable;
    overscroll-behavior: contain;
  }
  @supports not (scrollbar-color: auto) {
    .scroller { scrollbar-width: auto; }
    .scroller::-webkit-scrollbar { width: 8px; height: 8px; }
    .scroller::-webkit-scrollbar-thumb { background: var(--scrollbar-thumb); border-radius: 999px; }
    .scroller::-webkit-scrollbar-track { background: var(--scrollbar-track); }
  }

  pre {
    background: var(--bg-code);
    border: 1px solid var(--border);
    padding: 10px 12px;
    border-radius: 9px;
    font-family: ui-monospace, "Cascadia Code", Consolas, monospace;
    font-size: 11.2px;
    overflow: auto;
    max-block-size: 168px;
    margin: 10px 0 0;
    color: var(--text);
  }
  #timeline {
    max-block-size: 360px;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 7px;
  }
  .empty-tl { font-size: 12.5px; color: var(--text-muted); padding: 8px 2px; }
  .evt {
    padding: 8px 10px;
    border-radius: 9px;
    background: var(--bg-soft);
    border: 1px solid var(--border);
    border-inline-start: 3px solid var(--accent);
    font-size: 12px;
  }
  .evt.ok { border-inline-start-color: var(--ok); }
  .evt.fail { border-inline-start-color: var(--danger); }
  .evt .top {
    display: flex; justify-content: space-between; align-items: center; gap: 8px;
    color: var(--text); font-weight: 700; font-family: ui-monospace, Consolas, monospace; font-size: 11.5px;
  }
  .evt .ms { font-weight: 600; color: var(--text-faint); font-size: 10.5px; flex: none; }
  .evt .sub { color: var(--text-muted); margin-block-start: 3px; word-break: break-word; font-size: 11.8px; }
</style>
</head>
<body>
<header>
  <div class="brand">
    <div class="logo-box" aria-hidden="true">
      <svg viewBox="0 0 24 24" width="20" height="20" fill="none">
        <rect x="6" y="3" width="12" height="18" rx="6" stroke="#ffffff" stroke-width="1.9"/>
        <path d="M12 6.5v4.5" stroke="#bae6fd" stroke-width="2" stroke-linecap="round"/>
        <circle cx="18.2" cy="18.2" r="3.6" fill="#34d399" stroke="#0c1222" stroke-width="1.2"/>
      </svg>
    </div>
    <h1>Icon Control</h1>
    <span class="ver">v1.5.3</span>
    <span id="backend" class="badge">idle</span>
    <span id="pauseBadge" class="badge paused" hidden>PAUSED</span>
    <span id="stopBadge" class="badge stopped" hidden>E-STOP</span>
  </div>
  <div class="controls">
    <button id="togglePause" class="warn" type="button">Pause AI</button>
    <button id="toggleStop" class="danger" type="button">Emergency Stop</button>
    <button id="launchCdp" type="button">Launch BG Browser</button>
    <button id="langToggle" class="ghost" type="button" aria-label="Switch language">EN / 中文</button>
    <button id="themeToggle" class="ghost" type="button" aria-label="Toggle color theme">Theme</button>
  </div>
</header>
<div id="handoff" role="alert">
  <span id="handoffText">Human action required</span>
  <button id="completeHandoff" class="ok" type="button">Done, Resume AI</button>
</div>
<main>
  <section class="stage-card" aria-label="Background Viewport">
    <div class="stage-bar">
      <span class="dots" aria-hidden="true"><i></i><i></i><i></i></span>
      <div id="meta" aria-live="polite">Connecting...</div>
      <span class="live-pill" id="livePill">ZERO-FOCUS</span>
    </div>
    <div class="stage-wrap">
      <div class="stage">
        <img id="frame" alt="Live background window frame" hidden draggable="false">
        <div id="cursor" aria-hidden="true"></div>
      </div>
      <div id="emptyStage" class="empty-stage">
        <strong id="emptyTitle">Waiting for background engine frame...</strong>
        <p id="emptySub">Run any background tool (bg_look, bg_act, cdp_act) to watch live zero-focus execution here.</p>
        <code>icon-control setup --profile background --with-skill</code>
      </div>
    </div>
  </section>
  <aside>
    <section class="card">
      <div class="card-head">
        <h2 id="cfgHeading">MCP Quick Config</h2>
        <span class="count-chip" id="cfgSub">stdio / TOML</span>
      </div>
      <div class="cfg-row">
        <label for="clientSel" class="visually-hidden">MCP Client</label>
        <select id="clientSel">
          <option value="claude-desktop">Claude Desktop</option>
          <option value="claude-code">Claude Code</option>
          <option value="cursor">Cursor</option>
          <option value="antigravity">Antigravity</option>
          <option value="codex">OpenAI Codex (TOML)</option>
        </select>
        <label for="profileSel" class="visually-hidden">Tool Profile</label>
        <select id="profileSel">
          <option value="background">background (25)</option>
          <option value="minimal">minimal (12)</option>
          <option value="browser">browser (8)</option>
          <option value="full">full (105)</option>
        </select>
        <button id="copyCfg" type="button">Copy</button>
      </div>
      <pre id="cfgSnippet" class="scroller">Loading...</pre>
    </section>
    <section class="card">
      <div class="card-head">
        <h2 id="tlHeading">Action Timeline</h2>
        <span class="count-chip" id="tlCount">0 / 30</span>
      </div>
      <div id="timeline" class="scroller">No actions yet</div>
    </section>
  </aside>
</main>
<script src="/viewer.js"></script>
</body>
</html>"""

_SCRIPT = """const token = location.hash.slice(1);
history.replaceState(null, "", location.pathname);
const headers = () => ({ Authorization: "Bearer " + token });
const frame = document.querySelector("#frame");
const emptyStage = document.querySelector("#emptyStage");
const emptyTitle = document.querySelector("#emptyTitle");
const emptySub = document.querySelector("#emptySub");
const meta = document.querySelector("#meta");
const badge = document.querySelector("#backend");
const pauseBadge = document.querySelector("#pauseBadge");
const stopBadge = document.querySelector("#stopBadge");
const toggleBtn = document.querySelector("#togglePause");
const stopBtn = document.querySelector("#toggleStop");
const launchCdpBtn = document.querySelector("#launchCdp");
const handoffBar = document.querySelector("#handoff");
const handoffText = document.querySelector("#handoffText");
const completeHandoffBtn = document.querySelector("#completeHandoff");
const clientSel = document.querySelector("#clientSel");
const profileSel = document.querySelector("#profileSel");
const copyCfgBtn = document.querySelector("#copyCfg");
const cfgSnippet = document.querySelector("#cfgSnippet");
const timeline = document.querySelector("#timeline");
const tlCount = document.querySelector("#tlCount");
const cursor = document.querySelector("#cursor");
const langToggle = document.querySelector("#langToggle");
const themeToggle = document.querySelector("#themeToggle");
const cfgHeading = document.querySelector("#cfgHeading");
const tlHeading = document.querySelector("#tlHeading");
const livePill = document.querySelector("#livePill");
const schemeMeta = document.querySelector('meta[name="color-scheme"]');

const I18N = {
  en: {
    pause: "Pause AI", resume: "Resume AI", estop: "Emergency Stop", clearStop: "Clear E-Stop",
    launch: "Launch BG Browser", launching: "Launching...", launchFail: "Launch Failed",
    handoffPrefix: "Human Handoff: ", handoffFallback: "Complete action then resume",
    handoffDone: "Done, Resume AI", cfgHeading: "MCP Quick Config", tlHeading: "Action Timeline",
    copy: "Copy", copied: "Copied!", noActions: "No actions yet", noWindow: "No window yet",
    stoppedAuth: "Control center stopped or unauthorized", livePill: "ZERO-FOCUS",
    emptyTitle: "Waiting for background engine frame...",
    emptySub: "Run any background tool (bg_look, bg_act, cdp_act) to watch live zero-focus execution here.",
    intent: "Intent: ", action: "Action: ", langBtn: "EN / 中文",
  },
  zh: {
    pause: "暂停 AI", resume: "恢复 AI", estop: "紧急急停", clearStop: "解除急停",
    launch: "启动后台浏览器", launching: "启动中...", launchFail: "启动失败",
    handoffPrefix: "人工接管：", handoffFallback: "完成后点击恢复 AI",
    handoffDone: "已完成，恢复 AI", cfgHeading: "MCP 快速配置", tlHeading: "后台动作时间线",
    copy: "复制", copied: "已复制!", noActions: "暂无后台动作", noWindow: "尚无后台窗口",
    stoppedAuth: "控制台已停止或未授权", livePill: "零抢焦模式",
    emptyTitle: "正在等待后台引擎画面...",
    emptySub: "调用任意后台工具（bg_look / bg_act / cdp_act）后，此处将实时展示无焦点运行画面与虚拟光标。",
    intent: "意图：", action: "动作：", langBtn: "中文 / EN",
  },
};

let lang = "en";
try { const saved = localStorage.getItem("ic-lang"); if (saved === "zh" || saved === "en") lang = saved; } catch (_) {}
let imageUrl = null, pausedState = false, stoppedState = false, lastItems = [], cdpPort = null;

function t(k) { return (I18N[lang] || I18N.en)[k] || k; }

function applyLang() {
  document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
  cfgHeading.textContent = t("cfgHeading");
  tlHeading.textContent = t("tlHeading");
  livePill.textContent = t("livePill");
  emptyTitle.textContent = t("emptyTitle");
  emptySub.textContent = t("emptySub");
  completeHandoffBtn.textContent = t("handoffDone");
  copyCfgBtn.textContent = t("copy");
  langToggle.textContent = t("langBtn");
  toggleBtn.textContent = pausedState ? t("resume") : t("pause");
  stopBtn.textContent = stoppedState ? t("clearStop") : t("estop");
  if (!cdpPort) launchCdpBtn.textContent = t("launch");
  renderTimeline(lastItems);
}

function systemScheme() {
  return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}
function currentScheme() {
  const c = schemeMeta ? schemeMeta.content : "light dark";
  return (c === "dark" || c === "light") ? c : systemScheme();
}
function updateThemeButton() {
  const cur = currentScheme();
  themeToggle.textContent = cur === "dark" ? "☀ Light" : "☾ Dark";
}
themeToggle.addEventListener("click", () => {
  const target = currentScheme() === "dark" ? "light" : "dark";
  const sys = systemScheme();
  try {
    if (target === sys) {
      localStorage.removeItem("ic-color-scheme");
      schemeMeta.content = "light dark";
    } else {
      localStorage.setItem("ic-color-scheme", target);
      schemeMeta.content = target;
    }
  } catch (_) {
    schemeMeta.content = target;
  }
  updateThemeButton();
});
window.addEventListener("storage", (e) => {
  if (e.key === "ic-color-scheme" && schemeMeta) {
    schemeMeta.content = e.newValue ?? "light dark";
    updateThemeButton();
  }
});
langToggle.addEventListener("click", () => {
  lang = lang === "en" ? "zh" : "en";
  try { localStorage.setItem("ic-lang", lang); } catch (_) {}
  applyLang();
});
updateThemeButton();
applyLang();

toggleBtn.addEventListener("click", async () => {
  await fetch(pausedState ? "/resume" : "/pause", { method: "POST", headers: headers() });
});
stopBtn.addEventListener("click", async () => {
  await fetch(stoppedState ? "/emergency-resume" : "/emergency-stop", { method: "POST", headers: headers() });
});
completeHandoffBtn.addEventListener("click", async () => {
  await fetch("/handoff-complete", { method: "POST", headers: headers() });
});
launchCdpBtn.addEventListener("click", async () => {
  launchCdpBtn.textContent = t("launching");
  const r = await fetch("/launch-cdp", { method: "POST", headers: headers() });
  const d = await r.json();
  if (d.ok) { cdpPort = d.port; launchCdpBtn.textContent = `CDP :${d.port}`; }
  else { launchCdpBtn.textContent = t("launchFail"); }
});
async function loadSnippet() {
  try {
    const q = "client=" + encodeURIComponent(clientSel.value) + "&profile=" + encodeURIComponent(profileSel.value);
    const r = await fetch("/config-snippet?" + q, { headers: headers() });
    if (r.ok) { const d = await r.json(); cfgSnippet.textContent = d.snippet || ""; }
  } catch (_) {}
}
clientSel.addEventListener("change", loadSnippet);
profileSel.addEventListener("change", loadSnippet);
copyCfgBtn.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(cfgSnippet.textContent);
    copyCfgBtn.textContent = t("copied");
    setTimeout(() => copyCfgBtn.textContent = t("copy"), 1200);
  } catch (_) {}
});
loadSnippet();

function renderTimeline(items) {
  lastItems = Array.isArray(items) ? items : [];
  tlCount.textContent = `${lastItems.length} / 30`;
  if (!lastItems.length) {
    timeline.innerHTML = `<div class="empty-tl">${t("noActions")}</div>`;
    return;
  }
  timeline.innerHTML = "";
  for (const item of lastItems.slice().reverse()) {
    const div = document.createElement("div");
    const bad = item.outcome && item.outcome !== "ok" && item.outcome !== "verified_success";
    div.className = "evt " + (bad ? "fail" : "ok");
    const top = document.createElement("div");
    top.className = "top";
    const left = document.createElement("span");
    left.textContent = `[${item.backend || "?"}] ${item.action || ""}`;
    top.appendChild(left);
    if (item.elapsed_ms != null) {
      const ms = document.createElement("span");
      ms.className = "ms";
      ms.textContent = `${item.elapsed_ms}ms`;
      top.appendChild(ms);
    }
    const sub = document.createElement("div");
    sub.className = "sub";
    sub.textContent = [item.title, item.intent, item.outcome].filter(Boolean).join(" · ");
    div.appendChild(top);
    div.appendChild(sub);
    timeline.appendChild(div);
  }
}

async function tick() {
  if (document.hidden) { setTimeout(tick, 400); return; }
  try {
    const stResp = await fetch("/state", { headers: headers(), cache: "no-store" });
    if (stResp.status === 401 || stResp.status === 410) {
      meta.textContent = t("stoppedAuth");
      frame.hidden = true;
      emptyStage.hidden = false;
      return;
    }
    if (stResp.ok) {
      const st = await stResp.json();
      pausedState = Boolean(st.paused);
      stoppedState = Boolean(st.emergency_stopped);
      pauseBadge.hidden = !pausedState;
      stopBadge.hidden = !stoppedState;
      toggleBtn.textContent = pausedState ? t("resume") : t("pause");
      toggleBtn.className = pausedState ? "ok" : "warn";
      stopBtn.textContent = stoppedState ? t("clearStop") : t("estop");
      stopBtn.className = stoppedState ? "ok" : "danger";
      if (st.handoff && st.handoff.active) {
        handoffBar.className = "active";
        handoffText.textContent = t("handoffPrefix") + (st.handoff.reason || t("handoffFallback"));
      } else {
        handoffBar.className = "";
      }
      badge.textContent = st.backend || "idle";
      const parts = [st.title || t("noWindow")];
      if (st.intent) parts.push(t("intent") + st.intent);
      if (st.last_action) parts.push(t("action") + st.last_action);
      meta.textContent = parts.join(" · ");
      renderTimeline(st.timeline || []);
      if (st.cursor && st.width && st.height && typeof st.cursor.x === "number") {
        cursor.style.left = (st.cursor.x / st.width * 100) + "%";
        cursor.style.top = (st.cursor.y / st.height * 100) + "%";
        cursor.className = st.cursor.kind === "type" ? "type" : "";
        cursor.style.display = "block";
      } else {
        cursor.style.display = "none";
      }
    }
    const imgResp = await fetch("/frame", { headers: headers(), cache: "no-store" });
    if (imgResp.ok) {
      const next = URL.createObjectURL(await imgResp.blob());
      frame.src = next;
      if (imageUrl) URL.revokeObjectURL(imageUrl);
      imageUrl = next;
      frame.hidden = false;
      emptyStage.hidden = true;
    }
  } catch (_) {}
  setTimeout(tick, 300);
}
tick();"""


class _PreviewState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.server: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.token: str = ""
        self.url: str | None = None
        self.frame_bytes: bytes | None = None
        self.mime: str = "image/jpeg"
        self.paused: bool = False
        self.pause_reason: str = ""
        self.handoff: dict[str, Any] = {"active": False, "reason": "", "backend": "", "url": "", "requested_at": 0.0}
        self.timeline: deque[dict[str, Any]] = deque(maxlen=30)
        self.meta: dict[str, Any] = {
            "backend": "idle",
            "title": "",
            "hwnd": None,
            "intent": "",
            "last_action": "",
            "cursor": None,
            "width": 0,
            "height": 0,
            "updated_at": 0.0,
        }


_STATE = _PreviewState()


def _authorized(headers) -> bool:
    auth = headers.get("Authorization") or ""
    if not auth.startswith("Bearer "):
        return False
    return hmac.compare_digest(auth[7:].strip(), _STATE.token)


def is_paused() -> bool:
    with _STATE.lock:
        return bool(_STATE.paused)


def pause(reason: str = "Paused by user") -> dict[str, Any]:
    with _STATE.lock:
        _STATE.paused = True
        _STATE.pause_reason = str(reason or "Paused by user")
        return {"ok": True, "success": True, "paused": True, "reason": _STATE.pause_reason}


def resume() -> dict[str, Any]:
    with _STATE.lock:
        _STATE.paused = False
        _STATE.pause_reason = ""
        _STATE.handoff["active"] = False
        return {"ok": True, "success": True, "paused": False}


def request_handoff(*, reason: str, backend: str = "cdp_browser", url: str = "") -> dict[str, Any]:
    """Pause background execution and raise a prominent human-handoff banner."""
    now = time.time()
    with _STATE.lock:
        _STATE.paused = True
        _STATE.pause_reason = f"Handoff: {reason}"
        _STATE.handoff = {
            "active": True,
            "reason": str(reason),
            "backend": str(backend),
            "url": str(url),
            "requested_at": now,
        }
        return dict(_STATE.handoff)


def complete_handoff() -> dict[str, Any]:
    return resume()


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802
        if not _authorized(self.headers):
            self._send(401, b'{"error":"unauthorized"}', "application/json")
            return
        if self.path == "/pause":
            self._send(200, json.dumps(pause("Paused via Control Center")).encode("utf-8"), "application/json")
            return
        if self.path == "/resume":
            self._send(200, json.dumps(resume()).encode("utf-8"), "application/json")
            return
        if self.path == "/handoff-complete":
            self._send(200, json.dumps(complete_handoff()).encode("utf-8"), "application/json")
            return
        if self.path == "/emergency-stop":
            try:
                from computer_mcp import security

                security.latch_stop()
                out = {"ok": True, "emergency_stopped": True}
            except Exception as exc:
                out = {"ok": False, "error": str(exc)}
            self._send(200, json.dumps(out).encode("utf-8"), "application/json")
            return
        if self.path == "/emergency-resume":
            try:
                from computer_mcp import policy

                policy.resume()
                out = {"ok": True, "emergency_stopped": False}
            except Exception as exc:
                out = {"ok": False, "error": str(exc)}
            self._send(200, json.dumps(out).encode("utf-8"), "application/json")
            return
        if self.path == "/launch-cdp":
            try:
                from computer_mcp.backends import cdp_backend

                out = cdp_backend.launch_browser_cdp(browser="auto", profile="dashboard", headless=False)
            except Exception as exc:
                out = {"ok": False, "error": str(exc)}
            self._send(200, json.dumps(out, ensure_ascii=False).encode("utf-8"), "application/json")
            return
        self._send(404, b'{"error":"not found"}', "application/json")

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/":
            self._send(200, _HTML.encode("utf-8"), "text/html; charset=utf-8")
            return
        if self.path == "/viewer.js":
            self._send(200, _SCRIPT.encode("utf-8"), "application/javascript; charset=utf-8")
            return
        if self.path.startswith("/config-snippet"):
            if not _authorized(self.headers):
                self._send(401, b'{"error":"unauthorized"}', "application/json")
                return
            from urllib import parse as urlparse
            from computer_mcp import setup_clients

            qs = urlparse.parse_qs(urlparse.urlparse(self.path).query)
            client = (qs.get("client") or ["claude-desktop"])[0]
            profile = (qs.get("profile") or ["full"])[0]
            try:
                snippet = setup_clients.render_client_snippet(client, profile=profile)
                body = json.dumps(
                    {"ok": True, "client": client, "profile": profile, "snippet": snippet},
                    ensure_ascii=False,
                ).encode("utf-8")
            except Exception as exc:
                body = json.dumps({"ok": False, "error": str(exc)}).encode("utf-8")
            self._send(200, body, "application/json")
            return
        if self.path == "/state":
            if not _authorized(self.headers):
                self._send(401, b'{"error":"unauthorized"}', "application/json")
                return
            estop = False
            try:
                from computer_mcp import policy

                estop = policy.runtime_state() == "stopped"
            except Exception:
                pass
            with _STATE.lock:
                snapshot = dict(_STATE.meta)
                snapshot["paused"] = _STATE.paused
                snapshot["pause_reason"] = _STATE.pause_reason
                snapshot["emergency_stopped"] = estop
                snapshot["handoff"] = dict(_STATE.handoff)
                snapshot["timeline"] = list(_STATE.timeline)
                payload = json.dumps(snapshot, ensure_ascii=False).encode("utf-8")
            self._send(200, payload, "application/json")
            return
        if self.path == "/frame":
            if not _authorized(self.headers):
                self._send(401, b"", "text/plain")
                return
            with _STATE.lock:
                data = _STATE.frame_bytes
                mime = _STATE.mime
            if not data:
                self._send(204, b"", "text/plain")
                return
            self._send(200, data, mime)
            return
        self._send(404, b"not found", "text/plain")


def start() -> dict[str, Any]:
    with _STATE.lock:
        if _STATE.server is not None:
            return {"ok": True, "success": True, "running": True, "paused": _STATE.paused, "preview_url": _STATE.url}
        _STATE.token = secrets.token_urlsafe(24)
        srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        port = srv.server_address[1]
        _STATE.server = srv
        _STATE.url = f"http://127.0.0.1:{port}/#{_STATE.token}"
        t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
        t.start()
        _STATE.thread = t
        return {"ok": True, "success": True, "running": True, "paused": _STATE.paused, "preview_url": _STATE.url}


def stop() -> dict[str, Any]:
    with _STATE.lock:
        srv = _STATE.server
        _STATE.server = None
        _STATE.thread = None
        _STATE.url = None
        _STATE.token = ""
        _STATE.paused = False
        _STATE.pause_reason = ""
        _STATE.handoff["active"] = False
    if srv is not None:
        try:
            srv.shutdown()
            srv.server_close()
        except Exception:
            pass
    return {"ok": True, "success": True, "running": False, "paused": False, "preview_url": None}


def status() -> dict[str, Any]:
    with _STATE.lock:
        return {
            "ok": True,
            "running": _STATE.server is not None,
            "paused": _STATE.paused,
            "pause_reason": _STATE.pause_reason,
            "handoff": dict(_STATE.handoff),
            "preview_url": _STATE.url,
            "has_frame": _STATE.frame_bytes is not None,
            "timeline_count": len(_STATE.timeline),
            "timeline": list(_STATE.timeline)[-10:],
            "meta": dict(_STATE.meta),
        }


def publish_frame(
    data: bytes,
    *,
    mime: str = "image/jpeg",
    backend: str = "bg_window",
    title: str = "",
    hwnd: int | None = None,
    width: int = 0,
    height: int = 0,
) -> None:
    with _STATE.lock:
        _STATE.frame_bytes = bytes(data)
        _STATE.mime = mime
        _STATE.meta.update(
            backend=backend,
            title=title,
            hwnd=hwnd,
            width=int(width),
            height=int(height),
            updated_at=time.time(),
        )


def record_event(
    *,
    backend: str,
    action: str,
    hwnd: int | None = None,
    title: str = "",
    intent: str = "",
    cursor: dict[str, Any] | None = None,
    outcome: str = "ok",
    elapsed_ms: float | None = None,
) -> None:
    now = time.time()
    with _STATE.lock:
        resolved_title = title or _STATE.meta.get("title", "")
        _STATE.meta.update(
            backend=backend,
            last_action=action,
            hwnd=hwnd,
            title=resolved_title,
            intent=intent or _STATE.meta.get("intent", ""),
            cursor=cursor,
            updated_at=now,
        )
        _STATE.timeline.append({
            "ts": round(now, 3),
            "backend": backend,
            "action": action,
            "hwnd": hwnd,
            "title": resolved_title,
            "intent": intent,
            "outcome": outcome,
            "elapsed_ms": elapsed_ms,
        })
