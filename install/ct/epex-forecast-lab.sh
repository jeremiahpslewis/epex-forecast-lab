#!/usr/bin/env bash
# Proxmox VE: create a Debian 13 LXC container with epex-forecast-lab (the app API and the operational timers), in the
# style of community-scripts (https://community-scripts.org), on their engine (core/build.func).
#
# Run on the Proxmox host, from a checkout of the lab (the engine then takes install/install/epex-forecast-lab-install.sh
# from this checkout, so no raw download of the private repository is needed):
#   LAB_REPO_URL=<HTTPS URL of the lab repository> [GITHUB_TOKEN=<read token>] bash install/ct/epex-forecast-lab.sh
# The container clones LAB_REPO_URL (with GITHUB_TOKEN from the environment, if set; never written to disk).
# License: see NOTICE.md of the lab repository.
# shellcheck source=/dev/null
source <(curl -fsSL "${COMMUNITY_SCRIPTS_CORE_URL:-https://raw.githubusercontent.com/community-scripts/core/main}/core/build.func")

APP="epex-forecast-lab"
var_tags="${var_tags:-energy}"
var_cpu="${var_cpu:-4}"
var_ram="${var_ram:-8192}"
var_disk="${var_disk:-30}"
var_os="${var_os:-debian}"
var_version="${var_version:-13}"
var_unprivileged="${var_unprivileged:-1}"

if [ -z "${LAB_REPO_URL:-}" ] && command -v pct >/dev/null; then   # on the Proxmox host (not for an update in the container)
    read -rp "HTTPS URL of the lab repository: " LAB_REPO_URL
fi
export LAB_REPO_URL LAB_REF="${LAB_REF:-main}" GITHUB_TOKEN="${GITHUB_TOKEN:-}" EPEX_DATA_REPO_URL="${EPEX_DATA_REPO_URL:-}"

header_info "$APP"
variables
color
catch_errors

function update_script() {
  header_info
  check_container_storage
  check_container_resources
  if [[ ! -d /opt/epex-forecast-lab ]]; then
    msg_error "No ${APP} Installation Found!"
    exit
  fi
  msg_info "Updating ${APP}"
  cd /opt/epex-forecast-lab || exit 1
  # a private repository needs GITHUB_TOKEN in the environment of this shell (not stored)
  if [[ -n "${GITHUB_TOKEN:-}" ]]; then
    basic="$(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)"
    output=$(sudo -u epexlab env GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=http.https://github.com/.extraHeader \
      GIT_CONFIG_VALUE_0="Authorization: Basic $basic" git pull --ff-only)
  else
    output=$(sudo -u epexlab git pull --ff-only)
  fi
  if echo "$output" | grep -q "Already up to date."; then
    msg_ok "${APP} is already up to date."
    exit
  fi
  $STD /opt/epex-forecast-lab/install/setup.sh
  systemctl restart epex-forecast-lab-api
  msg_ok "Updated successfully!"
  exit
}

start
build_container
description

msg_ok "Completed successfully!\n"
echo -e "${CREATING}${GN}${APP} setup has been successfully initialized!${CL}"
echo -e "${INFO}${YW}The app API listens on port 8000 of the container:${CL}"
echo -e "${GATEWAY}${BGN}http://${IP}:8000${CL}"
echo -e "${INFO}${YW}It answers once it has downloaded its data. Timers: systemctl list-timers 'epex-lab-*'${CL}"
echo -e "${INFO}${YW}ENTSO-E key (optional): pct enter <id>, then /opt/epex-forecast-lab/install/set-entsoe-key.sh${CL}"
