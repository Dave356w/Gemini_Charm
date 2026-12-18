import asyncio
import hashlib
import hmac
import io
import os
import re
import secrets
import sys
import wave
from datetime import datetime
from zoneinfo import ZoneInfo

import json
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from google import genai

from router import hydrogen, live as live_router
from storage import drive_sync, fts
from storage.paths import DEFAULT_TZ, ROOT, WS, ensure_workspace, resolve_tz

TOKEN = os.getenv("CHARM_TOKEN") or secrets.token_urlsafe(24)
KEY = (os.getenv("GEMINI_API_KEY") or "").strip()
LIMIT = 32000 * 60

ensure_workspace()
app = FastAPI(title="Gemini Charm v7.4")
_ACTIVE_WS: set[WebSocket] = set()


async def _broadcast_ws(msg: dict) -> None:
    dead = []
    for client_ws in list(_ACTIVE_WS):
        try:
            await client_ws.send_json(msg)
        except Exception:
            dead.append(client_ws)
    for client_ws in dead:
        _ACTIVE_WS.discard(client_ws)


def _require_bearer(req: Request, expected: str) -> None:
    auth = req.headers.get("authorization", "")
    if not auth.startswith("Bearer ") or not hmac.compare_digest(auth[7:].strip().encode(), expected.encode()):
        raise HTTPException(401, "Unauthorized")


def _authorized_ws(ws: WebSocket) -> bool:
    return hmac.compare_digest(
        ws.headers.get("authorization", "").encode(),
        f"Bearer {TOKEN}".encode(),
    )


