import asyncio
import base64
import json
import os
from array import array
from contextlib import AsyncExitStack
from datetime import datetime
from zoneinfo import ZoneInfo

from google.genai import types as t

from storage import fts
from storage.paths import DEFAULT_TZ, ROOT, resolve_tz
from tools.registry import MEMORY_TOOLS, dispatch_tool_call

LIVE_MODEL = os.getenv("LIVE_MODEL", "gemini-4-live")
LIMIT = 32000 * 60


def _resolve_tz(tz_name: str | None) -> str:
    return resolve_tz(tz_name)


def build_live_config(handle, tz_name: str = DEFAULT_TZ):
    tz = _resolve_tz(tz_name)
    base_soul = (ROOT / "SOUL.md").read_text(encoding="utf-8") if (ROOT / "SOUL.md").exists() else ""
    now_local = datetime.now(ZoneInfo(tz))
    time_anchor = (
        f"Current local date and time on the user's device: {now_local.strftime('%A, %B %d, %Y at %I:%M %p %Z')} "
        f"(ISO: {now_local.isoformat(timespec='minutes')}, timezone: {tz}). "
        f"Use this exact local date, time, and timezone offset when reading or creating Google Calendar events and Google Tasks."
    )
    sys_prompt = fts.build_system_instruction(
        base_soul,
        tz_name=tz,
        live_header="## Live Device Context\n" + time_anchor,
    )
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
                        path = await asyncio.to_thread(fts.log_turn, label, text, "live", state.get("tz"))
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
                    if kind == "confirm_response":
                        cid = str(event.get("id", ""))
                        entry = state.get("confirmations", {}).get(cid)
                        if entry:
                            entry["approved"] = bool(event.get("approved", False))
                            entry["event"].set()
                        continue
                    if kind == "activityStart" and phase == "idle":
                        state["phase"] = "talk"
                        recording.clear()
                        if live:
                            await session.send_realtime_input(activity_start=t.ActivityStart())
                    elif kind == "vision_jpeg" and phase in ("talk", "waiting", "idle") and live:
                        jpeg = base64.b64decode(event["data"], validate=True)
                        if not jpeg.startswith(b"\xff\xd8") or len(jpeg) > 1000000:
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
