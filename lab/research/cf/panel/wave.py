"""One wave of the CF panel backfill: up to --procs member runs in parallel, each one process of faithful_bt.py (or
upstream_bt.py) over a few days, each under a hard timeout, and the wave itself ends within --budget seconds (the lab's
20-minute rule: no process runs longer than 20 minutes). Restartable: the harness writes one npz per day and skips days
that exist, so a wave simply picks the days still missing. Run it again until it reports nothing left.

Members (all at the midnight gate, strict vintages, --torch-threads 1, OMP_NUM_THREADS=1):
  champion    faithful_bt.py --rl-variant base                          (the frozen champion 37978d1 config)
  matched     faithful_bt.py --rl-variant matched, FAITHFUL_RL_LEAN=1   (skips the stored-only boosters; fed RL unchanged)
  matchedifs  faithful_bt.py --rl-variant matchedifs
  upstream    lab/upstream/upstream_bt.py, UPSTREAM_CHAMP_DIR = the champion's npz (needs the champion's day first)
Output: $LAB_SP/cf_panel/runs/<member>/<D>.npz, logs in $LAB_SP/cf_panel/logs/.

usage: LAB_SP=... python wave.py --start 2026-11-23 --end 2026-12-22 [--members champion,matched,...] [--procs 4]
       [--days-per-job N] [--budget 1140] [--dry]
"""
import argparse
import os
import subprocess
import sys
import time
from datetime import date, timedelta

SP = os.path.realpath(os.environ["LAB_SP"])
REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))
RUNS = f"{SP}/cf_panel/runs"
LOGS = f"{SP}/cf_panel/logs"
PY = f"{SP}/tsvenv/bin/python"
FAITHFUL = f"{REPO}/lab/harness/faithful_bt.py"
UPSTREAM = f"{REPO}/lab/upstream/upstream_bt.py"
ORDER = ("champion", "matched", "matchedifs", "upstream")
# rough seconds per day at one thread (first measurements; the wave packs days by these)
SECS = {"champion": 330, "matched": 330, "matchedifs": 360, "upstream": 60}
SETUP = {"champion": 60, "matched": 80, "matchedifs": 90, "upstream": 90}


def cmd(member, days, out):
    env = dict(os.environ, OMP_NUM_THREADS="1", FAITHFUL_GATE="midnight", LAB_SP=SP)
    ds = ",".join(map(str, days))
    if member == "upstream":
        env["UPSTREAM_CHAMP_DIR"] = f"{RUNS}/champion"
        return [PY, UPSTREAM, "--days", ds, "--out", out], env
    variant = {"champion": "base", "matched": "matched", "matchedifs": "matchedifs"}[member]
    if member == "matched":
        env["FAITHFUL_RL_LEAN"] = "1"
    return [PY, FAITHFUL, "--gate", "midnight", "--rl-variant", variant, "--torch-threads", "1", "--days", ds, "--out", out], env


def missing(member, days):
    return [d for d in days if not os.path.exists(f"{RUNS}/{member}/{d}.npz")
            and not (member == "upstream" and not os.path.exists(f"{RUNS}/champion/{d}.npz"))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--members", default=",".join(ORDER))
    ap.add_argument("--procs", type=int, default=4)
    ap.add_argument("--budget", type=int, default=1140, help="seconds; every job is killed at this point")
    ap.add_argument("--days-per-job", type=int, default=0, help="0 = as many as fit the budget by SECS")
    ap.add_argument("--newest-first", action="store_true")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    s, e = date.fromisoformat(a.start), date.fromisoformat(a.end)
    days = [s + timedelta(days=i) for i in range((e - s).days + 1)]
    if a.newest_first:
        days = days[::-1]
    os.makedirs(LOGS, exist_ok=True)
    jobs = []
    for m in [x for x in ORDER if x in a.members.split(",")]:
        todo = missing(m, days)
        n = a.days_per_job or max(1, (a.budget - SETUP[m] - 60) // SECS[m])
        jobs += [(m, todo[i:i + n]) for i in range(0, len(todo), n)]
    left = sum(len(d) for _, d in jobs)
    print(f"{left} member-days missing in {len(jobs)} jobs; this wave runs {min(len(jobs), a.procs)}", flush=True)
    if a.dry or not jobs:
        for m, d in jobs[:a.procs]:
            print(" ", m, d[0], "..", d[-1], len(d))
        return
    t0 = time.time()
    procs = []
    for m, d in jobs[:a.procs]:
        os.makedirs(f"{RUNS}/{m}", exist_ok=True)
        c, env = cmd(m, d, f"{RUNS}/{m}")
        logf = open(f"{LOGS}/{m}_{d[0]}_{int(t0)}.log", "w")
        procs.append((m, d, subprocess.Popen(c, env=env, stdout=logf, stderr=subprocess.STDOUT, cwd=SP, start_new_session=True), logf))
        print(f"  start {m} {d[0]}..{d[-1]} ({len(d)} days)", flush=True)
    for m, d, p, logf in procs:
        try:
            p.wait(timeout=max(1, a.budget - (time.time() - t0)))
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, 9)
            p.wait()
        logf.close()
        done = len(d) - len(missing(m, d))
        print(f"  {m} {d[0]}..{d[-1]}: {done}/{len(d)} days done, exit {p.returncode}, {time.time() - t0:.0f}s", flush=True)
    print(f"wave {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    sys.exit(main())
