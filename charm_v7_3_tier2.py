#!/usr/bin/env python3
"""
Gemini Charm v7.3 Installer — Hard Tier 2 Approve/Cancel Gate, Auto-Writing Dreams, Clean 2-Tab UI
- Adds code-enforced Tier 2 frosted-glass Approve / Cancel confirmation on the R1
  for create_calendar_event, draft_gmail, and complete_google_task.
- Enables nightly dream_runner (router/neon.py) to auto-promote durable facts into
  memory/facts.md (and legacy MEMORY.md) and sync to Google Drive automatically.
- Streamlines the R1 UI to a pure 2-tab dock (TALK & TASKS), removing DREAM and MEM tabs.
Run from ~/charm:  python3 charm_v7_3_tier2.py
"""
from pathlib import Path

BASE = Path.cwd()
if BASE.name != "charm" and (Path.home() / "charm").is_dir():
    BASE = Path.home() / "charm"

NEON_PY = '''import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from google import genai
from google.genai import types as t

from storage.fts import init_db, refresh_fts, update_card_state
from storage.paths import ROOT, SECRETS_DIR, WS

DEEP_MODEL = os.getenv("CHARM_DEEP_MODEL", "gemini-4-neon")
PROPOSED_HEADER = "## Proposed MEMORY.md Additions"


def deep_think(api_key: str, prompt: str) -> str:
    client = genai.Client(api_key=api_key)
    resp = client.models.generate_content(
        model=DEEP_MODEL,
        contents=prompt,
        config=t.GenerateContentConfig(tools=[t.Tool(google_search=t.GoogleSearch())]),
    )
    return (resp.text or "").strip()


def create_drive_document(api_key: str, title: str, instructions: str, folder: str = "outputs") -> dict:
    clean_folder = re.sub(r"[^a-zA-Z0-9_-]", "", folder.strip()) or "outputs"
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", title.lower()).strip("_")[:48] or "document"
    client = genai.Client(api_key=api_key)
    resp = client.models.generate_content(
        model=DEEP_MODEL,
        contents=(
            f"Write a clean, well-structured Markdown document titled '# {title}'.\\n"
            f"Do not include YAML frontmatter.\\n\\nInstructions:\\n{instructions}"
        ),
    )
    body = (resp.text or "").strip()
    summary = ""
    for ln in body.splitlines():
        s = ln.strip().lstrip("#").strip()
        if s and s.lower() != title.lower():
            summary = s[:140]
            break
    created = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    safe_title = title.replace('"', "'")
    safe_summary = summary.replace('"', "'")
    frontmatter = f'---\\ntitle: "{safe_title}"\\ncreated: "{created}"\\nsummary: "{safe_summary}"\\n---\\n\\n'
    full_text = frontmatter + body + "\\n"

    out_dir = WS / clean_folder
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{slug}.md"
    out_path.write_text(full_text, encoding="utf-8")

    conn = init_db()
    refresh_fts(conn)
    conn.close()

    meta = {
        "slug": slug,
        "title": title,
        "created": created,
        "summary": summary,
        "drive_path": f"GeminiCharm/{clean_folder}/{slug}.md",
        "body": body,
        "bytes": len(full_text.encode("utf-8")),
    }
    update_card_state("last_output", {
        "slug": slug,
        "title": title,
        "created": created,
        "summary": summary,
        "drive_path": meta["drive_path"],
    })
    return meta


def _read_optional(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip() if path.exists() else ""


def _extract_promoted_facts(body: str) -> list[str]:
    items: list[str] = []
    in_sec = False
    for ln in body.splitlines():
        if ln.startswith(PROPOSED_HEADER):
            in_sec = True
            continue
        if in_sec and ln.startswith("## "):
            break
        m = re.match(r"^\\s*[-*]\\s+(.+)$", ln)
        if in_sec and m:
            val = m.group(1).strip()
            if val.lower() not in {"none", "none."}:
                items.append(val)
    return items


def run_dream(day: str, model: str = DEEP_MODEL, account: str = "personal", no_sync: bool = False) -> Path:
    daily_path = WS / "daily" / f"{day}.md"
    if not daily_path.exists():
        raise SystemExit(f"No daily log found for {day}: {daily_path}")

    key_file = SECRETS_DIR / "gemini_api_key"
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key and key_file.exists():
        api_key = key_file.read_text(encoding="utf-8").strip()
    if not api_key:
        raise SystemExit("GEMINI_API_KEY is required to generate a dream reflection.")

    existing_mem = "\\n\\n".join(filter(None, [
        _read_optional(WS / "memory" / "facts.md"),
        _read_optional(WS / "MEMORY.md"),
    ]))

    prompt = f"""You are Gemini Charm's nightly reflection runner.
Analyze today's voice log against HEARTBEAT.md and existing memory.

Return clean Markdown using EXACTLY these three sections:
## Daily Summary
- 2-4 concise bullets covering what happened today.

## Heartbeat & Open Follow-Ups
- Actionable follow-ups or watch-items from today's log (or "- None").

{PROPOSED_HEADER}
- Only durable personal facts, preferences, or active project details NOT already in existing memory.
- Write each item as a standalone bullet starting with "- ". If nothing should be added, write "- None".

--- HEARTBEAT.md ---
{_read_optional(WS / "HEARTBEAT.md")}

--- EXISTING MEMORY ---
{existing_mem}

--- DAILY LOG ({day}) ---
{daily_path.read_text(encoding="utf-8").strip()}
"""

    client = genai.Client(api_key=api_key)
    resp = client.models.generate_content(model=model, contents=prompt)
    body = (resp.text or "").strip()
    if not body:
        raise SystemExit("Model returned an empty reflection.")

    # Auto-promote durable facts directly into memory/facts.md (and legacy MEMORY.md)
    promoted = _extract_promoted_facts(body)
    if promoted:
        facts_p = WS / "memory" / "facts.md"
        facts_p.parent.mkdir(parents=True, exist_ok=True)
        existing_facts = facts_p.read_text(encoding="utf-8") if facts_p.exists() else "# Distilled Facts\\n"
        new_facts = [it for it in promoted if it not in existing_facts]
        if new_facts:
            block = f"\\n\\n## Dream {day}\\n" + "\\n".join(f"- {it}" for it in new_facts) + "\\n"
            facts_p.write_text(existing_facts.rstrip() + block, encoding="utf-8")
            print(f"Auto-promoted {len(new_facts)} fact(s) to memory/facts.md")

        legacy_p = WS / "MEMORY.md"
        if legacy_p.exists():
            lm = legacy_p.read_text(encoding="utf-8")
            new_legacy = [it for it in promoted if it not in lm]
            if new_legacy:
                legacy_p.write_text(lm.rstrip() + "\\n" + "\\n".join(f"- {it}" for it in new_legacy) + "\\n", encoding="utf-8")

    # Save completed reflection directly to dreams/approved/
    out_dir = WS / "dreams" / "approved"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{day}.md"
    out.write_text(f"# Dream Reflection — {day}\\n\\n{body}\\n", encoding="utf-8")

    conn = init_db()
    refresh_fts(conn)
    conn.close()
    print(f"Wrote dream reflection: dreams/approved/{out.name}")

    if not no_sync and (SECRETS_DIR / f"drive_token_{account}.json").exists():
        subprocess.run(
            [sys.executable, "-m", "storage.drive_sync", "--account", account, "--sync"],
            cwd=str(ROOT),
            timeout=25,
            check=False,
        )
    return out
'''

