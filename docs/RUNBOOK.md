# Runbook: daily operation of the lab

Current commands. `docs/LIVE.md` is the fork's record of how the live forecast came about; where it differs, this file
wins. Times are UTC unless marked Berlin. The gate is D-1 12:00 Berlin (11:00 UTC in winter, 10:00 UTC in summer).

## Setup (once per machine)

```
export LAB_SP=/path/to/persistent/scratch        # outside the checkout; live_forecast.py refuses a path inside it
lab/setup_env.sh --weights                       # tsvenv, omvenv, venv from lab/env/*.lock.txt; Timestral weights
lab/upstream/fetch_upstream.sh                   # upstream 9c0c17c (and its LICENSE) into $LAB_SP/upstream
mkdir -p "$LAB_SP/entsoe" && chmod 700 "$LAB_SP/entsoe"   # optional key file $LAB_SP/entsoe/key, mode 600
```

- **Persistent state.** `$LAB_SP` must survive between runs: it holds the app's stores (about 87 MB, including EPEX
  prices, which may not go into either repository), the weather archives (`dense/`, `prev_all/`, `prev_d1/`,
  `ifs_hist/`, `fresh_data/`) and the live snapshots. Use a persistent volume, or sync it from a private bucket before
  each task and back after it. The producers in `lab/inputs/` can rebuild the archives only as far back as the APIs
  serve them, and the price history not at all.
- **Hugging Face cache.** The harness sets `HF_HUB_OFFLINE=1`. The Timestral weights must be in the cache (`HF_HOME`,
  default `~/.cache/huggingface`) of the user that runs the tasks; `setup_env.sh --weights` fetches them.
- **Data repository checkout**, for example `$DATA=/path/to/epex-forecast-data`, with push access (deploy key or token
  set up by the owner). Branch protection on `main` without force-push, set by the owner, is what makes the record
  tamper-evident (`docs/DESIGN.md` §8).

## The three daily tasks

All with `export LAB_SP=...` and from the lab checkout. Never run the fork's live pipeline and the lab's on the same
day on the same scratch: both write `$LAB_SP/live/stores` and `live/<D>/`. (The fork is deleted; this matters only for a
copy of it.)

### 1. Forecast, D-1 09:10 UTC (machine otherwise idle until about 09:45; no heavy CPU 09:00-09:50)

```
D=$(date -u -d tomorrow +%F)
timeout 1500 $LAB_SP/tsvenv/bin/python lab/live/live_forecast.py --day $D
```

- Output `$LAB_SP/live/$D/` (CSVs, input log, `SHA256SUMS`) and the note `docs/live/$D.md` in the checkout (never
  overwritten; a second note is written as `$D_2.md` and reported).
- About 7 minutes on an idle machine; the fetch alone can take up to about 11 minutes when Open-Meteo throttles.
- `timeout` sends SIGTERM: the script kills its children's process groups and releases its lock.
- If the fetch fails outright: rerun with `--skip-fetch --out DIR` on an earlier snapshot (`DIR` holding `stores/` and
  `fetch_log.json` from an earlier `live_fetch.py`). See `docs/LIVE.md` for the fallbacks.

**Pre-gate push (part of the forecast task, right after it, well before the gate):**

```
$LAB_SP/tsvenv/bin/python lab/live/export_data.py --day $D --data $DATA --part forecast --commit
git -C $DATA push
git add docs/live/$D.md && git commit -m "Live D=$D issued (hashes only)" && git push
```

`export_data.py` copies exactly the files named in `SHA256SUMS` (checked with `sha256sum -c` before and after), the
issue day's MOSMIX files and the IFS partitions, by allow-list only, and refuses prices, stores, npz, logs, credential
text and symlinks. A forecast whose push lands after the gate is still issued, but the record must say it was not
pre-gate.

### 2. MOSMIX log, about 09:44 UTC

```
$LAB_SP/tsvenv/bin/python lab/inputs/mosmix_log.py
```

