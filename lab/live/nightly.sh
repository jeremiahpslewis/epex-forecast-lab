#!/usr/bin/env bash
# The nightly cycle of the lab (midnight issue time, owner decision 2026-12-07), run in a Claude cloud session by the
# scheduled task at about 22:37 Europe/Berlin (watchdog rerun at 23:30 if forecasts/<D>/ is not on the data main). Works from a fresh container: builds what is missing, then
#   1. issue:  forecast for D (D-1 00:00 Berlin is the deadline), export forecasts/<D>/ to the data repository and push
#              it to main BEFORE the deadline, then commit docs/live/<D>.md to the lab's main;
#   2. score:  prices of D-1 (its auction cleared at noon today) and the residual load of today's date (its TSO day-ahead
#              figures are complete); export scores only, push;
#   3. eval:   lab/live/eval_day.py prints the numbers for docs/live/eval_<D-1>.md and the SCOREBOARD line (written by the
#              session, in prose; this script does not write them).
# D = (Berlin date at the coming 00:00 Berlin) + 1, i.e. the day after tomorrow as seen at 22:37 Berlin.
#
# Idempotent (the 23:30 Berlin watchdog reruns it if forecasts/<D>/ is not on the data repository's main): one run at a
# time ($LAB_SP/nightly.lock; a second start exits 3 while the first is alive); a D already on the data repository's
# main is not forecast again; a forecast already issued in scratch is exported and pushed, not recomputed; issued files
# are never overwritten (export_data.py refuses different content and skips identical files); a day/part already scored
# in the data repository is not scored again; a late push is written into the note before it is committed.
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
exec 9>"$LAB_SP/nightly.lock"
if ! flock -n 9; then log "another nightly run holds $LAB_SP/nightly.lock: exiting"; exit 3; fi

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
# scratch's scores.csv must extend the data repository's (append only): seed it from there when it does not
mkdir -p "$LAB_SP/live"
python3 - "$DATA/scores/scores.csv" "$LAB_SP/live/scores.csv" <<'EOF2' && log "scores.csv (re)seeded from the data repository"
import os, shutil, sys
src, dst = sys.argv[1:]
old = open(src, "rb").read()
cur = open(dst, "rb").read() if os.path.exists(dst) else b""
oh, _, orest = old.partition(b"\n")
ch, _, crest = cur.partition(b"\n")
ok = cur.startswith(old) or (ch == oh + b",team_blend,policy_id" and crest.startswith(orest))
sys.exit(1 if ok else shutil.copyfile(src, dst) and 0)
EOF2
ISSUED=0
[ "$DRY" = 0 ] && [ -f "$DATA/forecasts/$D/SHA256SUMS" ] && ISSUED=1 && log "forecasts/$D is already on the data repository's main: issue steps skipped"

# publication-time record of D-1's TSO day-ahead figures (docs/live/tso_pubtime.csv; counts and times only)
TSO_DAY=$(date -u -d "$D -1 day" +%F)
[ "$DRY" = 1 ] || timeout 300 python3 "$LAB/lab/live/tso_pubtime.py" --day "$TSO_DAY" || log "tso_pubtime probe failed (record only)"

# 1) price / TSO / gas history (scratch only; missing ranges only) and the MOSMIX log
step timeout 1200 "$PY" "$LAB/lab/live/bootstrap_stores.py" --parts prices,generation,gas || log "WARNING: bootstrap incomplete, see above"
if [ ! -f "$LAB_SP/live/stores/weather_v2_DE_LU.json.gz" ] || [ ! -f "$LAB_SP/live/stores/gridweather_v1_DE_LU.json.gz" ]; then
    # no weather history restored (inputs/weather absent or incomplete): rebuild it from the S3 bucket (~25 min cold)
    log "WARNING: weather history not restored from the data repository: rebuilding it from S3"
    step timeout 1800 "$PY" "$LAB/lab/live/bootstrap_stores.py" --parts weather-s3 --start "$(date -u -d '-560 days' +%F)" \
        || log "WARNING: S3 weather history incomplete; the forecast trains on what the stores hold"
fi
[ "$ISSUED" = 1 ] || step timeout 300 "$PY" "$LAB/lab/inputs/mosmix_log.py" || log "WARNING: MOSMIX log failed (a missed day is lost)"

