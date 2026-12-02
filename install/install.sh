#!/usr/bin/env bash
# Install epex-forecast-lab on any Debian/Ubuntu host (systemd), without Proxmox: the same steps as the LXC installer.
#
# From a checkout (recommended; works for the private repository without a token):
#   git clone <lab repository URL> && sudo epex-forecast-lab/install/install.sh
# As a one-liner (private repository: a GitHub token with read access, taken from the environment):
#   curl -fsSL -H "Authorization: Bearer $GITHUB_TOKEN" <raw URL of install/install.sh> \
#     | sudo LAB_REPO_URL=<lab repository URL> GITHUB_TOKEN="$GITHUB_TOKEN" bash
#
# The code is installed to /opt/epex-forecast-lab (a clone of the checkout this script came from, or of LAB_REPO_URL),
# the scratch directory to /var/lib/epex-forecast-lab; then install/setup.sh does the rest (environments, upstream,
# Timestral weights, optional ENTSO-E key, API service, timers). The token is used for this run's clones only and is
# never written to disk. Settings: see install/setup.sh (LAB_SP, LAB_USER, API_PORT, EPEX_DATA_REPO_URL).
set -euo pipefail
DEST="${LAB_DIR:-/opt/epex-forecast-lab}"
LAB_REF="${LAB_REF:-main}"
[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)" >&2; exit 1; }
command -v git >/dev/null || { apt-get update -qq && apt-get install -y -qq git ca-certificates >/dev/null; }

git_auth() {   # git with the token as an HTTP header, from the environment only
    if [ -n "${GITHUB_TOKEN:-}" ]; then
        local basic
        basic="$(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)"
        GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=http.https://github.com/.extraHeader \
            GIT_CONFIG_VALUE_0="Authorization: Basic $basic" git "$@"
    else
        git "$@"
    fi
}

SRC=""
if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then
    here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
    [ -f "$here/lab/live/live_forecast.py" ] && SRC="$here"
fi

if [ -d "$DEST/.git" ]; then
    echo "==> $DEST exists: kept (update with git pull as the service user, then rerun install/setup.sh)"
elif [ -n "$SRC" ] && [ "$SRC" != "$DEST" ]; then
    echo "==> cloning the local checkout $SRC -> $DEST"
    git clone -q "$SRC" "$DEST"
    git -C "$DEST" remote set-url origin "$(git -C "$SRC" remote get-url origin 2>/dev/null || echo "$SRC")"
elif [ -z "$SRC" ]; then
    : "${LAB_REPO_URL:?set LAB_REPO_URL (HTTPS URL of the lab repository), or run this script from a checkout}"
    echo "==> cloning $LAB_REPO_URL ($LAB_REF) -> $DEST"
    git_auth clone -q --branch "$LAB_REF" "$LAB_REPO_URL" "$DEST"
fi
exec "$DEST/install/setup.sh"
