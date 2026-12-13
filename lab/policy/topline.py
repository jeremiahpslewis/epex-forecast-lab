"""Running top-line test of A against the frozen champion (docs/DESIGN.md sections 1b and 4), as EPEX META reads it.

This is a reader, not the judge: the record of A is the scorer's output in the data repository, and if an official
implementation under lab/scoring/ exists, its numbers win. It computes, from a table of daily MAEs,

    d_t = MAE_t(A) - MAE_t(champion)                  (ct/kWh; negative = A better)

non-overlapping 7-day blocks counted from the first day of the current A version, block means clipped to [-B, B] with
B = 0.35, and an always-valid empirical-Bernstein confidence sequence (Waudby-Smith and Ramdas, predictable plug-in) on
the clipped block means at level alpha_k = 0.10 * 6 / (pi^2 k^2), k = A version. A block counts once its 7 calendar
days have passed and at least 4 of them are scored; failed days are excluded, as in section 4.

usage: python lab/policy/topline.py SCORES.csv [--a-col team_blend] [--c-col champion_blend] [--start 2026-12-15]
       [--a-version 2] [--test-k 1] [--block 7]
"""
from __future__ import annotations

import argparse
import csv
import math
import sys
from datetime import date, timedelta

B = 0.35
ALPHA = 0.10


def alpha_k(k: int) -> float:
    return ALPHA * 6 / (math.pi ** 2 * k ** 2)


def block_means(rows: list[tuple[date, float]], start: date, block: int = 7, min_days: int = 4, today: date | None = None):
    """[(block_start, mean d, n_days)] for complete blocks."""
    today = today or max((d for d, _ in rows), default=start)
    by: dict[int, list[float]] = {}
    for d, x in rows:
        if d >= start:
            by.setdefault((d - start).days // block, []).append(x)
    out = []
    for i in sorted(by):
        b0 = start + timedelta(days=i * block)
        if b0 + timedelta(days=block - 1) <= today and len(by[i]) >= min_days:
            out.append((b0, sum(by[i]) / len(by[i]), len(by[i])))
    return out


def eb_cs(x: list[float], alpha: float, lo: float = -B, hi: float = B, c: float = 0.5):
    """Predictable plug-in empirical-Bernstein CS for the mean of observations bounded in [lo, hi]; returns the running
    intersection (lower, upper) after each observation, in the original units."""
    span = hi - lo
    z = [(min(max(v, lo), hi) - lo) / span for v in x]
    s_lx = s_l = s_psi = 0.0
    mu_hat, var_hat = 0.5, 0.25
    s_x, s_sq = 0.0, 0.0
    lo_run, hi_run = 0.0, 1.0
    out = []
    la = math.log(2 / alpha)
    for i, zi in enumerate(z, start=1):
        lam = min(math.sqrt(2 * la / (var_hat * i * math.log(1 + i))), c)
        v = 4 * (zi - mu_hat) ** 2
        psi = (-math.log(1 - lam) - lam) / 4
        s_lx += lam * zi
        s_l += lam
        s_psi += v * psi
        centre = s_lx / s_l
        width = (la + s_psi) / s_l
        lo_run, hi_run = max(lo_run, centre - width), min(hi_run, centre + width)
        out.append((lo + span * lo_run, lo + span * hi_run))
        s_x += zi
        mu_hat = (0.5 + s_x) / (i + 1)
        s_sq += (zi - mu_hat) ** 2
        var_hat = (0.25 + s_sq) / (i + 1)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scores")
    ap.add_argument("--a-col", default="team_blend")
    ap.add_argument("--c-col", default="champion_blend")
    ap.add_argument("--day-col", default="day")
    ap.add_argument("--start", default="2026-12-15", help="first delivery day of the current A version")
    ap.add_argument("--a-version", type=int, default=2)
    ap.add_argument("--test-k", type=int, default=1, help="test number of the version (DESIGN 1b)")
    ap.add_argument("--block", type=int, default=7)
    a = ap.parse_args()
    start = date.fromisoformat(a.start)
    rows = []
    with open(a.scores) as f:
        for r in csv.DictReader(f):
            if r.get("part", "prices") != "prices":
                continue
            try:
                rows.append((date.fromisoformat(r[a.day_col]), float(r[a.a_col]) - float(r[a.c_col])))
            except (KeyError, ValueError, TypeError):   # short rows (residual load, rows before the team columns)
                continue
    rows = [(d, x) for d, x in rows if d >= start and math.isfinite(x)]
    n = len(rows)
    raw = sum(x for _, x in rows) / n if n else float("nan")
    print(f"A version {a.a_version} from D = {start}: {n} scored days, mean d = {raw:+.4f} ct/kWh (A - champion)")
    bm = block_means(rows, start, a.block)
    if not bm:
        print("no complete block yet")
        return 0
    al = alpha_k(a.test_k)
    cs = eb_cs([m for _, m, _ in bm], al)
    print(f"test number k = {a.test_k}, alpha_k = {al:.4f}, B = {B}, {len(bm)} complete blocks")
    print("| block from | days | mean d | clipped | CS lower | CS upper |")
    print("|---|---|---|---|---|---|")
    for (b0, m, k), (l, u) in zip(bm, cs):
        print(f"| {b0} | {k} | {m:+.3f} | {min(max(m, -B), B):+.3f} | {l:+.3f} | {u:+.3f} |")
    l, u = cs[-1]
    verdict = "A better than the champion" if u < 0 else "A worse than the champion" if l > 0 else "undecided"
    print(f"\nverdict: {verdict} (upper {u:+.3f}, lower {l:+.3f})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
