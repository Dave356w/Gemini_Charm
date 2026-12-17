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
   │                                  │
   └── POST /api/worker/complete ◄────┘  (Bearer CHARM_TOKEN)
          • Saves YAML-frontmatter report to /tmp/charm/outputs/
          • Calls existing sync_drive_now() (drive.file scope intact)
          • Adds summary to TASKS + pushes live Stage Card to R1
```

---

## Step 1: Drop Files Into `~/charm/`
Copy from this kit into your Chromebook repo:
- `~/charm/worker/Dockerfile`
- `~/charm/worker/requirements.txt`
- `~/charm/worker/runner.py`
- `~/charm/tools/agent_worker.py`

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
```python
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
    status = data.get("status", "done")

    # 1. Write YAML-frontmatter report. task_id in the filename so a recurring
    #    title (e.g. the daily morning brief) never overwrites an earlier report.
    created = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "report"
    out_path = Path(os.environ.get("CHARM_DATA_DIR", "/tmp/charm")) / "outputs" / f"{slug}-{task_id}.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        f"---\ntitle: {json.dumps(title)}\ncreated: {created}\nstatus: {json.dumps(status)}\n"
        f"task_id: {json.dumps(task_id)}\nsummary: {json.dumps(summary)}\n---\n\n{markdown}\n",
        encoding="utf-8",
    )

    # 2. Sync to Drive (preserves drive.file scope) & record Stage Card / Task
    await sync_drive_now()
    # Push live stage_card if R1 WebSocket is active + append to state/cards.json or heartbeat.json
    return {"ok": True, "file": out_path.name}
```

In the voice tool handler, call `await dispatch_worker_job_async(goal, mode, repo_hint)`,
not the sync `dispatch_worker_job` — the sync version makes two blocking HTTP calls.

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
for S in charm-gemini-api-key charm-token charm-workspace-url charm-workspace-secret charm-github-pat; do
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
  --set-secrets="GEMINI_API_KEY=charm-gemini-api-key:latest,CHARM_TOKEN=charm-token:latest,WORKSPACE_BRIDGE_URL=charm-workspace-url:latest,WORKSPACE_BRIDGE_SECRET=charm-workspace-secret:latest,GITHUB_PAT=charm-github-pat:latest"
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
```bash
gcloud run jobs execute charm-worker \
  --region us-central1 \
  --update-env-vars="TASK_GOAL=Check latest GitHub Actions runs on Dave356w/NFL-MODEL and summarize status" \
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