@app.get("/")
def home():
    return FileResponse(ROOT / "web" / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/web/{filename}")
def web_asset(filename: str):
    safe = re.sub(r"[^a-zA-Z0-9._-]", "", filename)
    target = ROOT / "web" / safe
    if not target.exists() or not target.is_file():
        raise HTTPException(404)
    return FileResponse(target, headers={"Cache-Control": "no-store"})


@app.get("/mic.js")
def mic():
    return FileResponse(ROOT / "mic.js")


@app.get("/manifest.json")
def manifest():
    return {
        "name": "Gemini Charm",
        "short_name": "Charm",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#06080f",
        "theme_color": "#06080f",
    }


@app.get("/inbox")
def inbox(request: Request):
    _require_bearer(request, TOKEN)
    path = ROOT / "inbox.md"
    raw = path.read_text(encoding="utf-8") if path.exists() else ""
    return {"cards": [part.strip() for part in raw.split("\n---\n") if part.strip()]}


@app.post("/capture")
async def capture(request: Request):
    _require_bearer(request, TOKEN)
    if not KEY:
        raise HTTPException(503, "Gemini key missing")
    pcm = bytearray()
    async for chunk in request.stream():
        pcm.extend(chunk)
        if len(pcm) > LIMIT:
            raise HTTPException(413)
    if not pcm or len(pcm) % 2:
        raise HTTPException(400)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", ""))
        out.writeframes(pcm)
    try:
        text = await hydrogen.transcribe_wav(KEY, buf.getvalue())
        return {"text": text}
    except Exception:
        raise HTTPException(502, "Check capture model and credentials") from None


@app.get("/api/state")
def api_state(req: Request):
    _require_bearer(req, TOKEN)
    tasks = fts.list_heartbeat_items()
    open_tasks = [it for it in tasks if not it["done"]]
    dreams = fts.list_pending_dreams()
    outputs = fts.list_outputs(limit=6)
    cards = fts.load_cards_state()
    return {
        "open_tasks": len(open_tasks),
        "total_tasks": len(tasks),
        "pending_dreams": len(dreams),
        "outputs_count": len(outputs),
        "latest_output": outputs[0] if outputs else cards.get("last_output"),
        "last_vision": cards.get("last_vision"),
        "last_search": cards.get("last_search"),
    }


@app.get("/api/heartbeat")
def api_heartbeat(req: Request):
    _require_bearer(req, TOKEN)
    return {"items": fts.list_heartbeat_items()}


@app.post("/api/heartbeat/toggle")
async def api_heartbeat_toggle(req: Request):
    _require_bearer(req, TOKEN)
    body = await req.json()
    ok = fts.toggle_heartbeat_item(int(body.get("line", 0)))
    if not ok:
        raise HTTPException(404, "Task not found")
    await drive_sync.sync_drive_now()
    return {"status": "ok"}


@app.get("/api/dreams/pending")
def api_dreams_pending(req: Request):
    _require_bearer(req, TOKEN)
    return {"proposals": fts.list_pending_dreams()}


@app.post("/api/dreams/approve")
async def api_dreams_approve(req: Request):
    _require_bearer(req, TOKEN)
    body = await req.json()
    rel_file = str(body.get("file", ""))
    text = str(body.get("text", "")).strip()
    approve = bool(body.get("approve", False))
    ok = fts.approve_dream_item(rel_file, text, approve)
    if not ok:
        raise HTTPException(404, "Proposal not found")
    await drive_sync.sync_drive_now()
    return {"status": "ok", "approved": approve}


@app.get("/api/outputs")
def api_outputs(req: Request):
    _require_bearer(req, TOKEN)
    return {"outputs": fts.list_outputs(limit=20)}


@app.get("/api/outputs/{slug}")
def api_output_detail(slug: str, req: Request):
    _require_bearer(req, TOKEN)
    doc = fts.read_output(slug)
    if not doc:
        raise HTTPException(404, "Output not found")
    return doc


@app.get("/api/memory")
def api_memory(req: Request):
    _require_bearer(req, TOKEN)
    facts_p = WS / "memory" / "facts.md"
    legacy_p = WS / "MEMORY.md"
    chunks = []
    if facts_p.exists():
        chunks.append(facts_p.read_text(encoding="utf-8").strip())
    if legacy_p.exists():
        txt = legacy_p.read_text(encoding="utf-8").strip()
        if txt and txt not in chunks:
            chunks.append(txt)
    today = fts._today_str(req.query_params.get("tz"))
    daily_p = WS / "daily" / f"{today}.md"
    daily = daily_p.read_text(encoding="utf-8")[-4000:] if daily_p.exists() else ""
    return {"memory": "\n\n".join(chunks), "daily": daily}


@app.get("/api/watches")
def api_watches(req: Request):
    _require_bearer(req, TOKEN)
    return {"watches": fts.list_watches(active_only=False)}


@app.post("/api/watches/clear")
async def api_watches_clear(req: Request, background_tasks: BackgroundTasks):
    _require_bearer(req, TOKEN)
    data = await req.json()
    target = str(data.get("id") or data.get("target") or "").strip()
    n = await asyncio.to_thread(fts.clear_watch, target)
    if n:
        await _broadcast_ws({"type": "state_dirty", "area": "watches"})
        background_tasks.add_task(drive_sync.sync_drive_now)
    return {"ok": True, "cleared": n}


def _check_watch_sync(api_key: str, title: str, query: str) -> tuple[str, str]:
    from google.genai import types as gt
    fast_model = os.getenv("CHARM_FAST_MODEL", "gemini-4-hydrogen")
    client = genai.Client(api_key=api_key)
    prompt = (
        f"Check live status for: {title} ({query}).\n"
        "Return ONLY valid JSON with two keys:\n"
        '  "fingerprint_key": a short uppercase canonical state token ignoring timestamps/wording jitter '
        '(e.g. "AA2834|ON_TIME|12:12PM|GATE_C14" or "DELAYED|1:05PM"),\n'
        '  "summary": a crisp 1-2 sentence factual status update.'
    )
    resp = client.models.generate_content(
        model=fast_model,
        contents=prompt,
        config=gt.GenerateContentConfig(
            tools=[gt.Tool(google_search=gt.GoogleSearch())],
            temperature=0.0,
        ),
    )
    raw = (resp.text or "").strip()
    stripped = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I | re.S).strip()
    dec = json.JSONDecoder()
    for candidate in (stripped, raw):
        idx = candidate.find("{")
        while idx != -1:
            try:
                obj, _ = dec.raw_decode(candidate, idx)
                if isinstance(obj, dict):
                    fp_key = str(obj.get("fingerprint_key") or "").strip().upper()
                    summary = str(obj.get("summary") or "").strip()
                    if fp_key and summary:
                        return hashlib.sha256(fp_key.encode()).hexdigest()[:16], summary
            except Exception:
                pass
            idx = candidate.find("{", idx + 1)
    clean = re.sub(r"\s+", " ", raw).strip()[:280]
    return hashlib.sha256(clean.lower().encode()).hexdigest()[:16], clean


