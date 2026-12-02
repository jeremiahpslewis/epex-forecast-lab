#!/usr/bin/env bash
# Store the ENTSO-E API key in $LAB_SP/entsoe/key (mode 600, owned by the service user). The key is read without
# echo and is never printed. An empty answer keeps the current file. Restart the API afterwards:
#   systemctl restart epex-forecast-lab-api
# usage (root): [LAB_SP=/var/lib/epex-forecast-lab] [LAB_USER=epexlab] install/set-entsoe-key.sh [--optional]
set -euo pipefail
LAB_SP="${LAB_SP:-/var/lib/epex-forecast-lab}"
LAB_USER="${LAB_USER:-epexlab}"
[ "$(id -u)" -eq 0 ] || { echo "run as root" >&2; exit 1; }
[ -t 0 ] || { echo "needs a terminal (the key is typed, not passed)" >&2; exit 1; }
if [ "${1:-}" = "--optional" ]; then
    echo "ENTSO-E API key (optional; Enter to skip; it is not shown):"
else
    echo "ENTSO-E API key (it is not shown):"
fi
IFS= read -rs key
echo
if [ -z "$key" ]; then
    echo "no key entered; $LAB_SP/entsoe/key unchanged"
    exit 0
fi
install -d -m 700 -o "$LAB_USER" -g "$LAB_USER" "$LAB_SP/entsoe"
umask 077
tmp="$(mktemp "$LAB_SP/entsoe/.key.XXXXXX")"
printf '%s\n' "$key" >"$tmp"
unset key
chown "$LAB_USER:$LAB_USER" "$tmp"
chmod 600 "$tmp"
mv -f "$tmp" "$LAB_SP/entsoe/key"
echo "stored in $LAB_SP/entsoe/key (mode 600)"