REGISTRY_PY = '''import asyncio
import base64
import secrets
import urllib.parse
from datetime import datetime
from zoneinfo import ZoneInfo

from google.genai import types as t

from router import hydrogen, neon
from storage import fts
from tools import workspace

MEMORY_TOOLS = [
    t.Tool(
        function_declarations=[
            t.FunctionDeclaration(
                name="search_memory",
                description=(
                    "Search the user's persistent GeminiCharm Markdown memory "
                    "(core, memory, HEARTBEAT, past daily logs, outputs, and dreams) "
                    "using keywords. Use this whenever the user asks about past days, "
                    "older notes, preferences, or facts not in today's log."
                ),
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "query": t.Schema(type=t.Type.STRING, description="Keywords to search in memory."),
                    },
                    required=["query"],
                ),
            ),
            t.FunctionDeclaration(
                name="add_heartbeat_item",
                description=(
                    "Append a task, reminder, follow-up, or quick note to HEARTBEAT.md "
                    "when the user asks to track, remember a to-do, or add something to their heartbeat."
                ),
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "item": t.Schema(type=t.Type.STRING, description="Concise task, reminder, or note to save."),
                        "category": t.Schema(type=t.Type.STRING, description="Short label such as Task, Reminder, Idea, or Follow-Up."),
                    },
                    required=["item"],
                ),
            ),
            t.FunctionDeclaration(
                name="list_calendar_events",
                description="Check the user's Google Calendar for upcoming events (today, tomorrow, or next N days) or search events by keyword.",
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "days": t.Schema(type=t.Type.INTEGER, description="Number of days ahead to check (default 3, max 30)."),
                        "query": t.Schema(type=t.Type.STRING, description="Optional keyword to filter event titles or locations."),
                    },
                ),
            ),
            t.FunctionDeclaration(
                name="create_calendar_event",
                description="Create a new event on the user's primary Google Calendar (Tier 2: shows an on-screen Approve/Cancel confirmation card to the user before creating).",
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "title": t.Schema(type=t.Type.STRING, description="Short event title."),
                        "start_iso": t.Schema(type=t.Type.STRING, description="Event start time in ISO 8601 format with the user's current local timezone offset."),
                        "duration_minutes": t.Schema(type=t.Type.INTEGER, description="Duration in minutes (default 60)."),
                        "location": t.Schema(type=t.Type.STRING, description="Optional location."),
                        "description": t.Schema(type=t.Type.STRING, description="Optional notes or details."),
                    },
                    required=["title", "start_iso"],
                ),
            ),
            t.FunctionDeclaration(
                name="list_google_tasks",
                description="List the user's open tasks from Google Tasks.",
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "show_completed": t.Schema(type=t.Type.BOOLEAN, description="Include completed tasks (default false)."),
                    },
                ),
            ),
            t.FunctionDeclaration(
                name="add_google_task",
                description="Add a new task to the user's Google Tasks list.",
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "title": t.Schema(type=t.Type.STRING, description="Task title."),
                        "notes": t.Schema(type=t.Type.STRING, description="Optional task notes."),
                        "due_iso": t.Schema(type=t.Type.STRING, description="Optional RFC3339 due date (e.g. 2026-12-18T00:00:00Z)."),
                    },
                    required=["title"],
                ),
            ),
            t.FunctionDeclaration(
                name="complete_google_task",
                description="Mark an existing Google Task as completed by matching its title (Tier 2: shows Approve/Cancel confirmation on screen).",
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "title": t.Schema(type=t.Type.STRING, description="Title or partial title of the task to complete."),
                    },
                    required=["title"],
                ),
            ),
            t.FunctionDeclaration(
                name="search_gmail",
                description="Search and read recent emails from the user's Gmail inbox (supports Gmail search syntax like 'is:unread', 'from:name', or keywords).",
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "query": t.Schema(type=t.Type.STRING, description="Gmail search query (default: 'in:inbox')."),
                        "max_results": t.Schema(type=t.Type.INTEGER, description="Number of threads to return (1 to 10, default 5)."),
                    },
                ),
            ),
            t.FunctionDeclaration(
                name="draft_gmail",
                description="Save a new email draft in the user's Gmail Drafts folder (Tier 2: shows an on-screen Approve/Cancel confirmation card before saving; never sends automatically).",
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "to": t.Schema(type=t.Type.STRING, description="Recipient email address."),
                        "subject": t.Schema(type=t.Type.STRING, description="Email subject line."),
                        "body": t.Schema(type=t.Type.STRING, description="Plain-text email body."),
                    },
                    required=["to", "subject", "body"],
                ),
            ),
            t.FunctionDeclaration(
                name="search_web",
                description="Search the live web for current facts, news, weather, prices, or answers not in memory.",
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "query": t.Schema(type=t.Type.STRING, description="Web search query."),
                    },
                    required=["query"],
                ),
            ),
            t.FunctionDeclaration(
                name="open_browser",
                description="Open a webpage URL or web search in the Rabbit R1 browser.",
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "url": t.Schema(type=t.Type.STRING, description="Full https:// URL to open (optional if query given)."),
                        "query": t.Schema(type=t.Type.STRING, description="Search query to open in browser if no exact URL."),
                    },
                ),
            ),
            t.FunctionDeclaration(
                name="play_youtube",
                description="Search and play a YouTube video on the Rabbit R1.",
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "query": t.Schema(type=t.Type.STRING, description="Video title, topic, or creator to play on YouTube."),
                    },
                    required=["query"],
                ),
            ),
            t.FunctionDeclaration(
                name="play_youtube_music",
                description="Play a song, artist, album, or playlist on YouTube Music on the Rabbit R1.",
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "query": t.Schema(type=t.Type.STRING, description="Song, artist, or playlist to play on YouTube Music."),
                    },
                    required=["query"],
                ),
            ),
            t.FunctionDeclaration(
                name="capture_vision",
                description="Activate the Rabbit R1 motorized camera, snap a photo, and analyze it with a high-accuracy vision model. ALWAYS call this whenever the user asks what something is, to read text, to look at something, or to look/try again.",
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "question": t.Schema(type=t.Type.STRING, description="Specific question about what is in view (e.g. 'What device is this?' or 'Read the label')."),
                    },
                ),
            ),
            t.FunctionDeclaration(
                name="deep_think",
                description="Delegate complex reasoning, research, analysis, math, coding, or detailed planning to the flagship high-intelligence model (gemini-4-neon).",
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "prompt": t.Schema(type=t.Type.STRING, description="Full detailed question or problem to analyze."),
                    },
                    required=["prompt"],
                ),
            ),
            t.FunctionDeclaration(
                name="create_drive_file",
                description="Generate a full Markdown document, report, plan, list, or note using gemini-4-neon and save/sync it directly to the user's GeminiCharm folder on Google Drive.",
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "title": t.Schema(type=t.Type.STRING, description="Short clear title for the document (used as filename)."),
                        "instructions": t.Schema(type=t.Type.STRING, description="Detailed description of what content the document should contain."),
                        "folder": t.Schema(type=t.Type.STRING, description="Subfolder inside GeminiCharm (default: 'outputs')."),
                    },
                    required=["title", "instructions"],
                ),
            ),
            t.FunctionDeclaration(
                name="set_volume",
                description="Set the Rabbit R1 media speaker volume percentage (0 to 100).",
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "percent": t.Schema(type=t.Type.INTEGER, description="Target volume percentage from 0 to 100."),
                    },
                    required=["percent"],
                ),
            ),
        ]
    )
]


async def _request_tier2_approval(
    ws, state: dict, title: str, subtitle: str, details: str, badge: str = "TIER 2 · CONFIRM", timeout: float = 40.0
) -> bool:
    cid = secrets.token_hex(6)
    ev = asyncio.Event()
    confs = state.setdefault("confirmations", {})
    confs[cid] = {"event": ev, "approved": False}
    await ws.send_json({
        "type": "confirm_action",
        "id": cid,
        "badge": badge,
        "title": title,
        "subtitle": subtitle,
        "details": details,
    })
    try:
        await asyncio.wait_for(ev.wait(), timeout=timeout)
        return bool(confs.get(cid, {}).get("approved", False))
    except asyncio.TimeoutError:
        await ws.send_json({"type": "confirm_dismiss", "id": cid})
        return False
    finally:
        confs.pop(cid, None)


async def dispatch_tool_call(fc, ws, state: dict, api_key: str, sync_fn) -> t.FunctionResponse:
    args = dict(fc.args or {})
    name = fc.name
    tz = state.get("tz", "America/Los_Angeles")

    if name == "search_memory":
        q = str(args.get("query", "")).strip()
        print(f"[tool] search_memory({q!r})")
        await ws.send_json({"type": "tool", "name": "Searching memory", "query": q})
        try:
            matches = await asyncio.to_thread(fts.search_memory, q, 5)
            payload = {"matches": matches, "count": len(matches)}
        except Exception as e:
            payload = {"error": str(e)}
        return t.FunctionResponse(id=fc.id, name=name, response=payload)

    if name == "add_heartbeat_item":
        item = str(args.get("item", "")).strip()
        cat = str(args.get("category", "Task")).strip() or "Task"
        print(f"[tool] add_heartbeat_item({item!r}, {cat!r})")
        await ws.send_json({"type": "tool", "name": "Saving task", "query": item})
        try:
            msg_ok = await asyncio.to_thread(fts.add_heartbeat_item, item, cat)
            state["logged"] = True
            await ws.send_json({"type": "state_dirty", "area": "heartbeat"})
            payload = {"status": "ok", "message": msg_ok}
        except Exception as e:
            payload = {"error": str(e)}
        return t.FunctionResponse(id=fc.id, name=name, response=payload)

    # ---------- Google Workspace Bridge Tools ----------
    if name == "list_calendar_events":
        days = int(args.get("days", 3) or 3)
        q = str(args.get("query", "")).strip()
        print(f"[tool] list_calendar_events(days={days}, query={q!r}, tz={tz})")
        await ws.send_json({"type": "model_state", "model": "hydrogen", "label": "CALENDAR", "pulse": True})
        await ws.send_json({"type": "tool", "name": "Checking calendar", "query": q or f"next {days}d"})
        try:
            res = await asyncio.to_thread(workspace.call_bridge, "calendar_list", days=days, query=q, tz=tz)
            events = res.get("events", [])
            if events:
                lines = [f"• {e['title']}\\n  {e['start']}" + (f" · {e['location']}" if e.get("location") else "") for e in events]
                await ws.send_json({
                    "type": "stage_card", "kind": "search", "model": "live",
                    "title": f"Calendar (Next {days}d)", "body": "\\n\\n".join(lines),
                })
            payload = res
        finally:
            await ws.send_json({"type": "model_state", "model": "live", "label": "LIVE", "pulse": False})
        return t.FunctionResponse(id=fc.id, name=name, response=payload)

    if name == "create_calendar_event":
        title = str(args.get("title", "Charm Event")).strip()
        start_iso = str(args.get("start_iso", "")).strip()
        mins = int(args.get("duration_minutes", 60) or 60)
        loc = str(args.get("location", "")).strip()
        desc = str(args.get("description", "")).strip()
        print(f"[tool:tier2] create_calendar_event({title!r}, {start_iso!r})")
        await ws.send_json({"type": "model_state", "model": "hydrogen", "label": "CONFIRM EVENT", "pulse": True})
        details = f"Event: {title}\\nStart: {start_iso}\\nDuration: {mins} min"
        if loc:
            details += f"\\nLocation: {loc}"
        if desc:
            details += f"\\nNotes: {desc}"
        try:
            approved = await _request_tier2_approval(
                ws, state, "Add Calendar Event?", "Google Calendar · Tier 2", details, badge="TIER 2 · CALENDAR"
            )
            if not approved:
                print("[tool:tier2] create_calendar_event cancelled by user")
                return t.FunctionResponse(id=fc.id, name=name, response={"status": "cancelled_by_user", "note": "User declined to add the calendar event."})
            await ws.send_json({"type": "tool", "name": "Adding event", "query": title[:36]})
            res = await asyncio.to_thread(
                workspace.call_bridge, "calendar_create",
                title=title, start_iso=start_iso, duration_minutes=mins, location=loc, description=desc, tz=tz,
            )
            if res.get("status") == "ok":
                await ws.send_json({
                    "type": "stage_card", "kind": "search", "model": "live",
                    "title": "Event Added", "body": f"{res.get('title')}\\n{res.get('start')} – {res.get('end')}",
                })
            payload = res
        finally:
            await ws.send_json({"type": "model_state", "model": "live", "label": "LIVE", "pulse": False})
        return t.FunctionResponse(id=fc.id, name=name, response=payload)

    if name == "list_google_tasks":
        show_c = bool(args.get("show_completed", False))
        print(f"[tool] list_google_tasks(show_completed={show_c})")
        await ws.send_json({"type": "model_state", "model": "hydrogen", "label": "TASKS", "pulse": True})
        await ws.send_json({"type": "tool", "name": "Loading Google Tasks", "query": ""})
        try:
            res = await asyncio.to_thread(workspace.call_bridge, "tasks_list", show_completed=show_c)
            tasks = res.get("tasks", [])
            if tasks:
                lines = [f"{'✓' if tk.get('status') == 'completed' else '○'} {tk['title']}" for tk in tasks]
                await ws.send_json({
                    "type": "stage_card", "kind": "search", "model": "live",
                    "title": "Google Tasks", "body": "\\n".join(lines),
                })
            payload = res
        finally:
            await ws.send_json({"type": "model_state", "model": "live", "label": "LIVE", "pulse": False})
        return t.FunctionResponse(id=fc.id, name=name, response=payload)

    if name == "add_google_task":
        title = str(args.get("title", "")).strip()
        notes = str(args.get("notes", "")).strip()
        due_iso = str(args.get("due_iso", "")).strip()
        print(f"[tool] add_google_task({title!r})")
        await ws.send_json({"type": "model_state", "model": "hydrogen", "label": "TASKS", "pulse": True})
        await ws.send_json({"type": "tool", "name": "Adding Google Task", "query": title[:36]})
        try:
            payload = await asyncio.to_thread(workspace.call_bridge, "tasks_add", title=title, notes=notes, due_iso=due_iso)
        finally:
            await ws.send_json({"type": "model_state", "model": "live", "label": "LIVE", "pulse": False})
        return t.FunctionResponse(id=fc.id, name=name, response=payload)

    if name == "complete_google_task":
        title = str(args.get("title", "")).strip()
        print(f"[tool:tier2] complete_google_task({title!r})")
        await ws.send_json({"type": "model_state", "model": "hydrogen", "label": "CONFIRM TASK", "pulse": True})
        try:
            approved = await _request_tier2_approval(
                ws, state, "Complete Google Task?", "Google Tasks · Tier 2", f"Mark as completed:\\n• {title}", badge="TIER 2 · TASKS"
            )
            if not approved:
                return t.FunctionResponse(id=fc.id, name=name, response={"status": "cancelled_by_user"})
            await ws.send_json({"type": "tool", "name": "Completing task", "query": title[:36]})
            payload = await asyncio.to_thread(workspace.call_bridge, "tasks_complete", title=title)
        finally:
            await ws.send_json({"type": "model_state", "model": "live", "label": "LIVE", "pulse": False})
        return t.FunctionResponse(id=fc.id, name=name, response=payload)

    if name == "search_gmail":
        q = str(args.get("query", "in:inbox")).strip() or "in:inbox"
        max_r = int(args.get("max_results", 5) or 5)
        print(f"[tool] search_gmail({q!r}, max={max_r}, tz={tz})")
        await ws.send_json({"type": "model_state", "model": "hydrogen", "label": "GMAIL", "pulse": True})
        await ws.send_json({"type": "tool", "name": "Checking Gmail", "query": q[:36]})
        try:
            res = await asyncio.to_thread(workspace.call_bridge, "gmail_search", query=q, max_results=max_r, tz=tz)
            msgs = res.get("messages", [])
            if msgs:
                lines = [f"• {m['subject']}\\n  {m['from']} · {m['date']}" for m in msgs]
                await ws.send_json({
                    "type": "stage_card", "kind": "search", "model": "live",
                    "title": f"Gmail: {q}", "body": "\\n\\n".join(lines),
                })
            payload = res
        finally:
            await ws.send_json({"type": "model_state", "model": "live", "label": "LIVE", "pulse": False})
        return t.FunctionResponse(id=fc.id, name=name, response=payload)

    if name == "draft_gmail":
        to = str(args.get("to", "")).strip()
        subject = str(args.get("subject", "")).strip()
        body = str(args.get("body", "")).strip()
        print(f"[tool:tier2] draft_gmail(to={to!r}, subject={subject!r})")
        await ws.send_json({"type": "model_state", "model": "neon", "label": "CONFIRM DRAFT", "pulse": True})
        details = f"To: {to}\\nSubject: {subject}\\n\\n{body}"
        try:
            approved = await _request_tier2_approval(
                ws, state, "Save Gmail Draft?", "Gmail Draft (will not send)", details, badge="TIER 2 · GMAIL"
            )
            if not approved:
                print("[tool:tier2] draft_gmail cancelled by user")
                return t.FunctionResponse(id=fc.id, name=name, response={"status": "cancelled_by_user", "note": "User declined to save the Gmail draft."})
            await ws.send_json({"type": "tool", "name": "Saving Gmail draft", "query": subject[:36]})
            res = await asyncio.to_thread(workspace.call_bridge, "gmail_draft", to=to, subject=subject, body=body)
            if res.get("status") == "ok":
                await ws.send_json({
                    "type": "stage_card", "kind": "output", "model": "neon",
                    "title": "Gmail Draft Saved", "subtitle": f"To: {to}", "body": f"Subject: {subject}\\n\\n{body}",
                })
            payload = res
        finally:
            await ws.send_json({"type": "model_state", "model": "live", "label": "LIVE", "pulse": False})
        return t.FunctionResponse(id=fc.id, name=name, response=payload)

    # ---------- Web, Media, Vision & Neon Tools ----------
    if name == "search_web":
        q = str(args.get("query", "")).strip()
        print(f"[tool] search_web({q!r}) -> {hydrogen.FAST_MODEL}")
        await ws.send_json({"type": "model_state", "model": "hydrogen", "label": "HYDROGEN · SEARCH", "pulse": True})
        await ws.send_json({"type": "tool", "name": "Searching web", "query": q})
        url = "https://www.google.com/search?q=" + urllib.parse.quote_plus(q)
        try:
            summary = await asyncio.to_thread(hydrogen.search_web, api_key, q)
            fts.update_card_state("last_search", {
                "query": q, "summary": summary[:300], "url": url,
                "at": datetime.now(ZoneInfo(tz)).strftime("%H:%M"),
            })
            await ws.send_json({
                "type": "stage_card", "kind": "search", "model": "hydrogen",
                "title": q, "body": summary, "url": url,
            })
            payload = {"status": "ok", "summary": summary, "url": url}
        except Exception as e:
            payload = {"error": str(e), "url": url}
        finally:
            await ws.send_json({"type": "model_state", "model": "live", "label": "LIVE", "pulse": False})
        return t.FunctionResponse(id=fc.id, name=name, response=payload)

    if name == "open_browser":
        q = str(args.get("query", "")).strip()
        url = str(args.get("url", "")).strip()
        if not url and q:
            url = "https://www.google.com/search?q=" + urllib.parse.quote_plus(q)
        if url and not url.startswith(("http://", "https://")):
            url = "https://" + url
        title = q or url
        print(f"[tool] open_browser({url!r})")
        await ws.send_json({"type": "device_action", "action": "open_browser", "label": "Opening browser", "title": title, "url": url})
        return t.FunctionResponse(id=fc.id, name=name, response={"status": "ok", "url": url})

    if name == "play_youtube":
        q = str(args.get("query", "")).strip()
        url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(q)
        print(f"[tool] play_youtube({q!r})")
        await ws.send_json({"type": "device_action", "action": "play_youtube", "label": f"YouTube: {q}", "title": f"YouTube: {q}", "query": q, "url": url})
        return t.FunctionResponse(id=fc.id, name=name, response={"status": "ok", "query": q, "url": url})

    if name == "play_youtube_music":
        q = str(args.get("query", "")).strip()
        url = "https://music.youtube.com/search?q=" + urllib.parse.quote_plus(q)
        print(f"[tool] play_youtube_music({q!r})")
        await ws.send_json({"type": "device_action", "action": "play_youtube_music", "label": f"YT Music: {q}", "title": f"YouTube Music: {q}", "query": q, "url": url})
        return t.FunctionResponse(id=fc.id, name=name, response={"status": "ok", "query": q, "url": url})

    if name == "capture_vision":
        vq = str(args.get("question", "")).strip() or "Describe clearly and accurately what is in front of the camera. If it is a device, object, or text, identify it specifically."
        print(f"[tool] capture_vision({vq!r}) -> {hydrogen.FAST_MODEL}")
        ev = asyncio.Event()
        state["vision_event"] = ev
        state["vision_jpeg"] = None
        await ws.send_json({"type": "model_state", "model": "hydrogen", "label": "HYDROGEN · VISION", "pulse": True})
        await ws.send_json({"type": "device_action", "action": "capture_vision", "label": "Capturing view…"})
        try:
            await asyncio.wait_for(ev.wait(), timeout=8.0)
            jpeg = state.get("vision_jpeg")
            if not jpeg:
                return t.FunctionResponse(id=fc.id, name=name, response={"status": "error", "note": "No image bytes received."})
            await ws.send_json({"type": "tool", "name": "Analyzing view (Hydrogen)", "query": vq[:40]})
            analysis = await asyncio.to_thread(hydrogen.analyze_vision, api_key, jpeg, vq)
            print(f"[vision:{hydrogen.FAST_MODEL}] {analysis[:140]}")
            thumb_b64 = base64.b64encode(jpeg).decode("ascii")
            fts.update_card_state("last_vision", {
                "question": vq[:120],
                "analysis": analysis[:400],
                "at": datetime.now(ZoneInfo(tz)).strftime("%H:%M"),
            })
            await ws.send_json({
                "type": "stage_card", "kind": "vision", "model": "hydrogen",
                "title": "Vision Capture", "subtitle": vq[:60], "body": analysis,
                "image": f"data:image/jpeg;base64,{thumb_b64}",
            })
            await ws.send_json({"type": "state_dirty", "area": "cards"})
            return t.FunctionResponse(id=fc.id, name=name, response={"status": "ok", "model": hydrogen.FAST_MODEL, "analysis": analysis})
        except asyncio.TimeoutError:
            return t.FunctionResponse(id=fc.id, name=name, response={"status": "timeout", "note": "Camera frame did not arrive in time."})
        except Exception as e:
            return t.FunctionResponse(id=fc.id, name=name, response={"status": "error", "error": str(e)})
        finally:
            await ws.send_json({"type": "model_state", "model": "live", "label": "LIVE", "pulse": False})

    if name == "deep_think":
        prompt = str(args.get("prompt", "")).strip()
        print(f"[tool] deep_think({prompt[:60]!r}) -> {neon.DEEP_MODEL}")
        await ws.send_json({"type": "model_state", "model": "neon", "label": "NEON · THINKING", "pulse": True})
        await ws.send_json({"type": "tool", "name": "Deep thinking (Neon)", "query": prompt[:40]})
        try:
            answer_txt = await asyncio.to_thread(neon.deep_think, api_key, prompt)
            await ws.send_json({
                "type": "stage_card", "kind": "deep_think", "model": "neon",
                "title": "Neon Deep Think", "subtitle": prompt[:60], "body": answer_txt,
            })
            payload = {"status": "ok", "model": neon.DEEP_MODEL, "answer": answer_txt}
        except Exception as e:
            payload = {"status": "error", "error": str(e)}
        finally:
            await ws.send_json({"type": "model_state", "model": "live", "label": "LIVE", "pulse": False})
        return t.FunctionResponse(id=fc.id, name=name, response=payload)

    if name == "create_drive_file":
        title = str(args.get("title", "charm_note")).strip() or "charm_note"
        instructions = str(args.get("instructions", "")).strip()
        folder = str(args.get("folder", "outputs")).strip() or "outputs"
        print(f"[tool] create_drive_file({folder}/{title!r}) -> {neon.DEEP_MODEL}")
        await ws.send_json({"type": "model_state", "model": "neon", "label": "NEON · WRITING", "pulse": True})
        await ws.send_json({"type": "tool", "name": "Writing to Drive (Neon)", "query": title[:36]})
        try:
            meta = await asyncio.to_thread(neon.create_drive_document, api_key, title, instructions, folder)
            state["logged"] = True
            await sync_fn(timeout=30.0)
            await ws.send_json({
                "type": "stage_card", "kind": "output", "model": "neon",
                "title": meta["title"], "subtitle": meta["drive_path"],
                "slug": meta["slug"], "body": meta["body"],
            })
            await ws.send_json({"type": "state_dirty", "area": "outputs"})
            payload = {
                "status": "ok", "model": neon.DEEP_MODEL,
                "drive_path": meta["drive_path"], "bytes": meta["bytes"],
            }
        except Exception as e:
            payload = {"status": "error", "error": str(e)}
        finally:
            await ws.send_json({"type": "model_state", "model": "live", "label": "LIVE", "pulse": False})
        return t.FunctionResponse(id=fc.id, name=name, response=payload)

    if name == "set_volume":
        pct = max(0, min(100, int(args.get("percent", 50))))
        print(f"[tool] set_volume({pct})")
        await ws.send_json({"type": "device_action", "action": "set_volume", "percent": pct, "label": f"Volume {pct}%"})
        return t.FunctionResponse(id=fc.id, name=name, response={"status": "ok", "percent": pct})

    return t.FunctionResponse(id=fc.id, name=name, response={"error": f"Unknown tool: {name}"})
'''

