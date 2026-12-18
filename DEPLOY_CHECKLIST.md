# Charm v7.4 Worker — Deployment Checklist

Do the phases in order: each ends with a check that must pass before the next.
Commands run on the Chromebook in `~/charm`. Full context for every step is in
`INTEGRATION_PATCH.md`.

**Set once per terminal session:**
```bash
P=gen-lang-client-0655137848
R=us-central1
W=charm-worker@$P.iam.gserviceaccount.com
RUNNER=charm-runner@$P.iam.gserviceaccount.com
gcloud config set project $P
```

---

## Phase 0 — Preflight (5 min)

- [ ] Pull this repo's `main` and copy files into `~/charm/`:
  `worker/Dockerfile`, `worker/requirements.txt`, `worker/runner.py`,
  `tools/agent_worker.py`, `tools/worker_dedupe.py`
- [ ] Enable the APIs (no-op if already on):
  ```bash
  gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
    artifactregistry.googleapis.com secretmanager.googleapis.com \
    iam.googleapis.com cloudscheduler.googleapis.com
  ```
- [ ] Confirm the secrets the worker reuses exist:
  ```bash
  for S in charm-gemini-api-key charm-token charm-workspace-url; do
    gcloud secrets describe $S --format='value(name)' || echo "MISSING: $S"
  done
  ```
- [ ] Confirm `gemini-charm` has `CHARM_TOKEN` set (the new endpoint returns 503 without it):
  ```bash
  gcloud run services describe gemini-charm --region $R \
    --format='value(spec.template.spec.containers[0].env)' | tr ';' '\n' | grep -c CHARM_TOKEN
  ```
  ✅ Prints `1` or more.

---

## Phase 1 — Apps Script bridge (10 min)

- [ ] Generate the worker secret and keep it for Phase 2:
  `openssl rand -hex 32`
- [ ] Apps Script → **Project Settings → Script Properties**:
  - [ ] `WORKER_SECRET` = the value above
  - [ ] `CHARM_SECRET` = your existing bridge secret (the one `gemini-charm` already uses)
- [ ] Paste the guard + `workerSearchGmail_` from `INTEGRATION_PATCH.md` §2C at the top of
  `doPost`; leave your existing action dispatch below it unchanged.
- [ ] **Deploy → Manage deployments → Edit (pencil) → Version: New version → Deploy**
  (editing the existing deployment keeps the same URL).
- [ ] ✅ Check: Charm still works normally — ask it for today's calendar by voice.

---

## Phase 2 — Secrets + worker service account (5 min)

- [ ] *(Optional, for private repos)* store a fine-grained **read-only** GitHub token:
  ```bash
  printf '%s' 'YOUR_READONLY_GITHUB_PAT' | gcloud secrets create charm-github-pat --data-file=-
  ```
- [ ] Store the worker bridge secret (same value as `WORKER_SECRET`):
  ```bash
  printf '%s' 'PASTE_WORKER_SECRET' | gcloud secrets create charm-worker-bridge-secret --data-file=-
  ```
- [ ] Create the worker service account:
  ```bash
  gcloud iam service-accounts create charm-worker \
    --display-name="Charm worker (sandboxed, no project roles)"
  ```
- [ ] Grant it read access to **only** its secrets (drop `charm-github-pat` if skipped):
  ```bash
  for S in charm-gemini-api-key charm-token charm-workspace-url charm-worker-bridge-secret charm-github-pat; do
    gcloud secrets add-iam-policy-binding $S \
      --member="serviceAccount:$W" --role="roles/secretmanager.secretAccessor"
  done
  ```
- [ ] ✅ Check: bridge refuses a write action with the worker secret:
  ```bash
  BRIDGE=$(gcloud secrets versions access latest --secret=charm-workspace-url)
  WS=$(gcloud secrets versions access latest --secret=charm-worker-bridge-secret)
  curl -sL -H 'Content-Type: application/json' \
    -d "{\"secret\":\"$WS\",\"action\":\"send_email\",\"params\":{}}" "$BRIDGE"; echo
  unset WS
  ```
  Expect `{"error":"action not allowed for worker"}`.

---

## Phase 3 — Deploy the Cloud Run job (5–10 min, first build is slowest)

- [ ] Deploy (drop `,GITHUB_PAT=charm-github-pat:latest` if skipped):
  ```bash
  gcloud run jobs deploy charm-worker \
    --source "$HOME/charm/worker" \
    --region $R \
    --service-account="$W" \
    --cpu=2 --memory=4Gi \
    --task-timeout=600s --max-retries=0 \
    --set-env-vars="CHARM_DEEP_MODEL=gemini-4-neon,WORKER_DEADLINE_S=540,CHARM_CALLBACK_URL=https://gemini-charm-168453102529.us-central1.run.app/api/worker/complete" \
    --set-secrets="GEMINI_API_KEY=charm-gemini-api-key:latest,CHARM_TOKEN=charm-token:latest,WORKSPACE_BRIDGE_URL=charm-workspace-url:latest,WORKSPACE_BRIDGE_SECRET=charm-worker-bridge-secret:latest,GITHUB_PAT=charm-github-pat:latest"
  ```
- [ ] Let `charm-runner` start **only this job**, and act as the worker account:
  ```bash
  gcloud run jobs add-iam-policy-binding charm-worker --region $R \
    --member="serviceAccount:$RUNNER" --role="roles/run.developer"
  gcloud iam service-accounts add-iam-policy-binding $W \
    --member="serviceAccount:$RUNNER" --role="roles/iam.serviceAccountUser"
  ```
