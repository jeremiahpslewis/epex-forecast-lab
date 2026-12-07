#!/usr/bin/env bash
# Shared install steps of epex-forecast-lab, run as root on the target (a Proxmox LXC or any Debian/Ubuntu host) from a
# checkout of the lab. Called by install/install.sh and install/install/epex-forecast-lab-install.sh; it is idempotent
# and can be run again to repair or update an installation.
#
# What it does:
#   - Debian packages (git, curl, ca-certificates, libgomp1, tzdata, sudo) and uv (to /usr/local/bin) if missing;
#   - a system user (default epexlab) that owns the checkout and the scratch directory LAB_SP (mode 700);
#   - the three Python environments from the hash locks (lab/setup_env.sh) and the Timestral weights (HF cache in
#     LAB_SP/hf);
#   - the upstream comparison code (lab/upstream/fetch_upstream.sh, github.com/b3nn0/epexpredictor at 9c0c17c);
#   - optionally the ENTSO-E key (install/set-entsoe-key.sh; asked only on a terminal, never echoed);
#   - optionally a checkout of the data repository (EPEX_DATA_REPO_URL);
#   - the app API service. The timers of the old operational cycle (forecast 09:10 UTC, MOSMIX 09:44 UTC, scoring 13:45
#     Europe/Berlin) are OBSOLETE since 2026-12-07 (midnight cycle in Claude cloud sessions, docs/RUNBOOK.md): their
#     units are written but not enabled unless EPEX_LEGACY_TIMERS=1. The research loop is never run from a timer.
#
# Settings (environment; defaults in brackets):
#   LAB_SP [/var/lib/epex-forecast-lab]   LAB_USER [epexlab]   API_PORT [8000]
#   EPEX_DATA_REPO_URL [none]: HTTPS URL of the data repository to clone into $LAB_SP/data
#   GITHUB_TOKEN [none]: read access for private repositories; used for this run's clones only, never written to disk
#   EPEX_SKIP_WEIGHTS=1: do not download the Timestral weights now
set -euo pipefail

LAB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LAB_SP="${LAB_SP:-/var/lib/epex-forecast-lab}"
LAB_USER="${LAB_USER:-epexlab}"
API_PORT="${API_PORT:-8000}"
CONF_DIR=/etc/epex-forecast-lab
UNIT_DIR=/etc/systemd/system

