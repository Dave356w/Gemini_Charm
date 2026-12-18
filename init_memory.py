"""Compatibility shim forwarding to storage.paths & storage.fts (v7.0)."""
from storage.fts import init_db, refresh_fts  # noqa: F401
from storage.paths import DB, WS, ensure_workspace  # noqa: F401

if __name__ == "__main__":
    ensure_workspace()
    conn = init_db()
    refresh_fts(conn)
    count = conn.execute("SELECT COUNT(*) FROM memory_fts").fetchone()[0]
    conn.close()
    print(f"SQLite ready: {DB.name} ({count} Markdown files indexed)")