@app.post("/cron/watch")
async def cron_watch(req: Request, background_tasks: BackgroundTasks):
    cron_secret = (os.getenv("CRON_SECRET") or "").strip()
    if not cron_secret:
        raise HTTPException(503, "CRON_SECRET not configured")
    _require_bearer(req, cron_secret)
    if not KEY:
        raise HTTPException(503, "Gemini key missing")

    watches = fts.list_watches(active_only=True)
    alerts = 0
    results = []
    for w in watches:
        try:
            fp, summary = await asyncio.to_thread(_check_watch_sync, KEY, w["title"], w["query"])
        except Exception as e:
            results.append({"id": w["id"], "error": str(e)})
            continue
        is_first = not bool(w["last_fingerprint"])
        changed = bool(fp and fp != w["last_fingerprint"])
        fts.update_watch_check(w["id"], fp, summary)
        if changed:
            alerts += 1
            try:
                fts.add_heartbeat_item(f"[WATCH] {w['title']}: {summary[:160]}", "Watch", DEFAULT_TZ)
            except Exception as e:
                print("watch heartbeat error:", e)
            await _broadcast_ws({
                "type": "stage_card",
                "kind": "search",
                "model": "hydrogen",
                "title": f"Watch · {w['title']}",
                "subtitle": "Initial status" if is_first else "Status changed",
                "body": summary,
            })
            await _broadcast_ws({"type": "state_dirty", "area": "heartbeat"})
            await _broadcast_ws({"type": "state_dirty", "area": "watches"})
        results.append({"id": w["id"], "changed": changed})
    if alerts:
        background_tasks.add_task(drive_sync.sync_drive_now)
    return {"checked": len(watches), "alerts": alerts, "results": results}


@app.post("/cron/dream")
async def cron_dream(req: Request):
    cron_secret = (os.getenv("CRON_SECRET") or "").strip()
    if not cron_secret:
        raise HTTPException(503, "CRON_SECRET not configured")
    _require_bearer(req, cron_secret)
    tz = resolve_tz(req.query_params.get("tz") or DEFAULT_TZ)
    today = datetime.now(ZoneInfo(tz)).strftime("%Y-%m-%d")
    dreams_dir = WS / "dreams"
    dreams_dir.mkdir(parents=True, exist_ok=True)
    marker = dreams_dir / f".done-{today}"
    if marker.exists():
        return {"status": "already_ran", "date": today, "tz": tz}
    proc = await asyncio.create_subprocess_exec(
        sys.executable, str(ROOT / "dream_runner.py"), "--date", today, "--tz", tz
    )
    code = await proc.wait()
    if code != 0:
        raise HTTPException(500, f"dream_runner exited with {code}")
    marker.write_text(datetime.now(ZoneInfo(tz)).isoformat() + "\n", encoding="utf-8")
    await drive_sync.sync_drive_now(timeout=60.0)
    return {"status": "ok", "date": today}


@app.get("/api/jobs")
def api_jobs(req: Request):
    _require_bearer(req, TOKEN)
    return {"jobs": fts.list_recent_jobs(limit=25)}


@app.get("/api/approvals")
def api_approvals(req: Request):
    _require_bearer(req, TOKEN)
    return {"approvals": fts.list_recent_approvals(limit=30)}


_WORKER_DEDUPE = None


def _get_worker_dedupe():
    global _WORKER_DEDUPE
    if _WORKER_DEDUPE is None:
        from tools.worker_dedupe import DedupeStore
        _WORKER_DEDUPE = DedupeStore(WS.parent / "worker_dedupe.json")
    return _WORKER_DEDUPE


