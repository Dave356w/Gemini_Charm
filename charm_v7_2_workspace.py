#!/usr/bin/env python3
"""
Gemini Charm v7.2 Installer — Google Workspace Voice Integration + Auto Device Timezone
- Adds tools/workspace.py (Apps Script bridge for Calendar, Tasks, Gmail)
- Wires 7 Workspace tools + R1 frosted-glass Stage Cards into tools/registry.py
- Auto-detects the Rabbit R1's live IANA timezone via WebSocket (?tz=...) with
  America/Los_Angeles (PST/PDT) as default fallback when offline/unset.
Run from ~/charm:  python3 charm_v7_2_workspace.py
"""
from pathlib import Path

BASE = Path.cwd()
if BASE.name != "charm" and (Path.home() / "charm").is_dir():
    BASE = Path.home() / "charm"

WORKSPACE_PY = '''import json
import os
import urllib.error
import urllib.request


def call_bridge(action: str, timeout: float = 15.0, **params) -> dict:
    url = (os.getenv("WORKSPACE_BRIDGE_URL") or "").strip()
    secret = (os.getenv("WORKSPACE_BRIDGE_SECRET") or "").strip()
    if not url or not secret:
        return {"error": "Workspace bridge not configured (missing WORKSPACE_BRIDGE_URL or WORKSPACE_BRIDGE_SECRET)."}

    payload = {"secret": secret, "action": action, **params}
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace").strip()
            return json.loads(raw) if raw else {"error": "Empty response from Workspace bridge"}
    except urllib.error.HTTPError as e:
        return {"error": f"HTTP {e.code}: {e.reason}"}
    except Exception as e:
        return {"error": str(e)}
'''

REGISTRY_PY = '''import asyncio
import base64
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
                description="Create a new event on the user's primary Google Calendar.",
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
                description="Mark an existing Google Task as completed by matching its title.",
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
                description="Save a new email draft in the user's Gmail Drafts folder (does not send automatically).",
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
        print(f"[tool] create_calendar_event({title!r}, {start_iso!r}, tz={tz})")
        await ws.send_json({"type": "model_state", "model": "hydrogen", "label": "CALENDAR", "pulse": True})
        await ws.send_json({"type": "tool", "name": "Adding event", "query": title[:36]})
        try:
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
        print(f"[tool] complete_google_task({title!r})")
        await ws.send_json({"type": "model_state", "model": "hydrogen", "label": "TASKS", "pulse": True})
        await ws.send_json({"type": "tool", "name": "Completing task", "query": title[:36]})
        try:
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
        print(f"[tool] draft_gmail(to={to!r}, subject={subject!r})")
        await ws.send_json({"type": "model_state", "model": "neon", "label": "GMAIL DRAFT", "pulse": True})
        await ws.send_json({"type": "tool", "name": "Saving Gmail draft", "query": subject[:36]})
        try:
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

LIVE_PY = '''import asyncio
import base64
import json
import os
from array import array
from contextlib import AsyncExitStack
from datetime import datetime
from zoneinfo import ZoneInfo

from google.genai import types as t

from storage import fts
from storage.paths import ROOT
from tools.registry import MEMORY_TOOLS, dispatch_tool_call

LIVE_MODEL = os.getenv("LIVE_MODEL", "gemini-4-live")
DEFAULT_TZ = os.getenv("CHARM_DEFAULT_TZ", "America/Los_Angeles")
LIMIT = 32000 * 60


def _resolve_tz(tz_name: str | None) -> str:
    cand = (tz_name or "").strip() or DEFAULT_TZ
    try:
        ZoneInfo(cand)
        return cand
    except Exception:
        return DEFAULT_TZ


