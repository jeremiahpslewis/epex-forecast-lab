# CF panel: midnight-gate backtest of the member forecasts

The common-factor sessions (CF-DECOMP, CF-MARKETS, CF-FUEL, CF-REVISIONS) decompose
e_{m,d,h} = forecast - actual across members, days and quarter hours. This directory builds the panel of member
forecasts they share and the loader that turns it into errors. The results and the coverage are in
`docs/research/cf/PANEL.md`.

## For users of the panel: rebuild e_{m,d,h} in minutes

```
git clone --depth 1 https://github.com/jeremiahpslewis/epex-forecast-data /home/user/epex-forecast-data
export LAB_SP=/tmp/lab_sp          # any scratch directory outside both repositories
python lab/research/cf/panel/load_panel.py --data /home/user/epex-forecast-data          # MAE / bias per member
```

```python
import sys; sys.path.insert(0, "lab/research/cf/panel")
from load_panel import load_panel, load_manifest, load_tidy
P = load_panel(DATA)                  # wide (CF-DECOMP's layout): index (day, qh); time_utc, hour_local, actual,
                                      # champion.trees/.timestral/.market/.blend, matched.*, matchedifs.*, upstream.blend,
                                      # naive, <source>.rl_*_GW, tso_rl_GW (+ tso_load/wind/solar_GW)
P_ll = load_panel(DATA, "live_like")  # the live-like weather mode
M = load_manifest(DATA)               # per day: weather_mode, weather_vintage_source, icon_share_DE, share_<model>, gate, ...
T = load_tidy(DATA, components=True)  # long: member, D, qh, time_utc, hour_local, forecast, actual, error
```

- Two weather modes, two folders in the data repository. `strict` (`research/backtest_midnight/<D>/`): weather after
  the gate from previous-runs vintages under the harness's whole-day rule (on D, runs at least 48 h before each valid
  time). `live_like` (`research/backtest_midnight_live_like/<D>/`): the stores a live fetch at the gate would have seen
  (per model the newest S3 run published by the gate; `replay_stores.py`). Compare the two to see how much of a
  common error is backtest staleness.
- Per day: `forecast_<D>_<member>.csv` (our own output). Members: `champion` (37978d1, rl base; columns trees,
  timestral, market, blend), `matched`, `matchedifs` (same columns), `upstream` (9c0c17c; blend only). The member CSVs
  also carry the residual load the trees read (`rl_trees_GW`), the one Timestral and the market route read
  (`rl_mixed_GW`), the residual-load components per model set (`rl_<base|matched|ifsapp>_tso_<wind|solar|load>_GW`,
  named as in live `forecast_<D>_all.csv` without the member prefix), `uses_d2_boosters` (matched, matchedifs) and
  `grid_k`, the previous-runs vintage of the DE grid weather in each slot (2 or 3 on D at the midnight gate).
- `tso_<D>.csv`: the TSO day-ahead load, wind (on- plus offshore), solar and `tso_rl_GW` = load − wind − solar for D,
  as stored in the lab's generation store (energy-charts public_power_forecast). An ORACLE: published on D-1, after
  the midnight gate, never a model input here.
- `manifest_<D>.json`: weather_mode, weather_vintage_source (`api` before D = 2026-09-25, `s3` from then on,
  `s3_latest_asof_gate` for live_like), `weather_model_mix_DE` (which model supplied D's DE hours, reconstructed from
  S3 run metadata by `model_mix.py`; the S3 frames carry no per-row model tag), gate, cutoff, training windows, the
  weather staging per store, the IFS use of matchedifs, run times and any missing member.
- Actual DE-LU prices are fetched from energy-charts (the live scorer's source; if it is down after the retries, the
  loader falls back to the scratch price store `$LAB_SP/live/stores/prices_v3_DE_LU.json.gz`, the same series, then to
  SMARD (BNetzA chart_data 4169, used only if it covers every requested quarter hour; it has no 2026-12-20)) into
  `$LAB_SP/cf_panel/` (or
  `$CF_PANEL_CACHE`) and joined there. They are never written into a repository; the loader refuses a cache directory
  inside one.
- `naive` (same local quarter hour, D-7; the repeated DST hour takes its first occurrence) is computed by the loader
  from the same prices. It is not published because it is a price series.
- `error = forecast - actual`, ct/kWh. `qh` counts local quarter hours of D from 0 (92 or 100 on DST days);
  `hour_local` is the local clock hour plus minute/60 in the wide frame, the integer hour in the tidy one.

Test: `$LAB_SP/venv/bin/python -m pytest tests/test_cf_panel.py` (offline; synthetic prices).

## For the operator: how the panel is built

All of this runs in scratch (`$LAB_SP`); prices and npz files never leave it.

1. Environments and stores (`docs/RUNBOOK.md`): `lab/setup_env.sh --weights`; `weather_archive.py restore --data DATA`;
   `lab/upstream/fetch_upstream.sh`; `bootstrap_stores.py --start 2025-03-01 --parts prices,generation,gas` (the default
   start, today − 560 d, is too late for the panel's first days: D = 2026-08-25 trains from 2025-03-03);
   `s3_weather.py points`, then `bootstrap_stores.py --start 2026-12-01 --parts weather-s3` for the weather days the
   archive lacks. Copy `$LAB_SP/live/stores` to `$LAB_SP/live_data` (the harness's read-only source) once, and do not
   refresh it during a backfill.
2. Weather vintages after the gate: `lab/inputs/fetch_vintages.py --start 2026-08-20 --end 2026-12-24 --out DIR`
   (Open-Meteo previous-runs API; run right after its 00:00 UTC quota reset) or, for days from ~2026-09-21,
   `s3_weather.py vintage` per store (no quota). Then `stage_vintages.py --src DIR` links them into the harness layout
   and extends the matched boosters' d2 history. Record what was fetched, when and from where in
   `$LAB_SP/cf_panel/vintages.json`; `build_csvs.py` copies it into every manifest.
3. `wave.py --start D1 --end D2 [--weather-mode live_like]`: one wave of at most four member runs in parallel, each killed at 19 minutes (the
   lab's 20-minute rule). The harness writes one npz per day and skips existing days, so waves are repeated until the
   wave reports nothing missing. `upstream` runs on days whose champion npz exists. For live_like, first
   `replay_stores.py --day D --vintage-grid GRID` per day (builds `$LAB_SP/cf_panel/replay/<D>/`), then the wave runs
   each member one day per process on the harness's live path. `model_mix.py --start D1 --end D2` records the weather
   model mix per day for the manifests.
4. `build_csvs.py --start D1 --end D2 [--mode live_like]` writes `$LAB_SP/cf_panel/publish[_live_like]/<D>/` (CSVs,
   tso file, manifest, SHA256SUMS).
5. `lab/live/export_data.py --part research [--weather-mode live_like] --day D --data DATA [--commit]` copies one day
   into `research/backtest_midnight[_live_like]/<D>/` by allow-list (forecast, tso and manifest names only, the live no-prices check against
   the DE prices of D, D-1 and D-7, no long numeric lists in the manifest). The data repository's `.gitignore` must
   allow `research/**`. Pushing is the coordinator's decision.