INDEX_HTML = '''<!doctype html>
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

    <!-- EPHEMERAL FROSTED-GLASS STAGE OVERLAY (Vision / Search / Workspace / Neon Doc) -->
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

    <!-- TIER 2 HARD CONFIRMATION OVERLAY (Approve / Cancel) -->
    <div class="confirm-overlay" id="confirmOverlay" hidden>
      <div class="confirm-sheet">
        <span class="confirm-badge" id="confirmBadge">TIER 2 · CONFIRM</span>
        <h2 class="confirm-title" id="confirmTitle">Confirm Action?</h2>
        <div class="confirm-sub" id="confirmSub"></div>
        <pre class="confirm-details" id="confirmDetails"></pre>
        <div class="confirm-actions">
          <button class="confirm-approve" id="confirmApprove" type="button">Approve</button>
          <button class="confirm-cancel" id="confirmCancel" type="button">Cancel</button>
        </div>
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

  <!-- ULTRA-CLEAN 2-TAB BOTTOM DOCK -->
  <nav class="nav nav-2" role="tablist">
    <button class="tab active" data-tab="talk" type="button">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/></svg>
      <span>TALK</span>
    </button>
    <button class="tab" data-tab="tasks" type="button">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 11 12 14 22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg>
      <span>TASKS</span>
    </button>
  </nav>
</div>
<script src="/web/app.js"></script>
</body>
</html>
'''

