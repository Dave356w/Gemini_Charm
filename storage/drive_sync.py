import argparse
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
    safe = name.replace("'", "\\'")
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


_sync_lock_map: dict[int, asyncio.Lock] = {}


def _get_sync_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    key = id(loop)
    lock = _sync_lock_map.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _sync_lock_map[key] = lock
    return lock


async def sync_drive_now(timeout: float = 25.0) -> None:
    account = os.getenv("CHARM_DRIVE_ACCOUNT", "personal")
    if not (SECRETS_DIR / f"drive_token_{account}.json").exists():
        return
    async with _get_sync_lock():
        proc = None
        try:
            proc = await asyncio.create_subprocess_exec(
                sys.executable, "-m", "storage.drive_sync", "--account", account,
                cwd=str(ROOT),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, err_bytes = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            if proc.returncode != 0:
                err_txt = (err_bytes or b"").decode("utf-8", errors="replace").strip()[:600]
                print(f"[drive_sync] failed (exit {proc.returncode}): {err_txt}")
        except asyncio.TimeoutError:
            if proc is not None and proc.returncode is None:
                proc.kill()
                await proc.wait()
            print(f"[drive_sync] timed out after {timeout}s")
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
