import os, shutil, subprocess, sys
import pandas as pd
sys.path.insert(0, "/home/user/epex-forecast-lab/lab/live")
from weather_archive import read_store
from concurrent.futures import ThreadPoolExecutor
L = "/tmp/claude-0/s/303022347248/scratchpad/lab_sp"
STORES = {"GRID": "gridweather_v1_DE_LU", "DE": "weather_v2_DE_LU", "AT": "weather_v2_AT", "BE": "weather_v2_BE", "FR": "weather_v2_FR",
          "NL": "weather_v2_NL", "SE4": "weather_v2_SE_4", "DK1": "weather_v2_DK_1", "DK2": "weather_v2_DK_2"}
day = sys.argv[1]
d = pd.Timestamp(day)
asof = (pd.Timestamp(day, tz="Europe/Berlin") - pd.Timedelta(days=1)).replace(hour=12).tz_convert("UTC") - pd.Timedelta(hours=1)  # gate - 1 h
out = f"{L}/noonsim/{day}"
if os.path.exists(out): shutil.rmtree(out)
shutil.copytree(f"{L}/live/{day}/stores", f"{out}/stores")
for f in ("fetch_log.json", "grid_prev_live.parquet", "ifs_live.json", "ifs_live.parquet"):
    if os.path.exists(f"{L}/live/{day}/{f}"): shutil.copy2(f"{L}/live/{day}/{f}", out)
start, end = (d - pd.Timedelta(days=2)).date(), (d + pd.Timedelta(days=5)).date()
def one(st):
    fn = f"{out}/s3_{st}.parquet"
    p = subprocess.run([f"{L}/omvenv/bin/python", "-I", "/home/user/epex-forecast-lab/lab/inputs/s3_weather.py", "store", "--store", st, "--start", str(start),
                        "--end", str(end), "--mode", "latest", "--asof", asof.isoformat(), "--out", fn], cwd=f"{L}/noonsim",
                       capture_output=True, text=True, env=dict(os.environ, LAB_SP=L), timeout=900)
    return st, p.returncode, p.stderr[-200:]
with ThreadPoolExecutor(5) as ex:
    res = list(ex.map(one, STORES))
cut = pd.Timestamp(d - pd.Timedelta(days=2), tz="UTC") + pd.Timedelta(hours=12)
for st, rc, err in res:
    if rc != 0: print(st, "FAILED", err); continue
    new = pd.read_parquet(f"{out}/s3_{st}.parquet").dropna()
    new.index = pd.DatetimeIndex(new.index).tz_convert("UTC")
    fn = f"{out}/stores/{STORES[st]}.json.gz"
    old = read_store(fn)
    new = new.loc[cut:, list(old.columns)]
    merged = pd.concat([old.loc[:cut - pd.Timedelta(minutes=1)], new])
    merged = merged[~merged.index.duplicated(keep="last")].sort_index()
    merged.index.name = "time"; merged.to_json(fn, compression="gzip")
    print(st, "replaced from", cut, "rows", len(new), "to", new.index.max())
print("asof", asof)
