import os
from pathlib import Path
from zoneinfo import ZoneInfo

# Override with CHARM_DEFAULT_TZ on Cloud Run (e.g. America/Chicago or America/Los_Angeles).
DEFAULT_TZ = os.getenv("CHARM_DEFAULT_TZ", "America/Chicago").strip() or "America/Chicago"


def resolve_tz(tz_name: str | None = None) -> str:
    cand = (tz_name or "").strip() or DEFAULT_TZ
    try:
        ZoneInfo(cand)
        return cand
    except Exception:
        return DEFAULT_TZ

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("CHARM_DATA_DIR") or ROOT)
WS = DATA_DIR / "GeminiCharm"
DB = DATA_DIR / "memory.db"
SECRETS_DIR = Path(os.getenv("CHARM_SECRETS_DIR") or (ROOT / "secrets"))

SUBDIRS = (
    "core",
    "memory",
    "daily",
    "dreams/pending",
    "dreams/approved",
    "outputs",
    "state",
)

CORE_TEMPLATES = {
    "core/persona.md": """# Gemini Charm — Persona & Guardrails

## Voice & Style
- Concise, direct spoken replies suited for the Rabbit R1 speaker.
- Ask one clarifying question when a request is ambiguous.

## Trust Tiers
- Tier 0 (Auto): Read memory, search, summarize, organize notes.
- Tier 1 (Auto + Log): Append to daily/ logs and draft dreams/pending/ reflections.
- Tier 2 (Explicit Approval): Send messages/emails, modify calendar, or alter core/ files.
""",
    "core/profile.md": """# User Profile

- Building and daily-driving Gemini Charm on an unlocked Rabbit R1 (AOSP Android 14).
""",
    "core/preferences.md": """# Preferences

- Keep long-term memory transparent in Markdown under GeminiCharm/.
- Prefer concise spoken answers paired with rich on-screen Stage Cards for vision, search, and Neon documents.
""",
    "memory/facts.md": "# Distilled Facts\n\n_Promoted from daily logs and nightly dream reviews._\n",
    "memory/projects.md": "# Active Projects\n\n- **Gemini Charm v7.0** — Pocket AI companion on Rabbit R1 + Cloud Run.\n",
    "memory/people.md": "# People & Context\n\n_Key contacts and collaborators._\n",
    "HEARTBEAT.md": "# Heartbeat & Proactive Routines\n\n- [ ] Review nightly dream proposals in Gemini Charm\n",
    "state/heartbeat.json": '{"items": []}\n',
    "state/cards.json": '{"last_vision": null, "last_output": null, "last_search": null}\n',
}


def ensure_workspace() -> None:
    for sub in SUBDIRS:
        (WS / sub).mkdir(parents=True, exist_ok=True)
    for rel, body in CORE_TEMPLATES.items():
        target = WS / rel
        if not target.exists():
            target.write_text(body.strip() + "\n", encoding="utf-8")


if __name__ == "__main__":
    ensure_workspace()
    from storage.fts import init_db, refresh_fts
    conn = init_db()
    refresh_fts(conn)
    count = conn.execute("SELECT COUNT(*) FROM memory_fts").fetchone()[0]
    conn.close()
    print(f"Workspace ready at {WS} ({count} Markdown files indexed in {DB.name})")
