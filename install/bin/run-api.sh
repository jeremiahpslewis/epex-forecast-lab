#!/usr/bin/env bash
# Start the app API (as upstream's service: uvicorn predictor.api.priceapi:app). The ENTSO-E key, if any, comes from
# the systemd credential "entsoe" (LoadCredential=, a copy of $LAB_SP/entsoe/key) and is put into the environment of
# this process only; it is never in a unit file or on a command line.
# usage (systemd): run-api.sh PORT
set -euo pipefail
LAB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
: "${LAB_SP:?LAB_SP not set (EnvironmentFile /etc/epex-forecast-lab/lab.env)}"
if [ -n "${CREDENTIALS_DIRECTORY:-}" ] && [ -s "$CREDENTIALS_DIRECTORY/entsoe" ]; then
    EPEXPREDICTOR_ENTSOE_API_KEY="$(head -n 1 "$CREDENTIALS_DIRECTORY/entsoe" | tr -d '[:space:]')"
    export EPEXPREDICTOR_ENTSOE_API_KEY
fi
cd "$LAB_DIR"
exec "$LAB_SP/tsvenv/bin/uvicorn" predictor.api.priceapi:app --host 0.0.0.0 --port "${1:-8000}"
