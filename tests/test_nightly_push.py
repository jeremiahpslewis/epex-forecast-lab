"""nightly.sh's push helpers (2026-12-23: another session pushed research commits to data main during the issue window;
every plain push retry was rejected while the log said the forecast was out). push_main must rebase over the other
commits and land the push; forecast_on_remote must confirm the issued SHA256SUMS on origin/main, and fail when it is not
there. The helpers are cut out of lab/live/nightly.sh and run in bash against throwaway git repositories."""
import os
import re
import shutil
import subprocess

import pytest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
NIGHTLY = f"{REPO}/lab/live/nightly.sh"
pytestmark = pytest.mark.skipif(shutil.which("git") is None or shutil.which("bash") is None, reason="needs git and bash")


def _helpers() -> str:
    src = open(NIGHTLY).read()
    out = []
    for name in ("push_main", "forecast_on_remote"):
        m = re.search(rf"^{name}\(\) \{{\n.*?^\}}\n", src, re.S | re.M)
        assert m, f"{name} not found in nightly.sh"
        out.append(m.group(0))
    return "log() { echo \"LOG $*\"; }\nsleep() { :; }\n" + "".join(out)


def _git(cwd, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@example.invalid", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True, env=env)


def _setup(tmp_path):
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    ours, theirs = tmp_path / "ours", tmp_path / "theirs"
    _git(tmp_path, "clone", "-q", str(origin), str(ours))
    (ours / "README").write_text("data\n")
    _git(ours, "add", "README")
    _git(ours, "commit", "-q", "-m", "init")
    _git(ours, "push", "-q", "origin", "HEAD:main")
    _git(tmp_path, "clone", "-q", str(origin), str(theirs))
    # another session pushes research commits after our last pull (the 12-23 case)
    for k in range(3):
        (theirs / "research").mkdir(exist_ok=True)
        (theirs / "research" / f"r{k}.txt").write_text(f"{k}\n")
        _git(theirs, "add", "research")
        _git(theirs, "commit", "-q", "-m", f"research {k}")
    _git(theirs, "push", "-q", "origin", "HEAD:main")
    # our issue: forecasts/<D>/ committed locally on the old base
    d = ours / "forecasts" / "2026-12-25"
    d.mkdir(parents=True)
    (d / "forecast.csv").write_text("x\n1\n")
    (d / "SHA256SUMS").write_text("abc  forecast.csv\n")
    _git(ours, "add", "forecasts")
    _git(ours, "commit", "-q", "-m", "Data D=2026-12-25 (forecast)")
    return origin, ours


def _run(ours, script):
    env = dict(os.environ, DATA=str(ours), D="2026-12-25", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid", GIT_CONFIG_GLOBAL="/dev/null",
               GIT_CONFIG_SYSTEM="/dev/null")
    return subprocess.run(["bash", "-c", _helpers() + script], capture_output=True, text=True, env=env)


def test_plain_push_is_rejected_but_push_main_lands_it(tmp_path):
    origin, ours = _setup(tmp_path)
    assert subprocess.run(["git", "-C", str(ours), "push", "-q", "origin", "HEAD:main"], capture_output=True).returncode != 0
    r = _run(ours, 'forecast_on_remote && echo ON || echo OFF; push_main "$DATA" data && echo PUSHED; '
                   'forecast_on_remote && echo VERIFIED || echo MISSING')
    assert r.stdout.splitlines()[0] == "OFF"
    assert "rejected or failed (try 1)" in r.stdout and "PUSHED" in r.stdout and "VERIFIED" in r.stdout, r.stdout + r.stderr
    files = _git(origin, "ls-tree", "-r", "--name-only", "main").stdout.split()
    assert "forecasts/2026-12-25/SHA256SUMS" in files and "research/r2.txt" in files   # both kept, nothing lost


def test_forecast_on_remote_fails_without_a_push(tmp_path):
    _, ours = _setup(tmp_path)
    r = _run(ours, "forecast_on_remote && echo VERIFIED || echo MISSING")
    assert r.stdout.strip() == "MISSING"


def test_push_main_rebases_with_a_modified_tracked_file(tmp_path):
    # the lab checkout often has docs/live/tso_pubtime.csv modified at push time; --autostash keeps the retry working
    origin, ours = _setup(tmp_path)
    (ours / "README").write_text("data, modified and not committed\n")
    r = _run(ours, 'push_main "$DATA" data && echo PUSHED; forecast_on_remote && echo VERIFIED || echo MISSING')
    assert "PUSHED" in r.stdout and "VERIFIED" in r.stdout, r.stdout + r.stderr
    assert (ours / "README").read_text() == "data, modified and not committed\n"   # the local change survives