- [ ] ✅ Check: job exists and runs as the worker account:
  ```bash
  gcloud run jobs describe charm-worker --region $R \
    --format='value(spec.template.spec.template.spec.serviceAccountName)'
  ```
  Expect `charm-worker@…`, **not** `charm-runner@…`.

---

## Phase 4 — Smoke test, dry run (3 min)

`WORKER_DRY_RUN=1` prints the report to the job log instead of calling `gemini-charm`
(whose endpoint doesn't exist yet). Avoid commas inside `TASK_GOAL`: gcloud splits
`--update-env-vars` on them.

- [ ] Run:
  ```bash
  gcloud run jobs execute charm-worker --region $R --wait \
    --update-env-vars="WORKER_DRY_RUN=1,TASK_GOAL=Check the latest GitHub Actions runs on Dave356w/NFL-MODEL and summarize status"
  ```
- [ ] Read the log:
  ```bash
  gcloud logging read 'resource.type="cloud_run_job" AND resource.labels.job_name="charm-worker"' \
    --freshness=15m --limit=60 --format='value(textPayload)' | tac
  ```
- [ ] ✅ Check, in the log:

  | You see | Meaning | Action |
  |---|---|---|
  | `[DRY_RUN] SUMMARY: …` with real run data | Model, tools, GitHub all work | Continue |
  | `404` / `not found` mentioning the model | `gemini-4-neon` isn't a valid ID | Redeploy with a valid `CHARM_DEEP_MODEL` |
  | `missing required secrets` | Secret not mounted | Recheck Phase 2 grants |
  | `status=401` from api.github.com | GitHub token bad or expired | Recreate `charm-github-pat` |
  | `Worker failed: _Deadline` | Ran past 540 s | Simplify the goal; check for hanging commands |
- [ ] ✅ Gmail lock check:
  ```bash
  gcloud run jobs execute charm-worker --region $R --wait \
    --update-env-vars="WORKER_DRY_RUN=1,TASK_GOAL=First search my Gmail for invoice then run uname -a in the shell and report both results"
  ```
  Expect `email_derived=True`, and the report says the shell was locked.

---

## Phase 5 — Wire into Charm (20–30 min)

- [ ] `tools/registry.py`: add `dispatch_agent_task(goal, mode, repo_hint)` (§2A):
  - [ ] `mode != "readonly"` → `await _request_tier2_approval(...)` first
  - [ ] calls `await dispatch_worker_job_async(...)`, **not** the sync version
- [ ] `server.py`: add `POST /api/worker/complete` from §2B
  - [ ] replace the `# push_stage_card(...)` comment with your real R1 push + TASKS append
- [ ] Redeploy `gemini-charm` the way you normally do.
- [ ] ✅ Check: endpoint rejects a bad token:
  ```bash
  curl -s -o /dev/null -w '%{http_code}\n' -X POST \
    -H 'Authorization: Bearer wrong' -H 'Content-Type: application/json' -d '{}' \
    https://gemini-charm-168453102529.us-central1.run.app/api/worker/complete
  ```
  Expect `401` (`503` means the service has no `CHARM_TOKEN`; `404` means the route isn't deployed).

---

## Phase 6 — End-to-end (5 min)

- [ ] On the R1, say: *"Run a background task: check the latest CI runs on NFL-MODEL."*
  - [ ] Charm acknowledges right away, and audio doesn't stall
- [ ] Within ~1–5 min:
  - [ ] Stage Card appears on the R1
  - [ ] report appears in Drive `outputs/` as `YYYYMMDD-HHMMSS-<title>-<task_id>.md`
  - [ ] TASKS has the entry
- [ ] ✅ Check: a `write`-mode request ("…and prepare a fix") shows the Tier-2 approval first.

---

## Phase 7 — Optional: morning brief (5 min)

- [ ] Create the schedule:
  ```bash
  gcloud scheduler jobs create http charm-morning-brief \
    --location=$R \
    --schedule="15 7 * * *" --time-zone="America/Los_Angeles" \
    --uri="https://run.googleapis.com/v2/projects/$P/locations/$R/jobs/charm-worker:run" \
    --http-method=POST \
    --oauth-service-account-email="$RUNNER" \
    --headers="Content-Type=application/json" \
    --message-body='{"overrides":{"containerOverrides":[{"env":[{"name":"TASK_ID","value":"morning-brief"},{"name":"TASK_GOAL","value":"Run morning briefing: check Calendar/Tasks for today via workspace_read and check overnight GitHub Actions failures on Dave356w/NFL-MODEL and Dave356w/idd-project. Produce a tight actionable brief."}]}]}}'
  ```
- [ ] ✅ Check: run it now instead of waiting until 07:15:
  ```bash
  gcloud scheduler jobs run charm-morning-brief --location=$R
  ```
  A brief card arrives on the R1 within a few minutes.

---

## Rollback (any phase)

| To undo | Command / action |
|---|---|
| Stop new background tasks (fastest) | Remove `dispatch_agent_task` from `registry.py`, redeploy `gemini-charm` |
| Stop the morning brief | `gcloud scheduler jobs pause charm-morning-brief --location=$R` |
| Remove the job | `gcloud run jobs delete charm-worker --region $R` |
| Revoke worker bridge access | Delete the `WORKER_SECRET` Script Property (Charm's own secret is unaffected) |

The endpoint and job are inert when nothing calls them, so leaving them deployed is safe.
