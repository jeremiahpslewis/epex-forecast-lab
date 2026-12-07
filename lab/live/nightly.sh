#!/usr/bin/env bash
# The nightly cycle of the lab (midnight issue time, owner decision 2026-12-07), run in a Claude cloud session by the
# scheduled task at about 23:07 Europe/Berlin. Works from a fresh container: builds what is missing, then
#   1. issue:  forecast for D (D-1 00:00 Berlin is the deadline), export forecasts/<D>/ to the data repository and push
#              it to main BEFORE the deadline, then commit docs/live/<D>.md to the lab's main;
#   2. score:  prices of D-1 (its auction cleared at noon today) and the residual load of today's date (its TSO day-ahead
#              figures are complete); export scores only, push;
#   3. eval:   lab/live/eval_day.py prints the numbers for docs/live/eval_<D-1>.md and the SCOREBOARD line (written by the
#              session, in prose; this script does not write them).
# D = (Berlin date at the coming 00:00 Berlin) + 1, i.e. the day after tomorrow as seen at 23:07 Berlin.
#
# usage: lab/live/nightly.sh [--dry-run] [--day D] [--skip-score]
#   --dry-run  everything runs, but nothing is pushed: the forecast goes to $LAB_SP/live/dry/<D> (labelled DRY RUN), the
#              export goes to a scratch clone of the data repository, nothing is committed to either main
# env: LAB_SP (default /tmp/lab_sp), EPEX_DATA_DIR (default: epex-forecast-data next to the lab checkout),
#      EPEX_GIT_NAME / EPEX_GIT_EMAIL (commit identity; else the repositories' own)
set -uo pipefail
LAB="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export LAB_SP="${LAB_SP:-/tmp/lab_sp}"
DATA="${EPEX_DATA_DIR:-$(dirname "$LAB")/epex-forecast-data}"
export EPEX_DATA_DIR="$DATA"
DRY=0; DAY=""; SKIP_SCORE=0
while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) DRY=1 ;;
        --day) DAY="$2"; shift ;;
        --skip-score) SKIP_SCORE=1 ;;
        *) echo "usage: $0 [--dry-run] [--day D] [--skip-score]" >&2; exit 2 ;;
    esac
    shift
done
T0=$(date +%s)
log() { printf '[%s +%4ds] %s\n' "$(date -u +%H:%M:%SZ)" "$(( $(date +%s) - T0 ))" "$*"; }
step() { local s=$(date +%s); "$@"; local rc=$?; log "  -> exit $rc in $(( $(date +%s) - s ))s: $*"; return $rc; }

# D and the deadline (DST-aware, from Europe/Berlin)
read -r D DEADLINE_UTC SCORE_P RL_T <<<"$(python3 - "$DAY" <<'EOF'
import sys
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
tz = ZoneInfo("Europe/Berlin")
if sys.argv[1]:
    d = date.fromisoformat(sys.argv[1])
else:
    now = datetime.now(tz)
    d = (now + timedelta(days=1)).date() + timedelta(days=1)   # the coming 00:00 Berlin starts D-1
dl = datetime.combine(d - timedelta(days=1), datetime.min.time(), tzinfo=tz).astimezone(timezone.utc)
print(d, dl.strftime("%Y-%m-%dT%H:%M:%SZ"), d - timedelta(days=1), d - timedelta(days=2))
EOF
)"
log "nightly cycle: D=$D, deadline $DEADLINE_UTC, score prices of $SCORE_P, residual load of $RL_T, dry run $DRY, LAB_SP=$LAB_SP"
PY="$LAB_SP/tsvenv/bin/python"
mkdir -p "$LAB_SP"

# 0) environments, upstream, data checkout, restored history (all no-ops when the container is warm)
if [ ! -x "$PY" ] || [ ! -x "$LAB_SP/omvenv/bin/python" ] || [ ! -x "$LAB_SP/venv/bin/python" ] \
   || [ ! -d "${HF_HOME:-$HOME/.cache/huggingface}/hub/models--mistralai--Timestral-123M" ]; then
    step bash "$LAB/lab/setup_env.sh" --weights || { log "ABORT: environments"; exit 1; }
fi
[ -d "$LAB_SP/upstream/predictor" ] || step bash "$LAB/lab/upstream/fetch_upstream.sh" || log "upstream extract failed: upstream comparison will be missing"
if [ ! -d "$DATA/.git" ]; then log "ABORT: no data checkout at $DATA"; exit 1; fi
if [ "$DRY" = 0 ]; then
    git -C "$DATA" pull -q --ff-only || log "WARNING: data repository pull failed"
fi
step "$PY" "$LAB/lab/live/weather_archive.py" restore --data "$DATA"
[ -f "$LAB_SP/live/scores.csv" ] || { mkdir -p "$LAB_SP/live"; cp "$DATA/scores/scores.csv" "$LAB_SP/live/scores.csv" && log "scores.csv seeded from the data repository"; }

# 1) price / TSO / gas history (scratch only; missing ranges only) and the MOSMIX log
step timeout 1200 "$PY" "$LAB/lab/live/bootstrap_stores.py" --parts prices,generation,gas || log "WARNING: bootstrap incomplete, see above"
for f in "$LAB_SP"/live/stores/weather_v2_DE_LU.json.gz "$LAB_SP"/live/stores/gridweather_v1_DE_LU.json.gz; do
    [ -f "$f" ] || log "WARNING: $(basename "$f") missing: the weather history was not restored; the forecast trains on what the fetch brings"
