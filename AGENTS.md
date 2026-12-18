# AGENTS.md — Gemini Charm (`Dave356w/Gemini_Charm`)

## Start Here
1. Read `BUILD_SPEC.md` for architecture, endpoints, SQLite schema, Trust Tiers, and R1 launcher constraints.
2. Read `LIVE_STATE.md` for the currently deployed Cloud Run revision, `charm-worker` image, Cloud Scheduler jobs, and commit.

## Working Style
- Make the smallest evidence-backed change; trace root causes before patching symptoms.
- Run `python3 -m py_compile` on every modified Python file before deploying.
- Keep `gemini-charm` (512 MiB / 1 vCPU live voice container) lean; offload heavy compute, git, or scraping to `charm-worker` (Cloud Run Job).

## Security & Hygiene Guardrails
- **Never commit secrets or backups:** All runtime credentials live in GCP Secret Manager (`BUILD_SPEC.md` Section 6). Keep `backup/` and local token files out of Git.
- **Preserve Trust Tiers:** `core/` (`persona.md`, `profile.md`, `preferences.md`) is Tier 2 protected—never let voice tools or `router/neon.py:run_dream()` silently rewrite `core/`. Keep `charm-worker` Apps Script bridge strictly read-only.
- **Google Drive `drive.file` scope:** Existing `GeminiCharm/` files must be updated in place (brand-new manually uploaded files are invisible to Charm).
- **Rabbit R1 APK (`com.charm.launcher`):** Never leave `.bak` files in `res/xml/` or `src/com/charm/launcher/`. Always re-enable `LockService` accessibility after `adb shell am force-stop com.charm.launcher`.

## After Any Deploy
- Run `./scripts/snapshot_spec.sh` to refresh `LIVE_STATE.md` and commit it with your changes.