# 2) the forecast (skipped if already issued in scratch or on the data repository)
if [ "$ISSUED" = 0 ]; then
FC=(timeout 1500 "$PY" "$LAB/lab/live/live_forecast.py" --day "$D")
OUT="$LAB_SP/live/$D"
if [ "$DRY" = 1 ]; then
    OUT="$LAB_SP/live/dry/$D"
    rm -rf "$OUT"
    FC+=(--dry-run --deadline "$(python3 -c "import sys,datetime as d;t=d.datetime.now(d.timezone.utc)+d.timedelta(minutes=22);print(t.strftime('%Y-%m-%dT%H:%M'))")")
fi
if [ -f "$OUT/SHA256SUMS" ]; then
    log "$OUT already holds an issued forecast: not recomputed, exported as it is"; rc_fc=0
else
    # Standing rule (coordinator, 2026-12-09): at the gate, use what is published and label what is missing. If D-1's
    # TSO wind/solar are not out yet, refetch every RETRY_MIN minutes while a full run can still finish before the
    # deadline; then issue on the newest snapshot with the TSO figures through D-2 (--tso-through-d2, labelled in the
    # input log and the note). Each aborted attempt is kept as $LAB_SP/live/aborted_<D>_<HHMM>.
    RETRY_MIN=8; LAST_FULL_START=$(( $(date -u -d "$DEADLINE_UTC" +%s) - 32 * 60 ))
    while :; do
        step "${FC[@]}" > "$LAB_SP/nightly_last_fc.log" 2>&1
        rc_fc=$?
        cat "$LAB_SP/nightly_last_fc.log"
        [ -f "$OUT/SHA256SUMS" ] && break
        # only this abort is retried; any other failure is left to the watchdog
        grep -q "^ABORT: TSO figures for D-1 incomplete$" "$LAB_SP/nightly_last_fc.log" || break
        if [ $(( $(date -u +%s) + RETRY_MIN * 60 )) -lt "$LAST_FULL_START" ]; then
            log "D-1's TSO wind/solar not published yet: refetching in $RETRY_MIN min"
            sleep $(( RETRY_MIN * 60 ))
            mv "$OUT" "$LAB_SP/live/aborted_${D}_$(date -u +%H%M)"
            continue
        fi
        log "D-1's TSO wind/solar still not published at $(date -u +%H:%M:%SZ): issuing on the newest snapshot with TSO through D-2 (labelled)"
        step timeout 1200 "$PY" "$LAB/lab/live/live_forecast.py" --day "$D" --skip-fetch --tso-through-d2 "${FC[@]:6}"
        rc_fc=$?
        break
    done
fi
if [ ! -f "$OUT/SHA256SUMS" ]; then
    log "ABORT: no forecast issued for D=$D (exit $rc_fc); see $OUT/*.log"
    exit 1
fi

# push to origin/main with up to 4 tries; before each retry `git pull --rebase` (2026-12-23: research commits pushed to
# data main during the issue window made every plain retry fail; the data repository is append-only, so rebasing our
# commits over others' is safe). Returns 1 if no try landed.
push_main() {
    local repo=$1 what=$2 i
    for i in 1 2 3 4; do
        git -C "$repo" push -q origin HEAD:main && return 0
        log "$what: push rejected or failed (try $i); pull --rebase and retry"
        # --autostash: a modified tracked file (e.g. docs/live/tso_pubtime.csv in the lab checkout) must not stop the rebase
        git -C "$repo" pull -q --rebase --autostash origin main || { log "$what: pull --rebase failed"; git -C "$repo" rebase --abort 2>/dev/null; }
        sleep $((2 ** i))
    done
    git -C "$repo" push -q origin HEAD:main && return 0   # the last rebase gets its own push
    log "$what: push failed after 4 rebases"
    return 1
}
# the issued forecast is on the data repository's origin/main, byte for byte (same SHA256SUMS blob as the local commit)
forecast_on_remote() {
    git -C "$DATA" fetch -q origin main || return 1
    local r l
    r=$(git -C "$DATA" rev-parse -q --verify "origin/main:forecasts/$D/SHA256SUMS" 2>/dev/null) || return 1
    l=$(git -C "$DATA" rev-parse -q --verify "HEAD:forecasts/$D/SHA256SUMS" 2>/dev/null) || return 1
    [ "$r" = "$l" ]
}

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
[ $rc_ex = 0 ] && log "forecasts/$D exported (committed locally) at $(date -u +%Y-%m-%dT%H:%M:%SZ)"
if [ "$DRY" = 0 ] && [ $rc_ex = 0 ]; then
    push_main "$DATA" "data (forecasts/$D)"
    if forecast_on_remote; then
        log "forecasts/$D pushed and verified on origin/main (SHA256SUMS matches) at $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    else
        log "PUSH FAILED: forecasts/$D is NOT on origin/main at $(date -u +%Y-%m-%dT%H:%M:%SZ); the issue is not done (the watchdog reruns)"
    fi
