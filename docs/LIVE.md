> Migrated from the fork at 489a6b8 (deleted 2026-12-02; provenance in `docs/MIGRATION.md`), `research/coupled-auction/io_min/team/E/LIVE.md`: verbatim, except that the fork session's scratch path is written `$SP`. Paths and commands inside refer to the fork's layout and scratch; `docs/MIGRATION.md` maps them to this repository.
>
> **Current commands are in [`docs/RUNBOOK.md`](RUNBOOK.md).** The commands below are the fork's, kept as the record. One correction (S review, 2026-12-02): the fork's lock was removed by `atexit`, which does not run on SIGKILL or on an unhandled SIGTERM, so a killed run could leave a stale lock. The lab's `live_forecast.py` writes its PID into the lock, treats a lock with a dead PID as stale, and on SIGTERM/SIGINT kills its children's process groups and releases the lock.

> **Midnight cycle from 2026-12-07 (owner decision).** The forecast for D is issued before D-1 00:00 Europe/Berlin by
> `lab/live/nightly.sh` in a Claude cloud session (scheduled task at about 22:37 Berlin on D-2); the 09:10 UTC run and the
> D-1 12:00 gate below are history (last issued day 2026-12-07). What changed in `live_forecast.py`: the gate is
> `gate_of(D, "midnight")` and is passed to the harness as `FAITHFUL_GATE`; hard stops are gate − 15 min for the shadows
> and gate − 8 min for app and champion; the team forecast is built by EPEX META's
> `lab/policy/apply.team_forecast` (run by `policy_run.py`, record `policy_<D>.json`); the input log adds
> `gas_day_D-1_present`, `gate_kind` and the policy block. **Owner's decision of 2026-12-07: the live weather comes
> from Open-Meteo's S3 bucket every night, for every member** (no paid API key; the free quota on the shared egress IP
> is spent by the evening). **The frozen champion from 2026-12-08 on** is the 37978d1 code (rl base) at the midnight gate, trained on the S3-rebuilt weather history (the fork's API archive was lost) and fed S3 weather every night. Its forward record from the first midnight issue (D = 2026-12-10) is therefore not comparable with its record up to 2026-12-07 (noon gate, API-sourced weather); the same holds for every shadow and for upstream. Comparisons of the lab's forecast A with the champion stay valid, since both are issued under the same conditions each day. Commands, state and budgets: `docs/RUNBOOK.md`.

# Daily live forecast (team E)

## Command (morning of D-1, machine otherwise idle, start ~09:30 UTC, CET gate 11:00 UTC)

```
SP=$SP
cd <fork checkout>/research/coupled-auction/io_min/team/E
SP=$SP $SP/tsvenv/bin/python live_forecast.py --day 2026-11-28
```

- Output directory `$SP/live/<D>/`; it refuses to run if that directory already holds an issued forecast (`SHA256SUMS`)
  or another run holds `$SP/live/<D>/.lock` (the lock is released automatically on any exit, abort included).
- Expected runtime on an idle machine ~12-17 min (dry run under load: fetch 6 min + forecasts 6.5 min); hard stop for
  the matched shadow at gate - 55 min (10:05 UTC); app and champion may run to gate - 10 min, so a late start still
  issues (`--deadline YYYY-MM-DDTHH:MM` overrides all). The input log records whether THE gas day D was already served
  (`gas_day_D_present`); the app path keeps it, the champion cuts it.
- If the fetch fails outright: rerun with `--skip-fetch` on a snapshot made earlier (`--out` pointing to a directory whose
  `stores/` and `fetch_log.json` come from an earlier `live_fetch.py`, e.g. the 06:05 prefetch
  `$SP/live/prefetch/2026-11-28_0605`, copied to a new directory first).
- Dry run for a day whose auction is past: `--dry-run` (writes to `$SP/live/dry/<D>/`, labelled, never scored).

## What it does

1. `live_fetch.py`: the app's own store classes update the persistent store directory `$SP/live/stores` (prices for
   8 zones, THE gas, TSO wind/solar/load, weather for 8 zones and the DE grid from `api.open-meteo.com` over the app's
   refresh window now - 1 d .. now + 8 d), then snapshot it to `$SP/live/<D>/stores`.
   - Weather contingency: on a failure (HTTP 429 daily quota) the identical request goes to
     `previous-runs-api.open-meteo.com` (unsuffixed variables = latest forecast, `minutely_15` supported); if that fails
     too, the store keeps the last good fetch. Each store's source and fetch time are logged and printed in every CSV
     header (`primary` / `fallback` / `stored`).
   - Also fetched: Open-Meteo previous-runs d1..d3 for the 58 grid points (matched shadow), energy-charts' day-ahead
     load / wind / solar for D as served at that moment (publication-timing evidence), Open-Meteo model run metadata.