done
step timeout 300 "$PY" "$LAB/lab/inputs/mosmix_log.py" || log "WARNING: MOSMIX log failed (a missed day is lost)"

# 2) the forecast
FC=(timeout 1500 "$PY" "$LAB/lab/live/live_forecast.py" --day "$D" --data "$DATA")
OUT="$LAB_SP/live/$D"
if [ "$DRY" = 1 ]; then
    OUT="$LAB_SP/live/dry/$D"
    rm -rf "$OUT"
    FC+=(--dry-run --deadline "$(python3 -c "import sys,datetime as d;t=d.datetime.now(d.timezone.utc)+d.timedelta(minutes=22);print(t.strftime('%Y-%m-%dT%H:%M'))")")
fi
step "${FC[@]}"
rc_fc=$?
if [ ! -f "$OUT/SHA256SUMS" ]; then
    log "ABORT: no forecast issued for D=$D (exit $rc_fc); see $OUT/*.log"
    exit 1
fi

# 3) export and push before the deadline
EXPORT_DATA="$DATA"
if [ "$DRY" = 1 ]; then
    EXPORT_DATA="$LAB_SP/dry_data"
    rm -rf "$EXPORT_DATA" && git clone -q --no-hardlinks "$DATA" "$EXPORT_DATA"
    # export_data.py reads $LAB_SP/live/<D>: point it at the dry output through a temporary scratch view
    mkdir -p "$LAB_SP/live" && rm -rf "$LAB_SP/live/$D.dry" && cp -a "$OUT" "$LAB_SP/live/$D.dry"
    [ -e "$LAB_SP/live/$D" ] && { log "ABORT (dry run): $LAB_SP/live/$D exists"; exit 1; }
    ln -s "$LAB_SP/live/$D.dry" "$LAB_SP/live/$D"
fi
step "$PY" "$LAB/lab/live/export_data.py" --day "$D" --data "$EXPORT_DATA" --part forecast --commit
rc_ex=$?
if [ "$DRY" = 1 ]; then rm -f "$LAB_SP/live/$D"; fi
if [ "$DRY" = 0 ] && [ $rc_ex = 0 ]; then
    for i in 1 2 3 4; do git -C "$DATA" push -q origin HEAD:main && break; log "data push failed (try $i)"; sleep $((2 ** i)); done
fi
NOW=$(date -u +%Y-%m-%dT%H:%M:%SZ)
if [[ "$NOW" < "$DEADLINE_UTC" ]]; then log "forecasts/$D exported at $NOW, before the deadline $DEADLINE_UTC"
else log "LATE: forecasts/$D exported at $NOW, after the deadline $DEADLINE_UTC: the note must say it was not pushed before it"; fi
if [ "$DRY" = 0 ]; then
    git -C "$LAB" add "docs/live/$D.md" && git -C "$LAB" commit -q -m "Live D=$D issued (hashes only)" -- "docs/live/$D.md" \
        && for i in 1 2 3 4; do git -C "$LAB" push -q origin HEAD:main && break; sleep $((2 ** i)); done
fi
log "issue done"

# 4) scores (prices of D-1, residual load of today's date); never touches forecasts/
[ "$SKIP_SCORE" = 1 ] && exit 0
for day_part in "$SCORE_P:prices" "$RL_T:rl"; do
    sd="${day_part%%:*}"; part="${day_part##*:}"
    if [ ! -f "$LAB_SP/live/$sd/forecast_${sd}_all.csv" ] && [ -d "$DATA/forecasts/$sd" ]; then
        mkdir -p "$LAB_SP/live/$sd" && cp "$DATA/forecasts/$sd"/* "$LAB_SP/live/$sd/" && log "forecasts/$sd copied from the data repository for scoring"
    fi
    if [ "$DRY" = 1 ]; then   # scored into a copy: scratch's scores.csv (exported later) is left as it was
        [ -d "$LAB_SP/live/$sd" ] || { log "dry run: nothing to score for $sd"; continue; }
        rm -rf "$LAB_SP/live/dry_score/$sd" && mkdir -p "$LAB_SP/live/dry_score" && cp -a "$LAB_SP/live/$sd" "$LAB_SP/live/dry_score/$sd"
        cp "$LAB_SP/live/scores.csv" "$LAB_SP/live/scores.csv.bak"
        step "$PY" "$LAB/lab/live/score_live.py" --day "$sd" --part "$part" --dir "$LAB_SP/live/dry_score/$sd"
        mv "$LAB_SP/live/scores.csv.bak" "$LAB_SP/live/scores.csv"
        continue
    fi
    step "$PY" "$LAB/lab/live/score_live.py" --day "$sd" --part "$part" \
        && step "$PY" "$LAB/lab/live/export_data.py" --day "$sd" --data "$DATA" --part scores --commit
done
if [ "$DRY" = 0 ]; then
    for i in 1 2 3 4; do git -C "$DATA" push -q origin HEAD:main && break; sleep $((2 ** i)); done
fi
step "$PY" "$LAB/lab/live/eval_day.py" --day "$SCORE_P" --data "$DATA"
log "cycle done"