def build_live_config(handle, tz_name: str = DEFAULT_TZ):
    tz = _resolve_tz(tz_name)
    base_soul = (ROOT / "SOUL.md").read_text(encoding="utf-8") if (ROOT / "SOUL.md").exists() else ""
    now_local = datetime.now(ZoneInfo(tz))
    time_anchor = (
        f"Current local date and time on the user's device: {now_local.strftime('%A, %B %d, %Y at %I:%M %p %Z')} "
        f"(ISO: {now_local.isoformat(timespec='minutes')}, timezone: {tz}). "
        f"Use this exact local date, time, and timezone offset when reading or creating Google Calendar events and Google Tasks."
    )
    sys_prompt = time_anchor + "\\n\\n" + fts.build_system_instruction(base_soul)
    return t.LiveConnectConfig(
        response_modalities=["AUDIO"],
        tools=MEMORY_TOOLS,
        system_instruction=sys_prompt,
        realtime_input_config={"automatic_activity_detection": {"disabled": True}},
        session_resumption={"handle": handle},
        context_window_compression={
            "trigger_tokens": 16000,
            "sliding_window": {"target_tokens": 6000},
        },
        input_audio_transcription={},
        output_audio_transcription={},
    )


def echo(pcm: bytes) -> bytes:
    samples = array("h", pcm)
    result = array("h")
    for i in range(0, len(samples) - 1, 2):
        a, b = samples[i:i + 2]
        result.extend((a, (a + b) // 2, b))
    return result.tobytes()


async def receive_turn(ws, session, state: dict, api_key: str, sync_fn):
    heard = False
    chunks = {"you": [], "charm": []}
    async for msg in session.receive():
        update = msg.session_resumption_update
        if update and update.resumable and update.new_handle:
            state["handle"] = update.new_handle
        if msg.go_away:
            state["renew"] = True
            if state["phase"] == "idle":
                return
        if msg.tool_call and msg.tool_call.function_calls:
            responses = []
            for fc in msg.tool_call.function_calls:
                resp = await dispatch_tool_call(fc, ws, state, api_key, sync_fn)
                responses.append(resp)
            if responses:
                await session.send_tool_response(function_responses=responses)
            continue
        content = msg.server_content
        if not content:
            continue
        if msg.data:
            heard = True
            await ws.send_bytes(msg.data)
        for role, transcript in (
            ("you", content.input_transcription),
            ("charm", content.output_transcription),
        ):
            if transcript and transcript.text:
                chunks[role].append(transcript.text)
                await ws.send_json({"type": role, "text": transcript.text})
        if content.turn_complete:
            for role, label in (("you", "User"), ("charm", "Charm")):
                text = "".join(chunks[role]).strip()
                chunks[role].clear()
                if text:
                    try:
                        path = await asyncio.to_thread(fts.log_turn, label, text)
                        state["logged"] = True
                        print(f"[memory] logged {label} -> {path.name}")
                    except Exception as e:
                        print("Memory log error:", e)
            if not heard:
                await ws.send_json({"type": "empty_turn"})
            state["phase"] = "idle"
            await ws.send_json({"type": "done"})
            return
    raise RuntimeError("Live stream closed")


async def bridge(ws, live, api_key: str, sync_fn, tz_name: str = DEFAULT_TZ):
    tz = _resolve_tz(tz_name)
    state = {"phase": "idle", "handle": None, "renew": True, "tz": tz}
    pending = asyncio.create_task(ws.receive())
    listener = None
    recording = bytearray()
    try:
        while True:
            async with AsyncExitStack() as stack:
                if live:
                    session = await stack.enter_async_context(
                        live.connect(model=LIVE_MODEL, config=build_live_config(state["handle"], tz))
                    )
                    state["renew"] = False
                await ws.send_json({"type": "ready", "mode": LIVE_MODEL if live else "Loopback", "tz": tz})
                await ws.send_json({"type": "model_state", "model": "live", "label": "LIVE", "pulse": False})
                while True:
                    if live and listener is None:
                        listener = asyncio.create_task(receive_turn(ws, session, state, api_key, sync_fn))
                    tasks = {pending, listener} if listener else {pending}
                    done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                    if listener in done:
                        try:
                            listener.result()
                        except Exception as exc:
                            if "1008" in str(exc) or "inactivity" in str(exc).lower():
                                print("[live] idle session expired; renewing cleanly")
                                state["renew"] = True
                                state["phase"] = "idle"
                            else:
                                raise
                        listener = None
                        if state["renew"]:
                            break
                    if pending not in done:
                        continue
                    frame = pending.result()
                    if frame["type"] == "websocket.disconnect":
                        return
                    pending = asyncio.create_task(ws.receive())
                    phase = state["phase"]
                    data = frame.get("bytes")
                    if data is not None:
                        if phase != "talk" or len(data) % 2 or len(recording) + len(data) > LIMIT:
                            raise ValueError
                        recording.extend(data)
                        if live:
                            await session.send_realtime_input(
                                audio=t.Blob(data=data, mime_type="audio/pcm;rate=16000")
                            )
                        continue
                    event = json.loads(frame["text"])
                    kind = event["type"]
                    if kind == "sleep":
                        await ws.close()
                        return
                    if kind == "activityStart" and phase == "idle":
                        state["phase"] = "talk"
                        recording.clear()
                        if live:
                            await session.send_realtime_input(activity_start=t.ActivityStart())
                    elif kind == "vision_jpeg" and phase in ("talk", "waiting", "idle") and live:
                        jpeg = base64.b64decode(event["data"], validate=True)
                        if not jpeg.startswith(b"\\xff\\xd8") or len(jpeg) > 1000000:
                            raise ValueError
                        ev = state.get("vision_event")
                        if ev and not ev.is_set():
                            print(f"[vision] captured {len(jpeg)}B jpeg for Hydrogen")
                            state["vision_jpeg"] = jpeg
                            ev.set()
                        else:
                            print(f"[vision] forwarding {len(jpeg)}B jpeg to live session")
                            await session.send_realtime_input(video=t.Blob(data=jpeg, mime_type="image/jpeg"))
                    elif kind == "activityEnd" and phase == "talk":
                        state["phase"] = "waiting"
                        if live:
                            await session.send_realtime_input(activity_end=t.ActivityEnd())
                        else:
                            audio = echo(recording)
                            if audio:
                                await ws.send_bytes(audio)
                            else:
                                await ws.send_json({"type": "empty_turn"})
                            state["phase"] = "idle"
                            await ws.send_json({"type": "done"})
                    else:
                        raise ValueError
    finally:
        tasks = [task for task in (pending, listener) if task]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if state.get("logged"):
            await sync_fn()
'''


def main() -> None:
    print(f"Installing Gemini Charm v7.2 Workspace Bridge + Auto-TZ into {BASE} ...")
    for rel, content in (
        ("tools/workspace.py", WORKSPACE_PY),
        ("tools/registry.py", REGISTRY_PY),
        ("router/live.py", LIVE_PY),
    ):
        target = BASE / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        print(f"  wrote {rel} ({len(content.encode('utf-8'))} B)")

    # Patch server.py to forward ?tz=... query param to live_router.bridge
    srv = BASE / "server.py"
    if srv.exists():
        st = srv.read_text(encoding="utf-8")
        if "tz_name=" not in st:
            st = st.replace(
                "await ws.accept(subprotocol=\"charm\" if browser else None)\n    try:",
                "await ws.accept(subprotocol=\"charm\" if browser else None)\n    client_tz = ws.query_params.get(\"tz\", \"America/Los_Angeles\")\n    try:",
                1,
            )
            st = st.replace(
                "await live_router.bridge(ws, client.live, KEY, drive_sync.sync_drive_now)",
                "await live_router.bridge(ws, client.live, KEY, drive_sync.sync_drive_now, tz_name=client_tz)",
                1,
            )
            st = st.replace(
                "await live_router.bridge(ws, None, KEY, drive_sync.sync_drive_now)",
                "await live_router.bridge(ws, None, KEY, drive_sync.sync_drive_now, tz_name=client_tz)",
                1,
            )
            srv.write_text(st, encoding="utf-8")
            print("  patched server.py (forwards device ?tz=...)")

    # Patch web/app.js to send the R1's live IANA timezone on WebSocket connect
    app_js = BASE / "web" / "app.js"
    if app_js.exists():
        jt = app_js.read_text(encoding="utf-8")
        old_ws = "const socket = new WebSocket(`${proto}//${location.host}/ws`, protocols);"
        new_ws = "const devTz = encodeURIComponent(Intl.DateTimeFormat().resolvedOptions().timeZone || 'America/Los_Angeles');\n    const socket = new WebSocket(`${proto}//${location.host}/ws?tz=${devTz}`, protocols);"
        if old_ws in jt:
            app_js.write_text(jt.replace(old_ws, new_ws, 1), encoding="utf-8")
            print("  patched web/app.js (sends device timezone automatically)")

    print("\nGemini Charm v7.2 installed! Ready to store secrets and deploy.")


if __name__ == "__main__":
    main()