Bright Sky keeps no past forecasts; a missed day is lost. Its file goes to the data repository with the next forecast
export (or run `export_data.py --part forecast` again: issued files are skipped as unchanged).

### 3. Scoring, 13:45 Berlin (after D's auction results are published)

```
$LAB_SP/tsvenv/bin/python lab/live/score_live.py --day $D --part prices        # prices of D (today's auction)
$LAB_SP/tsvenv/bin/python lab/live/export_data.py --day $D --data $DATA --part scores --commit
git -C $DATA push
```

The residual-load score of a day D needs the TSO day-ahead figures for all of D, which are complete on the morning of
D; the fork ran it right after the forecast task (for example D = 2026-12-02 at 09:28 UTC on 12-02):

```
T=$(date -u +%F)
$LAB_SP/tsvenv/bin/python lab/live/score_live.py --day $T --part rl
$LAB_SP/tsvenv/bin/python lab/live/export_data.py --day $T --data $DATA --part scores --commit && git -C $DATA push
```

The scoring steps commit scores only (`scores/<D>/`, `scores/scores.csv`, which is append only); they never touch
`forecasts/`.

## Cutover rehearsal (before the lab takes over a live day)

A dry run on a copy of an issued snapshot must reproduce the issued files:

```
mkdir -p /tmp/rehearsal && cp -a $LAB_SP/live/<D>/{stores,fetch_log.json,grid_prev_live.parquet} /tmp/rehearsal/
$LAB_SP/tsvenv/bin/python lab/live/live_forecast.py --day <D> --skip-fetch --dry-run --no-matchedifs --out /tmp/rehearsal
# compare data rows (not the '#' header lines) of forecast_<D>_{champion,matched,upstream}.csv and team_forecast_<D>.csv
# with the issued ones; the app depends on the wall clock (training window now - 540 d) and is compared within the
# same quarter hour only. Delete docs/live/dry_<D>.md afterwards.
```

`--no-matchedifs` keeps the dry run off the network: the IFS step tops up `$LAB_SP/ifs_hist` even with `--skip-fetch`.
For `matchedifs`, run the harness alone with `FAITHFUL_LIVE=1 FAITHFUL_LIVE_DIR=<snapshot with ifs_live.parquet/json>`
and `FAITHFUL_IFS_HIST=<frozen copy of ifs_hist>`.

## Proxies: why the app's Nord Pool test fails in proxied containers

The app's stores use `aiohttp.ClientSession()`, and aiohttp ignores `HTTPS_PROXY` unless the session is created with
`trust_env=True`. The app does not set it. In a container that reaches the internet only through a proxy, every request
of the app itself fails; the Nord Pool integration test (`tests/test_pricestore.py::TestPriceStoreNordPoolIntegration`)
is where this shows, because it is the only live network test.

The live pipeline is not affected for a different reason than the host: `lab/live/live_fetch.py` and
`lab/live/score_live.py` replace `aiohttp.ClientSession` with a subclass that sets `trust_env=True` before they import
the app, so the app's own store classes (energy-charts prices and TSO figures, THE gas, Open-Meteo) go through the proxy
when called from them. Their `urllib` requests (previous-runs API, Bright Sky, model metadata) honour `HTTPS_PROXY`
natively. `app_run.py` and the harness run offline on the fetched snapshot. To run the Nord Pool test behind a proxy,
start pytest through a wrapper that sets `trust_env=True` on `aiohttp.ClientSession.__init__`.

## Checks after any change to `lab/` or `predictor/`

- `$LAB_SP/venv/bin/python -m pytest tests`
- the champion backtest of one day must stay bit-identical:
  `OMP_NUM_THREADS=1 $LAB_SP/tsvenv/bin/python lab/harness/faithful_bt.py --days 2026-10-14 --rl-variant base --torch-threads 1 --out DIR`
  (always pass `--out`; the default directory is the stored champion backtest)
- the cutover rehearsal above.