fi
NOW=$(date -u +%Y-%m-%dT%H:%M:%SZ)
if [ "$DRY" = 1 ] || [[ "$NOW" < "$DEADLINE_UTC" ]]; then log "issue time check: $NOW, before the deadline $DEADLINE_UTC"
else
    LATE_MIN=$(( ( $(date -u +%s) - $(date -u -d "$DEADLINE_UTC" +%s) ) / 60 ))
    log "LATE: forecasts/$D pushed at $NOW, $LATE_MIN min after the deadline $DEADLINE_UTC"
    if [ "$DRY" = 0 ] && ! git -C "$LAB" ls-files --error-unmatch "docs/live/$D.md" >/dev/null 2>&1 && [ -f "$LAB/docs/live/$D.md" ]; then
        printf '\n**Not pushed before the issue time:** forecasts/%s/ reached the data repository at %s, %s minutes after the deadline %s. The forecast was computed before the deadline (input log) but the record does not prove it.\n' \
            "$D" "$NOW" "$LATE_MIN" "$DEADLINE_UTC" >> "$LAB/docs/live/$D.md"
    fi
fi
if [ "$DRY" = 0 ]; then
    git -C "$LAB" add "docs/live/$D.md" && git -C "$LAB" commit -q -m "Live D=$D issued (hashes only)" -- "docs/live/$D.md" \
        && { push_main "$LAB" "lab note (docs/live/$D.md)"
             if git -C "$LAB" fetch -q origin main && git -C "$LAB" cat-file -e "origin/main:docs/live/$D.md" 2>/dev/null; then
                 log "docs/live/$D.md pushed and verified on the lab's origin/main"
             else log "PUSH FAILED: docs/live/$D.md is NOT on the lab's origin/main"; fi; }
fi
# which runs produced a forecast: the input log's runs_ok, not the processes' exit codes (the harness exits 0 when a day
# fails; it logs the failure instead). Every report of the night quotes this line.
log "runs_ok: $(python3 -c "import json,sys; j=json.load(open(sys.argv[1])); print(j['runs_ok'], ('inputs held: ' + str(j['inputs_held'])) if j.get('inputs_held') else '')" "$OUT/input_log_$D.json" 2>/dev/null || echo unknown)"
if [ "$DRY" = 1 ] || forecast_on_remote; then log "issue done"; else log "ISSUE NOT CONFIRMED: forecasts/$D not on origin/main"; fi
[ "$DRY" = 1 ] || timeout 300 python3 "$LAB/lab/live/tso_pubtime.py" --day "$TSO_DAY" || log "tso_pubtime probe failed (record only)"
fi

# 4) scores (prices of D-1, residual load of today's date); never touches forecasts/
[ "$SKIP_SCORE" = 1 ] && exit 0
for day_part in "$SCORE_P:prices" "$RL_T:rl"; do
    sd="${day_part%%:*}"; part="${day_part##*:}"
    if [ "$DRY" = 0 ] && [ -f "$DATA/scores/$sd/score_$part.md" ]; then log "scores/$sd/score_$part.md exists: not scored again"; continue; fi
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
    push_main "$DATA" "data (scores)" && log "scores pushed to the data repository's origin/main" || log "PUSH FAILED: scores not on origin/main"
fi
step "$PY" "$LAB/lab/live/eval_day.py" --day "$SCORE_P" --data "$DATA"
log "cycle done"
