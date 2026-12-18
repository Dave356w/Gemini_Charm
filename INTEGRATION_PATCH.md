# Gemini Charm v7.4 — Cloud Run Jobs Agent Worker Integration

## Architecture Overview
```
Rabbit R1 (Voice / 2-Tab UI)
   │  WebSocket (gemini-live-1)
   ▼
gemini-charm (Cloud Run Service, 512Mi, --min-instances=1)
   ├── tools/agent_worker.py  ──► Cloud Run Jobs API (:run)
   │                                  │
   │                                  ▼
   │                         charm-worker (Cloud Run Job, 2 vCPU / 4 GiB, $0 idle)
   │                           • gemini-4-neon bounded ReAct loop (MAX_STEPS=12)
   │                           • non-root bash, git, Python/pandas, GitHub API, read-only Workspace
   │                           • NO Drive OAuth, NO Gmail send
   │                           • Gmail lock: after search_gmail, run_shell + fetch_url are off for the run
   │                                  │
   └── POST /api/worker/complete ◄────┘  (Bearer CHARM_TOKEN)
          • Saves YAML-frontmatter report to /tmp/charm/outputs/
          • Calls existing sync_drive_now() (drive.file scope intact)
          • Dedupe: ignores callback replays; repeat news is saved but not pushed
          • Adds summary to TASKS + pushes live Stage Card to R1
```

---

## Step 1: Drop Files Into `~/charm/`
Copy from this kit into your Chromebook repo:
- `~/charm/worker/Dockerfile`
- `~/charm/worker/requirements.txt`
- `~/charm/worker/runner.py`
- `~/charm/tools/agent_worker.py`
- `~/charm/tools/worker_dedupe.py`

---

## Step 2: Wire Two Small Hooks in `~/charm/`

### A. `tools/registry.py` — Register `dispatch_agent_task`
Add a voice tool declaration:
- **Name:** `dispatch_agent_task`
- **Args:** `goal` (required string), `mode` (`"readonly"` default, or `"write"`), `repo_hint` (optional string, e.g. `"Dave356w/NFL-MODEL"`)
- **Tiering:**
  - If `mode != "readonly"`, gate with your existing `await _request_tier2_approval(...)` modal on the R1.
    Note: the worker holds no write credentials. `write` mode lets it edit a local clone and return a
    unified diff in the report for you to apply; it cannot push or change anything itself.
  - Otherwise dispatch directly via `await dispatch_worker_job_async(goal, mode, repo_hint)` and return immediately so `gemini-live-1` speaks a short ack without blocking the voice loop.

### B. `server.py` — Add `POST /api/worker/complete`
Copy `tools/worker_dedupe.py` next to `tools/agent_worker.py`. It decides two things:
- **Replay** (the worker retried a callback you already processed) → acknowledged, nothing written or pushed.
- **Repeat news** (a new run whose Stage Card summary matches one from the last 24 h, e.g. an
  unchanged morning brief) → report saved to `outputs/` + Drive, **no R1 push**. Matching is
  on normalized wording, so a reworded repeat still pushes. Error reports always push.

```python
from tools.worker_dedupe import DedupeStore, delivery_key

DATA_DIR = Path(os.environ.get("CHARM_DATA_DIR", "/tmp/charm"))
WORKER_DEDUPE = DedupeStore(DATA_DIR / "state" / "worker_dedupe.json")

@app.post("/api/worker/complete")
async def worker_complete(request: Request):
    token = os.environ.get("CHARM_TOKEN", "")
    if not token:  # never accept "Bearer " when the secret is unset
        raise HTTPException(status_code=503, detail="CHARM_TOKEN not configured")
    auth = request.headers.get("authorization", "").encode()
    if not hmac.compare_digest(auth, f"Bearer {token}".encode()):
        raise HTTPException(status_code=401, detail="Unauthorized")

    data = await request.json()
    task_id = re.sub(r"[^A-Za-z0-9_-]+", "-", str(data.get("task_id", "task")))[:64] or "task"
    title = str(data.get("title", task_id))[:200]
    summary = str(data.get("summary", ""))[:500]
    markdown = str(data.get("markdown", ""))[:200_000]
    status = "error" if data.get("status") == "error" else "done"
    email_derived = data.get("email_derived") is True

    verdict = WORKER_DEDUPE.check_and_record(delivery_key(data), summary, status)
    if verdict.replay:
        return {"ok": True, "duplicate": True}

    # 1. Write YAML-frontmatter report. Timestamp + task_id in the filename: a recurring
    #    job has a fixed task_id ("morning-brief"), so task_id alone would overwrite daily.
    now = datetime.datetime.now(datetime.timezone.utc)
    created = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "report"
    out_path = DATA_DIR / "outputs" / f"{now:%Y%m%d-%H%M%S}-{slug}-{task_id}.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        f"---\ntitle: {json.dumps(title)}\ncreated: {created}\nstatus: {json.dumps(status)}\n"
        f"task_id: {json.dumps(task_id)}\nemail_derived: {json.dumps(email_derived)}\n"
        f"repeat: {json.dumps(verdict.repeat_content)}\nsummary: {json.dumps(summary)}\n---\n\n{markdown}\n",
        encoding="utf-8",
    )

    # 2. Always sync to Drive (preserves drive.file scope)
    await sync_drive_now()

    # 3. Stage Card / TASKS only when it is news
    if verdict.push:
        card_label = "From email: " if email_derived else ""  # injected text can reach the summary
        # push_stage_card(f"{card_label}{summary}", file=out_path.name)  # your existing R1 push
        # + append to state/cards.json or heartbeat.json
    return {"ok": True, "file": out_path.name, "pushed": verdict.push,
            "repeat": verdict.repeat_content}
```
Dedupe state lives in `CHARM_DATA_DIR` and is per instance: with `--max-instances` above 1,
or after a restart that clears `/tmp`, the worst case is a duplicate card, never a lost report.

