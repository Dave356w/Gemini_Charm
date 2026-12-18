#!/usr/bin/env bash
set -e
mkdir -p "${CHARM_DATA_DIR:-/tmp/charm}" "${CHARM_SECRETS_DIR:-/tmp/charm/secrets}"
if [ -f /secrets/drive_token_personal.json ]; then
  cat /secrets/drive_token_personal.json > "${CHARM_SECRETS_DIR}/drive_token_personal.json"
  chmod 600 "${CHARM_SECRETS_DIR}/drive_token_personal.json"
fi
python -m storage.paths
timeout 25 python -m storage.drive_sync --account "${CHARM_DRIVE_ACCOUNT:-personal}" --sync || echo "[warn] startup drive sync skipped/timed out"
exec uvicorn server:app --host 0.0.0.0 --port "${PORT:-8080}" --ws-max-size 1500000
