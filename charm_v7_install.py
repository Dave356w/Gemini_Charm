#!/usr/bin/env python3
"""
Gemini Charm v7.0 Installer
Run from ~/charm:  python3 charm_v7_install.py
Backs up v6.1 into backup/v6_1/, writes the modular v7.0 backend
(storage/, router/, tools/, server.py, cloud_start.sh + shims)
and the 3-Zone 480x640 HD Appliance Canvas UI (web/index.html, web/r1.css, web/app.js).
"""
import os
import shutil
import stat
from pathlib import Path

BASE = Path.cwd()
if BASE.name != "charm" and (Path.home() / "charm").is_dir():
    BASE = Path.home() / "charm"

FILES: dict[str, str] = {}

# ==============================================================================
# storage/
# ==============================================================================
FILES["storage/__init__.py"] = ""

FILES["storage/paths.py"] = '''import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("CHARM_DATA_DIR") or ROOT)
WS = DATA_DIR / "GeminiCharm"
DB = DATA_DIR / "memory.db"
SECRETS_DIR = Path(os.getenv("CHARM_SECRETS_DIR") or (ROOT / "secrets"))

SUBDIRS = (
    "core",
    "memory",
    "daily",
    "dreams/pending",
    "dreams/approved",
    "outputs",
    "state",
)

CORE_TEMPLATES = {
    "core/persona.md": """# Gemini Charm — Persona & Guardrails

## Voice & Style
- Concise, direct spoken replies suited for the Rabbit R1 speaker.
- Ask one clarifying question when a request is ambiguous.

## Trust Tiers
- Tier 0 (Auto): Read memory, search, summarize, organize notes.
- Tier 1 (Auto + Log): Append to daily/ logs and draft dreams/pending/ reflections.
- Tier 2 (Explicit Approval): Send messages/emails, modify calendar, or alter core/ files.
""",
    "core/profile.md": """# User Profile

- Building and daily-driving Gemini Charm on an unlocked Rabbit R1 (AOSP Android 14).
""",
    "core/preferences.md": """# Preferences

- Keep long-term memory transparent in Markdown under GeminiCharm/.
- Prefer concise spoken answers paired with rich on-screen Stage Cards for vision, search, and Neon documents.
""",
    "memory/facts.md": "# Distilled Facts\\n\\n_Promoted from daily logs and nightly dream reviews._\\n",
    "memory/projects.md": "# Active Projects\\n\\n- **Gemini Charm v7.0** — Pocket AI companion on Rabbit R1 + Cloud Run.\\n",
    "memory/people.md": "# People & Context\\n\\n_Key contacts and collaborators._\\n",
    "HEARTBEAT.md": "# Heartbeat & Proactive Routines\\n\\n- [ ] Review nightly dream proposals in Gemini Charm\\n",
    "state/heartbeat.json": '{"items": []}\\n',
    "state/cards.json": '{"last_vision": null, "last_output": null, "last_search": null}\\n',
}


def ensure_workspace() -> None:
    for sub in SUBDIRS:
        (WS / sub).mkdir(parents=True, exist_ok=True)
    for rel, body in CORE_TEMPLATES.items():
        target = WS / rel
        if not target.exists():
            target.write_text(body.strip() + "\\n", encoding="utf-8")


if __name__ == "__main__":
    ensure_workspace()
    from storage.fts import init_db, refresh_fts
    conn = init_db()
    refresh_fts(conn)
    count = conn.execute("SELECT COUNT(*) FROM memory_fts").fetchone()[0]
    conn.close()
    print(f"Workspace ready at {WS} ({count} Markdown files indexed in {DB.name})")
'''

FILES["storage/fts.py"] = '''import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from storage.paths import DB, WS, ensure_workspace

CORE_PROMPT_FILES = (
    "core/persona.md",
    "core/profile.md",
    "core/preferences.md",
    "SOUL.md",
    "USER.md",
    "MEMORY.md",
    "memory/facts.md",
    "memory/projects.md",
)


def _today_str() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d")


def init_db() -> sqlite3.Connection:
    DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB)
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS drive_files (
            account TEXT NOT NULL,
            rel_path TEXT NOT NULL,
            drive_id TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (account, rel_path)
        );
        CREATE TABLE IF NOT EXISTS turns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            session_id TEXT NOT NULL,
            role TEXT NOT NULL,
            text TEXT NOT NULL
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts
        USING fts5(rel_path, content);
    """)
    conn.commit()
    return conn


def refresh_fts(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM memory_fts")
    if WS.exists():
        for md in sorted(WS.rglob("*.md")):
            if ".drive_conflict" in md.name:
                continue
            rel = md.relative_to(WS).as_posix()
            try:
                conn.execute(
                    "INSERT INTO memory_fts (rel_path, content) VALUES (?, ?)",
                    (rel, md.read_text(encoding="utf-8")),
                )
            except Exception:
                pass
    conn.commit()


def build_system_instruction(base_instruction: str = "", max_daily_chars: int = 2000) -> str:
    ensure_workspace()
    parts: list[str] = []
    if base_instruction.strip():
        parts.append(base_instruction.strip())

    seen_bodies: set[str] = set()
    for rel in CORE_PROMPT_FILES:
        p = WS / rel
        if p.exists():
            text = p.read_text(encoding="utf-8").strip()
            if text and text not in seen_bodies:
                seen_bodies.add(text)
                parts.append(f"## {rel}\\n{text[:1800]}")

    today_file = WS / "daily" / f"{_today_str()}.md"
    if today_file.exists():
        daily = today_file.read_text(encoding="utf-8").strip()
        if daily:
            if len(daily) > max_daily_chars:
                daily = "...\\n" + daily[-max_daily_chars:]
            parts.append(f"## Today's Log ({today_file.name})\\n{daily}")

    return "\\n\\n".join(parts)


def log_turn(role: str, text: str, session_id: str = "live") -> Path | None:
    clean = " ".join(text.strip().split())
    if not clean:
        return None
    now = datetime.now().astimezone()
    day = now.strftime("%Y-%m-%d")
    stamp = now.strftime("%H:%M:%S")
    daily_dir = WS / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    target = daily_dir / f"{day}.md"
    if not target.exists():
        target.write_text(f"# Daily Log — {day}\\n\\n", encoding="utf-8")
    with target.open("a", encoding="utf-8") as f:
        f.write(f"- [{stamp}] **{role}:** {clean}\\n")

    rel = target.relative_to(WS).as_posix()
    conn = init_db()
    try:
        conn.execute(
            "INSERT INTO turns (ts, session_id, role, text) VALUES (?, ?, ?, ?)",
            (now.isoformat(timespec="seconds"), session_id, role, clean),
        )
        conn.execute("DELETE FROM memory_fts WHERE rel_path = ?", (rel,))
        conn.execute(
            "INSERT INTO memory_fts (rel_path, content) VALUES (?, ?)",
            (rel, target.read_text(encoding="utf-8")),
        )
        conn.commit()
    finally:
        conn.close()
    return target


def search_memory(query: str, limit: int = 5) -> list[dict]:
    tokens = re.findall(r"[A-Za-z0-9_]+", query)
    if not tokens:
        return []
    fts_query = " OR ".join(f'"{tok}"' for tok in tokens)
    conn = init_db()
    try:
        rows = conn.execute(
            """SELECT rel_path, snippet(memory_fts, 1, '[', ']', '...', 24)
               FROM memory_fts
               WHERE memory_fts MATCH ?
               ORDER BY rank
               LIMIT ?""",
            (fts_query, limit),
        ).fetchall()
    except sqlite3.OperationalError:
        rows = []
    finally:
        conn.close()
    return [{"file": r[0], "snippet": r[1]} for r in rows]


def _write_heartbeat_state(items: list[dict]) -> None:
    st = WS / "state" / "heartbeat.json"
    st.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "items": items,
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    st.write_text(json.dumps(payload, indent=2) + "\\n", encoding="utf-8")


def list_heartbeat_items() -> list[dict]:
    hb = WS / "HEARTBEAT.md"
    items: list[dict] = []
    if hb.exists():
        for idx, line in enumerate(hb.read_text(encoding="utf-8").splitlines(), 1):
            s = line.strip()
            if s.startswith(("- [ ] ", "- [x] ", "- [X] ")):
                items.append({"line": idx, "done": s[3].lower() == "x", "text": s[6:].strip()})
    return items


def add_heartbeat_item(item: str, category: str = "Task") -> str:
    clean = " ".join(item.strip().split())
    if not clean:
        raise ValueError("Empty heartbeat item")
    now = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    target = WS / "HEARTBEAT.md"
    if not target.exists():
        target.write_text("# Heartbeat\\n", encoding="utf-8")
    with target.open("a", encoding="utf-8") as f:
        f.write(f"- [ ] [{now}] ({category}) {clean}\\n")
    _write_heartbeat_state(list_heartbeat_items())
    rel = target.relative_to(WS).as_posix()
    conn = init_db()
    try:
        conn.execute("DELETE FROM memory_fts WHERE rel_path = ?", (rel,))
        conn.execute(
            "INSERT INTO memory_fts (rel_path, content) VALUES (?, ?)",
            (rel, target.read_text(encoding="utf-8")),
        )
        conn.commit()
    finally:
        conn.close()
    return f"Added to HEARTBEAT.md: {clean}"


def toggle_heartbeat_item(target_line: int) -> bool:
    hb = WS / "HEARTBEAT.md"
    if not hb.exists() or target_line < 1:
        return False
    lines = hb.read_text(encoding="utf-8").splitlines()
    if target_line > len(lines):
        return False
    ln = lines[target_line - 1]
    if "- [ ] " in ln:
        lines[target_line - 1] = ln.replace("- [ ] ", "- [x] ", 1)
    elif "- [x] " in ln or "- [X] " in ln:
        lines[target_line - 1] = ln.replace("- [x] ", "- [ ] ", 1).replace("- [X] ", "- [ ] ", 1)
    else:
        return False
    hb.write_text("\\n".join(lines) + "\\n", encoding="utf-8")
    _write_heartbeat_state(list_heartbeat_items())
    return True


def list_pending_dreams() -> list[dict]:
    proposals: list[dict] = []
    candidates: list[Path] = []
    pending_dir = WS / "dreams" / "pending"
    legacy_dir = WS / "dreams"
    if pending_dir.exists():
        candidates.extend(sorted(pending_dir.glob("*.md"), reverse=True)[:10])
    if legacy_dir.exists():
        candidates.extend(sorted(legacy_dir.glob("*.md"), reverse=True)[:7])

    for f in candidates:
        rel = f.relative_to(WS).as_posix()
        in_sec = False
        for ln in f.read_text(encoding="utf-8").splitlines():
            if ln.startswith("## Proposed MEMORY.md Additions"):
                in_sec = True
                continue
            if in_sec and ln.startswith("## "):
                break
            s = ln.strip()
            if in_sec and s.startswith("- ") and not s.startswith("- ["):
                val = s[2:].strip()
                if val.lower() not in {"none", "none."}:
                    proposals.append({"file": rel, "name": f.name, "text": val})
    return proposals


def approve_dream_item(rel_file: str, text: str, approve: bool) -> bool:
    clean_rel = rel_file.lstrip("/")
    dream_file = (WS / clean_rel).resolve()
    dreams_root = (WS / "dreams").resolve()
    if not str(dream_file).startswith(str(dreams_root)) or not dream_file.exists():
        dream_file = (WS / "dreams" / Path(rel_file).name).resolve()
    if not dream_file.exists() or not text:
        return False

    lines = dream_file.read_text(encoding="utf-8").splitlines()
    new_lines = []
    matched = False
    remaining_pending = 0
    in_sec = False
    for ln in lines:
        if ln.startswith("## Proposed MEMORY.md Additions"):
            in_sec = True
        elif in_sec and ln.startswith("## "):
            in_sec = False
        if not matched and ln.strip() == f"- {text}":
            mark = "x" if approve else "-"
            new_lines.append(f"- [{mark}] {text}")
            matched = True
        else:
            new_lines.append(ln)
            if in_sec and ln.strip().startswith("- ") and not ln.strip().startswith("- ["):
                if ln.strip()[2:].strip().lower() not in {"none", "none."}:
                    remaining_pending += 1
    if not matched:
        return False

    dream_file.write_text("\\n".join(new_lines) + "\\n", encoding="utf-8")

    if approve:
        facts = WS / "memory" / "facts.md"
        facts.parent.mkdir(parents=True, exist_ok=True)
        existing = facts.read_text(encoding="utf-8") if facts.exists() else "# Distilled Facts\\n"
        if text not in existing:
            facts.write_text(existing.rstrip() + f"\\n- {text}\\n", encoding="utf-8")
        legacy_mem = WS / "MEMORY.md"
        if legacy_mem.exists():
            lm = legacy_mem.read_text(encoding="utf-8")
            if text not in lm:
                legacy_mem.write_text(lm.rstrip() + f"\\n- {text}\\n", encoding="utf-8")

    if remaining_pending == 0 and dream_file.parent.name == "pending":
        approved_dir = WS / "dreams" / "approved"
        approved_dir.mkdir(parents=True, exist_ok=True)
        dream_file.rename(approved_dir / dream_file.name)

    conn = init_db()
    refresh_fts(conn)
    conn.close()
    return True


def _parse_frontmatter(raw: str, fallback_title: str) -> tuple[dict, str]:
    meta = {"title": fallback_title, "created": "", "summary": ""}
    body = raw
    if raw.startswith("---\\n"):
        end = raw.find("\\n---\\n", 4)
        if end != -1:
            fm = raw[4:end]
            body = raw[end + 5:].lstrip()
            for line in fm.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    k = k.strip().lower()
                    if k in meta:
                        meta[k] = v.strip().strip('"').strip("'")
    if not meta["summary"]:
        for ln in body.splitlines():
            s = ln.strip().lstrip("#").strip()
            if s and not s.startswith("---"):
                meta["summary"] = s[:140]
                break
    return meta, body


def list_outputs(limit: int = 12) -> list[dict]:
    out_dir = WS / "outputs"
    if not out_dir.exists():
        return []
    files = sorted(out_dir.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]
    items = []
    for f in files:
        raw = f.read_text(encoding="utf-8")
        meta, _ = _parse_frontmatter(raw, f.stem.replace("_", " ").title())
        items.append({
            "slug": f.stem,
            "file": f"outputs/{f.name}",
            "title": meta["title"],
            "created": meta["created"] or datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
            "summary": meta["summary"],
            "bytes": len(raw.encode("utf-8")),
        })
    return items


def read_output(slug: str) -> dict | None:
    safe = re.sub(r"[^a-zA-Z0-9_-]", "", slug)
    if not safe:
        return None
    f = WS / "outputs" / f"{safe}.md"
    if not f.exists():
        return None
    raw = f.read_text(encoding="utf-8")
    meta, body = _parse_frontmatter(raw, safe.replace("_", " ").title())
    return {
        "slug": safe,
        "file": f"outputs/{f.name}",
        "title": meta["title"],
        "created": meta["created"],
        "summary": meta["summary"],
        "body": body,
    }


def load_cards_state() -> dict:
    st = WS / "state" / "cards.json"
    if st.exists():
        try:
            return json.loads(st.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"last_vision": None, "last_output": None, "last_search": None}


def update_card_state(key: str, payload: dict) -> None:
    st = WS / "state" / "cards.json"
    st.parent.mkdir(parents=True, exist_ok=True)
    data = load_cards_state()
    data[key] = payload
    st.write_text(json.dumps(data, indent=2) + "\\n", encoding="utf-8")
'''

