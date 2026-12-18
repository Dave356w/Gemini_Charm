# Gemini Charm — Build Spec (v7.4)

> Architecture & operational reference for `Dave356w/Gemini_Charm`.
> Live deployment state (current revision, commit, scheduler status, APK) is auto-generated into `LIVE_STATE.md` via `./scripts/snapshot_spec.sh`.

## 1. Runtime Architecture
- **GCP Project / Region:** `gen-lang-client-0655137848` · `us-central1`
- **Primary Voice Backend (Cloud Run Service):** `gemini-charm`
  - Service Account: `charm-runner@gen-lang-client-0655137848.iam.gserviceaccount.com`
  - Sizing: `1 vCPU`, `512 MiB`, `--min-instances=1`, `--max-instances=1`, `--timeout=3600`
  - Live Model: `LIVE_MODEL=gemini-live-1` · Fast Model: `CHARM_FAST_MODEL=gemini-4-hydrogen` · Deep Model: `CHARM_DEEP_MODEL=gemini-4-neon`
- **Sandboxed Async Worker (Cloud Run Job):** `charm-worker`
  - Service Account: `charm-worker@gen-lang-client-0655137848.iam.gserviceaccount.com`
  - Sizing: `2 vCPU`, `4 GiB`, `WORKER_DEADLINE_S=540`, `task-timeout=600s`, `max-retries=0`
  - Callback: POSTs finished Markdown report + Stage Card summary to `POST /api/worker/complete` (Bearer `CHARM_TOKEN`) so `server.py` writes `outputs/YYYYMMDD-HHMMSS-<slug>-<task_id>.md`, updates `HEARTBEAT.md`, broadcasts `stage_card` + `state_dirty`, and runs `drive_sync.sync_drive_now`.

## 2. Cloud Scheduler Jobs (`us-central1`)
- **`charm-watch-poll`** (`*/15 * * * *` `Etc/UTC`): `POST /cron/watch` (Bearer `CRON_SECRET`) — checks active SQLite watches with silence-on-no-change + SHA-256 fingerprint dedupe.
- **`charm-morning-brief`** (`15 7 * * *` `America/Los_Angeles`): triggers `charm-worker` (`TASK_ID=morning-brief`) for GitHub (`Dave356w/-nfl-top25-rankings`, `Dave356w/Gemini_Charm`), Calendar (2 days), Tasks, and unread Gmail (2 days, run last).
- **`charm-nightly-dream`** (`55 23 * * *` `America/Chicago`): `POST /cron/dream` (Bearer `CRON_SECRET`) — runs `router/neon.py:run_dream()`.

## 3. Storage, Memory & Nightly Dream Loop
- **SQLite (`memory.db`, `WAL`, `timeout=10.0`):** `memory_fts` (FTS5), `jobs`, `approvals`, `watches`.
- **Google Drive Tree (`GeminiCharm/`, narrow `drive.file` scope):**
  - `core/`: `persona.md`, `profile.md`, `preferences.md` (**Tier 2 protected** — never silently rewritten)
  - `memory/`: `facts.md`, `projects.md`, `people.md`, `people/INDEX.md`
  - `daily/`: `YYYY-MM-DD.md` voice turn logs
  - `dreams/approved/`: nightly reflection outputs
  - `outputs/`: `charm-worker` reports (`ALLOWED_OUTPUT_FOLDERS = {"outputs"}` + `is_relative_to()`)
  - `state/`: `session_checkpoint.md` (~70% compaction checkpoint)
- **Nightly Dream (`router/neon.py`):** Reads `facts.md`, `projects.md`, and `people.md`; applies dated in-place `REPLACE:` edits across all three files; routes new voice-confirmed promotions via `[projects]`, `[people]`, or default `facts.md`; ignores untrusted external tool outputs; syncs to Drive.

## 4. Live Voice Guardrails & Tools
- **Session Compaction & Budget (`router/live.py`):** `COMPACT_CHAR_THRESHOLD=12000`, `KEEP_RECENT_TURNS=6`, `MAX_TOOLS_PER_TURN=6`.
- **Proactive Watches (`tools/registry.py`):** `set_watch`, `clear_watch`.
- **Async Worker (`tools/agent_worker.py`):** `dispatch_agent_task` (Tier 2 Approve/Cancel modal when `mode != "readonly"`, 40 s timeout).
- **Apps Script Workspace Bridge (`Charm Bridge`):**
  - Voice tools (7): `list_calendar_events`, `create_calendar_event`, `list_google_tasks`, `add_google_task`, `complete_google_task`, `search_gmail`, `draft_gmail` (draft-only; writes gated by Tier 2 modal).
  - Worker bridge secret (`charm-worker-bridge-secret`): strictly read-only (`list_calendar_events`, `list_google_tasks`, `search_gmail` with `email_derived: true`).

## 5. Key API Endpoints (`server.py`)
- `GET /api/jobs` · `GET /api/approvals` · `GET /api/watches` (Bearer `CHARM_TOKEN`)
- `POST /api/worker/complete` (Bearer `CHARM_TOKEN`)
- `POST /cron/watch` · `POST /cron/dream` (Bearer `CRON_SECRET`)

## 6. Secret Manager Names (values never stored in repo)
- `charm-gemini-api-key`, `charm-token`, `charm-cron-secret`, `charm-workspace-url`, `charm-workspace-secret`, `charm-worker-bridge-secret`, `charm-drive-token-personal`, `charm-github-pat`
- **Git Auth (any machine with `gcloud`):**
  `git config --global credential.helper '!f() { [ "$1" = "get" ] && echo "username=dave356w" && echo "password=$(gcloud secrets versions access latest --secret=charm-github-pat)"; }; f'`

## 7. Rabbit R1 Native Launcher (`com.charm.launcher`)
- Hardware/OS: Unlocked Rabbit R1, AOSP API 34 `userdebug`, `480x640` @ `180 dpi`, WebView 137, 2 cameras (Back/Front).
- UI/Controls (v7.3 APK): Full-Bleed Living Gemini Orb, 2-tab dock (`TALK` & `TASKS`), forward/selfie camera toggle, top-third hold + wheel silent volume, global YT/YT Music wheel volume (`LockService`), global double-tap `F12` sleep, AirPods single-squeeze PTT toggle.
- Gotchas: Keep `.bak` files out of `res/xml/` and `src/com/charm/launcher/`; always re-enable `LockService` accessibility after `adb shell am force-stop com.charm.launcher`.
