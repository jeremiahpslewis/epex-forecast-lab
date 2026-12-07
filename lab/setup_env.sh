#!/usr/bin/env bash
# Build the lab's three Python environments in $LAB_SP (README "Scratch") from hash-locked requirements:
#   tsvenv  lab/env/tsvenv.lock.txt (the app, LightGBM, torch, Timestral's dependencies), then Timestral itself from its
#           git pin in requirements-timestral.txt (--no-deps) (live forecast, harness, app run, scorers, upstream)
#   omvenv  lab/env/omvenv.lock.txt (omfiles, fsspec, s3fs, pyproj, pandas, pyarrow; lab/inputs)
#   venv    lab/env/venv.lock.txt (the app + pytest; tests/)
# The locks pin exactly the versions installed in the lab's environments on 2026-12-02 and are installed with
# --require-hashes. torch is PyPI's default build (as installed then; it pulls the CUDA wheels, several GB).
# Existing environments are left alone (delete one to rebuild it). Needs uv (https://docs.astral.sh/uv/) and git.
#
# The Timestral weights are NOT downloaded here unless --weights is given. The harness, app_run.py and the live run
# set HF_HUB_OFFLINE=1, so the weights (mistralai/Timestral-123M at the revision pinned in
# predictor/model/timestralblend.py, ~470 MB) must already be in the Hugging Face cache (HF_HOME, default
# ~/.cache/huggingface) of the user that runs the lab. --weights fetches them once into that cache.
#
# usage: LAB_SP=/path/to/scratch lab/setup_env.sh [--weights]
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LAB_SP="${LAB_SP:-$REPO/scratch}"
PYVER="${LAB_PYTHON:-3.13}"
mkdir -p "$LAB_SP"
command -v uv >/dev/null || { echo "uv not found (https://docs.astral.sh/uv/)" >&2; exit 1; }

mkvenv() {   # name, then the install commands run with VIRTUAL_ENV set
    local name="$1"; shift
    if [ -x "$LAB_SP/$name/bin/python" ]; then
        echo "ok: $LAB_SP/$name exists (not touched)"
        return
    fi
    uv venv -q --python "$PYVER" "$LAB_SP/$name"
    VIRTUAL_ENV="$LAB_SP/$name" "$@"
    echo "built $LAB_SP/$name"
}

build_tsvenv() {
    uv pip install -q --require-hashes -r "$REPO/lab/env/tsvenv.lock.txt"
    # Timestral: a git pin cannot carry a wheel hash; the commit SHA is the pin. Its dependencies come from the lock.
    uv pip install -q --no-deps "$(grep -E '^timestral @ git\+' "$REPO/requirements-timestral.txt")"
}
build_omvenv() {
    uv pip install -q --require-hashes -r "$REPO/lab/env/omvenv.lock.txt"
}
build_venv() {
    uv pip install -q --require-hashes -r "$REPO/lab/env/venv.lock.txt"
}

mkvenv tsvenv build_tsvenv
mkvenv omvenv build_omvenv
mkvenv venv build_venv

if [ "${1:-}" = "--weights" ]; then
    # hf_xet downloads from cas-server.xethub.hf.co, which the cloud egress proxy refuses; the plain CDN path works
    export HF_HUB_DISABLE_XET="${HF_HUB_DISABLE_XET:-1}"
    "$LAB_SP/tsvenv/bin/python" - "$REPO" <<'EOF'
import sys
sys.path.insert(0, sys.argv[1])
from huggingface_hub import snapshot_download
from predictor.model.timestralblend import TESTED_REVISIONS
name = "mistralai/Timestral-123M"
print("Timestral weights:", snapshot_download(name, revision=TESTED_REVISIONS.get(name)))
EOF
fi
echo "done. Check a new environment against the record with a dry run (docs/RUNBOOK.md) before relying on it."