FILES["storage/drive_sync.py"] = '''import argparse
import asyncio
import hashlib
import io
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload

from storage.fts import init_db, refresh_fts
from storage.paths import ROOT, SECRETS_DIR, SUBDIRS, WS, ensure_workspace

SCOPES = ["https://www.googleapis.com/auth/drive.file"]
CLIENT_FILE = SECRETS_DIR / "google_oauth_client.json"
FOLDER_MIME = "application/vnd.google-apps.folder"
SYNC_EXTS = {".md", ".json"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def get_drive_service(account: str):
    token_file = SECRETS_DIR / f"drive_token_{account}.json"
    creds = None
    if token_file.exists():
        creds = Credentials.from_authorized_user_file(str(token_file), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CLIENT_FILE.exists():
                raise SystemExit(f"Missing OAuth client file: {CLIENT_FILE}")
            flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_FILE), SCOPES)
            creds = flow.run_local_server(port=8080, open_browser=False)
        token_file.write_text(creds.to_json(), encoding="utf-8")
        os.chmod(token_file, 0o600)
    return build("drive", "v3", credentials=creds)


def ensure_folder(svc, name: str, parent_id: str | None = None) -> str:
    safe = name.replace("'", "\\\\'")
    q = f"name = '{safe}' and mimeType = '{FOLDER_MIME}' and trashed = false"
    if parent_id:
        q += f" and '{parent_id}' in parents"
    res = svc.files().list(q=q, spaces="drive", fields="files(id, name)", pageSize=5).execute()
    files = res.get("files", [])
    if files:
        return files[0]["id"]
    meta = {"name": name, "mimeType": FOLDER_MIME}
    if parent_id:
        meta["parents"] = [parent_id]
    created = svc.files().create(body=meta, fields="id").execute()
    return created["id"]


def ensure_folder_path(svc, rel_dir: str, cache: dict[str, str]) -> str:
    rel_dir = rel_dir.strip("/")
    if rel_dir in cache:
        return cache[rel_dir]
    if not rel_dir or rel_dir == ".":
        return cache[""]
    parts = rel_dir.split("/")
    cur_path = ""
    parent_id = cache[""]
    for part in parts:
        cur_path = f"{cur_path}/{part}" if cur_path else part
        if cur_path not in cache:
            cache[cur_path] = ensure_folder(svc, part, parent_id)
        parent_id = cache[cur_path]
    return parent_id


def ensure_tree(svc) -> dict[str, str]:
    root_id = ensure_folder(svc, "GeminiCharm")
    cache: dict[str, str] = {"": root_id}
    for sub in SUBDIRS:
        ensure_folder_path(svc, sub, cache)
    return cache


def _walk_remote_folders(svc, folder_id: str, prefix: str, out: dict[str, str]) -> None:
    out[prefix] = folder_id
    q = f"'{folder_id}' in parents and mimeType = '{FOLDER_MIME}' and trashed = false"
    res = svc.files().list(q=q, spaces="drive", fields="files(id, name)", pageSize=100).execute()
    for f in res.get("files", []):
        sub_prefix = f"{prefix}/{f['name']}" if prefix else f["name"]
        _walk_remote_folders(svc, f["id"], sub_prefix, out)


def _download(svc, file_id: str) -> bytes:
    buf = io.BytesIO()
    downloader = MediaIoBaseDownload(buf, svc.files().get_media(fileId=file_id))
    done = False
    while not done:
        _, done = downloader.next_chunk()
    return buf.getvalue()


def _upsert(conn: sqlite3.Connection, account: str, rel: str, drive_id: str, digest: str, now: str) -> None:
    conn.execute(
        """INSERT INTO drive_files (account, rel_path, drive_id, sha256, updated_at)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(account, rel_path)
           DO UPDATE SET drive_id=excluded.drive_id, sha256=excluded.sha256, updated_at=excluded.updated_at""",
        (account, rel, drive_id, digest, now),
    )


def _is_syncable(path: Path) -> bool:
    if ".drive_conflict" in path.name:
        return False
    if path.suffix.lower() in SYNC_EXTS:
        return True
    if path.name.startswith(".done-"):
        return True
    return False


def _mime_for(name: str) -> str:
    if name.endswith(".json"):
        return "application/json"
    if name.endswith(".md"):
        return "text/markdown"
    return "text/plain"


def push(svc, conn: sqlite3.Connection, account: str) -> None:
    ensure_workspace()
    folders = ensure_tree(svc)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for p in sorted(WS.rglob("*")):
        if not p.is_file() or not _is_syncable(p):
            continue
        rel = p.relative_to(WS).as_posix()
        digest = sha256_bytes(p.read_bytes())
        row = conn.execute(
            "SELECT drive_id, sha256 FROM drive_files WHERE account=? AND rel_path=?",
            (account, rel),
        ).fetchone()
        if row and row[1] == digest:
            continue
        media = MediaFileUpload(str(p), mimetype=_mime_for(p.name), resumable=False)
        if row:
            svc.files().update(fileId=row[0], media_body=media).execute()
            drive_id = row[0]
            print(f"Updated in Drive: {rel}")
        else:
            parent_rel = p.parent.relative_to(WS).as_posix()
            parent_rel = "" if parent_rel == "." else parent_rel
            parent_id = ensure_folder_path(svc, parent_rel, folders)
            created = svc.files().create(
                body={"name": p.name, "parents": [parent_id]},
                media_body=media,
                fields="id",
            ).execute()
            drive_id = created["id"]
            print(f"Uploaded to Drive: {rel}")
        _upsert(conn, account, rel, drive_id, digest, now)
    conn.commit()
    refresh_fts(conn)


def pull(svc, conn: sqlite3.Connection, account: str, safe: bool = False) -> None:
    ensure_workspace()
    folders = ensure_tree(svc)
    remote_folders: dict[str, str] = {}
    _walk_remote_folders(svc, folders[""], "", remote_folders)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for prefix, folder_id in remote_folders.items():
        q = f"'{folder_id}' in parents and mimeType != '{FOLDER_MIME}' and trashed = false"
        res = svc.files().list(q=q, spaces="drive", fields="files(id, name)", pageSize=100).execute()
        for f in res.get("files", []):
            name = f["name"]
            if not _is_syncable(Path(name)):
                continue
            rel = f"{prefix}/{name}" if prefix else name
            remote_data = _download(svc, f["id"])
            remote_sha = sha256_bytes(remote_data)
            target = WS / rel
            row = conn.execute(
                "SELECT drive_id, sha256 FROM drive_files WHERE account=? AND rel_path=?",
                (account, rel),
            ).fetchone()
            last_sha = row[1] if row else None

            if target.exists():
                local_sha = sha256_bytes(target.read_bytes())
                if local_sha == remote_sha:
                    _upsert(conn, account, rel, f["id"], remote_sha, now)
                    continue
                if safe:
                    if last_sha and remote_sha == last_sha:
                        continue
                    if last_sha and local_sha != last_sha and remote_sha != last_sha:
                        conflict = target.with_name(f"{target.stem}.drive_conflict{target.suffix}")
                        conflict.write_bytes(remote_data)
                        print(f"Conflict saved (kept local): {conflict.relative_to(WS)}")
                        continue

            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(remote_data)
            _upsert(conn, account, rel, f["id"], remote_sha, now)
            print(f"Pulled from Drive: {rel}")
    conn.commit()
    refresh_fts(conn)


async def sync_drive_now(timeout: float = 25.0) -> None:
    account = os.getenv("CHARM_DRIVE_ACCOUNT", "personal")
    if not (SECRETS_DIR / f"drive_token_{account}.json").exists():
        return
    try:
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "storage.drive_sync", "--account", account,
            cwd=str(ROOT),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        await asyncio.wait_for(proc.wait(), timeout=timeout)
    except Exception as e:
        print(f"[drive_sync] warning: {e}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Recursive sync for GeminiCharm <-> Google Drive")
    parser.add_argument("--account", default=os.getenv("CHARM_DRIVE_ACCOUNT", "personal"))
    parser.add_argument("--pull", action="store_true")
    parser.add_argument("--sync", action="store_true")
    args = parser.parse_args()

    conn = init_db()
    svc = get_drive_service(args.account)
    if args.sync:
        pull(svc, conn, args.account, safe=True)
        push(svc, conn, args.account)
    elif args.pull:
        pull(svc, conn, args.account, safe=False)
    else:
        push(svc, conn, args.account)
    conn.close()


if __name__ == "__main__":
    main()
'''

