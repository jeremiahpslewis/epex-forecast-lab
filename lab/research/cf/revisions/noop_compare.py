import glob, os, json, sys
import numpy as np, pandas as pd
N = "/tmp/claude-0/s/375805837647/scratchpad/noop/out"
for fm in sorted(glob.glob(f"{N}/*_main.parquet")):
    tag = os.path.basename(fm)[:-len("_main.parquet")]
    fb = f"{N}/{tag}_branch.parquet"
    if not os.path.exists(fb):
        print(tag, "branch missing"); continue
    a, b = pd.read_parquet(fm), pd.read_parquet(fb)
    same_shape = a.shape == b.shape and list(a.columns) == list(b.columns) and a.index.equals(b.index)
    eq = same_shape and a.equals(b)
    d = (a - b).abs().to_numpy() if same_shape else None
    nan_mis = int((a.isna() != b.isna()).to_numpy().sum()) if same_shape else None
    fbytes = open(fm, "rb").read() == open(fb, "rb").read()
    print(f"{tag:14s} rows {len(a):5d} cols {a.shape[1]:4d} identical {eq} bytes {fbytes} max|diff| {np.nanmax(d) if d is not None else 'shape differs'} nan-mismatch {nan_mis}")