In the voice tool handler, call `await dispatch_worker_job_async(goal, mode, repo_hint)`,
not the sync `dispatch_worker_job` — the sync version makes two blocking HTTP calls.

### C. Apps Script bridge — worker secret + snippet-only Gmail
The worker's read-only rule is enforced in `runner.py` today; enforce it in the bridge too, with
a secret only the worker holds. Add two Script Properties (Project Settings → Script Properties):
`CHARM_SECRET` (your existing full-access secret) and `WORKER_SECRET` (new; generate with
`openssl rand -hex 32`). Then put this guard at the top of your existing `doPost`:

```javascript
const WORKER_ACTIONS = ["list_calendar_events", "list_google_tasks", "search_gmail"];

function safeEquals_(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

// Worker version of search_gmail: headers + short snippet only, recent, never spam/trash.
function workerSearchGmail_(params) {
  const userQuery = String((params && params.query) || "").replace(/[(){}]/g, " ").slice(0, 200);
  const query = `(${userQuery}) newer_than:7d -in:spam -in:trash`;
  const max = Math.min(Number((params && params.max) || 20), 20);
  return GmailApp.search(query, 0, max).map((t) => {
    const m = t.getMessages().pop();
    return {
      from: m.getFrom(),
      subject: m.getSubject(),
      date: m.getDate().toISOString(),
      snippet: m.getPlainBody().replace(/\s+/g, " ").slice(0, 300),
      unread: t.isUnread(),
    };
  });
}

function doPost(e) {
  const body = JSON.parse(e.postData.contents || "{}");
  const props = PropertiesService.getScriptProperties();
  const isWorker = safeEquals_(body.secret, props.getProperty("WORKER_SECRET"));
  const isCharm = !isWorker && safeEquals_(body.secret, props.getProperty("CHARM_SECRET"));
  if (!isWorker && !isCharm) return json_({ error: "unauthorized" });

  if (isWorker) {
    if (WORKER_ACTIONS.indexOf(body.action) === -1) return json_({ error: "action not allowed for worker" });
    if (body.action === "search_gmail") return json_({ threads: workerSearchGmail_(body.params) });
    // calendar/tasks: fall through to your existing read handlers below
  }

  // ... your existing action dispatch, unchanged ...
}
```
Redeploy the web app (**Deploy → Manage deployments → Edit → New version**) so the URL stays the same.
Stripping `(){}` and appending the filters at the top level means a query like
`x) OR (in:spam` cannot widen the search.

---

## Step 3: Deploy `charm-worker` Job on GCP (`us-central1`)

