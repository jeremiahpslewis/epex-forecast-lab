"""Weather vintages for one A/B arm from the Open-Meteo S3 bucket, in the harness's VINTAGE_EXTRA format
(prev_<zone>.parquet: wind/temp/irradiance/pressure/humidity_<i>_d<k>; grid_prev.parquet: w120/sw/t2_<i>_d<k>).

Arms: native = ICON-EU native grid via native_s3.py (December, after the regular-grid ICON stopped), IFS filling gaps;
icon = the reader's ICON-first blend (dwd_icon_d2, dwd_icon_eu, dwd_icon, ecmwf_ifs025), as the history and the
API's best match are; ifs = ecmwf_ifs025 only, as the live run since 2026-12-02. Resumable per (store, chunk).
usage: omvenv/bin/python s3_arm.py --arm icon|ifs --start 2026-11-16 --end 2026-11-25 --out DIR [--stores GRID DE ...]
"""
import argparse, os, subprocess, sys
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
S3W = os.path.join(HERE, "..", "..", "..", "inputs", "s3_weather.py")
MODELS = {"icon": ["dwd_icon_d2", "dwd_icon_eu", "dwd_icon", "ecmwf_ifs025"], "ifs": ["ecmwf_ifs025"],
          "native": ["icon_eu_native", "ecmwf_ifs025"]}   # native: ICON-EU native grid (native_s3.py), IFS only where ICON lacks a value
NATIVE_S3 = os.path.join(HERE, "native_s3.py")
FILE = {"DE": "DE", "AT": "AT", "BE": "BE", "FR": "FR", "NL": "NL", "SE4": "SE4", "DK1": "DK1", "DK2": "DK2"}
ZREN = {"w80": "wind", "t2": "temp", "irradiance": "irradiance", "pressure": "pressure", "humidity": "humidity"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", required=True); ap.add_argument("--start"); ap.add_argument("--end"); ap.add_argument("--out")
    ap.add_argument("--stores", nargs="+", default=["GRID", "DE", "AT", "BE", "FR", "NL", "SE4", "DK1", "DK2"])
    ap.add_argument("--chunk-days", type=int, default=5)
    a = ap.parse_args()
    os.makedirs(f"{a.out}/parts", exist_ok=True)
    days = pd.date_range(a.start, a.end, freq="D")
    for st in a.stores:
        for i in range(0, len(days), a.chunk_days):
            s, e = days[i].date(), days[min(i + a.chunk_days, len(days)) - 1].date()
            fn = f"{a.out}/parts/{st}_{s}.parquet"
            if os.path.exists(fn):
                continue
            cmd = [sys.executable, NATIVE_S3 if a.arm == "native" else S3W, "vintage", "--store", st, "--k", "1", "2", "3", "--start", str(s), "--end", str(e),
                   "--models", *MODELS[a.arm], "--out", fn + ".tmp.parquet"]
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode != 0:
                print(st, s, "FAILED", r.stderr[-500:], flush=True); sys.exit(1)
            os.replace(fn + ".tmp.parquet", fn)
            print(st, s, e, r.stdout.strip()[-120:], flush=True)
    for st in a.stores:
        parts = sorted(f for f in os.listdir(f"{a.out}/parts") if f.startswith(st + "_") and f.endswith(".parquet") and ".tmp" not in f)
        if not parts:
            continue
        df = pd.concat([pd.read_parquet(f"{a.out}/parts/{f}") for f in parts]).sort_index()
        df = df[~df.index.duplicated()]
        if st == "GRID":
            df.astype("float32").to_parquet(f"{a.out}/grid_prev.parquet")
        else:
            df = df.rename(columns=lambda c: ZREN[c.split("_")[0]] + "_" + "_".join(c.split("_")[1:]))
            df.astype("float32").to_parquet(f"{a.out}/prev_{FILE[st]}.parquet")
        print("combined", st, df.shape, df.index.min(), df.index.max())


if __name__ == "__main__":
    main()
