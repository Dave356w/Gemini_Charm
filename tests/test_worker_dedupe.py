import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from worker_dedupe import DedupeStore, delivery_key, fingerprint  # noqa: E402

DAY = 24 * 3600


def store(tmp_path):
    return DedupeStore(tmp_path / "state" / "dedupe.json", window_s=DAY, replay_window_s=3600)


def test_first_delivery_pushes(tmp_path):
    v = store(tmp_path).check_and_record("exec-1", "2 CI failures on NFL-MODEL", now=0)
    assert v.push and not v.replay and not v.repeat_content


def test_callback_retry_is_a_replay(tmp_path):
    s = store(tmp_path)
    s.check_and_record("exec-1", "2 CI failures", now=0)
    v = s.check_and_record("exec-1", "2 CI failures", now=60)
    assert v.replay and not v.push


def test_same_news_next_run_saved_but_not_pushed(tmp_path):
    s = store(tmp_path)
    s.check_and_record("exec-1", "All green. 0 failures.", now=0)
    v = s.check_and_record("exec-2", "all green - 0 failures", now=3600)
    assert v.repeat_content and not v.replay and not v.push


def test_different_numbers_are_different_news(tmp_path):
    s = store(tmp_path)
    s.check_and_record("exec-1", "3 failing runs", now=0)
    assert s.check_and_record("exec-2", "4 failing runs", now=10).push


def test_timestamps_ignored_in_fingerprint():
    assert fingerprint("Brief at 2026-12-18T07:15:00Z: all green") == fingerprint("Brief at 2026-12-19T07:15:02Z: all green")


def test_content_window_expires(tmp_path):
    s = store(tmp_path)
    s.check_and_record("exec-1", "all green", now=0)
    assert s.check_and_record("exec-2", "all green", now=DAY + 1).push


def test_fixed_task_id_does_not_swallow_next_days_run(tmp_path):
    s = store(tmp_path)
    s.check_and_record("morning-brief", "brief A", now=0)
    v = s.check_and_record("morning-brief", "brief B", now=DAY - 600)  # scheduler a bit early
    assert v.push


def test_errors_are_never_content_deduped(tmp_path):
    s = store(tmp_path)
    s.check_and_record("exec-1", "Worker failed: timeout", status="error", now=0)
    assert s.check_and_record("exec-2", "Worker failed: timeout", status="error", now=10).push


def test_corrupt_state_file_is_tolerated(tmp_path):
    s = store(tmp_path)
    s.path.parent.mkdir(parents=True)
    s.path.write_text("{not json")
    assert s.check_and_record("exec-1", "x", now=0).push


def test_delivery_key_prefers_execution():
    assert delivery_key({"execution": "charm-worker-abc12", "task_id": "morning-brief"}) == "charm-worker-abc12"
    assert delivery_key({"task_id": "task 1/../x"}) == "task-1/../x"
    assert delivery_key({}) == ""