@app.post("/api/worker/complete")
async def worker_complete(req: Request, background_tasks: BackgroundTasks):
    if not (os.getenv("CHARM_TOKEN") or "").strip():
        raise HTTPException(503, "CHARM_TOKEN not configured")
    _require_bearer(req, TOKEN)
    data = await req.json()
    task_id = re.sub(r"[^A-Za-z0-9_-]+", "-", str(data.get("task_id", "task")))[:64] or "task"
    title = str(data.get("title", task_id)).strip()[:200] or task_id
    summary = str(data.get("summary", "")).strip()[:500]
    markdown = str(data.get("markdown", ""))[:200_000]
    status = str(data.get("status", "done")).strip()[:32] or "done"
    email_derived = bool(data.get("email_derived", False))

    from tools.worker_dedupe import delivery_key
    verdict = _get_worker_dedupe().check_and_record(
        delivery_key(data), summary, status=status
    )
    if verdict.replay:
        return {"ok": True, "deduped": "replay"}

    now_local = datetime.now(ZoneInfo(DEFAULT_TZ))
    created = now_local.isoformat()
    stamp = now_local.strftime("%Y%m%d-%H%M%S")
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "report"
    out_dir = WS / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{stamp}-{slug}-{task_id}.md"
    out_path.write_text(
        f"---\ntitle: {json.dumps(title)}\ncreated: {created}\nstatus: {json.dumps(status)}\n"
        f"task_id: {json.dumps(task_id)}\nemail_derived: {json.dumps(email_derived)}\n"
        f"summary: {json.dumps(summary)}\n---\n\n{markdown}\n",
        encoding="utf-8",
    )

    try:
        fts.record_job_completed(task_id, status, title, summary, out_path.name, email_derived)
    except Exception as e:
        print("worker job db log error:", e)

    try:
        fts.add_heartbeat_item(f"[{status.upper()}] {title} — {summary[:140]} (outputs/{out_path.name})", "Worker", DEFAULT_TZ)
    except Exception as e:
        print("worker heartbeat append error:", e)

    if verdict.push:
        await _broadcast_ws({
            "type": "stage_card",
            "kind": "output",
            "model": "neon",
            "title": title,
            "subtitle": f"outputs/{out_path.name}",
            "slug": out_path.stem,
            "body": summary or markdown[:600],
        })
    await _broadcast_ws({"type": "state_dirty", "area": "outputs"})
    await _broadcast_ws({"type": "state_dirty", "area": "heartbeat"})
    background_tasks.add_task(drive_sync.sync_drive_now)
    resp = {"ok": True, "file": out_path.name, "pushed": verdict.push}
    if verdict.repeat_content:
        resp["deduped"] = "repeat_content"
    return resp


@app.websocket("/ws")
async def socket(ws: WebSocket):
    protocols = ws.scope["subprotocols"]
    browser = "charm" in protocols and any(
        hmac.compare_digest(p.encode(), ("bearer." + TOKEN).encode()) for p in protocols
    )
    if not browser and not _authorized_ws(ws):
        return await ws.close(code=1008)
    await ws.accept(subprotocol="charm" if browser else None)
    _ACTIVE_WS.add(ws)
    client_tz = resolve_tz(ws.query_params.get("tz") or DEFAULT_TZ)
    try:
        if KEY:
            async with genai.Client(api_key=KEY, http_options={"api_version": "v1beta"}).aio as client:
                await live_router.bridge(ws, client.live, KEY, drive_sync.sync_drive_now, tz_name=client_tz)
        else:
            await live_router.bridge(ws, None, KEY, drive_sync.sync_drive_now, tz_name=client_tz)
    except WebSocketDisconnect:
        pass
    except (ValueError, KeyError):
        await ws.close(code=1008, reason="Invalid frame or recording over 60 seconds")
    except Exception as error:
        safe_msg = re.sub(r"([?&]key=)[^&\s'\x22]+", r"\1REDACTED", str(getattr(error, "message", "") or error))
        print("Relay error:", type(error).__name__, getattr(error, "code", ""), getattr(error, "status", ""), safe_msg)
        await ws.close(code=1011, reason="Check Gemini key, model and network")
    finally:
        _ACTIVE_WS.discard(ws)


if __name__ == "__main__":
    import uvicorn
    print("Relay token for localhost only:", TOKEN, flush=True)
    uvicorn.run(app, host="127.0.0.1", port=8000, ws_max_size=1500000)
