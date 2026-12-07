#!/usr/bin/env bash
# OBSOLETE since 2026-12-07: the lab issues at D-1 00:00 Berlin from a Claude cloud session (lab/live/nightly.sh,
# docs/RUNBOOK.md); the 09:10 UTC forecast, 09:44 MOSMIX and 13:45 Berlin scoring timers below belong to the old noon
# gate and must not be enabled. Kept for the record of how the self-hosted installer operated.
#
# The operational tasks of the lab, as run by the systemd timers of install/setup.sh (docs/RUNBOOK.md had the same
# steps by hand). Never the research loop: that runs in Claude sessions.
#
#   forecast  09:10 UTC: live forecast for tomorrow (timeout 1500), then the pre-gate export of forecasts/<D>/ to the
#             data repository and the lab's docs/live/<D>.md note (commit; push if EPEX_PUSH=1), then the
#             residual-load score of today (its TSO day-ahead figures are complete) and its export (scores only)
#   mosmix    09:44 UTC: DWD MOSMIX log, then its export (with tomorrow's forecast day, issued files unchanged)
#   score     13:45 Europe/Berlin: price score of tomorrow's delivery day (today's auction) and its export (scores only)
#
# Settings: /etc/epex-forecast-lab/lab.env (LAB_SP, EPEX_DATA_DIR, EPEX_PUSH, EPEX_GIT_NAME, EPEX_GIT_EMAIL).
# usage: lab-task.sh forecast|mosmix|score
set -uo pipefail
LAB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
: "${LAB_SP:?LAB_SP not set (/etc/epex-forecast-lab/lab.env)}"
export LAB_SP
PY="$LAB_SP/tsvenv/bin/python"
DATA="${EPEX_DATA_DIR:-$LAB_SP/data}"
TODAY="$(date -u +%F)"
TOMORROW="$(date -u -d tomorrow +%F)"
cd "$LAB_DIR" || exit 1

log() { printf '[%s] %s\n' "$(date -u +%H:%M:%SZ)" "$*"; }

can_commit() {
    if [ -z "${EPEX_GIT_NAME:-}" ] || [ -z "${EPEX_GIT_EMAIL:-}" ]; then
        log "EPEX_GIT_NAME / EPEX_GIT_EMAIL not set in lab.env: no commit"
        return 1
    fi
    export GIT_AUTHOR_NAME="$EPEX_GIT_NAME" GIT_COMMITTER_NAME="$EPEX_GIT_NAME"
    export GIT_AUTHOR_EMAIL="$EPEX_GIT_EMAIL" GIT_COMMITTER_EMAIL="$EPEX_GIT_EMAIL"
}

push() {   # repository directory
    if [ "${EPEX_PUSH:-0}" = "1" ]; then
        if git -C "$1" push -q; then log "pushed $1"; else log "PUSH FAILED: $1"; fi
    else
        log "EPEX_PUSH=0: $1 not pushed"
    fi
}

export_part() {   # day, part
    if [ ! -d "$DATA/.git" ]; then
        log "no data checkout at $DATA: export skipped"
        return 0
    fi
    local commit=()
    can_commit && commit=(--commit)
    "$PY" lab/live/export_data.py --day "$1" --data "$DATA" --part "$2" "${commit[@]}" || { log "export $2 $1 FAILED"; return 1; }
    [ ${#commit[@]} -gt 0 ] && push "$DATA"
    return 0
}

case "${1:-}" in
forecast)
    log "forecast D=$TOMORROW"
    timeout 1500 "$PY" lab/live/live_forecast.py --day "$TOMORROW"
    rc=$?
    log "live_forecast exit $rc"
    if [ -f "$LAB_SP/live/$TOMORROW/SHA256SUMS" ]; then
        export_part "$TOMORROW" forecast
        if can_commit && [ -f "docs/live/$TOMORROW.md" ]; then
            git add -- "docs/live/$TOMORROW.md" && git commit -q -m "Live D=$TOMORROW issued (hashes only)" -- "docs/live/$TOMORROW.md" \
                && push "$LAB_DIR"
        fi
    fi
    log "residual-load score D=$TODAY"
    if "$PY" lab/live/score_live.py --day "$TODAY" --part rl; then
        export_part "$TODAY" scores
    fi
    exit "$rc"
    ;;
mosmix)
    "$PY" lab/inputs/mosmix_log.py || exit 1
    # the MOSMIX file of today belongs to tomorrow's forecast day: export it (issued files are skipped as unchanged)
    [ -f "$LAB_SP/live/$TOMORROW/SHA256SUMS" ] && export_part "$TOMORROW" forecast
    exit 0
    ;;
score)
    log "price score D=$TOMORROW"
    "$PY" lab/live/score_live.py --day "$TOMORROW" --part prices || exit 1
    export_part "$TOMORROW" scores
    ;;
*)
    echo "usage: $0 forecast|mosmix|score" >&2
    exit 2
    ;;
esac
