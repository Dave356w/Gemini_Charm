import asyncio
from tools.agent_worker import dispatch_worker_job_async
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
                    "Save a quick scratchpad note, idea, or Charm-specific follow-up to HEARTBEAT.md "
                    "(use add_google_task for personal to-dos/reminders, and set_watch for live changing external status like flights or weather)."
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
                description=(
                    "Add a personal to-do or reminder to Google Tasks (default whenever the user says "
                    "'remind me to...', 'add ... to my list', or mentions a task/errand to do)."
                ),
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
                description=(
                    "Search and read recent emails from Gmail (supports 'is:unread', 'from:name', or keywords). "
                    "Use for casual checks like 'check my email', 'did X email me?', or finding confirmations/receipts."
                ),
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
                description="Search and play a video on YouTube on the Rabbit R1 (use when the user asks to watch or see a video; default to play_youtube_music for songs, artists, or albums).",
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
                description="Play a song, artist, album, or playlist on YouTube Music on the Rabbit R1 (default whenever the user says 'play [song/artist/album/music]').",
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
                description=(
                    "Delegate complex in-conversation reasoning, analysis, math, or architecture planning to gemini-4-neon. "
                    "Do NOT use for GitHub repos, shell/code tasks, or multi-step background research (use dispatch_agent_task), or saving Drive docs (use create_drive_file)."
                ),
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
                description=(
                    "Set the Rabbit R1 media speaker volume (0 to 100). For casual relative requests without a number, "
                    "pick a sensible target directly without asking (mute=0, quiet/low=20, normal/half=50, loud=80, max=100)."
                ),
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "percent": t.Schema(type=t.Type.INTEGER, description="Target volume percentage from 0 to 100."),
                    },
                    required=["percent"],
                ),
            ),
            t.FunctionDeclaration(
                name="dispatch_agent_task",
                description=(
                    "Run a multi-step background job via charm-worker (shell, git, GitHub repos/PRs/issues, web fetch, "
                    "and read-only Calendar/Tasks/Gmail). Returns immediately so voice audio does not stall and posts "
                    "the finished report to TASKS and Drive outputs/. Use whenever the user asks to check GitHub, "
                    "research across multiple sources, or says 'work on this in the background' / 'send me a report'. "
                    "Use mode='readonly' by default; mode='write' shows a Tier 2 Approve/Cancel card on R1."
                ),
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "goal": t.Schema(type=t.Type.STRING, description="Clear, self-contained task goal for the background worker."),
                        "mode": t.Schema(type=t.Type.STRING, description="'readonly' (default) or 'write' (Tier 2 gated)."),
                        "repo_hint": t.Schema(type=t.Type.STRING, description="Optional GitHub repo hint like 'Dave356w/Gemini_Charm'."),
                    },
                    required=["goal"],
                ),
            ),
            t.FunctionDeclaration(
                name="set_watch",
                description=(
                    "Monitor live, changing external info in the background (flights, weather, scores, schedules, events) "
                    "and alert the R1 only when status changes. Use whenever the user says 'keep an eye on', 'watch', "
                    "'monitor', 'track [flight/game/weather]', or 'let me know if ... changes'."
                ),
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "title": t.Schema(type=t.Type.STRING, description="Short watch name, e.g. 'Flight AA 2834'."),
                        "query": t.Schema(type=t.Type.STRING, description="Exact live search query to monitor, e.g. 'American Airlines flight AA 2834 DFW to SJC status Dec 18 2026'."),
                    },
                    required=["title", "query"],
                ),
            ),
            t.FunctionDeclaration(
                name="list_watches",
                description=(
                    "List currently active proactive watches and their latest status summary. "
                    "Use when the user asks 'what are you watching?', checks active alerts, or before clearing a vaguely named watch."
                ),
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "active_only": t.Schema(type=t.Type.BOOLEAN, description="Only return active watches (default true)."),
                    },
                ),
            ),
            t.FunctionDeclaration(
                name="clear_watch",
                description=(
                    "Stop/deactivate an active watch by title or id, or pass 'all' to clear every watch "
                    "(use when the user says 'stop watching', 'cancel that alert', or 'turn off notifications for...')."
                ),
                parameters=t.Schema(
                    type=t.Type.OBJECT,
                    properties={
                        "target": t.Schema(type=t.Type.STRING, description="Watch title/id to stop, or 'all'."),
                    },
                    required=["target"],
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
        ok = bool(confs.get(cid, {}).get("approved", False))
        try:
            fts.record_approval(cid, badge, title, subtitle, details, "approved" if ok else "denied")
        except Exception as e:
            print("approval log error:", e)
        return ok
    except asyncio.TimeoutError:
        await ws.send_json({"type": "confirm_dismiss", "id": cid})
        try:
            fts.record_approval(cid, badge, title, subtitle, details, "timeout")
        except Exception as e:
            print("approval log error:", e)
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
            msg_ok = await asyncio.to_thread(fts.add_heartbeat_item, item, cat, tz)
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
                lines = [f"• {e['title']}\n  {e['start']}" + (f" · {e['location']}" if e.get("location") else "") for e in events]
                await ws.send_json({
                    "type": "stage_card", "kind": "search", "model": "live",
                    "title": f"Calendar (Next {days}d)", "body": "\n\n".join(lines),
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
        details = f"Event: {title}\nStart: {start_iso}\nDuration: {mins} min"
        if loc:
            details += f"\nLocation: {loc}"
        if desc:
            details += f"\nNotes: {desc}"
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
                    "title": "Event Added", "body": f"{res.get('title')}\n{res.get('start')} – {res.get('end')}",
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
                    "title": "Google Tasks", "body": "\n".join(lines),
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
                ws, state, "Complete Google Task?", "Google Tasks · Tier 2", f"Mark as completed:\n• {title}", badge="TIER 2 · TASKS"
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
                lines = [f"• {m['subject']}\n  {m['from']} · {m['date']}" for m in msgs]
                await ws.send_json({
                    "type": "stage_card", "kind": "search", "model": "live",
                    "title": f"Gmail: {q}", "body": "\n\n".join(lines),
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
        details = f"To: {to}\nSubject: {subject}\n\n{body}"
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
                    "title": "Gmail Draft Saved", "subtitle": f"To: {to}", "body": f"Subject: {subject}\n\n{body}",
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
            meta = await asyncio.to_thread(neon.create_drive_document, api_key, title, instructions, folder, tz)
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

    if name == "dispatch_agent_task":
        goal = str(args.get("goal") or "").strip()
        mode = str(args.get("mode") or "readonly").strip().lower()
        if mode not in {"readonly", "write"}:
            mode = "readonly"
        repo_hint = str(args.get("repo_hint") or "").strip()
        print(f"[tool] dispatch_agent_task(mode={mode!r}, repo={repo_hint!r}, goal={goal[:60]!r})")
        if not goal:
            return t.FunctionResponse(id=fc.id, name=name, response={"ok": False, "message": "No goal given."})
        if mode != "readonly":
            approved = await _request_tier2_approval(
                ws,
                state,
                title=f"Worker ({mode})",
                subtitle=repo_hint or "Background Agent",
                details=goal[:220],
                badge="TIER 2 · WORKER",
            )
            if not approved:
                return t.FunctionResponse(
                    id=fc.id,
                    name=name,
                    response={"ok": False, "cancelled": True, "message": "Cancelled by user on R1."},
                )
        await ws.send_json({"type": "tool", "name": "Dispatching worker", "query": goal[:36]})
        res = await dispatch_worker_job_async(goal=goal, mode=mode, repo_hint=repo_hint)
        if res.get("ok"):
            try:
                fts.record_job_dispatched(res.get("task_id", ""), goal, mode, repo_hint, res.get("execution", ""))
            except Exception as e:
                print("job dispatch log error:", e)
        return t.FunctionResponse(id=fc.id, name=name, response=res)

    if name == "set_watch":
        title = str(args.get("title") or "").strip()
        query = str(args.get("query") or title).strip()
        if not title:
            return t.FunctionResponse(id=fc.id, name=name, response={"error": "Watch title is required"})
        print(f"[tool] set_watch({title!r}, {query!r})")
        await ws.send_json({"type": "tool", "name": "Setting watch", "query": title[:36]})
        w = await asyncio.to_thread(fts.upsert_watch, title, query)
        try:
            await ws.send_json({"type": "state_dirty", "area": "watches"})
        except Exception:
            pass
        try:
            from storage import drive_sync
            asyncio.create_task(drive_sync.sync_drive_now())
        except Exception:
            pass
        return t.FunctionResponse(id=fc.id, name=name, response={"ok": True, "watch": w})

    if name == "list_watches":
        active_only = bool(args.get("active_only", True))
        print(f"[tool] list_watches(active_only={active_only})")
        watches = await asyncio.to_thread(fts.list_watches, active_only)
        return t.FunctionResponse(id=fc.id, name=name, response={"ok": True, "watches": watches})

    if name == "clear_watch":
        target = str(args.get("target") or "").strip()
        print(f"[tool] clear_watch({target!r})")
        n = await asyncio.to_thread(fts.clear_watch, target)
        if n:
            try:
                await ws.send_json({"type": "state_dirty", "area": "watches"})
            except Exception:
                pass
            try:
                from storage import drive_sync
                asyncio.create_task(drive_sync.sync_drive_now())
            except Exception:
                pass
        return t.FunctionResponse(id=fc.id, name=name, response={"ok": True, "cleared": n})

    return t.FunctionResponse(id=fc.id, name=name, response={"error": f"Unknown tool: {name}"})
