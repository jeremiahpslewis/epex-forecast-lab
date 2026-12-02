"""Block bootstrap and daily-MAE helpers, shared by the lab's scorers (lab/live/naive.py, score_cache.py).

Lab copy of research/coupled-auction/io_min/distill/common.py (fork jeremiahpslewis/EpexPredictor @ 489a6b8). The
distillation-study loaders (struct_member, series_to_grid, load_members) were left behind: they read another session's
scratch, the fork's research/market-model/exp (market1) and pre-team member arrays. day_mae, boot (with its module-level
RNG seeded 0) and paired below are byte-identical to the fork's.
"""
import sys, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")

def day_mae(F, a, m=None):
    m = np.ones_like(a, bool) if m is None else m
    return np.array([np.abs(F[d] - a[d])[m[d]].mean() if m[d].any() else np.nan for d in range(len(a))])

_rng = np.random.default_rng(0)
def boot(x, blk=7, n=4000):
    """circular moving-block bootstrap by day (7-day blocks) over all days, so the interval refers to the reported mean
    (ensemble_bt.py drops the last len % 7 days from the resampling instead)"""
    x = np.asarray(x); x = x[np.isfinite(x)]; m = len(x); nb = int(np.ceil(m / blk)); xx = np.r_[x, x[:blk]]
    st = _rng.integers(0, m, (n, nb)); idx = (st[:, :, None] + np.arange(blk)[None, None, :]).reshape(n, -1)[:, :m] % m
    return np.percentile(x[idx].mean(1), [5, 95])

def paired(F1, F2, a, m=None):
    d = day_mae(F1, a, m) - day_mae(F2, a, m); b = boot(d); return f"{d.mean():+.3f} [{b[0]:+.3f}, {b[1]:+.3f}]"