2. If every Open-Meteo host failed and no earlier fetch covers D, the snapshot (never the persistent store) is filled
   from the newest local previous-runs files (d1 > d2 > d3; this run's grid file first), labelled `EMERGENCY fill` in
   every header: a forecast on stale weather is issued, not withheld. Checks that abort: DE prices end exactly at D-1 23:45 local with all of D-1; TSO figures complete for D-1; weather
   covers D. The matched shadow runs only if its d2 grid history is genuine to the cutoff (valid time - 48 h before the
   file's fetch time).
3. Three forecasts in parallel, one thread each, on the same snapshot (hard stops above):
   - `app`: the deployed app path (`app_run.py`: `BaseModelCoordinator._do_update` + `RegionPriceManager`), network off;
   - `champion`: `faithful_bt.py --rl-variant base` with `FAITHFUL_LIVE=1` (the frozen champion config on live inputs);
   - `matched`: `faithful_bt.py --rl-variant matched`, **shadow only** (d2-trained RL boosters on live weather has no
     backtest; S, 2026-11-26).
   - `matchedifs` (from D = 2026-12-03, I008, `team/I/MATCHEDIFS.md`): `faithful_bt.py --rl-variant matchedifs`,
     **shadow only**. It is `matched` plus ECMWF IFS features in the RL boosters.
     - **IFS input:** `team/I/ifs_live.py` (omvenv) runs in the background from the start of the run. It reads the S3
       bucket, not Open-Meteo's API, and takes about 10 s. It tops up the IFS archive `SP/ifs_hist` and writes
       `OUT/ifs_live.parquet/.json`: the newest IFS run published (S3 `created_at`) before the fetch time, or before
       the snapshot's `fetch_start_utc` with `--skip-fetch`.
     - **Launch:** after the other three, only if that frame is ok and the d2 grid history is genuine. It is niced.
     - **Hard stop:** gate − 55 min, and never later than 22 min after the start.
     - **Failure:** any failure is logged in the input log, and the other three issue as before.
     - **Switch off:** `--no-matchedifs`.
     - **Cost (12-02 dry runs, `--skip-fetch`):**

       | run | processes | forecast phase |
       |---|---|---|
       | with matchedifs, not niced | 4 | 557 s |
       | with matchedifs, niced | 4 | 425 s |
       | IFS step failed, so without matchedifs | 3 | 406 s |

       Two runs cannot tell whether `nice` caused the difference. The issue waits for matchedifs, capped as above.
   - `upstream` (from D = 2026-12-03, E-upstream-live, section below): the upstream EpexPredictor (commit 9c0c17c) via
     `upstream_bt.py` on the champion's live staging, **comparison only**. Launched last, `nice -n 19`, one thread; own
     hard stop; `--no-upstream` switches it off.
4. Files in `$SP/live/<D>/`: `team_forecast_<D>.csv` (= champion, else app), `forecast_<D>_{app,champion,matched,matchedifs,upstream}.csv`,
   `forecast_<D>_all.csv` (all members + residual load per run and model set, GW), `input_log_<D>.{md,json}`,
   `SHA256SUMS`; the hashes, absolute paths and input log are copied as text to `team/E/live/<D>.md` (no data in the
   repo). CSVs are ct/kWh, one row per local quarter hour of D, '#' header lines (read with `comment="#"`).

## `upstream`: the upstream project as a live comparison (E-upstream-live, from D = 2026-12-03)

So the fork can be compared with the project it came from day by day (backtest: `team/E/UPSTREAM.md`, fork ~35% better
over 79 days).

- **What runs:** upstream's own code at commit 9c0c17c (`$SP/upstream/predictor`, imported as `upredictor`), exactly
  as in `upstream_bt.py`: 8 stage-1 PricePredictors, then a DE stage-2 with all 8 as cross predictors, trained on
  [cutoff - 180 d, cutoff], gas from the harness's THE store, no ENTSO-E key. Prediction from cutoff - 14 d, sliced to D.
- **Staging = the champion's live staging.** With `FAITHFUL_LIVE=1`, `upstream_bt.py` imports the WORKING-TREE
  `faithful/faithful_bt.py` (the pinned 37978d1 copy has no live path; the backtest still uses the pin). It calls
  `Harness.setup()` and `stage_day(D)` on `OUT/stores`, so prices (8 zones) and gas are cut at the cutoff and the weather
  is the store as fetched. The staged frames go to upstream's stores through the same `Upstream.stage()` as the
  backtest. Only the checks against a stored champion backtest npz are skipped, since a live day has none.
  `faithful_bt.py` is unchanged.
- **Launch:** after app / champion / matched / matchedifs, `nice -n 19`, `OMP_NUM_THREADS=1`, `UPSTREAM_GAS=harness`.
- **Hard stop:** gate - 55 min (dry run 15 min, `--deadline` overrides), at most 22 min after the start, AND at most
  120 s after the other four are done. So it never holds the issue by more than 2 min, and never pushes the run past
  the scheduled `timeout 1500`.
- **Failure:** a failed, killed or unusable upstream run is logged (input log md/json, `checks.upstream`), and the
  other files are written unchanged. Its assembly is a separate guarded block, outside the team-forecast choice.
- **Outputs:**
  - `forecast_<D>_upstream.csv`: the `blend` column is upstream's forecast; there are no members;
  - `upstream_blend` in `_all.csv`;
  - its hash in `SHA256SUMS`;
  - a line in the input log: exit code, own seconds, training window, number of features, and whether the gate, cutoff
    and weather staging stats equal the champion's meta that day (`staging == champion`).
- **Team forecast:** unchanged (champion, else app).
- **Scoring:** `score_live.py --part prices` lists `upstream (9c0c17c, comparison)` with the blend only. It is not
  written to `scores.csv`, whose header is fixed.
- **Switch off:** `--no-upstream`.

Checks (2026-12-01, D = 2026-12-02, copies of the 12-01 morning snapshot under `$SP/live/dry/`, `--skip-fetch --dry-run`):

| check | result |
|---|---|
| (a) new script with upstream (`2026-12-02_up_new`) vs HEAD script (`2026-12-02_up_head`), both launched in the same quarter hour (the app path depends on the wall clock) | app / champion / matched / matchedifs CSV data rows identical, team forecast identical, `_all.csv` identical on all 44 shared columns (+ `upstream_blend`), npz arrays bit-identical (5 / 32 / 48 / 39 arrays) |
| (b) full dry run, 5 processes | upstream setup 22 s + day 22 s, done 64 s after its launch (other four still running); forecast phase 388 s (HEAD run without upstream: 394 s; I008 final: 425 s); peak used memory 10.5 GB of 15.6 GB. Final script (`2026-12-02_up_final`, 21:00 UTC): upstream done 58.5 s after the fetch step (own 22 s), forecast phase 378 s; the same script with `--no-upstream` right after (`_final_noup`, same quarter hour): 376 s, and all four other outputs (app included) bit-identical to the run with upstream |
| (b) forced failures | (i) upstream code unreachable (`upredictor` symlink moved away): upstream exit 1 (ModuleNotFoundError in `run_upstream.log`), forecast phase 412 s; (ii) upstream replaced by a sleeper: killed at others-done + 120 s (exit -9), total 515 s; (iii) final script, failure inside `run_day` (`runs/upstream` made a file): exit 1, input log `FAILED: exit 1: FileExistsError ...`, forecast phase 412 s. (i)/(ii) ran before the final reason-line edit and logged only `output not usable: FileNotFoundError`. All three: no `forecast_<D>_upstream.csv` / `upstream_blend`; champion / matched / matchedifs npz bit-identical to the HEAD run, team forecast identical; app identical between (i) and (ii) (same quarter hour) |
| (c) live-mode replay of a stored backtest day (2026-11-20, fresh18): synthetic `FAITHFUL_LIVE_DIR` = the backtest's store files with each weather store replaced by the pinned harness's staged frame for that day (`$SP/upl/synth_live_dir.py`), then `upstream_bt.py` in live mode | bit-identical to `$SP/team/E/upstream/out_fresh18/2026-11-20.npz` (max abs diff 0.0; MAE 1.4649 both; same 47 features, train window, 17,281 stage-2 rows, staging info) |
| live staging vs the champion's (dry run) | gate, cutoff and weather staging statistics of all 9 stores equal the champion's npz meta |
| repeatability | two standalone runs and the dry run on the same snapshot: identical forecast (mean 21.464 ct/kWh) |
| (d) `score_live.py --part prices` on the dry D = 12-02 | upstream 2.359 ct/kWh (rMAE 0.816), champion 1.364, matched 1.219, matchedifs 1.276, naive 2.889; upstream − champion +0.995. One day; the row went to `scores_dry.csv`, header unchanged |

Timing of one upstream run alone on this machine: 33 s warm, 93 s with a cold file cache.

## Differences between `app` and `champion`

Both run the app's code on the same stores. `app` trains on [now - 540 d, now + 7 d] exactly as the running app;
`champion` on [cutoff - 540 d, cutoff] (harness deviation 7), and its stage-1/stage-2 are the harness's explicit calls.
Rows after the cutoff have no price, so both train on the same rows except the first ~12 h of the window.
Known app quirk, not reproduced: the running app computes `currts` once per cycle and refreshes the 8 regions with
5-20 s pauses, so after about a minute `needs_history_query` switches its later regions to the historical-forecast host.
Here `now` is recomputed per store, so every store asks the forecast host.

## Why `app` and `champion` differ (dry run 11-27: max |diff| trees 1.79, Timestral 0.31, market 0.32, blend 0.69 ct/kWh)

Same code, same snapshot, one thread each, but not the same training set. Explanation from the code, not tested by an
ablation run:
- **Training window (harness deviation 7):** `app` trains on [now - 540 d, now + 7 d], `champion` on
  [cutoff - 540 d, cutoff]. Rows after the cutoff have no price and are dropped either way. But the window starts about
  6.5 h apart in the dry run (run at 16:20 UTC vs cutoff 22:45 UTC), and about 13 h apart in a 09:30 live run. So the
  8 stage-1 models, the stage-2 model and the residual-load trees all see slightly different rows. LightGBM trees
  are not stable under a change of training rows. This is the main source of the tree difference (1.79 at most,
  smaller on average).
- **Knock-on to Timestral and the market route:** both read the residual load from the trees, mixed with Timestral's
  own. Different trees give a slightly different mixed residual load, hence the 0.3 differences. The price context is
  identical.
- **Gas:** not a factor in the 11-27 dry run, because the app path still cut gas then. From 11-28 the app path keeps
  THE's gas day D if it is served before the gate, and the champion cuts it. That can add a difference on live days.
  `gas_day_D_present` in the input log says whether it applied.
- **Not a cause:**
  - Prediction start: the harness predicts from cutoff - 14 d, the app from now - 540 d. Per-row tree predictions do not
    depend on it.
  - Seeds: LightGBM's default seed is fixed, and Timestral is deterministic given its inputs.

Expect the two forecasts to differ by a few tenths of a ct/kWh on the blend every day.

## Daily rhythm (S, 2026-11-26)

| when (UTC) | what |
|---|---|
| D-1 ~09:30 | `live_forecast.py --day D` (machine reserved 09:20-10:30; no Open-Meteo use by anyone before it ends) |
| D-1 by 10:15 | files hashed; `team/E/live/<D>.md` holds hashes, absolute paths, input log; coordinator sends the team file |
| D-1 ~11:45 | D's prices published: first price score of app vs champion vs matched shadow (posted D-1 afternoon) |
| D+1 | D's TSO wind/solar/load complete: RL score per run and model set (base vs matched boosters on live weather) |

Live and dry runs are never scored inside `live_forecast.py` (actual prices are blanked); scoring is a separate step.

## Incident 2026-11-27 (D = 11-28): the grid weather was not refreshed

- **What happened**: the DE grid store (`gridweather_v1`), which feeds the residual load of every member, kept the
  stored 2026-11-26 15:56 UTC fetch. The 8 zone stores were refreshed between 09:17 and 09:22: DE, AT, BE, SE4 and DK1
  from the forecast host, FR, NL and DK2 from the fallback host.
- **Cause**: Open-Meteo returned 429 ("Daily API request limit exceeded") on and off from 09:17. The grid store came
  last in the loop, after AT had used the retries. Its two attempts at 09:22:22 failed on both hosts, and the shared
  4-minute retry budget was spent, so it was not retried.
- **Quota state**: at 10:37 the previous-runs host reported X-RateLimit-Remaining 0 of 10,000 for the day, with reset
  at 00:00:54 UTC; the forecast host answered. The daily counters appear to be shared beyond our own use: this egress
  IP had exhausted the previous-runs quota by 10:37.
- **Fix in `live_fetch.py`, from 11-28 on**:
  - the grid store is fetched first;
  - each store gets its own retries: primary, fallback, then 40 s pause, then both again, then 80 s pause, then both
    again;
  - the overall cap is 9 min, after which a store keeps its stored forecast, labelled;
  - 15 s spacing between stores, as in the app.
  - In the worst case the fetch takes about 11 min, so a 09:15 start still finishes before 09:45.
