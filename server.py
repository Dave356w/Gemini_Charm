import asyncio
import hmac
import io
import os
import re
import secrets
import sys
import wave
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from google import genai

from router import hydrogen, live as live_router
from storage import drive_sync, fts
from storage.paths import DEFAULT_TZ, ROOT, WS, ensure_workspace, resolve_tz

TOKEN = os.getenv("CHARM_TOKEN") or secrets.token_urlsafe(24)
KEY = (os.getenv("GEMINI_API_KEY") or "").strip()
LIMIT = 32000 * 60

ensure_workspace()
app = FastAPI(title="Gemini Charm v7.0")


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


@app.websocket("/ws")
async def socket(ws: WebSocket):
    protocols = ws.scope["subprotocols"]
    browser = "charm" in protocols and any(
        hmac.compare_digest(p.encode(), ("bearer." + TOKEN).encode()) for p in protocols
    )
    if not browser and not _authorized_ws(ws):
        return await ws.close(code=1008)
    await ws.accept(subprotocol="charm" if browser else None)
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


if __name__ == "__main__":
    import uvicorn
    print("Relay token for localhost only:", TOKEN, flush=True)
    uvicorn.run(app, host="127.0.0.1", port=8000, ws_max_size=1500000)