R1_CSS_APPEND = '''
/* v7.3 — 2-Tab Dock & Tier 2 Approve / Cancel Overlay */
.nav.nav-2{grid-template-columns:repeat(2,1fr);padding-left:28px;padding-right:28px;gap:14px}

.confirm-overlay{
  position:absolute;inset:8px 12px 10px;z-index:8;
  display:flex;flex-direction:column;justify-content:center;
}
.confirm-overlay[hidden]{display:none}
.confirm-sheet{
  display:flex;flex-direction:column;gap:8px;max-height:100%;
  padding:16px 15px 14px;border-radius:22px;
  background:rgba(9,13,24,0.94);
  backdrop-filter:blur(26px);-webkit-backdrop-filter:blur(26px);
  border:1.5px solid rgba(251,191,36,0.62);
  box-shadow:0 22px 60px rgba(0,0,0,0.82),0 0 28px rgba(251,191,36,0.18);
  animation:sheetIn .2s cubic-bezier(.22,1,.36,1);
}
.confirm-badge{
  align-self:flex-start;font-size:10px;font-weight:800;letter-spacing:.8px;text-transform:uppercase;
  padding:3px 9px;border-radius:999px;background:rgba(251,191,36,0.22);color:#fde68a;
}
.confirm-title{margin:0;font-size:18px;font-weight:800;letter-spacing:-0.2px}
.confirm-sub{font-size:12px;color:var(--muted)}
.confirm-details{
  margin:2px 0 4px;padding:10px 12px;border-radius:14px;
  background:rgba(15,23,42,0.75);border:1px solid var(--border);
  white-space:pre-wrap;word-break:break-word;
  font-family:inherit;font-size:14px;line-height:1.45;color:#f1f5f9;
  max-height:200px;overflow-y:auto;scrollbar-width:none;
}
.confirm-details::-webkit-scrollbar{display:none}
.confirm-actions{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:4px}
.confirm-actions button{
  padding:12px 10px;border-radius:14px;font-size:14.5px;font-weight:800;cursor:pointer;border:0;
}
.confirm-approve{background:var(--g-grad);color:#fff;box-shadow:0 6px 20px rgba(66,133,244,0.38)}
.confirm-cancel{background:rgba(30,41,59,0.85);color:#cbd5e1;border:1px solid var(--border)!important}
'''

