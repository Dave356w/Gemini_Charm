#!/usr/bin/env python3
"""
Gemini Charm v7.1 UI Installer — Full-Bleed Living Gemini Orb
Updates only web/index.html, web/r1.css, and web/app.js while keeping
the v7.0 modular backend (storage/, router/, tools/, server.py) intact.
Run from ~/charm:  python3 charm_v7_1_ui.py
"""
from pathlib import Path

BASE = Path.cwd()
if BASE.name != "charm" and (Path.home() / "charm").is_dir():
    BASE = Path.home() / "charm"

FILES: dict[str, str] = {}

FILES["web/index.html"] = '''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">
<meta name="theme-color" content="#04060c">
<meta name="apple-mobile-web-app-capable" content="yes">
<link rel="manifest" href="/manifest.json">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Cpath fill='%2338bdf8' d='M16 2c1.2 8.2 5.8 12.8 14 14-8.2 1.2-12.8 5.8-14 14-1.2-8.2-5.8-12.8-14-14 8.2-1.2 12.8-5.8 14-14z'/%3E%3C/svg%3E">
<title>Gemini Charm</title>
<link rel="stylesheet" href="/web/r1.css">
</head>
<body>
<div class="app" id="app" data-state="off" data-model="live" data-tab="talk">
  <!-- FULL-BLEED LIVING GEMINI ORB CANVAS -->
  <canvas id="orbCanvas" aria-hidden="true"></canvas>

  <!-- WHISPER-QUIET FLOATING TOP BAR -->
  <header class="topbar">
    <div class="top-left">
      <svg class="spark-mini" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <defs>
          <linearGradient id="gMini" x1="0" y1="0" x2="24" y2="24">
            <stop offset="0%" stop-color="#7dd3fc"/>
            <stop offset="50%" stop-color="#60a5fa"/>
            <stop offset="100%" stop-color="#c084fc"/>
          </linearGradient>
        </defs>
        <path fill="url(#gMini)" d="M12 2c1 6.2 3.8 9 10 10-6.2 1-9 3.8-10 10-1-6.2-3.8-9-10-10 6.2-1 9-3.8 10-10z"/>
      </svg>
      <span class="clock-time" id="clockTime">--:--</span>
    </div>
    <div class="top-right">
      <button class="model-pill" id="modelPill" type="button" title="Tap to reconnect">
        <i class="dot"></i>
        <span id="modelLabel">CONNECTING</span>
      </button>
      <button class="icon-btn" id="camBtn" type="button" aria-label="Toggle Vision Camera">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z"/>
          <circle cx="12" cy="13" r="3"/>
        </svg>
      </button>
    </div>
  </header>

  <!-- MAIN STAGE -->
  <main class="stage">
    <!-- TALK PANEL: Pure Full-Bleed Orb + Floating Captions -->
    <section class="panel active" id="panel-talk">
      <div class="orb-hit" id="orbWrap">
        <div class="spark-center" aria-hidden="true">
          <svg viewBox="0 0 48 48" fill="none">
            <defs>
              <linearGradient id="gSpark" x1="0" y1="0" x2="48" y2="48">
                <stop offset="0%" stop-color="#e0f2fe"/>
                <stop offset="45%" stop-color="#60a5fa"/>
                <stop offset="100%" stop-color="#d8b4fe"/>
              </linearGradient>
            </defs>
            <path fill="url(#gSpark)" d="M24 2c2.1 14.2 7.8 19.9 22 22-14.2 2.1-19.9 7.8-22 22-2.1-14.2-7.8-19.9-22-22 14.2-2.1 19.9-7.8 22-22z"/>
          </svg>
        </div>
      </div>

      <div class="caption-zone">
        <div class="eyebrow-row">
          <span class="state-eyebrow" id="status">GEMINI CHARM</span>
          <span class="tool-pill" id="toolChip" hidden>✦ <span id="toolLabel"></span></span>
        </div>
        <div class="caption-scroll" id="captionScroll">
          <div class="caption-text" id="message">Hold the side key to speak.</div>
        </div>
        <button id="talk" type="button">
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z"/>
            <path d="M19 10v2a7 7 0 0 1-14 0v-2"/>
            <line x1="12" y1="19" x2="12" y2="22"/>
          </svg>
          <span id="talkLabel">Hold to talk</span>
        </button>
      </div>
    </section>

    <!-- TASKS PANEL -->
    <section class="panel glass-panel" id="panel-tasks">
      <div class="panel-head">
        <h2>Heartbeat Tasks</h2>
        <button class="mini-btn" id="refreshTasks" type="button">Refresh</button>
      </div>
      <div class="scroll-list" id="tasksList"><div class="empty">Loading tasks…</div></div>
    </section>

    <!-- DREAM PANEL -->
    <section class="panel glass-panel" id="panel-dream">
      <div class="panel-head">
        <h2>Dream Proposals</h2>
        <button class="mini-btn" id="refreshDreams" type="button">Refresh</button>
      </div>
      <div class="scroll-list" id="dreamsList"><div class="empty">Checking pending proposals…</div></div>
    </section>

    <!-- MEMORY + NEON OUTPUTS PANEL -->
    <section class="panel glass-panel" id="panel-mem">
      <div class="panel-head">
        <h2>Docs &amp; Memory</h2>
        <button class="mini-btn" id="refreshMem" type="button">Refresh</button>
      </div>
      <div class="scroll-list" id="memList"><div class="empty">Loading Neon docs &amp; memory…</div></div>
    </section>

    <!-- EPHEMERAL FROSTED-GLASS STAGE OVERLAY (Vision / Search / Neon Doc) -->
    <div class="stage-overlay" id="stageCard" hidden>
      <div class="stage-sheet" id="stageSheet" data-model="live">
        <div class="stage-head">
          <div class="stage-titles">
            <span class="stage-badge" id="stageBadge">HYDROGEN</span>
            <h2 class="stage-title" id="stageTitle">Result</h2>
          </div>
          <button class="stage-close" id="stageClose" type="button" aria-label="Close">✕</button>
        </div>
        <div class="stage-body" id="stageBody"></div>
      </div>
    </div>

    <!-- LIVE CAMERA VIEWFINDER OVERLAY -->
    <div class="vision-box" id="visionBox">
      <video id="visionVideo" autoplay playsinline muted></video>
      <div class="vision-hud"></div>
      <span class="vision-tag">VISION LIVE</span>
      <button class="vision-snap" id="visionSnap" type="button">Send Frame</button>
    </div>
  </main>

  <!-- CLEAN MINIMAL 4-TAB BOTTOM DOCK -->
  <nav class="nav" role="tablist">
    <button class="tab active" data-tab="talk" type="button">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/></svg>
      <span>TALK</span>
    </button>
    <button class="tab" data-tab="tasks" type="button">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 11 12 14 22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg>
      <span>TASKS</span>
    </button>
    <button class="tab" data-tab="dream" type="button">
      <i class="tab-dot" id="dreamDot" hidden></i>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></svg>
      <span>DREAM</span>
    </button>
    <button class="tab" data-tab="mem" type="button">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/></svg>
      <span>MEM</span>
    </button>
  </nav>
</div>
<script src="/web/app.js"></script>
</body>
</html>
'''