# ==============================================================================
# router/
# ==============================================================================
FILES["router/__init__.py"] = ""

FILES["router/hydrogen.py"] = '''import os
from google import genai
from google.genai import types as t

FAST_MODEL = os.getenv("CHARM_FAST_MODEL", "gemini-4-hydrogen")


def analyze_vision(api_key: str, jpeg_bytes: bytes, question: str) -> str:
    client = genai.Client(api_key=api_key)
    resp = client.models.generate_content(
        model=FAST_MODEL,
        contents=[
            t.Part.from_bytes(data=jpeg_bytes, mime_type="image/jpeg"),
            f"You are looking through the user's Rabbit R1 camera. Answer concisely and accurately: {question}",
        ],
    )
    return (resp.text or "").strip()


def search_web(api_key: str, query: str) -> str:
    client = genai.Client(api_key=api_key)
    resp = client.models.generate_content(
        model=FAST_MODEL,
        contents=f"Answer concisely in 2-3 spoken sentences for a pocket voice assistant: {query}",
        config=t.GenerateContentConfig(tools=[t.Tool(google_search=t.GoogleSearch())]),
    )
    return (resp.text or "").strip()


async def transcribe_wav(api_key: str, wav_bytes: bytes) -> str:
    async with genai.Client(api_key=api_key).aio as client:
        reply = await client.models.generate_content(
            model=FAST_MODEL,
            contents=[
                "Transcribe verbatim. Return only the transcript.",
                t.Part.from_bytes(data=wav_bytes, mime_type="audio/wav"),
            ],
        )
        return (reply.text or "").strip()
'''

FILES["router/neon.py"] = '''import os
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
PROPOSED_HEADER = "## Proposed MEMORY.md Additions (Pending Tier 2 Approval)"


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

    prompt = f"""You are Gemini Charm's nightly reflection runner (Tier 1).
Analyze today's voice log against HEARTBEAT.md and existing memory.

Return clean Markdown using EXACTLY these three sections:
## Daily Summary
- 2-4 concise bullets covering what happened today.

## Heartbeat & Open Follow-Ups
- Actionable follow-ups or watch-items from today's log (or "- None").

{PROPOSED_HEADER}
- Only durable personal facts, preferences, or active project details NOT already in existing memory.
- Write each item as a standalone bullet starting with "- ". If nothing should be promoted, write "- None".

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

    pending_dir = WS / "dreams" / "pending"
    pending_dir.mkdir(parents=True, exist_ok=True)
    out = pending_dir / f"{day}.md"
    out.write_text(f"# Dream Reflection — {day}\\n\\n{body}\\n", encoding="utf-8")

    conn = init_db()
    refresh_fts(conn)
    conn.close()
    print(f"Wrote dream reflection: dreams/pending/{out.name}")

    if not no_sync and (SECRETS_DIR / f"drive_token_{account}.json").exists():
        subprocess.run(
            [sys.executable, "-m", "storage.drive_sync", "--account", account, "--sync"],
            cwd=str(ROOT),
            timeout=25,
            check=False,
        )
    return out
'''

# ==============================================================================
# tools/
# ==============================================================================
FILES["tools/__init__.py"] = ""

FILES["tools/registry.py"] = '''import asyncio
import base64
import urllib.parse
from datetime import datetime

from google.genai import types as t

from router import hydrogen, neon
from storage import fts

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
                "at": datetime.now().astimezone().strftime("%H:%M"),
            })
            await ws.send_json({
                "type": "stage_card",
                "kind": "search",
                "model": "hydrogen",
                "title": q,
                "body": summary,
                "url": url,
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
                "at": datetime.now().astimezone().strftime("%H:%M"),
            })
            await ws.send_json({
                "type": "stage_card",
                "kind": "vision",
                "model": "hydrogen",
                "title": "Vision Capture",
                "subtitle": vq[:60],
                "body": analysis,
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
                "type": "stage_card",
                "kind": "deep_think",
                "model": "neon",
                "title": "Neon Deep Think",
                "subtitle": prompt[:60],
                "body": answer_txt,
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
                "type": "stage_card",
                "kind": "output",
                "model": "neon",
                "title": meta["title"],
                "subtitle": meta["drive_path"],
                "slug": meta["slug"],
                "body": meta["body"],
            })
            await ws.send_json({"type": "state_dirty", "area": "outputs"})
            payload = {
                "status": "ok",
                "model": neon.DEEP_MODEL,
                "drive_path": meta["drive_path"],
                "bytes": meta["bytes"],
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

FILES["router/live.py"] = '''import asyncio
import base64
import json
import os
from array import array
from contextlib import AsyncExitStack

from google.genai import types as t

from storage import fts
from storage.paths import ROOT
from tools.registry import MEMORY_TOOLS, dispatch_tool_call

LIVE_MODEL = os.getenv("LIVE_MODEL", "gemini-4-live")
LIMIT = 32000 * 60