### 1. Optional: store a fine-grained **read-only** GitHub PAT for `Dave356w/*`
Create this first so the secret-binding loop in step 2 succeeds cleanly:
```bash
printf '%s' 'YOUR_READONLY_GITHUB_PAT' | \
  gcloud secrets create charm-github-pat --data-file=- --project=gen-lang-client-0655137848
```
*(Skip this step and drop `charm-github-pat` from step 2 and step 3 if you don't need private repo access.)*

### 2. Create a dedicated, near-zero-privilege worker service account (one-time)
The worker runs model-driven bash. Any shell in Cloud Run can mint an access token for the
job's service account from the metadata server, so **do not run the worker as `charm-runner`**
(which would also hold `run.developer`, i.e. it could redeploy `gemini-charm`).
```bash
P=gen-lang-client-0655137848
gcloud iam service-accounts create charm-worker --project=$P \
  --display-name="Charm worker (sandboxed, no project roles)"
W=charm-worker@$P.iam.gserviceaccount.com

# Worker may read ONLY its own secrets — grant per secret, not project-wide
# Worker-only bridge secret (same value as the WORKER_SECRET Script Property in Step 2C)
printf '%s' 'PASTE_WORKER_SECRET' | gcloud secrets create charm-worker-bridge-secret --data-file=- --project=$P

for S in charm-gemini-api-key charm-token charm-workspace-url charm-worker-bridge-secret charm-github-pat; do
  gcloud secrets add-iam-policy-binding $S --project=$P \
    --member="serviceAccount:$W" --role="roles/secretmanager.secretAccessor"
done
```

### 3. Build & deploy the `charm-worker` Cloud Run Job
```bash
gcloud run jobs deploy charm-worker \
  --source "$HOME/charm/worker" \
  --region us-central1 \
  --service-account="charm-worker@gen-lang-client-0655137848.iam.gserviceaccount.com" \
  --cpu=2 \
  --memory=4Gi \
  --task-timeout=600s \
  --max-retries=0 \
  --set-env-vars="CHARM_DEEP_MODEL=gemini-4-neon,WORKER_DEADLINE_S=540,CHARM_CALLBACK_URL=https://gemini-charm-168453102529.us-central1.run.app/api/worker/complete" \
  --set-secrets="GEMINI_API_KEY=charm-gemini-api-key:latest,CHARM_TOKEN=charm-token:latest,WORKSPACE_BRIDGE_URL=charm-workspace-url:latest,WORKSPACE_BRIDGE_SECRET=charm-worker-bridge-secret:latest,GITHUB_PAT=charm-github-pat:latest"
```
*(Drop `,GITHUB_PAT=charm-github-pat:latest` if you skipped step 1.)*
Worst case is 12 steps × 45 s shell + model latency, which is over 300 s. `WORKER_DEADLINE_S`
is enforced in `runner.py` (SIGALRM + SIGTERM handlers) about 60 s under `--task-timeout` so the error callback still goes out.

Then let `charm-runner` (the service's SA) trigger **only this job**, with overrides:
```bash
gcloud run jobs add-iam-policy-binding charm-worker --region us-central1 \
  --member="serviceAccount:charm-runner@gen-lang-client-0655137848.iam.gserviceaccount.com" \
  --role="roles/run.developer"
# and allow it to act as the worker SA when launching executions
gcloud iam service-accounts add-iam-policy-binding \
  charm-worker@gen-lang-client-0655137848.iam.gserviceaccount.com \
  --member="serviceAccount:charm-runner@gen-lang-client-0655137848.iam.gserviceaccount.com" \
  --role="roles/iam.serviceAccountUser"
```

### 4. Smoke-test from your Chromebook (before touching `server.py`)
`WORKER_DRY_RUN=1` prints the report to the job log instead of calling the endpoint, which doesn't exist yet.
Step-by-step version with checks: `DEPLOY_CHECKLIST.md`.
```bash
gcloud run jobs execute charm-worker \
  --region us-central1 \
  --update-env-vars="WORKER_DRY_RUN=1,TASK_GOAL=Check latest GitHub Actions runs on Dave356w/NFL-MODEL and summarize status" \
  --wait
```

### 5. Optional: Add a Muse-Style Proactive Morning Briefing (Cloud Scheduler)
```bash
gcloud scheduler jobs create http charm-morning-brief \
  --location=us-central1 \
  --schedule="15 7 * * *" \
  --time-zone="America/Los_Angeles" \
  --uri="https://run.googleapis.com/v2/projects/gen-lang-client-0655137848/locations/us-central1/jobs/charm-worker:run" \
  --http-method=POST \
  --oauth-service-account-email="charm-runner@gen-lang-client-0655137848.iam.gserviceaccount.com" \
  --headers="Content-Type=application/json" \
  --message-body='{"overrides":{"containerOverrides":[{"env":[{"name":"TASK_ID","value":"morning-brief"},{"name":"TASK_GOAL","value":"Run morning briefing: check Calendar/Tasks for today via workspace_read and check overnight GitHub Actions failures on Dave356w/NFL-MODEL and Dave356w/idd-project. Produce a tight actionable brief."}]}]}}'
```
