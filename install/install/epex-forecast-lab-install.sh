#!/usr/bin/env bash
# Runs inside the LXC container created by install/ct/epex-forecast-lab.sh (community-scripts engine): clones the lab
# to /opt/epex-forecast-lab and runs install/setup.sh (environments, upstream, Timestral weights, service user,
# LAB_SP=/var/lib/epex-forecast-lab, API service, timers).
# License: see NOTICE.md of the lab repository.

# shellcheck source=/dev/null
source /dev/stdin <<<"$FUNCTIONS_FILE_PATH"
color
verb_ip6
catch_errors
setting_up_container
network_check
update_os

msg_info "Installing Dependencies"
$STD apt install -y git curl ca-certificates libgomp1 tzdata sudo
msg_ok "Installed Dependencies"

PYTHON_VERSION="3.13" setup_uv

msg_info "Cloning epex-forecast-lab"
if [[ -z "${LAB_REPO_URL:-}" ]]; then
  msg_error "LAB_REPO_URL is not set (export it before running the ct script)"
  exit 1
fi
if [[ -n "${GITHUB_TOKEN:-}" ]]; then
  basic="$(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)"
  GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=http.https://github.com/.extraHeader \
    GIT_CONFIG_VALUE_0="Authorization: Basic $basic" $STD git clone --branch "${LAB_REF:-main}" "$LAB_REPO_URL" /opt/epex-forecast-lab
  unset basic
else
  $STD git clone --branch "${LAB_REF:-main}" "$LAB_REPO_URL" /opt/epex-forecast-lab
fi
msg_ok "Cloned epex-forecast-lab"

msg_info "Setting up epex-forecast-lab (Python environments, upstream, Timestral weights; this takes a while)"
$STD /opt/epex-forecast-lab/install/setup.sh
unset GITHUB_TOKEN
msg_ok "Set up epex-forecast-lab"

motd_ssh
customize
cleanup_lxc