def build_live_config(handle):
    base_soul = (ROOT / "SOUL.md").read_text(encoding="utf-8") if (ROOT / "SOUL.md").exists() else ""
    return t.LiveConnectConfig(
        response_modalities=["AUDIO"],
        tools=MEMORY_TOOLS,
        system_instruction=fts.build_system_instruction(base_soul),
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


async def bridge(ws, live, api_key: str, sync_fn):
    state = {"phase": "idle", "handle": None, "renew": True}
    pending = asyncio.create_task(ws.receive())
    listener = None
    recording = bytearray()
    try:
        while True:
            async with AsyncExitStack() as stack:
                if live:
                    session = await stack.enter_async_context(
                        live.connect(model=LIVE_MODEL, config=build_live_config(state["handle"]))
                    )
                    state["renew"] = False
                await ws.send_json({"type": "ready", "mode": LIVE_MODEL if live else "Loopback"})
                await ws.send_json({"type": "model_state", "model": "live", "label": "LIVE", "pulse": False})
                while True:
                    if live and listener is None:
                        listener = asyncio.create_task(receive_turn(ws, session, state, api_key, sync_fn))
                    tasks = {pending, listener} if listener else {pending}
                    done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                    if listener in done:
                        listener.result()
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

# ==============================================================================
# server.py (thin entrypoint)
# ==============================================================================
FILES["server.py"] = '''import asyncio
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
from storage.paths import ROOT, WS, ensure_workspace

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
    return {"cards": [part.strip() for part in raw.split("\\n---\\n") if part.strip()]}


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
    today = datetime.now().astimezone().strftime("%Y-%m-%d")
    daily_p = WS / "daily" / f"{today}.md"
    daily = daily_p.read_text(encoding="utf-8")[-4000:] if daily_p.exists() else ""
    return {"memory": "\\n\\n".join(chunks), "daily": daily}


@app.post("/cron/dream")
async def cron_dream(req: Request):
    cron_secret = (os.getenv("CRON_SECRET") or "").strip()
    if not cron_secret:
        raise HTTPException(503, "CRON_SECRET not configured")
    _require_bearer(req, cron_secret)
    today = datetime.now(ZoneInfo("America/Chicago")).strftime("%Y-%m-%d")
    dreams_dir = WS / "dreams"
    dreams_dir.mkdir(parents=True, exist_ok=True)
    marker = dreams_dir / f".done-{today}"
    if marker.exists():
        return {"status": "already_ran", "date": today}
    proc = await asyncio.create_subprocess_exec(sys.executable, str(ROOT / "dream_runner.py"))
    code = await proc.wait()
    if code != 0:
        raise HTTPException(500, f"dream_runner exited with {code}")
    marker.write_text(datetime.now(ZoneInfo("America/Chicago")).isoformat() + "\\n", encoding="utf-8")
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
    try:
        if KEY:
            async with genai.Client(api_key=KEY, http_options={"api_version": "v1beta"}).aio as client:
                await live_router.bridge(ws, client.live, KEY, drive_sync.sync_drive_now)
        else:
            await live_router.bridge(ws, None, KEY, drive_sync.sync_drive_now)
    except WebSocketDisconnect:
        pass
    except (ValueError, KeyError):
        await ws.close(code=1008, reason="Invalid frame or recording over 60 seconds")
    except Exception as error:
        safe_msg = re.sub(r"([?&]key=)[^&\\s'\\x22]+", r"\\1REDACTED", str(getattr(error, "message", "") or error))
        print("Relay error:", type(error).__name__, getattr(error, "code", ""), getattr(error, "status", ""), safe_msg)
        await ws.close(code=1011, reason="Check Gemini key, model and network")


if __name__ == "__main__":
    import uvicorn
    print("Relay token for localhost only:", TOKEN, flush=True)
    uvicorn.run(app, host="127.0.0.1", port=8000, ws_max_size=1500000)
'''

# ==============================================================================
# Compatibility Shims & cloud_start.sh
# ==============================================================================
FILES["relay.py"] = '''"""Compatibility shim forwarding to server:app (v7.0)."""
from server import app  # noqa: F401
'''

FILES["init_memory.py"] = '''"""Compatibility shim forwarding to storage.paths & storage.fts (v7.0)."""
from storage.fts import init_db, refresh_fts  # noqa: F401
from storage.paths import DB, WS, ensure_workspace  # noqa: F401

if __name__ == "__main__":
    ensure_workspace()
    conn = init_db()
    refresh_fts(conn)
    count = conn.execute("SELECT COUNT(*) FROM memory_fts").fetchone()[0]
    conn.close()
    print(f"SQLite ready: {DB.name} ({count} Markdown files indexed)")
'''

FILES["memory_store.py"] = '''"""Compatibility shim forwarding to storage.fts (v7.0)."""
from storage.fts import (  # noqa: F401
    add_heartbeat_item,
    build_system_instruction,
    log_turn,
    search_memory,
)
'''

FILES["drive_sync.py"] = '''"""Compatibility shim forwarding to storage.drive_sync (v7.0)."""
from storage.drive_sync import main

if __name__ == "__main__":
    main()
'''

FILES["dream_runner.py"] = '''import argparse
import os
from datetime import datetime

from router.neon import DEEP_MODEL, run_dream


def main() -> None:
    today = datetime.now().astimezone().strftime("%Y-%m-%d")
    parser = argparse.ArgumentParser(description="Gemini Charm nightly dreams runner (v7.0)")
    parser.add_argument("--date", default=today, help="Target date YYYY-MM-DD")
    parser.add_argument("--model", default=DEEP_MODEL, help=f"Gemini model ID (default: {DEEP_MODEL})")
    parser.add_argument("--account", default=os.getenv("CHARM_DRIVE_ACCOUNT", "personal"))
    parser.add_argument("--no-sync", action="store_true", help="Skip Google Drive sync after writing")
    args = parser.parse_args()
    run_dream(args.date, args.model, args.account, args.no_sync)


if __name__ == "__main__":
    main()
'''

FILES["cloud_start.sh"] = '''#!/usr/bin/env bash
set -e
mkdir -p "${CHARM_DATA_DIR:-/tmp/charm}" "${CHARM_SECRETS_DIR:-/tmp/charm/secrets}"
if [ -f /secrets/drive_token_personal.json ]; then
  cat /secrets/drive_token_personal.json > "${CHARM_SECRETS_DIR}/drive_token_personal.json"
  chmod 600 "${CHARM_SECRETS_DIR}/drive_token_personal.json"
fi
python -m storage.paths
timeout 25 python -m storage.drive_sync --account "${CHARM_DRIVE_ACCOUNT:-personal}" --sync || echo "[warn] startup drive sync skipped/timed out"
exec uvicorn server:app --host 0.0.0.0 --port "${PORT:-8080}" --ws-max-size 1500000
'''

# ==============================================================================
# web/ — v7.0 3-Zone 480x640 HD Appliance Canvas
# ==============================================================================
FILES["web/index.html"] = '''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">
<meta name="theme-color" content="#06080f">
<meta name="apple-mobile-web-app-capable" content="yes">
<link rel="manifest" href="/manifest.json">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Cpath fill='%2338bdf8' d='M16 2c1.2 8.2 5.8 12.8 14 14-8.2 1.2-12.8 5.8-14 14-1.2-8.2-5.8-12.8-14-14 8.2-1.2 12.8-5.8 14-14z'/%3E%3C/svg%3E">
<title>Gemini Charm</title>
<link rel="stylesheet" href="/web/r1.css">
</head>
<body>
<div class="app" id="app" data-state="off" data-model="live">
  <div class="ambient" aria-hidden="true"></div>

  <!-- ZONE 1: TOP TELEMETRY BAR (~52px) -->
  <header class="telemetry">
    <div class="clock-block">
      <svg class="spark-mini" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <defs>
          <linearGradient id="gMini" x1="0" y1="0" x2="24" y2="24">
            <stop offset="0%" stop-color="#38bdf8"/>
            <stop offset="55%" stop-color="#6366f1"/>
            <stop offset="100%" stop-color="#a855f7"/>
          </linearGradient>
        </defs>
        <path fill="url(#gMini)" d="M12 2c1 6.2 3.8 9 10 10-6.2 1-9 3.8-10 10-1-6.2-3.8-9-10-10 6.2-1 9-3.8 10-10z"/>
      </svg>
      <div class="clock-text">
        <span class="clock-time" id="clockTime">--:--</span>
        <span class="clock-date" id="clockDate">---</span>
      </div>
    </div>
    <div class="telemetry-right">
      <button class="model-pill" id="modelPill" type="button" title="Tap to reconnect">
        <i class="pulse-dot"></i>
        <span id="modelLabel">CONNECTING</span>
      </button>
      <button class="cam-btn" id="camBtn" type="button" aria-label="Toggle Vision Camera">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z"/>
          <circle cx="12" cy="13" r="3"/>
        </svg>
      </button>
    </div>
  </header>

  <!-- ZONE 2: DYNAMIC HERO STAGE (~300px) -->
  <section class="hero" id="hero">
    <!-- Voice / Idle Orb Mode -->
    <div class="hero-voice" id="heroVoice">
      <div class="orb-wrap" id="orbWrap">
        <canvas id="orbCanvas" width="320" height="320"></canvas>
        <div class="spark-center" aria-hidden="true">
          <svg viewBox="0 0 48 48" fill="none">
            <defs>
              <linearGradient id="gSpark" x1="0" y1="0" x2="48" y2="48">
                <stop offset="0%" stop-color="#7dd3fc"/>
                <stop offset="48%" stop-color="#60a5fa"/>
                <stop offset="100%" stop-color="#c084fc"/>
              </linearGradient>
            </defs>
            <path fill="url(#gSpark)" d="M24 3c2 13.5 7.5 19 21 21-13.5 2-19 7.5-21 21-2-13.5-7.5-19-21-21 13.5-2 19-7.5 21-21z"/>
          </svg>
        </div>
      </div>
      <div class="hero-meta">
        <div class="state-line">
          <span class="state-label" id="status">Gemini Charm</span>
          <span class="tool-badge" id="toolChip" hidden>✦ <span id="toolLabel"></span></span>
        </div>
        <div class="caption-box" id="captionBox">
          <div id="message">Hold R1 side key to talk.</div>
        </div>
      </div>
    </div>

    <!-- Active Tool / Result Stage Card Mode -->
    <div class="stage-card" id="stageCard" hidden>
      <div class="stage-card-head">
        <div class="stage-card-titles">
          <span class="stage-badge" id="stageBadge">HYDROGEN</span>
          <h2 class="stage-title" id="stageTitle">Result</h2>
        </div>
        <button class="stage-close" id="stageClose" type="button" aria-label="Close card">✕</button>
      </div>
      <div class="stage-card-body" id="stageBody"></div>
    </div>

    <!-- Live Camera Viewfinder Overlay -->
    <div class="vision-box" id="visionBox">
      <video id="visionVideo" autoplay playsinline muted></video>
      <div class="vision-hud"></div>
      <span class="vision-tag">VISION LIVE</span>
      <button class="vision-snap" id="visionSnap" type="button">Send Frame</button>
    </div>
  </section>

  <!-- ZONE 3: SCROLL-WHEEL DECK (~280px) -->
  <section class="deck" id="deck">
    <!-- Overview Deck Cards -->
    <div class="deck-home" id="deckHome">
      <button class="deck-card" id="deckDreamCard" type="button" data-open="dreams">
        <div class="deck-card-top">
          <span class="deck-kicker kicker-cyan">DREAMS &amp; HEARTBEAT</span>
          <span class="deck-badge" id="deckDreamBadge">0</span>
        </div>
        <div class="deck-card-title" id="deckDreamTitle">All caught up</div>
        <div class="deck-card-sub" id="deckDreamSub">Tap to review tasks &amp; dream proposals</div>
      </button>

      <button class="deck-card" id="deckOutputCard" type="button" data-open="latest_output">
        <div class="deck-card-top">
          <span class="deck-kicker kicker-violet">RECENT NEON OUTPUT</span>
          <span class="deck-badge" id="deckOutputBadge">0</span>
        </div>
        <div class="deck-card-title" id="deckOutputTitle">No Drive files yet</div>
        <div class="deck-card-sub" id="deckOutputSub">Ask Charm to write a doc to Drive</div>
      </button>

      <div class="action-row" id="deckActions">
        <button class="quick-pill" type="button" data-act="vision">Vision</button>
        <button class="quick-pill" type="button" data-act="tasks">Tasks</button>
        <button class="quick-pill" type="button" data-act="dreams">Dreams</button>
        <button class="quick-pill" type="button" data-act="outputs">Outputs</button>
      </div>
    </div>

    <!-- Contextual Drawer inside Zone 3 -->
    <div class="deck-drawer" id="deckDrawer" hidden>
      <div class="drawer-head">
        <button class="drawer-back" id="drawerBack" type="button">← Deck</button>
        <span class="drawer-title" id="drawerTitle">Tasks</span>
        <button class="drawer-refresh" id="drawerRefresh" type="button">↻</button>
      </div>
      <div class="drawer-list" id="drawerList"></div>
    </div>

    <!-- Desktop / Web PTT Fallback (hidden on native R1) -->
    <button id="talk" type="button">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z"/>
        <path d="M19 10v2a7 7 0 0 1-14 0v-2"/>
        <line x1="12" y1="19" x2="12" y2="22"/>
      </svg>
      <span id="talkLabel">Hold to talk</span>
    </button>
  </section>
</div>
<script src="/web/app.js"></script>
</body>
</html>
'''

FILES["web/r1.css"] = '''/* Gemini Charm v7.0 — 3-Zone 480x640 HD Appliance Canvas */
:root{
  --bg:#06080f;
  --surface:#0e1422;
  --surface-2:#151d30;
  --border:rgba(148,163,184,0.16);
  --text:#f8fafc;
  --muted:#94a3b8;
  --cyan:#38bdf8;
  --blue:#4285f4;
  --indigo:#6366f1;
  --amber:#fbbf24;
  --violet:#a855f7;
  --ok:#34d399;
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
  background:radial-gradient(130% 75% at 50% 0%,rgba(56,189,248,0.14) 0%,rgba(99,102,241,0.06) 44%,var(--bg) 80%);
  overflow:hidden;
}
/* Desktop preview frame matching R1 3:4 aspect ratio */
@media (min-width:540px) and (min-height:660px){
  body{background:#020408}
  .app{
    width:420px;height:min(680px,94svh);
    border-radius:30px;
    border:1px solid rgba(148,163,184,0.2);
    box-shadow:0 28px 80px rgba(0,0,0,0.82),0 0 0 1px rgba(56,189,248,0.14) inset;
  }
}

.ambient{
  position:absolute;inset:-35% -20% auto -20%;height:65%;
  background:radial-gradient(circle at 50% 45%,rgba(56,189,248,0.22),rgba(168,85,247,0.10) 48%,transparent 74%);
  pointer-events:none;transition:opacity .4s ease,transform .55s ease,background .4s ease;
  opacity:.55;z-index:0;
}
.app[data-model="hydrogen"] .ambient{
  background:radial-gradient(circle at 50% 45%,rgba(251,191,36,0.24),rgba(245,158,11,0.10) 48%,transparent 74%);
  opacity:.9;
}
.app[data-model="neon"] .ambient{
  background:radial-gradient(circle at 50% 45%,rgba(168,85,247,0.32),rgba(99,102,241,0.14) 48%,transparent 74%);
  opacity:1;
}
.app[data-state="talk"] .ambient{opacity:1;transform:scale(1.12)}
.app[data-state="playing"] .ambient{opacity:.95;transform:scale(1.06)}

/* ==========================================================================
   ZONE 1: TOP TELEMETRY BAR (~52px)
   ========================================================================== */
.telemetry{
  position:relative;z-index:4;flex-shrink:0;
  height:52px;padding:8px 12px 4px;
  display:flex;align-items:center;justify-content:space-between;gap:8px;
}
.clock-block{display:flex;align-items:center;gap:8px;min-width:0}
.spark-mini{width:18px;height:18px;flex-shrink:0}
.clock-text{display:flex;align-items:baseline;gap:6px;white-space:nowrap}
.clock-time{font-size:16px;font-weight:800;letter-spacing:-0.3px;font-variant-numeric:tabular-nums}
.clock-date{font-size:11px;font-weight:600;color:var(--muted);letter-spacing:0.2px}

.telemetry-right{display:flex;align-items:center;gap:6px;flex-shrink:0}
.model-pill{
  display:inline-flex;align-items:center;gap:6px;
  padding:5px 10px;border-radius:999px;
  background:rgba(14,20,34,0.92);
  border:1px solid rgba(148,163,184,0.22);
  color:#cbd5e1;font-size:10.5px;font-weight:800;letter-spacing:.7px;text-transform:uppercase;
  cursor:pointer;transition:all .25s ease;
}
.pulse-dot{
  width:7px;height:7px;border-radius:50%;background:var(--muted);
  transition:background .25s ease,box-shadow .25s ease;
}
.model-pill.live{
  border-color:rgba(56,189,248,0.48);color:#e0f2fe;
  box-shadow:0 0 14px rgba(56,189,248,0.22);
}
.model-pill.live .pulse-dot{background:var(--cyan);box-shadow:0 0 8px var(--cyan)}

.model-pill.hydrogen{
  border-color:rgba(251,191,36,0.65);color:#fef3c7;
  background:rgba(120,53,15,0.28);
  box-shadow:0 0 18px rgba(251,191,36,0.34);
}
.model-pill.hydrogen .pulse-dot{background:var(--amber);box-shadow:0 0 10px var(--amber)}

.model-pill.neon{
  border-color:rgba(168,85,247,0.72);color:#f3e8ff;
  background:rgba(88,28,135,0.34);
  box-shadow:0 0 20px rgba(168,85,247,0.45);
}
.model-pill.neon .pulse-dot{background:var(--violet);box-shadow:0 0 10px var(--violet)}

.model-pill.connecting .pulse-dot{background:var(--amber)}
.model-pill.pulsing{animation:pillPulse 1.15s ease-in-out infinite}
@keyframes pillPulse{
  0%,100%{transform:scale(1);filter:brightness(1)}
  50%{transform:scale(1.04);filter:brightness(1.22)}
}

.cam-btn{
  width:30px;height:30px;border-radius:999px;
  border:1px solid var(--border);background:rgba(14,20,34,0.9);
  color:var(--muted);display:grid;place-items:center;cursor:pointer;padding:0;
}
.cam-btn svg{width:15px;height:15px}
.cam-btn.active{color:#fff;border-color:rgba(56,189,248,0.65);background:rgba(56,189,248,0.22)}

/* ==========================================================================
   ZONE 2: DYNAMIC HERO STAGE (~46% height / ~295px on R1)
   ========================================================================== */
.hero{
  position:relative;z-index:2;
  flex:1.05;min-height:220px;
  padding:4px 12px 6px;
  display:flex;flex-direction:column;
}
.hero-voice{
  flex:1;min-height:0;
  display:flex;flex-direction:column;align-items:center;justify-content:space-between;
}
.orb-wrap{
  position:relative;flex:1;min-height:110px;width:100%;
  display:flex;align-items:center;justify-content:center;cursor:pointer;
}
#orbCanvas{width:152px;height:152px;max-width:44vw;max-height:100%;display:block}
.spark-center{
  position:absolute;width:40px;height:40px;pointer-events:none;
  display:grid;place-items:center;transition:transform .25s ease;
}
.spark-center svg{
  width:34px;height:34px;
  filter:drop-shadow(0 0 14px rgba(56,189,248,0.75));
  animation:sparkIdle 4.5s ease-in-out infinite;
}
.app[data-state="talk"] .spark-center{transform:scale(1.18)}
.app[data-state="waiting"] .spark-center svg{animation:sparkSpin 1.7s linear infinite}
.app[data-state="playing"] .spark-center svg{animation:sparkPulse .85s ease-in-out infinite}
@keyframes sparkIdle{0%,100%{transform:scale(1);opacity:.92}50%{transform:scale(1.08);opacity:1}}
@keyframes sparkSpin{0%{transform:rotate(0deg) scale(1.04)}50%{transform:rotate(180deg) scale(.92)}100%{transform:rotate(360deg) scale(1.04)}}
@keyframes sparkPulse{0%,100%{transform:scale(1)}50%{transform:scale(1.22)}}

.hero-meta{width:100%;flex-shrink:0;display:flex;flex-direction:column;gap:5px}
.state-line{display:flex;align-items:center;justify-content:center;gap:8px;min-height:20px}
.state-label{font-size:12px;font-weight:700;letter-spacing:.6px;text-transform:uppercase;color:var(--muted)}
.tool-badge{
  display:inline-flex;align-items:center;gap:4px;
  padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;
  background:rgba(99,102,241,0.22);border:1px solid rgba(129,140,248,0.45);color:#e0e7ff;
}
.tool-badge[hidden]{display:none}
.caption-box{
  max-height:92px;overflow-y:auto;
  background:rgba(14,20,34,0.78);
  border:1px solid var(--border);border-radius:16px;
  padding:9px 12px;
  font-size:18px;font-weight:600;line-height:1.32;letter-spacing:-0.2px;
  color:#f8fafc;text-align:left;scrollbar-width:none;
}
.caption-box::-webkit-scrollbar{display:none}

/* Full-Bleed Stage Card */
.stage-card{
  position:absolute;inset:4px 12px 6px;z-index:5;
  display:flex;flex-direction:column;
  background:rgba(11,16,28,0.97);
  border:1px solid rgba(56,189,248,0.38);
  border-radius:18px;overflow:hidden;
  box-shadow:0 16px 40px rgba(0,0,0,0.65);
}
.stage-card[hidden]{display:none}
.stage-card[data-model="hydrogen"]{border-color:rgba(251,191,36,0.5)}
.stage-card[data-model="neon"]{border-color:rgba(168,85,247,0.55)}
.stage-card-head{
  display:flex;align-items:center;justify-content:space-between;gap:8px;
  padding:9px 11px 7px;border-bottom:1px solid var(--border);flex-shrink:0;
}
.stage-card-titles{display:flex;align-items:center;gap:7px;min-width:0}
.stage-badge{
  font-size:9.5px;font-weight:800;letter-spacing:.6px;text-transform:uppercase;
  padding:3px 7px;border-radius:999px;flex-shrink:0;
  background:rgba(56,189,248,0.18);color:#7dd3fc;
}
.stage-card[data-model="hydrogen"] .stage-badge{background:rgba(251,191,36,0.2);color:#fde68a}
.stage-card[data-model="neon"] .stage-badge{background:rgba(168,85,247,0.24);color:#e9d5ff}
.stage-title{margin:0;font-size:14px;font-weight:800;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.stage-close{
  width:26px;height:26px;border-radius:999px;border:1px solid var(--border);
  background:var(--surface-2);color:#e2e8f0;font-size:13px;font-weight:700;
  cursor:pointer;flex-shrink:0;display:grid;place-items:center;
}
.stage-card-body{
  flex:1;min-height:0;overflow-y:auto;padding:10px 12px;
  font-size:14.5px;line-height:1.45;color:#e2e8f0;scrollbar-width:none;
}
.stage-card-body::-webkit-scrollbar{display:none}
.stage-vision-img{
  width:100%;max-height:125px;object-fit:cover;border-radius:12px;
  border:1px solid var(--border);margin-bottom:8px;display:block;
}
.stage-sub{font-size:11.5px;color:var(--muted);margin-bottom:6px}
.stage-pre{margin:0;white-space:pre-wrap;word-break:break-word;font-family:inherit;font-size:14px;line-height:1.45}
.stage-link{
  display:inline-block;margin-top:8px;padding:6px 11px;border-radius:10px;
  background:rgba(56,189,248,0.18);border:1px solid rgba(56,189,248,0.4);
  color:#7dd3fc;font-size:12px;font-weight:700;text-decoration:none;
}

/* Camera Viewfinder Overlay */
.vision-box{
  position:absolute;inset:4px 12px 6px;border-radius:18px;overflow:hidden;
  background:#000;border:1px solid rgba(251,191,36,0.55);display:none;z-index:6;
}
.vision-box.active{display:block}
.vision-box video{width:100%;height:100%;object-fit:cover}
.vision-hud{position:absolute;inset:10px;pointer-events:none;border:1px solid rgba(251,191,36,0.35);border-radius:12px}
.vision-tag{
  position:absolute;top:8px;left:10px;font-size:10px;font-weight:800;letter-spacing:.7px;
  padding:3px 8px;border-radius:999px;background:rgba(6,8,15,0.78);color:var(--amber);
  border:1px solid rgba(251,191,36,0.45);
}
.vision-snap{
  position:absolute;bottom:10px;left:50%;transform:translateX(-50%);
  padding:6px 14px;border-radius:999px;border:0;font-size:11.5px;font-weight:800;
  background:var(--g-grad);color:#fff;cursor:pointer;
}

/* ==========================================================================
   ZONE 3: SCROLL-WHEEL DECK (~44% height / ~265px on R1)
   ========================================================================== */
.deck{
  position:relative;z-index:3;
  flex:0.95;min-height:215px;
  padding:4px 12px 10px;
  display:flex;flex-direction:column;gap:8px;
  border-top:1px solid rgba(148,163,184,0.10);
  background:linear-gradient(180deg,rgba(10,14,24,0.4) 0%,rgba(6,8,15,0.96) 100%);
}
.deck-home{flex:1;min-height:0;display:flex;flex-direction:column;gap:8px}
.deck-home[hidden]{display:none}

.deck-card{
  width:100%;text-align:left;cursor:pointer;
  background:var(--surface);border:1px solid var(--border);
  border-radius:15px;padding:10px 12px;color:var(--text);
  display:flex;flex-direction:column;gap:2px;
  transition:border-color .18s ease,background .18s ease,transform .12s ease;
}
.deck-card:active{transform:scale(0.99)}
.deck-card-top{display:flex;align-items:center;justify-content:space-between;gap:8px}
.deck-kicker{font-size:10px;font-weight:800;letter-spacing:.7px;text-transform:uppercase}
.kicker-cyan{color:var(--cyan)}
.kicker-violet{color:#c084fc}
.deck-badge{
  font-size:10.5px;font-weight:800;padding:1px 7px;border-radius:999px;
  background:var(--surface-2);color:#cbd5e1;border:1px solid var(--border);
}
.deck-badge.hot{background:rgba(56,189,248,0.22);color:#7dd3fc;border-color:rgba(56,189,248,0.45)}
.deck-card-title{font-size:14.5px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.deck-card-sub{font-size:12px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}

.action-row{
  display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-top:auto;flex-shrink:0;
}
.quick-pill{
  border:1px solid var(--border);background:var(--surface);color:#e2e8f0;
  border-radius:12px;padding:9px 4px;font-size:12px;font-weight:700;
  cursor:pointer;text-align:center;transition:all .15s ease;
}
.quick-pill:active{background:rgba(56,189,248,0.18)}

/* Contextual Drawer inside Zone 3 */
.deck-drawer{flex:1;min-height:0;display:flex;flex-direction:column;gap:7px}
.deck-drawer[hidden]{display:none}
.drawer-head{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-shrink:0}
.drawer-back,.drawer-refresh{
  border:1px solid var(--border);background:var(--surface);color:#e2e8f0;
  border-radius:999px;padding:4px 10px;font-size:11.5px;font-weight:700;cursor:pointer;
}
.drawer-title{font-size:13px;font-weight:800;letter-spacing:.3px;text-transform:uppercase;color:#cbd5e1}
.drawer-list{
  flex:1;min-height:0;overflow-y:auto;
  display:flex;flex-direction:column;gap:7px;scrollbar-width:none;
}
.drawer-list::-webkit-scrollbar{display:none}
.item-card{
  background:var(--surface);border:1px solid var(--border);
  border-radius:13px;padding:9px 11px;font-size:13.5px;line-height:1.38;
}
.task-row{display:flex;align-items:flex-start;gap:9px;cursor:pointer}
.task-box{
  width:18px;height:18px;border-radius:6px;flex-shrink:0;margin-top:1px;
  border:1.5px solid #475569;display:grid;place-items:center;font-size:11px;font-weight:800;
}
.task-row.done .task-box{background:var(--g-grad);border-color:transparent;color:#fff}
.task-row.done .task-text{text-decoration:line-through;color:var(--muted)}
.dream-btns{display:flex;gap:7px;margin-top:7px}
.dream-btns button{flex:1;padding:7px;border-radius:9px;border:0;font-size:12px;font-weight:700;cursor:pointer}
.btn-approve{background:var(--g-grad);color:#fff}
.btn-skip{background:var(--surface-2);color:var(--muted);border:1px solid var(--border)!important}
.out-row{cursor:pointer;width:100%;text-align:left;color:var(--text)}
.out-title{font-size:14px;font-weight:700}
.out-meta{font-size:11px;color:var(--muted);margin-top:2px}
.empty{color:var(--muted);font-size:13px;text-align:center;padding:18px 8px}

/* Web PTT Button (hidden on native R1) */
#talk{
  width:100%;flex-shrink:0;border:0;border-radius:14px;padding:11px 14px;
  font-size:14px;font-weight:700;color:#fff;background:var(--g-grad);
  cursor:pointer;touch-action:none;display:flex;align-items:center;justify-content:center;gap:7px;
  box-shadow:0 6px 20px rgba(66,133,244,0.3);
}
#talk:disabled{background:#1e293b;color:#64748b;box-shadow:none;cursor:default}
#talk.active{box-shadow:0 0 0 3px rgba(56,189,248,0.48);filter:brightness(1.12)}
body.native-r1 #talk{display:none!important}

/* R1 Scroll-Wheel Cyan Focus Ring */
.r1-focus{
  outline:2.5px solid #38bdf8!important;
  outline-offset:2px;
  box-shadow:0 0 16px rgba(56,189,248,0.52)!important;
}
'''

FILES["web/app.js"] = '''/* Gemini Charm v7.0 — R1 Appliance Controller */
const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));

const app = $('#app');
const clockTime = $('#clockTime'), clockDate = $('#clockDate');
const modelPill = $('#modelPill'), modelLabel = $('#modelLabel');
const camBtn = $('#camBtn'), orbWrap = $('#orbWrap');
const statusEl = $('#status'), msgEl = $('#message'), captionBox = $('#captionBox');
const toolChip = $('#toolChip'), toolLabel = $('#toolLabel');
const stageCard = $('#stageCard'), stageBadge = $('#stageBadge'), stageTitle = $('#stageTitle'), stageBody = $('#stageBody'), stageClose = $('#stageClose');
const visionBox = $('#visionBox'), visionVideo = $('#visionVideo'), visionSnap = $('#visionSnap');
const deckHome = $('#deckHome'), deckDrawer = $('#deckDrawer'), drawerTitle = $('#drawerTitle'), drawerList = $('#drawerList');
const deckDreamCard = $('#deckDreamCard'), deckDreamBadge = $('#deckDreamBadge'), deckDreamTitle = $('#deckDreamTitle'), deckDreamSub = $('#deckDreamSub');
const deckOutputCard = $('#deckOutputCard'), deckOutputBadge = $('#deckOutputBadge'), deckOutputTitle = $('#deckOutputTitle'), deckOutputSub = $('#deckOutputSub');
const talk = $('#talk'), talkLabel = $('#talkLabel');

let ws = null, ctx = null, workletLoaded = false, stream = null, node = null, camStream = null;
let startAt = 0, held = false, phase = 'off', activeModel = 'live', timer = null, readyTimer = null, toolTimer = null, retryTimer = null, retryMs = 2000;
let answer = '', savedToken = localStorage.getItem('charm_token') || '';
let audioEnergy = 0, targetEnergy = 0, orbTick = 0;
let currentDrawer = null, latestOutputSlug = null, r1FocusIdx = -1, camCloseTimer = null;

function esc(str) {
  return String(str || '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
}

/* ---------- Live Telemetry Clock ---------- */
function tickClock() {
  const d = new Date();
  clockTime.textContent = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  clockDate.textContent = d.toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' });
}
tickClock();
setInterval(tickClock, 15000);

/* ---------- Reactive Gemini Orb ---------- */
const canvas = $('#orbCanvas'), c2d = canvas.getContext('2d');
const MODEL_PALETTES = {
  live:     ['rgba(56,189,248,0.75)', 'rgba(99,102,241,0.62)', 'rgba(168,85,247,0.52)'],
  hydrogen: ['rgba(251,191,36,0.85)', 'rgba(245,158,11,0.65)', 'rgba(56,189,248,0.45)'],
  neon:     ['rgba(192,132,252,0.88)', 'rgba(168,85,247,0.72)', 'rgba(99,102,241,0.58)'],
};
function renderOrb() {
  orbTick += 0.024;
  audioEnergy += (targetEnergy - audioEnergy) * 0.18;
  const w = canvas.width, h = canvas.height, cx = w / 2, cy = h / 2;
  c2d.clearRect(0, 0, w, h);
  const isTalk = phase === 'talk', isPlay = phase === 'playing', isWait = phase === 'waiting';
  const baseR = 64 + audioEnergy * 28 + (isPlay ? Math.sin(orbTick * 5) * 7 : Math.sin(orbTick * 1.6) * 3.5);
  const glow0 = activeModel === 'neon' ? 'rgba(168,85,247,0.48)'
    : activeModel === 'hydrogen' ? 'rgba(251,191,36,0.44)'
    : isTalk ? 'rgba(56,189,248,0.46)' : isPlay ? 'rgba(168,85,247,0.42)' : 'rgba(66,133,244,0.28)';
  const grad = c2d.createRadialGradient(cx, cy, baseR * 0.12, cx, cy, baseR * 1.75);
  grad.addColorStop(0, glow0);
  grad.addColorStop(0.55, 'rgba(99,102,241,0.16)');
  grad.addColorStop(1, 'rgba(6,8,15,0)');
  c2d.fillStyle = grad;
  c2d.beginPath(); c2d.arc(cx, cy, baseR * 1.75, 0, Math.PI * 2); c2d.fill();

  const strokes = MODEL_PALETTES[activeModel] || MODEL_PALETTES.live;
  for (let r = 0; r < 3; r++) {
    c2d.beginPath();
    const speed = isWait ? 3.2 : isTalk ? 2.4 : isPlay ? 2.0 : 0.88;
    const shift = orbTick * speed + r * 2.1;
    const radius = baseR * (0.76 + r * 0.14);
    for (let a = 0; a <= Math.PI * 2 + 0.12; a += 0.12) {
      const wobble = Math.sin(a * 3 + shift) * (3.5 + audioEnergy * 14) + Math.cos(a * 5 - shift * 1.3) * (2 + audioEnergy * 7);
      const x = cx + Math.cos(a) * (radius + wobble);
      const y = cy + Math.sin(a) * (radius + wobble);
      if (a === 0) c2d.moveTo(x, y); else c2d.lineTo(x, y);
    }
    c2d.closePath();
    c2d.strokeStyle = strokes[r];
    c2d.lineWidth = r === 0 ? 2.6 : 1.7;
    c2d.stroke();
  }
  requestAnimationFrame(renderOrb);
}
requestAnimationFrame(renderOrb);

/* ---------- Telemetry Model Pill ---------- */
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
  else if (st === 'waiting') { talk.disabled = true; talk.classList.remove('active'); talkLabel.textContent = 'Thinking…'; targetEnergy = 0.36; }
  else if (st === 'playing') { talk.disabled = true; talk.classList.remove('active'); talkLabel.textContent = 'Gemini speaking…'; targetEnergy = 0.65; }
  else if (st === 'connecting') { talk.disabled = true; talk.classList.remove('active'); talkLabel.textContent = 'Connecting…'; targetEnergy = 0.2; }
  else { talk.disabled = false; talk.classList.remove('active'); talkLabel.textContent = 'Tap to reconnect'; targetEnergy = 0; }
}

function showTool(label) {
  clearTimeout(toolTimer);
  toolLabel.textContent = label;
  toolChip.hidden = false;
  toolTimer = setTimeout(() => { toolChip.hidden = true; }, 4500);
}

/* ---------- Dynamic Hero Stage Cards ---------- */
function openStageCard(card) {
  const model = card.model || 'live';
  stageCard.dataset.model = model;
  const badgeMap = { vision: 'HYDROGEN · VISION', search: 'HYDROGEN · WEB', deep_think: 'NEON · THINK', output: 'NEON · DRIVE DOC' };
  stageBadge.textContent = badgeMap[card.kind] || model.toUpperCase();
  stageTitle.textContent = card.title || 'Charm';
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

/* ---------- REST API & Deck Refresh ---------- */
async function apiFetch(path, opts = {}) {
  const headers = { 'Content-Type': 'application/json', ...(opts.headers || {}) };
  if (savedToken) headers['Authorization'] = 'Bearer ' + savedToken;
  const res = await fetch(path, { ...opts, headers });
  if (!res.ok) throw new Error(res.status);
  return res.json();
}

async function refreshDeckSummary() {
  try {
    const st = await apiFetch('/api/state');
    const pending = st.pending_dreams || 0;
    const tasks = st.open_tasks || 0;
    const totalAlerts = pending + tasks;
    deckDreamBadge.textContent = String(totalAlerts);
    deckDreamBadge.classList.toggle('hot', totalAlerts > 0);
    if (pending > 0) {
      deckDreamTitle.textContent = `${pending} dream proposal${pending > 1 ? 's' : ''} waiting`;
      deckDreamSub.textContent = tasks ? `${tasks} open heartbeat task${tasks > 1 ? 's' : ''}` : 'Select to approve or skip';
      deckDreamCard.dataset.open = 'dreams';
    } else if (tasks > 0) {
      deckDreamTitle.textContent = `${tasks} open heartbeat task${tasks > 1 ? 's' : ''}`;
      deckDreamSub.textContent = 'Select to check off tasks';
      deckDreamCard.dataset.open = 'tasks';
    } else {
      deckDreamTitle.textContent = 'All caught up';
      deckDreamSub.textContent = 'No pending dreams or open tasks';
      deckDreamCard.dataset.open = 'tasks';
    }

    deckOutputBadge.textContent = String(st.outputs_count || 0);
    deckOutputBadge.classList.toggle('hot', (st.outputs_count || 0) > 0);
    if (st.latest_output) {
      latestOutputSlug = st.latest_output.slug;
      deckOutputTitle.textContent = st.latest_output.title || st.latest_output.slug;
      deckOutputSub.textContent = st.latest_output.summary || st.latest_output.drive_path || 'Open Neon Drive document';
    } else if (st.last_vision) {
      latestOutputSlug = null;
      deckOutputTitle.textContent = 'Last Vision Capture';
      deckOutputSub.textContent = st.last_vision.analysis || '';
    } else {
      latestOutputSlug = null;
      deckOutputTitle.textContent = 'No Drive files yet';
      deckOutputSub.textContent = 'Ask Charm to create a Drive doc';
    }
  } catch { /* silent until auth/online */ }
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

async function openDrawer(kind) {
  currentDrawer = kind;
  deckHome.hidden = true;
  deckDrawer.hidden = false;
  r1FocusIdx = -1;
  const titles = { tasks: 'Heartbeat Tasks', dreams: 'Dream Proposals', outputs: 'Neon Drive Outputs', memory: 'Memory' };
  drawerTitle.textContent = titles[kind] || kind;
  drawerList.innerHTML = '<div class="empty">Loading…</div>';

  try {
    if (kind === 'tasks') {
      const data = await apiFetch('/api/heartbeat');
      const items = data.items || [];
      if (!items.length) { drawerList.innerHTML = '<div class="empty">No heartbeat tasks yet.</div>'; return; }
      drawerList.innerHTML = items.map(it =>
        `<div class="item-card task-row ${it.done ? 'done' : ''}" data-line="${it.line}">
          <div class="task-box">${it.done ? '✓' : ''}</div>
          <div class="task-text">${esc(it.text)}</div>
        </div>`
      ).join('');
      drawerList.querySelectorAll('.task-row').forEach(el => {
        el.onclick = async () => {
          await apiFetch('/api/heartbeat/toggle', { method: 'POST', body: JSON.stringify({ line: Number(el.dataset.line) }) });
          openDrawer('tasks');
          refreshDeckSummary();
        };
      });
    } else if (kind === 'dreams') {
      const data = await apiFetch('/api/dreams/pending');
      const items = data.proposals || [];
      if (!items.length) { drawerList.innerHTML = '<div class="empty">All dream proposals reviewed.</div>'; return; }
      drawerList.innerHTML = items.map(p =>
        `<div class="item-card">
          <div>${esc(p.text)}</div>
          <div class="dream-btns">
            <button class="btn-approve" data-file="${esc(p.file)}" data-text="${encodeURIComponent(p.text)}" data-act="approve">Promote</button>
            <button class="btn-skip" data-file="${esc(p.file)}" data-text="${encodeURIComponent(p.text)}" data-act="skip">Skip</button>
          </div>
        </div>`
      ).join('');
      drawerList.querySelectorAll('button').forEach(btn => {
        btn.onclick = async () => {
          await apiFetch('/api/dreams/approve', {
            method: 'POST',
            body: JSON.stringify({ file: btn.dataset.file, text: decodeURIComponent(btn.dataset.text), approve: btn.dataset.act === 'approve' }),
          });
          openDrawer('dreams');
          refreshDeckSummary();
        };
      });
    } else if (kind === 'outputs') {
      const data = await apiFetch('/api/outputs');
      const items = data.outputs || [];
      if (!items.length) { drawerList.innerHTML = '<div class="empty">No Neon Drive files in outputs/ yet.</div>'; return; }
      drawerList.innerHTML = items.map(o =>
        `<button class="item-card out-row" type="button" data-slug="${esc(o.slug)}">
          <div class="out-title">${esc(o.title)}</div>
          <div class="out-meta">${esc(o.created || '')} · ${esc(o.summary || o.file)}</div>
        </button>`
      ).join('');
      drawerList.querySelectorAll('.out-row').forEach(btn => {
        btn.onclick = () => openOutputBySlug(btn.dataset.slug);
      });
    }
  } catch {
    drawerList.innerHTML = '<div class="empty">Syncing with Gemini Charm Cloud…</div>';
  }
}

function closeDrawer() {
  currentDrawer = null;
  deckDrawer.hidden = true;
  deckHome.hidden = false;
  r1FocusIdx = -1;
}

$('#drawerBack').onclick = closeDrawer;
$('#drawerRefresh').onclick = () => { if (currentDrawer) openDrawer(currentDrawer); };

deckDreamCard.onclick = () => openDrawer(deckDreamCard.dataset.open || 'dreams');
deckOutputCard.onclick = () => {
  if (latestOutputSlug) openOutputBySlug(latestOutputSlug);
  else openDrawer('outputs');
};
$$('#deckActions .quick-pill').forEach(btn => {
  btn.onclick = () => {
    const act = btn.dataset.act;
    if (act === 'vision') window.charmCaptureVision();
    else openDrawer(act);
  };
});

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
function disconnect(reason = 'Reconnecting to Gemini Cloud…') {
  held = false; clearTimeout(timer); clearTimeout(readyTimer); stopMic(); node?.disconnect(); node = null;
  if (ws?.readyState === 1) { try { ws.send('{"type":"sleep"}'); } catch {} }
  ws?.close(); ws = null;
  setModelState('offline', 'OFFLINE', false);
  setState('off', 'Offline', reason);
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
  setState('playing', 'Gemini speaking');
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
  setState('connecting', 'Connecting…', 'Linking to Gemini Charm Cloud…');
  try {
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const protocols = savedToken ? ['charm', 'bearer.' + savedToken] : ['charm'];
    const socket = new WebSocket(`${proto}//${location.host}/ws`, protocols);
    ws = socket; ws.binaryType = 'arraybuffer';
    socket.onclose = e => { if (ws === socket) disconnect(e.reason || 'Connection paused. Reconnecting…'); };
    socket.onmessage = e => {
      if (ws !== socket) return;
      if (typeof e.data !== 'string') return play(new Int16Array(e.data));
      const m = JSON.parse(e.data);
      if (m.type === 'ready') {
        retryMs = 2000;
        setModelState('live', 'LIVE', false);
        setState('ready', 'Ready', 'Hold R1 side key to talk.');
        refreshDeckSummary();
      }
      if (m.type === 'model_state') setModelState(m.model, m.label, !!m.pulse);
      if (m.type === 'stage_card') openStageCard(m);
      if (m.type === 'state_dirty') {
        refreshDeckSummary();
        if (currentDrawer) openDrawer(currentDrawer);
      }
      if (m.type === 'charm') {
        answer += m.text;
        msgEl.textContent = answer;
        captionBox.scrollTop = captionBox.scrollHeight;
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
      if (m.type === 'empty_turn') setState('ready', 'Didn’t catch that', 'Try speaking again.');
      if (m.type === 'done') {
        const waitMs = ctx ? Math.max(0, startAt - ctx.currentTime) * 1000 + 80 : 80;
        readyTimer = setTimeout(() => { if (ws === socket) setState('ready', 'Ready'); }, waitMs);
      }
    };
  } catch { disconnect('Could not reach Gemini Charm Cloud. Retrying…'); }
}

async function press() {
  if (phase === 'off') { connect(); return; }
  if (phase !== 'ready' || !ws || ws.readyState !== 1) return;
  closeStageCard();
  held = true; phase = 'permission'; const socket = ws;
  setState('permission', 'Opening mic…');
  try {
    await ensureAudio();
    const audio = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 }, video: false });
    if (socket !== ws || !held) { audio.getTracks().forEach(t => t.stop()); if (socket === ws) setState('ready', 'Ready'); return; }
    stream = audio; answer = '';
    const processor = new AudioWorkletNode(ctx, 'mic'); node = processor;
    processor.port.onmessage = ({ data }) => {
      if (ws !== socket || node !== processor) return;
      if (data === null) { processor.disconnect(); node = null; if (ws.readyState === 1) ws.send('{"type":"activityEnd"}'); return; }
      if (ws.readyState === 1) ws.send(data);
      const samples = new Int16Array(data); let peak = 0;
      for (let i = 0; i < samples.length; i += 8) { const v = Math.abs(samples[i]); if (v > peak) peak = v; }
      targetEnergy = Math.min(1, peak / 3200);
    };
    ws.send('{"type":"activityStart"}');
    ctx.createMediaStreamSource(stream).connect(node).connect(ctx.destination);
    setState('talk', 'Listening…', 'Release when finished speaking.');
    timer = setTimeout(release, 59000);
  } catch { if (socket === ws) disconnect('Microphone permission unavailable.'); }
}
function release() {
  held = false;
  if (phase !== 'talk') return;
  clearTimeout(timer);
  setState('waiting', 'Thinking…', '');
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
  if (!wasOpen) camCloseTimer = setTimeout(() => { if (camStream) toggleCamera(); }, 4500);
};

/* ---------- R1 Hardware Wheel & Side-Button Hooks ---------- */
window.charmPTT = pressed => { if (pressed) press(); else release(); };
function getFocusables() {
  const scope = !stageCard.hidden
    ? stageCard.querySelectorAll('#stageClose, a[href]')
    : !deckDrawer.hidden
      ? deckDrawer.querySelectorAll('#drawerBack, #drawerRefresh, .task-row, .out-row, .dream-btns button')
      : deckHome.querySelectorAll('.deck-card, .quick-pill');
  return Array.from(scope).filter(el => el.offsetParent !== null);
}
window.charmWheel = delta => {
  // If Stage Card is open and scrollable, scroll it smoothly before stepping focus
  if (!stageCard.hidden && stageBody.scrollHeight > stageBody.clientHeight + 8) {
    const prev = stageBody.scrollTop;
    stageBody.scrollTop += (delta > 0 ? 72 : -72);
    if (stageBody.scrollTop !== prev) return;
  }
  const items = getFocusables();
  if (!items.length) return;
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
window.charmWake = () => { if (!ws || ws.readyState > 1) connect(); else refreshDeckSummary(); };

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
    print(f"Installing Gemini Charm v7.0 into {BASE} ...")
    backup_dir = BASE / "backup" / "v6_1"
    backup_dir.mkdir(parents=True, exist_ok=True)
    for fname in (
        "relay.py", "drive_sync.py", "init_memory.py", "memory_store.py",
        "dream_runner.py", "cloud_start.sh", "gemini_charm_simulator.html",
    ):
        src = BASE / fname
        dst = backup_dir / fname
        if src.exists() and not dst.exists():
            shutil.copy2(src, dst)
            print(f"  backed up {fname} -> backup/v6_1/{fname}")

    for rel, content in FILES.items():
        target = BASE / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        print(f"  wrote {rel} ({len(content.encode('utf-8'))} B)")

    cs = BASE / "cloud_start.sh"
    cs.chmod(cs.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    print("\nGemini Charm v7.0 installed successfully!")


if __name__ == "__main__":
    main()