FILES["web/r1.css"] = '''/* Gemini Charm v7.1 — Full-Bleed Living Gemini Orb UI */
:root{
  --bg:#04060c;
  --glass:rgba(10,14,26,0.72);
  --glass-strong:rgba(9,13,24,0.88);
  --border:rgba(255,255,255,0.12);
  --text:#f8fafc;
  --muted:#94a3b8;
  --cyan:#38bdf8;
  --blue:#4285f4;
  --indigo:#6366f1;
  --amber:#fbbf24;
  --violet:#c084fc;
  --g-grad:linear-gradient(135deg,#38bdf8 0%,#4285f4 40%,#6366f1 72%,#a855f7 100%);
}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{
  margin:0;padding:0;width:100%;height:100%;
  background:var(--bg);color:var(--text);
  font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Inter,system-ui,sans-serif;
  overflow:hidden;user-select:none;
}
body{display:flex;align-items:center;justify-content:center}

.app{
  position:relative;width:100%;height:100%;
  display:flex;flex-direction:column;
  background:var(--bg);overflow:hidden;
}
@media (min-width:540px) and (min-height:660px){
  body{background:#020307}
  .app{
    width:420px;height:min(680px,94svh);
    border-radius:34px;
    border:1px solid rgba(255,255,255,0.14);
    box-shadow:0 32px 90px rgba(0,0,0,0.86),0 0 0 1px rgba(56,189,248,0.14) inset;
  }
}

/* Full-Bleed Living Orb Canvas */
#orbCanvas{
  position:absolute;inset:0;width:100%;height:100%;
  display:block;z-index:0;pointer-events:none;
  transition:opacity .35s ease,filter .35s ease;
}
.app:not([data-tab="talk"]) #orbCanvas{opacity:.38;filter:blur(6px)}

/* Whisper-Quiet Floating Top Bar */
.topbar{
  position:relative;z-index:4;flex-shrink:0;
  display:flex;align-items:center;justify-content:space-between;
  padding:12px 14px 4px;gap:8px;
}
.top-left{display:flex;align-items:center;gap:7px}
.spark-mini{width:17px;height:17px;flex-shrink:0;opacity:.92}
.clock-time{
  font-size:15px;font-weight:700;letter-spacing:-0.2px;
  font-variant-numeric:tabular-nums;color:rgba(248,250,252,0.88);
  text-shadow:0 1px 10px rgba(0,0,0,0.6);
}
.top-right{display:flex;align-items:center;gap:7px}

.model-pill{
  display:inline-flex;align-items:center;gap:6px;
  padding:5px 10px;border-radius:999px;
  background:rgba(8,12,22,0.52);
  backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);
  border:1px solid rgba(255,255,255,0.14);
  color:rgba(241,245,249,0.85);
  font-size:10px;font-weight:800;letter-spacing:.75px;text-transform:uppercase;
  cursor:pointer;transition:all .28s ease;
}
.model-pill .dot{width:6px;height:6px;border-radius:50%;background:var(--muted);transition:all .28s ease}
.model-pill.live{border-color:rgba(56,189,248,0.42);color:#e0f2fe}
.model-pill.live .dot{background:var(--cyan);box-shadow:0 0 8px var(--cyan)}
.model-pill.hydrogen{
  border-color:rgba(251,191,36,0.65);color:#fef3c7;
  background:rgba(120,53,15,0.38);box-shadow:0 0 18px rgba(251,191,36,0.3);
}
.model-pill.hydrogen .dot{background:var(--amber);box-shadow:0 0 10px var(--amber)}
.model-pill.neon{
  border-color:rgba(192,132,252,0.7);color:#f3e8ff;
  background:rgba(88,28,135,0.42);box-shadow:0 0 22px rgba(168,85,247,0.45);
}
.model-pill.neon .dot{background:var(--violet);box-shadow:0 0 10px var(--violet)}
.model-pill.connecting .dot{background:var(--amber)}
.model-pill.pulsing{animation:pillPulse 1.15s ease-in-out infinite}
@keyframes pillPulse{0%,100%{transform:scale(1);filter:brightness(1)}50%{transform:scale(1.05);filter:brightness(1.22)}}

.icon-btn{
  width:30px;height:30px;border-radius:999px;
  border:1px solid rgba(255,255,255,0.14);
  background:rgba(8,12,22,0.52);
  backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);
  color:rgba(226,232,240,0.78);display:grid;place-items:center;cursor:pointer;padding:0;
  transition:all .2s;
}
.icon-btn svg{width:15px;height:15px}
.icon-btn.active{color:#fff;border-color:rgba(251,191,36,0.65);background:rgba(251,191,36,0.22)}

/* Stage & Panels */
.stage{position:relative;z-index:2;flex:1;min-height:0;display:flex;flex-direction:column}
.panel{display:none;flex:1;min-height:0;flex-direction:column;overflow:hidden}
.panel.active{display:flex}

/* TALK PANEL — Pure Living Orb + Borderless Floating Captions */
#panel-talk{padding:0 18px 10px;justify-content:space-between}
.orb-hit{
  flex:1;min-height:160px;position:relative;
  display:flex;align-items:center;justify-content:center;cursor:pointer;
}
.spark-center{
  width:52px;height:52px;pointer-events:none;
  display:grid;place-items:center;transition:transform .3s cubic-bezier(.22,1,.36,1);
}
.spark-center svg{
  width:44px;height:44px;
  filter:drop-shadow(0 0 22px rgba(96,165,250,0.85));
  animation:sparkIdle 4.8s ease-in-out infinite;
}
.app[data-model="hydrogen"] .spark-center svg{filter:drop-shadow(0 0 24px rgba(251,191,36,0.9))}
.app[data-model="neon"] .spark-center svg{filter:drop-shadow(0 0 26px rgba(192,132,252,0.95))}
.app[data-state="talk"] .spark-center{transform:scale(1.26)}
.app[data-state="waiting"] .spark-center svg{animation:sparkSpin 1.75s linear infinite}
.app[data-state="playing"] .spark-center svg{animation:sparkPulse .85s ease-in-out infinite}
@keyframes sparkIdle{0%,100%{transform:scale(1);opacity:.88}50%{transform:scale(1.1);opacity:1}}
@keyframes sparkSpin{0%{transform:rotate(0deg) scale(1.06)}50%{transform:rotate(180deg) scale(.9)}100%{transform:rotate(360deg) scale(1.06)}}
@keyframes sparkPulse{0%,100%{transform:scale(1)}50%{transform:scale(1.24)}}

.caption-zone{
  flex-shrink:0;display:flex;flex-direction:column;align-items:center;gap:8px;
  padding-bottom:6px;
}
.eyebrow-row{display:flex;align-items:center;justify-content:center;gap:8px;min-height:20px}
.state-eyebrow{
  font-size:11px;font-weight:800;letter-spacing:1.4px;text-transform:uppercase;
  color:rgba(226,232,240,0.68);text-shadow:0 1px 10px rgba(0,0,0,0.75);
}
.tool-pill{
  display:inline-flex;align-items:center;gap:4px;
  padding:3px 10px;border-radius:999px;font-size:11px;font-weight:700;
  background:rgba(15,23,42,0.68);border:1px solid rgba(148,163,184,0.28);
  color:#e0f2fe;backdrop-filter:blur(10px);
}
.tool-pill[hidden]{display:none}
.caption-scroll{
  width:100%;max-height:126px;overflow-y:auto;text-align:center;
  scrollbar-width:none;padding:2px 4px;
  -webkit-mask-image:linear-gradient(180deg,transparent 0%,#000 14%,#000 100%);
  mask-image:linear-gradient(180deg,transparent 0%,#000 14%,#000 100%);
}
.caption-scroll::-webkit-scrollbar{display:none}
.caption-text{
  font-size:20px;font-weight:600;line-height:1.34;letter-spacing:-0.25px;
  color:rgba(248,250,252,0.96);
  text-shadow:0 2px 16px rgba(4,6,12,0.92),0 0 28px rgba(4,6,12,0.7);
}

#talk{
  width:100%;max-width:340px;margin-top:4px;border:0;border-radius:999px;padding:13px 18px;
  font-size:14.5px;font-weight:700;color:#fff;background:var(--g-grad);
  cursor:pointer;touch-action:none;display:flex;align-items:center;justify-content:center;gap:8px;
  box-shadow:0 8px 28px rgba(66,133,244,0.36);transition:transform .12s,filter .2s;
}
#talk:disabled{background:rgba(30,41,59,0.75);color:#64748b;box-shadow:none;cursor:default}
#talk.active{transform:scale(0.98);box-shadow:0 0 0 3px rgba(56,189,248,0.5);filter:brightness(1.14)}
body.native-r1 #talk{display:none!important}

/* Secondary Panels (Tasks / Dream / Mem) — Clean Frosted Glass */
.glass-panel{padding:8px 14px 10px}
.panel-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:10px;flex-shrink:0}
.panel-head h2{margin:0;font-size:16px;font-weight:800;letter-spacing:-0.2px}
.mini-btn{
  border:1px solid var(--border);background:var(--glass);color:#e2e8f0;
  font-size:11px;font-weight:700;padding:5px 11px;border-radius:999px;cursor:pointer;
}
.scroll-list{flex:1;min-height:0;overflow-y:auto;display:flex;flex-direction:column;gap:9px;padding-bottom:6px;scrollbar-width:none}
.scroll-list::-webkit-scrollbar{display:none}
.section-kicker{
  font-size:10.5px;font-weight:800;letter-spacing:.9px;text-transform:uppercase;
  color:var(--muted);margin:4px 2px 0;
}
.card{
  background:var(--glass);
  backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);
  border:1px solid var(--border);border-radius:16px;padding:11px 13px;
  font-size:14px;line-height:1.42;color:var(--text);
}
.task-item{display:flex;align-items:flex-start;gap:10px;cursor:pointer}
.task-box{
  width:19px;height:19px;border-radius:6px;flex-shrink:0;margin-top:1px;
  border:1.5px solid #64748b;display:grid;place-items:center;font-size:11px;font-weight:800;
}
.task-item.done .task-box{background:var(--g-grad);border-color:transparent;color:#fff}
.task-item.done .task-text{text-decoration:line-through;color:var(--muted)}
.dream-actions{display:flex;gap:8px;margin-top:9px}
.dream-actions button{flex:1;padding:8px;border-radius:10px;border:0;font-size:12.5px;font-weight:700;cursor:pointer}
.btn-approve{background:var(--g-grad);color:#fff}
.btn-skip{background:rgba(30,41,59,0.75);color:var(--muted);border:1px solid var(--border)!important}
.out-btn{width:100%;text-align:left;cursor:pointer;display:flex;flex-direction:column;gap:3px}
.out-title{font-size:14.5px;font-weight:700;color:#f3e8ff}
.out-sub{font-size:12px;color:var(--muted)}
.mem-pre{margin:0;white-space:pre-wrap;word-break:break-word;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;color:#cbd5e1}
.empty{color:var(--muted);font-size:13.5px;text-align:center;padding:28px 12px}

/* Ephemeral Frosted-Glass Stage Overlay */
.stage-overlay{
  position:absolute;inset:6px 12px 10px;z-index:6;
  display:flex;flex-direction:column;
}
.stage-overlay[hidden]{display:none}
.stage-sheet{
  flex:1;min-height:0;display:flex;flex-direction:column;
  background:var(--glass-strong);
  backdrop-filter:blur(24px);-webkit-backdrop-filter:blur(24px);
  border:1px solid rgba(56,189,248,0.4);border-radius:22px;overflow:hidden;
  box-shadow:0 20px 55px rgba(0,0,0,0.72);
  animation:sheetIn .22s cubic-bezier(.22,1,.36,1);
}
@keyframes sheetIn{from{opacity:0;transform:translateY(14px) scale(.98)}to{opacity:1;transform:none}}
.stage-sheet[data-model="hydrogen"]{border-color:rgba(251,191,36,0.52)}
.stage-sheet[data-model="neon"]{border-color:rgba(192,132,252,0.56)}
.stage-head{
  display:flex;align-items:center;justify-content:space-between;gap:8px;
  padding:11px 13px 9px;border-bottom:1px solid var(--border);flex-shrink:0;
}
.stage-titles{display:flex;align-items:center;gap:8px;min-width:0}
.stage-badge{
  font-size:9.5px;font-weight:800;letter-spacing:.7px;text-transform:uppercase;
  padding:3px 8px;border-radius:999px;flex-shrink:0;
  background:rgba(56,189,248,0.2);color:#7dd3fc;
}
.stage-sheet[data-model="hydrogen"] .stage-badge{background:rgba(251,191,36,0.22);color:#fde68a}
.stage-sheet[data-model="neon"] .stage-badge{background:rgba(168,85,247,0.26);color:#e9d5ff}
.stage-title{margin:0;font-size:15px;font-weight:800;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.stage-close{
  width:28px;height:28px;border-radius:999px;border:1px solid var(--border);
  background:rgba(30,41,59,0.7);color:#f8fafc;font-size:13px;font-weight:700;
  cursor:pointer;flex-shrink:0;display:grid;place-items:center;
}
.stage-body{
  flex:1;min-height:0;overflow-y:auto;padding:12px 14px;
  font-size:15px;line-height:1.48;color:#f1f5f9;scrollbar-width:none;
}
.stage-body::-webkit-scrollbar{display:none}
.stage-vision-img{
  width:100%;max-height:210px;object-fit:cover;border-radius:14px;
  border:1px solid var(--border);margin-bottom:10px;display:block;
}
.stage-sub{font-size:12px;color:var(--muted);margin-bottom:8px}
.stage-pre{margin:0;white-space:pre-wrap;word-break:break-word;font-family:inherit;font-size:14.5px;line-height:1.48}
.stage-link{
  display:inline-block;margin-top:10px;padding:7px 13px;border-radius:999px;
  background:rgba(56,189,248,0.18);border:1px solid rgba(56,189,248,0.42);
  color:#7dd3fc;font-size:12.5px;font-weight:700;text-decoration:none;
}

/* Camera Viewfinder Overlay */
.vision-box{
  position:absolute;inset:6px 12px 10px;border-radius:22px;overflow:hidden;
  background:#000;border:1px solid rgba(251,191,36,0.55);display:none;z-index:7;
}
.vision-box.active{display:block}
.vision-box video{width:100%;height:100%;object-fit:cover}
.vision-hud{position:absolute;inset:12px;pointer-events:none;border:1px solid rgba(251,191,36,0.35);border-radius:14px}
.vision-tag{
  position:absolute;top:10px;left:12px;font-size:10px;font-weight:800;letter-spacing:.7px;
  padding:3px 9px;border-radius:999px;background:rgba(4,6,12,0.75);color:var(--amber);
  border:1px solid rgba(251,191,36,0.45);
}
.vision-snap{
  position:absolute;bottom:14px;left:50%;transform:translateX(-50%);
  padding:8px 16px;border-radius:999px;border:0;font-size:12px;font-weight:800;
  background:var(--g-grad);color:#fff;cursor:pointer;
}

/* Clean Minimal 4-Tab Bottom Dock */
.nav{
  position:relative;z-index:4;flex-shrink:0;
  display:grid;grid-template-columns:repeat(4,1fr);gap:4px;
  padding:6px 12px calc(8px + env(safe-area-inset-bottom,0px));
  background:linear-gradient(180deg,rgba(4,6,12,0) 0%,rgba(4,6,12,0.76) 35%,rgba(4,6,12,0.94) 100%);
}
.tab{
  position:relative;border:0;background:transparent;color:rgba(148,163,184,0.72);
  display:flex;flex-direction:column;align-items:center;gap:3px;
  padding:6px 4px;border-radius:14px;cursor:pointer;
  font-size:10px;font-weight:700;letter-spacing:.55px;transition:all .18s;
}
.tab svg{width:18px;height:18px}
.tab.active{color:#fff;background:rgba(255,255,255,0.08)}
.tab.active svg{color:var(--cyan)}
.tab-dot{
  position:absolute;top:5px;right:calc(50% - 14px);
  width:6px;height:6px;border-radius:50%;
  background:var(--cyan);box-shadow:0 0 8px var(--cyan);
}
.tab-dot[hidden]{display:none}

/* R1 Scroll-Wheel Cyan Focus Ring */
.r1-focus{
  outline:2px solid #7dd3fc!important;
  outline-offset:2px;
  box-shadow:0 0 16px rgba(125,211,252,0.52)!important;
}
'''