APP_JS = '''/* Gemini Charm v7.3 — Full-Bleed Living Orb + Tier 2 Approve/Cancel + 2-Tab Dock */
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
const talk = $('#talk'), talkLabel = $('#talkLabel');

const TABS = ['talk', 'tasks'];
let ws = null, ctx = null, workletLoaded = false, stream = null, node = null, camStream = null;
let startAt = 0, held = false, phase = 'off', activeTab = 'talk', activeModel = 'live';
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

function switchTab(name) {
  if (!TABS.includes(name)) return;
  activeTab = name;
  app.dataset.tab = name;
  closeStageCard();
  r1FocusIdx = -1;
  $$('.tab').forEach(t => t.classList.toggle('active', t.dataset.tab === name));
  $$('.panel').forEach(p => p.classList.toggle('active', p.id === 'panel-' + name));
  if (name === 'tasks') loadTasks();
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
  held = false; clearTimeout(timer); clearTimeout(readyTimer); clearTimeout(fadeTimer);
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
      }
      if (m.type === 'model_state') setModelState(m.model, m.label, !!m.pulse);
      if (m.type === 'stage_card') openStageCard(m);
      if (m.type === 'confirm_action') showConfirmModal(m);
      if (m.type === 'confirm_dismiss') { confirmOverlay.hidden = true; pendingConfirmId = null; }
      if (m.type === 'state_dirty' && activeTab === 'tasks') loadTasks();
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

async function press() {
  if (!confirmOverlay.hidden) return;
  if (phase === 'off') { connect(); return; }
  if (phase !== 'ready' || !ws || ws.readyState !== 1) return;
  if (activeTab !== 'talk') switchTab('talk');
  clearTimeout(readyTimer); clearTimeout(fadeTimer);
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
  if (!confirmOverlay.hidden) return [confirmApprove, confirmCancel];
  if (!stageCard.hidden) return Array.from(stageCard.querySelectorAll('#stageClose, a[href]')).filter(el => el.offsetParent !== null);
  const panel = $(`#panel-${activeTab}`);
  const items = [
    ...(panel ? panel.querySelectorAll('button:not([hidden]):not(#talk), .task-item') : []),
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
  if (cur) { cur.click(); window.CharmNative?.haptic?.('confirm'); }
  else if (!stageCard.hidden) { closeStageCard(); window.CharmNative?.haptic?.('confirm'); }
};
window.charmWake = () => { if (!ws || ws.readyState > 1) connect(); };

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
    print(f"Installing Gemini Charm v7.3 (Tier 2 Approve/Cancel + Auto Dreams + 2-Tab UI) into {BASE} ...")
    for rel, content in (
        ("router/neon.py", NEON_PY),
        ("tools/registry.py", REGISTRY_PY),
        ("web/index.html", INDEX_HTML),
        ("web/app.js", APP_JS),
    ):
        target = BASE / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        print(f"  wrote {rel} ({len(content.encode('utf-8'))} B)")

    # Patch router/live.py to accept confirm_response frames from the R1
    live_p = BASE / "router" / "live.py"
    if live_p.exists():
        lt = live_p.read_text(encoding="utf-8")
        if "confirm_response" not in lt:
            old_blk = '                    if kind == "sleep":\n                        await ws.close()\n                        return'
            new_blk = (
                '                    if kind == "sleep":\n'
                '                        await ws.close()\n'
                '                        return\n'
                '                    if kind == "confirm_response":\n'
                '                        cid = str(event.get("id", ""))\n'
                '                        entry = state.get("confirmations", {}).get(cid)\n'
                '                        if entry:\n'
                '                            entry["approved"] = bool(event.get("approved", False))\n'
                '                            entry["event"].set()\n'
                '                        continue'
            )
            assert old_blk in lt, "Could not find sleep block in router/live.py"
            live_p.write_text(lt.replace(old_blk, new_blk, 1), encoding="utf-8")
            print("  patched router/live.py (handles confirm_response)")

    # Append v7.3 CSS rules to web/r1.css (idempotent)
    css_p = BASE / "web" / "r1.css"
    if css_p.exists():
        ct = css_p.read_text(encoding="utf-8")
        if ".confirm-overlay" not in ct:
            css_p.write_text(ct.rstrip() + "\n" + R1_CSS_APPEND, encoding="utf-8")
            print("  updated web/r1.css (2-tab dock + Tier 2 modal styles)")

    print("\nGemini Charm v7.3 installed! Ready to deploy to Cloud Run.")


if __name__ == "__main__":
    main()