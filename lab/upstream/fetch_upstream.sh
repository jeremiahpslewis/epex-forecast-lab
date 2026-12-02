#!/usr/bin/env bash
# Fetch the upstream EpexPredictor (b3nn0/EpexPredictor, commit 9c0c17c) into the lab scratch, for
# lab/upstream/upstream_bt.py, which imports it as `upredictor`:
#   $LAB_SP/upstream/predictor                    upstream's predictor/ package at 9c0c17c (and LICENSE next to it)
#   $LAB_SP/team/E/upstream/pkg/upredictor        symlink to it (the import alias, so it does not clash with ./predictor)
#
# It replaces the fork's `git archive 9c0c17c predictor` (the lab has no fork history): a shallow fetch of exactly that
# commit from GitHub, checked by full SHA. An existing extract is never overwritten; it is compared with a fresh fetch
# instead (exit 1 if they differ). Upstream's code is BSD 3-Clause, Copyright (c) 2025 Adrian Batzill (see NOTICE.md).
#
# usage: LAB_SP=/path/to/scratch lab/upstream/fetch_upstream.sh
set -euo pipefail

URL="https://github.com/b3nn0/epexpredictor"
SHA="9c0c17c6eb6af297b1ba933af930c0acf3689ff9"
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LAB_SP="${LAB_SP:-$REPO/scratch}"
DEST="$LAB_SP/upstream"
PKG="$LAB_SP/team/E/upstream/pkg"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
git -C "$tmp" init -q src
git -C "$tmp/src" fetch -q --depth 1 "$URL" "$SHA"
got="$(git -C "$tmp/src" rev-parse FETCH_HEAD)"
[ "$got" = "$SHA" ] || { echo "fetched $got, expected $SHA" >&2; exit 1; }
mkdir -p "$tmp/x"
git -C "$tmp/src" archive FETCH_HEAD predictor LICENSE | tar -x -C "$tmp/x"

if [ -e "$DEST/predictor" ]; then
    # bytecode caches are not upstream's code: remove them before comparing (the lab runs upstream with -B /
    # PYTHONDONTWRITEBYTECODE=1, so they should not come back)
    find "$DEST/predictor" -type d -name __pycache__ -prune -exec rm -rf {} +
    if diff -r "$tmp/x/predictor" "$DEST/predictor" >/dev/null; then
        echo "ok: $DEST/predictor already equals upstream $SHA (not touched)"
    else
        echo "DIFFERENT: $DEST/predictor does not equal upstream $SHA; left as is" >&2
        exit 1
    fi
else
    mkdir -p "$DEST"
    cp -a "$tmp/x/predictor" "$DEST/predictor"
    echo "fetched upstream $SHA -> $DEST/predictor"
fi
# upstream's licence travels with its code: put it next to the extract whenever it is missing (also on an old extract)
if [ ! -e "$DEST/LICENSE" ]; then
    cp -a "$tmp/x/LICENSE" "$DEST/LICENSE"
    echo "added upstream LICENSE -> $DEST/LICENSE"
elif ! cmp -s "$tmp/x/LICENSE" "$DEST/LICENSE"; then
    echo "DIFFERENT: $DEST/LICENSE does not equal upstream's LICENSE at $SHA; left as is" >&2
    exit 1
fi

mkdir -p "$PKG"
if [ ! -e "$PKG/upredictor" ]; then
    ln -s "$DEST/predictor" "$PKG/upredictor"
fi
[ "$(realpath "$PKG/upredictor")" = "$(realpath "$DEST/predictor")" ] || { echo "$PKG/upredictor does not point to $DEST/predictor" >&2; exit 1; }
echo "ok: $PKG/upredictor -> $DEST/predictor"
