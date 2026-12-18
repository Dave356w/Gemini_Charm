import argparse
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from router.neon import DEEP_MODEL, run_dream
from storage.paths import DEFAULT_TZ, resolve_tz


def main() -> None:
    parser = argparse.ArgumentParser(description="Gemini Charm nightly dreams runner (v7.3)")
    parser.add_argument("--tz", default=DEFAULT_TZ, help=f"IANA timezone (default: {DEFAULT_TZ})")
    parser.add_argument("--date", default=None, help="Target date YYYY-MM-DD (defaults to today in --tz)")
    parser.add_argument("--model", default=DEEP_MODEL, help=f"Gemini model ID (default: {DEEP_MODEL})")
    parser.add_argument("--account", default=os.getenv("CHARM_DRIVE_ACCOUNT", "personal"))
    parser.add_argument("--no-sync", action="store_true", help="Skip Google Drive sync after writing")
    args = parser.parse_args()
    tz = resolve_tz(args.tz)
    day = args.date or datetime.now(ZoneInfo(tz)).strftime("%Y-%m-%d")
    run_dream(day, args.model, args.account, args.no_sync)


if __name__ == "__main__":
    main()
