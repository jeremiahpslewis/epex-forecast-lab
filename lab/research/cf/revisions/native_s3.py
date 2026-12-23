"""Research-only wrapper: lab/inputs/s3_weather.py with ICON-EU NATIVE-grid models (lab/inputs is not changed).

Since 2026-11-30 the regular-grid dwd_icon* datasets on the Open-Meteo S3 bucket have stopped; the native icosahedral
ICON-EU datasets continue (data_run from 2026-10-03):
  dwd_icon_eu_native_model_level  u/v wind at 80 / 120 / 180 m  (the app's 80 m zone wind and 120 m grid wind)
  dwd_icon_eu_native              direct + diffuse radiation, temperature_2m, pressure_msl, relative_humidity_2m
Files are [1, ncell, ntime]; a point maps to cell (0, i), i = the nearest native cell centre (great-circle, from
data/dwd_icon_eu_native/static/coordinates.om, the same 768,608-cell grid for both datasets). Everything else
(run choice by publication time, vintage k semantics, time interpolation, radiation handling) is s3_weather.py's.
Model name to pass: "icon_eu_native" expands to the two datasets in that order.
usage: omvenv/bin/python native_s3.py vintage --store GRID --k 1 2 3 --start .. --end .. --models icon_eu_native --out X
"""
import os, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "inputs"))
import s3_weather as sw  # noqa: E402

NATIVE = ("dwd_icon_eu_native_model_level", "dwd_icon_eu_native")
_coord = None
_orig_cells = sw.cells


def _coords():
    global _coord
    if _coord is None:
        fn = f"{sw.CACHE}/coord_dwd_icon_eu_native.npz"
        if not os.path.exists(fn):
            from omfiles import OmFileReader
            os.makedirs(sw.CACHE, exist_ok=True)
            tmp = fn + ".om"
            with sw.fs().open(f"{sw.BUCKET}/data/dwd_icon_eu_native/static/coordinates.om", "rb") as f, open(tmp, "wb") as g:
                g.write(f.read())
            r = OmFileReader(tmp)
            lat = np.asarray(r.get_child_by_name("lat").read_array((slice(None), slice(None)))).ravel()
            lon = np.asarray(r.get_child_by_name("lon").read_array((slice(None), slice(None)))).ravel()
            np.savez(fn, lat=lat, lon=lon); os.remove(tmp)
        z = np.load(fn)
        la, lo = np.radians(z["lat"].astype(float)), np.radians(z["lon"].astype(float))
        _coord = np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], axis=1)
    return _coord


def nearest(points):
    xyz = _coords()
    out = []
    for la, lo in points:
        la, lo = np.radians(la), np.radians(lo)
        p = np.array([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)])
        i = int(np.argmax(xyz @ p))
        d = np.degrees(np.arccos(min(1.0, float(xyz[i] @ p)))) * 111.2
        out.append((0, i, d))
    return out


def cells(model, points):
    if model in NATIVE:
        return [(c[0], c[1]) for c in nearest(points)]
    return _orig_cells(model, points)


sw.cells = cells


def _expand(argv):
    if "--models" in argv:
        i = argv.index("--models") + 1
        j = i
        while j < len(argv) and not argv[j].startswith("--"):
            j += 1
        ms = []
        for m in argv[i:j]:
            ms += list(NATIVE) if m == "icon_eu_native" else [m]
        argv = argv[:i] + ms + argv[j:]
    return argv


if __name__ == "__main__":
    sys.argv = _expand(sys.argv)
    sw.main()
