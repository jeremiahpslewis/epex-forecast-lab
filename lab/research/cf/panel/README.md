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
from load_panel import load_panel
df = load_panel("/home/user/epex-forecast-data")                       # member, D, qh, time_utc, hour_local, forecast, actual, error
df = load_panel(DATA, members=["champion"], components=True)           # adds champion.trees / .timestral / .market
```

- Forecasts come from `research/backtest_midnight/<D>/forecast_<D>_<member>.csv` in the data repository (our own
  output). Members: `champion` (37978d1, rl base; columns trees, timestral, market, blend), `matched`, `matchedifs`
  (same columns), `upstream` (9c0c17c; blend only). The member CSVs also carry the residual load the trees read
  (`rl_trees_GW`), the one Timestral and the market route read (`rl_mixed_GW`), and `grid_k`, the previous-runs vintage
  of the DE grid weather in each slot (2 or 3 on D at the midnight gate).
- Actual DE-LU prices are fetched from energy-charts (the live scorer's source) into `$LAB_SP/cf_panel/` (or
  `$CF_PANEL_CACHE`) and joined there. They are never written into a repository; the loader refuses a cache directory
  inside one.
- `naive` (same local quarter hour, D-7) is computed by the loader from the same prices. It is not published because
  it is a price series.
- `error = forecast - actual`, ct/kWh. `qh` counts local quarter hours of D from 0 (92 or 100 on DST days); `hour_local`
  is for presentation only.
- `manifest_<D>.json` next to the CSVs records the gate, cutoff, training windows, the weather staging per store (how
  many cells came from previous_day1/2/3, fallbacks), the IFS use of matchedifs, run times and any missing member.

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
3. `wave.py --start D1 --end D2`: one wave of at most four member runs in parallel, each killed at 19 minutes (the
   lab's 20-minute rule). The harness writes one npz per day and skips existing days, so waves are repeated until the
   wave reports nothing missing. `upstream` runs on days whose champion npz exists.
4. `build_csvs.py --start D1 --end D2` writes `$LAB_SP/cf_panel/publish/<D>/` (CSVs, manifest, SHA256SUMS).
5. `lab/live/export_data.py --part research --day D --data DATA [--commit]` copies one day into
   `research/backtest_midnight/<D>/` by allow-list (forecast and manifest names only, the live no-prices check against
   the DE prices of D, D-1 and D-7, no long numeric lists in the manifest). The data repository's `.gitignore` must
   allow `research/**`. Pushing is the coordinator's decision.
