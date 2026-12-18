"""
tools/worker_dedupe.py — Delivery dedupe for /api/worker/complete (Gemini Charm v7.4).

Two separate questions, two answers:

1. Is this the SAME delivery again?  (idempotency)
   The worker retries its callback on 5xx/timeouts, so a callback that was
   processed but whose response was lost arrives twice. Keyed on the Cloud Run
   execution name (identical across retries, unique per run). A replay is
   acknowledged and otherwise ignored: no second report file, no second card.

2. Is this the same NEWS again?  (repeat content)
   A recurring job (e.g. the daily morning brief) that finds nothing new.
   Keyed on a normalized fingerprint of the Stage Card summary. A repeat is
   still saved to outputs/ and Drive, but not pushed to the R1.
   Limitation: the fingerprint only matches identical wording after
   normalization. Model output often rewords the same facts, so this catches
   verbatim repeats, not every "nothing changed" day.

State is a small JSON file under CHARM_DATA_DIR. It is per-instance: with more
than one gemini-charm instance, or after an instance restart that clears /tmp,
dedupe is best-effort (a duplicate card at worst, never a lost report).
No third-party dependencies.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path

DEFAULT_WINDOW_S = int(os.environ.get("CHARM_DEDUPE_WINDOW_S", str(24 * 3600)))
# Replays (callback retries) arrive within minutes. Keep this short so a recurring
# job whose key falls back to a fixed task_id can never swallow the next day's run.
REPLAY_WINDOW_S = int(os.environ.get("CHARM_REPLAY_WINDOW_S", "3600"))
_MAX_ENTRIES = 2000  # hard cap so the state file can never grow without bound


def fingerprint(summary: str) -> str:
    """Normalize case, whitespace and punctuation, so trivially different
    renderings of the same summary match. Digits are kept on purpose:
    "3 failing runs" and "4 failing runs" are different news."""
    text = (summary or "").lower()
    text = re.sub(r"\d{4}-\d{2}-\d{2}t?[\d:.]*z?", " ", text)  # ISO timestamps / dates
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


@dataclass(frozen=True)
class Verdict:
    replay: bool          # same delivery seen before: do nothing
    repeat_content: bool  # new delivery, same news: save report, skip the R1 push
    fingerprint: str

    @property
    def push(self) -> bool:
        return not self.replay and not self.repeat_content


class DedupeStore:
    def __init__(self, path: Path | str, window_s: int = DEFAULT_WINDOW_S,
                 replay_window_s: int = REPLAY_WINDOW_S) -> None:
        self.path = Path(path)
        self.window_s = window_s
        self.replay_window_s = replay_window_s
        self._lock = threading.Lock()

    # -- persistence -------------------------------------------------------
    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {"deliveries": dict(data.get("deliveries", {})),
                        "content": dict(data.get("content", {}))}
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            pass
        return {"deliveries": {}, "content": {}}

    def _save(self, state: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(state), encoding="utf-8")
        os.replace(tmp, self.path)  # atomic: a crash never leaves half a file

    @staticmethod
    def _prune(table: dict, now: float, window_s: int) -> dict:
        fresh = {k: v for k, v in table.items() if now - float(v) < window_s}
        if len(fresh) > _MAX_ENTRIES:
            fresh = dict(sorted(fresh.items(), key=lambda kv: kv[1])[-_MAX_ENTRIES:])
        return fresh

    # -- API ---------------------------------------------------------------
    def check_and_record(self, delivery_key: str, summary: str, status: str = "done",
                         now: float | None = None) -> Verdict:
        """Decide and record in one step. Error reports are never content-deduped
        (a repeated failure is still worth hearing), only replay-deduped."""
        now = time.time() if now is None else now
        fp = fingerprint(summary)
        with self._lock:
            state = self._load()
            deliveries = self._prune(state["deliveries"], now, self.replay_window_s)
            content = self._prune(state["content"], now, self.window_s)

            if delivery_key and delivery_key in deliveries:
                return Verdict(replay=True, repeat_content=False, fingerprint=fp)

            repeat = status == "done" and bool(summary.strip()) and fp in content
            if delivery_key:
                deliveries[delivery_key] = now
            if status == "done" and not repeat:
                content[fp] = now  # a repeat does not extend its own window
            self._save({"deliveries": deliveries, "content": content})
            return Verdict(replay=False, repeat_content=repeat, fingerprint=fp)


def delivery_key(data: dict) -> str:
    """Execution name if the worker sent one, else task_id (manual runs, older workers)."""
    key = str(data.get("execution") or data.get("task_id") or "").strip()
    return re.sub(r"[^A-Za-z0-9_./-]+", "-", key)[:200]