FILES["web/app.js"] = '''/* Gemini Charm v7.1 — Full-Bleed Living Gemini Orb Controller */
const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));

const app = $('#app');
const clockTime = $('#clockTime');
const modelPill = $('#modelPill'), modelLabel = $('#modelLabel');
const camBtn = $('#camBtn'), orbWrap = $('#orbWrap');
const statusEl = $('#status'), msgEl = $('#message'), captionScroll = $('#captionScroll');
const toolChip = $('#toolChip'), toolLabel = $('#toolLabel');
const stageCard = $('#stageCard'), stageSheet = $('#stageSheet'), stageBadge = $('#stageBadge'), stageTitle = $('#stageTitle'), stageBody = $('#stageBody'), stageClose = $('#stageClose');
const visionBox = $('#visionBox'), visionVideo = $('#visionVideo'), visionSnap = $('#visionSnap');
const talk = $('#talk'), talkLabel = $('#talkLabel'), dreamDot = $('#dreamDot');

const TABS = ['talk', 'tasks', 'dream', 'mem'];
let ws = null, ctx = null, workletLoaded = false, stream = null, node = null, camStream = null;
let startAt = 0, held = false, phase = 'off', activeTab = 'talk', activeModel = 'live';
let timer = null, readyTimer = null, toolTimer = null, retryTimer = null, retryMs = 2000;
let answer = '', savedToken = localStorage.getItem('charm_token') || '';
let audioEnergy = 0, targetEnergy = 0, orbTick = 0, r1FocusIdx = -1, camCloseTimer = null;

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
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const w = app.clientWidth || 480;
  const h = app.clientHeight || 640;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
  }
}
resizeCanvas();
window.addEventListener('resize', resizeCanvas);

function renderOrb() {
  resizeCanvas();
  const isTalk = phase === 'talk', isPlay = phase === 'playing', isWait = phase === 'waiting';
  orbTick += isWait ? 0.036 : isTalk ? 0.028 : isPlay ? 0.026 : 0.014;
  audioEnergy += (targetEnergy - audioEnergy) * 0.16;

  // Smooth RGB color chemistry lerp
  const targetPal = PALETTES[activeModel] || PALETTES.live;
  for (let i = 0; i < 3; i++) {
    for (let j = 0; j < 3; j++) {
      curRGB[i][j] += (targetPal[i][j] - curRGB[i][j]) * 0.06;
    }
  }
  const rgba = (idx, a) => `rgba(${Math.round(curRGB[idx][0])},${Math.round(curRGB[idx][1])},${Math.round(curRGB[idx][2])},${a})`;

  const w = canvas.width, h = canvas.height;
  const cx = w * 0.5, cy = h * 0.41;
  const minDim = Math.min(w, h);

  c2d.globalCompositeOperation = 'source-over';
  c2d.fillStyle = '#04060c';
  c2d.fillRect(0, 0, w, h);

  // Additive volumetric light clouds filling the full 480x640 screen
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
    c2d.beginPath();
    c2d.arc(ox, oy, r, 0, Math.PI * 2);
    c2d.fill();
  }

  // Luminous core halo
  const coreR = minDim * (0.27 + audioEnergy * 0.12 + Math.sin(orbTick * 1.7) * 0.015);
  const coreGrad = c2d.createRadialGradient(cx, cy, coreR * 0.05, cx, cy, coreR * 1.45);
  coreGrad.addColorStop(0, rgba(0, 0.42 + audioEnergy * 0.2));
  coreGrad.addColorStop(0.48, rgba(1, 0.22));
  coreGrad.addColorStop(1, 'rgba(4,6,12,0)');
  c2d.fillStyle = coreGrad;
  c2d.beginPath(); c2d.arc(cx, cy, coreR * 1.45, 0, Math.PI * 2); c2d.fill();

  // Four organic harmonic Gemini ribbons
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
  requestAnimationFrame(renderOrb);
}
requestAnimationFrame(renderOrb);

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
  if (st === 'ready') { talk.disabled = false; talk.classList.remove('active'); talkLabel.textContent = 'Hold to talk'; targetEnergy = 0.08; }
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

/* ---------- REST API & Panels ---------- */
async function apiFetch(path, opts = {}) {
  const headers = { 'Content-Type': 'application/json', ...(opts.headers || {}) };
  if (savedToken) headers['Authorization'] = 'Bearer ' + savedToken;
  const res = await fetch(path, { ...opts, headers });
  if (!res.ok) throw new Error(res.status);
  return res.json();
}

async function checkAlerts() {
  try {
    const st = await apiFetch('/api/state');
    dreamDot.hidden = !(st.pending_dreams > 0);
  } catch {}
}

async function openOutputBySlug(slug) {
  try {
    const doc = await apiFetch(`/api/outputs/${encodeURIComponent(slug)}`);
    openStageCard({
      kind: 'output',
      model: 'neon',
      title: doc.title,
      subtitle: `GeminiCharm/${doc.file}${doc.created ? ' · ' + doc.created : ''}`,
      body: doc.body,
    });
  } catch {
    showTool('Could not load document');
  }
}

async function loadTasks() {
  const box = $('#tasksList');
  try {
    const data = await apiFetch('/api/heartbeat');
    const items = data.items || [];
    if (!items.length) { box.innerHTML = '<div class="empty">No active heartbeat tasks yet.</div>'; return; }
    box.innerHTML = items.map(it =>
      `<div class="card task-item ${it.done ? 'done' : ''}" data-line="${it.line}">
        <div class="task-box">${it.done ? '✓' : ''}</div>
        <div class="task-text">${esc(it.text)}</div>
      </div>`
    ).join('');
    box.querySelectorAll('.task-item').forEach(el => {
      el.onclick = async () => {
        await apiFetch('/api/heartbeat/toggle', { method: 'POST', body: JSON.stringify({ line: Number(el.dataset.line) }) });
        loadTasks();
      };
    });
  } catch { box.innerHTML = '<div class="empty">Heartbeat API will appear once synced.</div>'; }
}

async function loadDreams() {
  const box = $('#dreamsList');
  try {
    const data = await apiFetch('/api/dreams/pending');
    const items = data.proposals || [];
    dreamDot.hidden = !items.length;
    if (!items.length) { box.innerHTML = '<div class="empty">All dream proposals reviewed.</div>'; return; }
    box.innerHTML = items.map(p =>
      `<div class="card">
        <div>${esc(p.text)}</div>
        <div class="dream-actions">
          <button class="btn-approve" data-file="${esc(p.file)}" data-text="${encodeURIComponent(p.text)}" data-act="approve">Promote</button>
          <button class="btn-skip" data-file="${esc(p.file)}" data-text="${encodeURIComponent(p.text)}" data-act="skip">Skip</button>
        </div>
      </div>`
    ).join('');
    box.querySelectorAll('button').forEach(btn => {
      btn.onclick = async () => {
        await apiFetch('/api/dreams/approve', {
          method: 'POST',
          body: JSON.stringify({ file: btn.dataset.file, text: decodeURIComponent(btn.dataset.text), approve: btn.dataset.act === 'approve' }),
        });
        loadDreams();
      };
    });
  } catch { box.innerHTML = '<div class="empty">Dream proposals will appear once synced.</div>'; }
}

async function loadMem() {
  const box = $('#memList');
  try {
    const [outData, memData] = await Promise.all([
      apiFetch('/api/outputs').catch(() => ({ outputs: [] })),
      apiFetch('/api/memory'),
    ]);
    let html = '';
    const outs = outData.outputs || [];
    if (outs.length) {
      html += '<div class="section-kicker">Neon Drive Outputs</div>';
      html += outs.map(o =>
        `<button class="card out-btn" type="button" data-slug="${esc(o.slug)}">
          <div class="out-title">${esc(o.title)}</div>
          <div class="out-sub">${esc(o.created || '')} · ${esc(o.summary || o.file)}</div>
        </button>`
      ).join('');
    }
    html += '<div class="section-kicker">Long-Term Memory</div>';
    html += `<div class="card"><pre class="mem-pre">${esc(memData.memory || 'Memory empty')}</pre></div>`;
    if (memData.daily) {
      html += `<div class="section-kicker">Today's Log</div>`;
      html += `<div class="card"><pre class="mem-pre">${esc(memData.daily)}</pre></div>`;
    }
    box.innerHTML = html;
    box.querySelectorAll('.out-btn').forEach(btn => {
      btn.onclick = () => openOutputBySlug(btn.dataset.slug);
    });
  } catch { box.innerHTML = '<div class="empty">Memory snapshot will appear once synced.</div>'; }
}

function switchTab(name) {
  if (!TABS.includes(name)) return;
  activeTab = name;
  app.dataset.tab = name;
  closeStageCard();
  r1FocusIdx = -1;
  $$('.tab').forEach(t => t.classList.toggle('active', t.dataset.tab === name));
  $$('.panel').forEach(p => p.classList.toggle('active', p.id === 'panel-' + name));
  if (name === 'tasks') loadTasks();
  if (name === 'dream') loadDreams();
  if (name === 'mem') loadMem();
}
$$('.tab').forEach(t => { t.onclick = () => switchTab(t.dataset.tab); });
$('#refreshTasks').onclick = loadTasks;
$('#refreshDreams').onclick = loadDreams;
$('#refreshMem').onclick = loadMem;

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
  held = false; clearTimeout(timer); clearTimeout(readyTimer); stopMic(); node?.disconnect(); node = null;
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
    const socket = new WebSocket(`${proto}//${location.host}/ws`, protocols);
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
        checkAlerts();
      }
      if (m.type === 'model_state') setModelState(m.model, m.label, !!m.pulse);
      if (m.type === 'stage_card') openStageCard(m);
      if (m.type === 'state_dirty') {
        checkAlerts();
        if (activeTab === 'tasks') loadTasks();
        if (activeTab === 'dream') loadDreams();
        if (activeTab === 'mem') loadMem();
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
        readyTimer = setTimeout(() => { if (ws === socket) setState('ready', 'READY'); }, waitMs);
      }
    };
  } catch { disconnect('Could not reach Gemini Cloud. Retrying…'); }
}

async function press() {
  if (phase === 'off') { connect(); return; }
  if (phase !== 'ready' || !ws || ws.readyState !== 1) return;
  if (activeTab !== 'talk') switchTab('talk');
  closeStageCard();
  held = true; phase = 'permission'; const socket = ws;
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
  held = false;
  if (phase !== 'talk') return;
  clearTimeout(timer);
  setState('waiting', 'THINKING', '');
  node?.port.postMessage('flush');
  stopMic();
}

/* ---------- Camera & Vision ---------- */
async function toggleCamera() {
  if (camStream) {
    camStream.getTracks().forEach(t => t.stop()); camStream = null;
    visionVideo.srcObject = null; visionBox.classList.remove('active'); camBtn.classList.remove('active');
    return;
  }
  try {
    camStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment', width: { ideal: 640 } }, audio: false });
    visionVideo.srcObject = camStream; visionBox.classList.add('active'); camBtn.classList.add('active');
  } catch { showTool('Camera unavailable'); }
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

window.charmCaptureVision = async () => {
  if (!ws || ws.readyState !== 1) return;
  clearTimeout(camCloseTimer);
  const wasOpen = !!camStream;
  if (!wasOpen) {
    showTool('Rotating camera… hold steady');
    try {
      camStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment', width: { ideal: 640 } }, audio: false });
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
};

/* ---------- R1 Hardware Wheel & Side-Button Hooks ---------- */
window.charmPTT = pressed => { if (pressed) press(); else release(); };
function getFocusables() {
  if (!stageCard.hidden) return Array.from(stageCard.querySelectorAll('#stageClose, a[href]')).filter(el => el.offsetParent !== null);
  const panel = $(`#panel-${activeTab}`);
  const items = [
    ...(panel ? panel.querySelectorAll('button:not([hidden]):not(#talk), .task-item, .out-btn') : []),
    ...$$('.tab'),
  ];
  return items.filter(el => el.offsetParent !== null);
}
window.charmWheel = delta => {
  if (!stageCard.hidden && stageBody.scrollHeight > stageBody.clientHeight + 8) {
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
  if (cur) { cur.click(); window.CharmNative?.haptic?.('confirm'); }
  else if (!stageCard.hidden) { closeStageCard(); window.CharmNative?.haptic?.('confirm'); }
};
window.charmWake = () => { if (!ws || ws.readyState > 1) connect(); else checkAlerts(); };

/* ---------- Desktop & Lifecycle Events ---------- */
modelPill.onclick = () => connect();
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
document.addEventListener('visibilitychange', () => { if (!document.hidden) window.charmWake(); });

/* ---------- Boot ---------- */
const params = new URLSearchParams(location.search);
const nativeTok = window.CharmNative && CharmNative.getToken ? CharmNative.getToken() : '';
if (nativeTok) { savedToken = nativeTok.trim(); localStorage.setItem('charm_token', savedToken); }
if (params.get('token')) { savedToken = params.get('token').trim(); localStorage.setItem('charm_token', savedToken); history.replaceState({}, '', location.pathname); }
if (window.CharmNative) document.body.classList.add('native-r1');
connect();
'''


def main() -> None:
    print(f"Installing Gemini Charm v7.1 Full-Bleed Living Orb UI into {BASE} ...")
    for rel, content in FILES.items():
        target = BASE / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        print(f"  wrote {rel} ({len(content.encode('utf-8'))} B)")
    print("\nGemini Charm v7.1 UI installed! Ready to deploy to Cloud Run.")


if __name__ == "__main__":
    main()