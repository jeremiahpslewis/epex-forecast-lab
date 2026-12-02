# epex-forecast-lab

A research lab for day-ahead price forecasts for Germany. It is built around the deployed EpexPredictor ensemble.

- **Design (what the lab is meant to become):** [`docs/DESIGN.md`](docs/DESIGN.md).
- **Migration (what was carried over from the fork and what was left behind):** [`docs/MIGRATION.md`](docs/MIGRATION.md).
- **Licence and attribution:** [`LICENSE`](LICENSE) (BSD 3-Clause, Adrian Batzill) and [`NOTICE.md`](NOTICE.md).
- **Data** (issued forecasts, hashes, input logs, scores, logged inputs; no prices): the separate repository
  `epex-forecast-data`.

## Layout

| path | what |
|---|---|
| `predictor/`, `tests/`, `requirements*.txt` | The app, byte-identical to the fork jeremiahpslewis/EpexPredictor at 489a6b8. Its docs are in `docs/APP_README.md`. Changes to it go to the fork by pull request. |
| `lab/harness/faithful_bt.py` | The as-of-gate harness. It reruns `predictor/` as it would have run at the gate (backtest), or on the morning's stores (`FAITHFUL_LIVE=1`). |
| `lab/harness/common.py` | Daily MAE and the paired 7-day block bootstrap. |
| `lab/live/` | The daily live forecast: `live_forecast.py` runs `live_fetch.py`, `app_run.py`, the harness (champion, `matched`, `matchedifs`) and upstream. It also holds the scorers `score_live.py` (live days), `score_cache.py` (stored npz) and `naive.py`. |
| `lab/inputs/` | Input readers and loggers: `s3_weather.py` (Open-Meteo S3 bucket), `ifs_live.py` / `ifs_build.py` (ECMWF IFS vintages on the 58 grid points) and `mosmix_log.py` (DWD MOSMIX). |
| `lab/upstream/` | The upstream comparison: `upstream_bt.py`, `fetch_upstream.sh` (fetches b3nn0/EpexPredictor at 9c0c17c into scratch) and `faithful_bt_37978d1.py` (the pinned harness used by its backtest mode). |
| `docs/` | The record: `TEAM_PLAN.md`, `SCOREBOARD.md`, `TRIALS.md`, `LIVE.md`, `UPSTREAM.md`; per-role notes in `docs/results/`; the daily live notes in `docs/live/`. |

## Scratch (`LAB_SP`)

Everything that is not code lives in a scratch directory named by the environment variable `LAB_SP`. Its default is
`./scratch`, which is ignored by git. It holds:

- the Python environments:
  - `tsvenv`: the app, LightGBM, torch and Timestral;
  - `omvenv`: `omfiles`, `s3fs` and `pyproj`, for `lab/inputs`;
  - `venv`: the app and pytest;
- the app's data stores;
- the inputs and outputs of the harness, such as `live_data/`, `faithful/`, `fresh_data/`, `dense/`, `prev_all/`,
  `prev_d1/` and `ifs_hist/`;
- the live outputs (`live/<D>/`);
- the upstream extract;
- the ENTSO-E key (`entsoe/key`). The key is never in either repository.

The fork's code used `SP` with a hard-coded default. The lab uses `LAB_SP` and passes it to every child process. The
layout inside scratch is unchanged, so an existing fork scratch directory works as it is (`docs/MIGRATION.md` names
which script produced which input).

```
export LAB_SP=/path/to/scratch
lab/upstream/fetch_upstream.sh                                        # once: upstream 9c0c17c -> $LAB_SP/upstream
$LAB_SP/tsvenv/bin/python lab/live/live_forecast.py --day 2026-12-04  # live forecast for D (docs/LIVE.md)
$LAB_SP/tsvenv/bin/python lab/live/live_forecast.py --day D --skip-fetch --dry-run --out DIR   # replay on a snapshot copy
$LAB_SP/tsvenv/bin/python lab/live/score_live.py --day D --part prices
$LAB_SP/tsvenv/bin/python lab/harness/faithful_bt.py --days 2026-10-14 --rl-variant base --out DIR   # always pass --out
$LAB_SP/venv/bin/python -m pytest tests
```

`faithful_bt.py` writes to `$LAB_SP/faithful/out_<vintage>` if no `--out` is given. That is where the stored champion
backtest lives, so always pass `--out`.

## Rules carried over from the fork

- Every run takes at most 20 minutes of wall-clock time.
- No EPEX price data and no EPEX rules documents go in either repository.
- The ENTSO-E key stays in scratch.
- `predictor/` changes only by a pull request to the fork, after a promotion decision by the user.
