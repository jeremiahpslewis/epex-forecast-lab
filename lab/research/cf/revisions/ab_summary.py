"""Summarise the ICON-first vs IFS-only full-harness A/B (scratch npz from faithful_bt.py); prints aggregates only.

Per arm and member (trees, timestral, market, issued blend): the forecast level shift against the ICON arm (mean over
QH of forecast_arm - forecast_icon, ct/kWh), the change in MAE, and the RL shift of the trees' residual load (GW).
Intervals: bootstrap over days (n is small; with 7 days a 7-day block is the whole sample, so days are resampled iid).
usage: python ab_summary.py BASE_DIR [arms...]
"""
import glob, os, sys
import numpy as np

BASE = sys.argv[1]
ARMS = sys.argv[2:] or ["ifs", "gridifs"]
MEM = ["trees", "timestral", "market", "issued"]


def load(arm):
    out = {}
    for f in sorted(glob.glob(f"{BASE}/ab_{arm}/out/*.npz")):
        z = np.load(f, allow_pickle=True)
        out[os.path.basename(f)[:10]] = {k: z[k] for k in z.files if k != "meta"}
    return out


def ci(x, rng=np.random.default_rng(0)):
    x = np.asarray(x); b = [x[rng.integers(0, len(x), len(x))].mean() for _ in range(4000)]
    return f"{x.mean():+.2f} [{np.percentile(b, 2.5):+.2f}, {np.percentile(b, 97.5):+.2f}]"


def main():
    ref = load("icon")
    print("days icon:", sorted(ref))
    for arm in ARMS:
        a = load(arm)
        days = sorted(set(ref) & set(a))
        print(f"\n== {arm} - icon, {len(days)} days: {days[0]}..{days[-1]}")
        rl = [np.mean(a[d]["rl_trees"] - ref[d]["rl_trees"]) for d in days]
        rlb = [np.mean(ref[d]["rl_trees"] - ref[d]["rl_true"]) for d in days]
        rla = [np.mean(a[d]["rl_trees"] - a[d]["rl_true"]) for d in days]
        print(f"RL trees shift GW {ci(rl)} | RL bias icon {np.mean(rlb):+.2f} {arm} {np.mean(rla):+.2f}")
        for k in ("rlc_base_tso_wind", "rlc_base_tso_load", "rlc_base_tso_solar"):
            if k in a[days[0]]:
                print(f"  {k} shift GW {ci([np.mean(a[d][k] - ref[d][k]) for d in days])}")
        print("member     level shift ct/kWh          MAE icon  MAE arm   dMAE                bias icon  bias arm")
        for m in MEM:
            lev = [np.mean(a[d][m] - ref[d][m]) for d in days]
            mi = [np.mean(np.abs(ref[d][m] - ref[d]["actual"])) for d in days]
            ma = [np.mean(np.abs(a[d][m] - a[d]["actual"])) for d in days]
            bi = np.mean([np.median(ref[d][m] - ref[d]["actual"]) for d in days])
            ba = np.mean([np.median(a[d][m] - a[d]["actual"]) for d in days])
            print(f"{m:10s} {ci(lev):28s} {np.mean(mi):8.3f} {np.mean(ma):8.3f}  {ci(np.array(ma) - np.array(mi)):20s} {bi:+.2f}  {ba:+.2f}")
        per = [f"{d[5:]}: rl {np.mean(a[d]['rl_trees'] - ref[d]['rl_trees']):+.1f} lev {np.mean(a[d]['issued'] - ref[d]['issued']):+.2f}" for d in days]
        print("per day (RL GW, blend level ct/kWh):", "; ".join(per))


if __name__ == "__main__":
    main()