[ "$(id -u)" -eq 0 ] || { echo "run as root" >&2; exit 1; }
[ -f "$LAB_DIR/lab/live/live_forecast.py" ] || { echo "$LAB_DIR is not a checkout of epex-forecast-lab" >&2; exit 1; }
case "$LAB_SP/" in "$LAB_DIR"/*) echo "LAB_SP must be outside the checkout" >&2; exit 1 ;; esac

say() { printf '==> %s\n' "$*"; }

# git with the token as an HTTP header for this one command (environment-only config: not in .git/config, not on the
# command line)
git_auth() {
    if [ -n "${GITHUB_TOKEN:-}" ]; then
        local basic
        basic="$(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)"
        GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=http.https://github.com/.extraHeader \
            GIT_CONFIG_VALUE_0="Authorization: Basic $basic" git "$@"
    else
        git "$@"
    fi
}

say "Debian packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq git curl ca-certificates libgomp1 tzdata sudo >/dev/null

if ! command -v uv >/dev/null; then
    say "uv"
    curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh >/dev/null
fi

say "service user $LAB_USER and $LAB_SP"
if ! id "$LAB_USER" >/dev/null 2>&1; then
    useradd --system --home-dir "$LAB_SP" --no-create-home --shell /usr/sbin/nologin "$LAB_USER"
fi
install -d -m 700 -o "$LAB_USER" -g "$LAB_USER" "$LAB_SP" "$LAB_SP/entsoe" "$LAB_SP/hf" "$LAB_SP/appdata"
chown -R "$LAB_USER:$LAB_USER" "$LAB_DIR"

as_lab() { sudo -u "$LAB_USER" -H env HOME="$LAB_SP" LAB_SP="$LAB_SP" HF_HOME="$LAB_SP/hf" UV_CACHE_DIR="$LAB_SP/.cache/uv" "$@"; }

say "Python environments (lab/env/*.lock.txt; the first build downloads several GB)"
if [ "${EPEX_SKIP_WEIGHTS:-0}" = "1" ]; then
    as_lab "$LAB_DIR/lab/setup_env.sh"
else
    as_lab "$LAB_DIR/lab/setup_env.sh" --weights
fi

say "upstream comparison code (b3nn0/epexpredictor at 9c0c17c)"
as_lab "$LAB_DIR/lab/upstream/fetch_upstream.sh"

if [ -n "${EPEX_DATA_REPO_URL:-}" ] && [ ! -d "$LAB_SP/data/.git" ]; then
    say "data repository -> $LAB_SP/data"
    git_auth clone -q "$EPEX_DATA_REPO_URL" "$LAB_SP/data"
    chown -R "$LAB_USER:$LAB_USER" "$LAB_SP/data"
fi

# the key file always exists (empty = no key), so that the API unit's LoadCredential= can always read it
[ -e "$LAB_SP/entsoe/key" ] || install -m 600 -o "$LAB_USER" -g "$LAB_USER" /dev/null "$LAB_SP/entsoe/key"
if [ ! -s "$LAB_SP/entsoe/key" ] && [ -t 0 ] && [ -t 1 ]; then   # only when someone can see the prompt
    "$LAB_DIR/install/set-entsoe-key.sh" --optional
fi

say "configuration $CONF_DIR/lab.env (no secrets)"
install -d -m 755 "$CONF_DIR"
if [ ! -f "$CONF_DIR/lab.env" ]; then
    cat >"$CONF_DIR/lab.env" <<EOF
# epex-forecast-lab settings (no secrets: the ENTSO-E key is $LAB_SP/entsoe/key, mode 600)
LAB_SP=$LAB_SP
HF_HOME=$LAB_SP/hf
# checkout of the data repository; export and commits are skipped if it is missing
EPEX_DATA_DIR=$LAB_SP/data
# 1 = push the data repository and the lab's docs/live note after committing. Needs push credentials for user
# $LAB_USER (a deploy key in $LAB_SP/.ssh or a git credential helper), set up by you.
EPEX_PUSH=0
# author of the daily commits; commits are skipped while these are empty
EPEX_GIT_NAME=
EPEX_GIT_EMAIL=
# the app API (deployed app path, with Timestral as deployed)
EPEXPREDICTOR_DATADIR=$LAB_SP/appdata
EPEXPREDICTOR_TIMESTRAL_MODEL=mistralai/Timestral-123M
EOF
fi
chmod 644 "$CONF_DIR/lab.env"

say "systemd units"
cat >"$UNIT_DIR/epex-forecast-lab-api.service" <<EOF
[Unit]
Description=epex-forecast-lab: app API (predictor.api.priceapi)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$LAB_USER
WorkingDirectory=$LAB_DIR
EnvironmentFile=$CONF_DIR/lab.env
# the key reaches the process as a systemd credential, never through this file
LoadCredential=entsoe:$LAB_SP/entsoe/key
ExecStart=$LAB_DIR/install/bin/run-api.sh $API_PORT
Restart=on-failure
RestartSec=60
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths=$LAB_SP

[Install]
WantedBy=multi-user.target
EOF

unit_task() {   # name, description, OnCalendar, start timeout (s)
    cat >"$UNIT_DIR/epex-lab-$1.service" <<EOF
[Unit]
Description=epex-forecast-lab: $2
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=$LAB_USER
WorkingDirectory=$LAB_DIR
EnvironmentFile=$CONF_DIR/lab.env
Environment=HOME=$LAB_SP
ExecStart=$LAB_DIR/install/bin/lab-task.sh $1
TimeoutStartSec=$4
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths=$LAB_SP $LAB_DIR
EOF
    cat >"$UNIT_DIR/epex-lab-$1.timer" <<EOF
[Unit]
Description=epex-forecast-lab: $2 ($3)

[Timer]
OnCalendar=$3
# a missed run is not made up later: a forecast after the gate is not a forecast
Persistent=false

[Install]
WantedBy=timers.target
EOF
}
unit_task forecast "live forecast for tomorrow, pre-gate export, residual-load score of today" "*-*-* 09:10:00 UTC" 2700
unit_task mosmix "DWD MOSMIX log" "*-*-* 09:44:00 UTC" 600
unit_task score "price score of tomorrow's auction" "*-*-* 13:45:00 Europe/Berlin" 1200

systemctl daemon-reload
systemctl enable -q --now epex-forecast-lab-api.service
# OBSOLETE since 2026-12-07: the lab issues at D-1 00:00 Berlin from a Claude cloud session (lab/live/nightly.sh). The
# 09:10 UTC timers belong to the old noon gate: the units are written but no longer enabled, and running timers are
# stopped. (EPEX_LEGACY_TIMERS=1 enables them, for a replay of the old cycle only.)
if [ "${EPEX_LEGACY_TIMERS:-0}" = "1" ]; then
    systemctl enable -q --now epex-lab-forecast.timer epex-lab-mosmix.timer epex-lab-score.timer
else
    systemctl disable -q --now epex-lab-forecast.timer epex-lab-mosmix.timer epex-lab-score.timer 2>/dev/null || true
fi
say "done: API on port $API_PORT; timers: $(systemctl list-timers 'epex-lab-*' --no-legend | wc -l) active (the 09:10 cycle is obsolete; docs/RUNBOOK.md)"
