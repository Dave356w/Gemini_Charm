"""
tools/agent_worker.py — Async Cloud Run Job dispatcher for Gemini Charm v7.4.

Triggers the `charm-worker` Cloud Run Job via the Cloud Run v2 REST API using
the container's native GCP metadata token (no static service-account JSON keys).
"""

import asyncio
import os
import time
import uuid

import requests

GCP_PROJECT = os.environ.get("GCP_PROJECT", "gen-lang-client-0655137848")
GCP_REGION = os.environ.get("GCP_REGION", "us-central1")
WORKER_JOB_NAME = os.environ.get("CHARM_WORKER_JOB", "charm-worker")

METADATA_TOKEN_URL = (
    "http://metadata.google.internal/computeMetadata/v1/"
    "instance/service-accounts/default/token"
)


def _get_gcp_access_token() -> str:
    r = requests.get(METADATA_TOKEN_URL, headers={"Metadata-Flavor": "Google"}, timeout=5)
    r.raise_for_status()
    return r.json()["access_token"]


def dispatch_worker_job(goal: str, mode: str = "readonly", repo_hint: str = "") -> dict:
    """Launch a Cloud Run Job execution and return with task_id.

    BLOCKING (two HTTP calls, up to ~20s). From the async voice loop call
    `await dispatch_worker_job_async(...)` instead, or audio will stall.
    """
    goal = (goal or "").strip()
    if not goal:
        return {"ok": False, "message": "No goal given; nothing dispatched."}
    mode = (mode or "readonly").strip().lower()
    if mode not in {"readonly", "write"}:
        mode = "readonly"
    repo_hint = (repo_hint or "").strip()
    task_id = f"task-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    token = _get_gcp_access_token()
    url = (
        f"https://run.googleapis.com/v2/projects/{GCP_PROJECT}"
        f"/locations/{GCP_REGION}/jobs/{WORKER_JOB_NAME}:run"
    )
    body = {
        "overrides": {
            "containerOverrides": [
                {
                    "env": [
                        {"name": "TASK_ID", "value": task_id},
                        {"name": "TASK_GOAL", "value": goal},
                        {"name": "TASK_MODE", "value": mode},
                        {"name": "REPO_HINT", "value": repo_hint},
                    ]
                }
            ]
        }
    }
    r = requests.post(
        url,
        json=body,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        timeout=15,
    )
    if r.status_code >= 400:
        return {
            "ok": False,
            "task_id": task_id,
            "message": f"Worker dispatch failed: HTTP {r.status_code} {r.text[:300]}",
        }
    op = r.json()
    return {
        "ok": True,
        "task_id": task_id,
        "execution": op.get("metadata", {}).get("name", ""),
        "message": f"Dispatched background worker ({task_id}). Report will appear in TASKS and outputs/ when finished.",
    }


async def dispatch_worker_job_async(goal: str, mode: str = "readonly", repo_hint: str = "") -> dict:
    """Non-blocking wrapper for the asyncio voice loop."""
    try:
        return await asyncio.to_thread(dispatch_worker_job, goal, mode, repo_hint)
    except Exception as e:  # metadata server unreachable, timeout, etc.
        return {"ok": False, "message": f"Worker dispatch failed: {type(e).__name__}: {e}"}
