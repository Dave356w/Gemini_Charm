import storage.fts as fts


def test_watches_persist_across_db_wipe(tmp_path, monkeypatch):
    ws = tmp_path / "GeminiCharm"
    db = tmp_path / "memory.db"
    ws.mkdir(parents=True)
    monkeypatch.setattr(fts, "WS", ws)
    monkeypatch.setattr(fts, "DB", db)
    monkeypatch.setattr(fts, "_WATCHES_HYDRATED", False)

    w = fts.upsert_watch("Flight AA 2834", "AA 2834 DFW to SJC Dec 18 2026")
    fts.update_watch_check(w["id"], "abc123", "On time at Gate C14")
    assert (ws / "state" / "watches.json").exists()

    # Simulate Cloud Run container restart wiping ephemeral memory.db
    db.unlink()
    monkeypatch.setattr(fts, "_WATCHES_HYDRATED", False)

    restored = fts.list_watches(active_only=True)
    assert len(restored) == 1
    assert restored[0]["id"] == w["id"]
    assert restored[0]["last_fingerprint"] == "abc123"
    assert restored[0]["last_summary"] == "On time at Gate C14"

    # Clearing persists inactive status to state/watches.json
    assert fts.clear_watch(w["id"]) == 1
    db.unlink()
    monkeypatch.setattr(fts, "_WATCHES_HYDRATED", False)
    assert fts.list_watches(active_only=True) == []
