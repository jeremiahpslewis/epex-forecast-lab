# `matchedifs`: ECMWF IFS in the residual-load boosters, as a live shadow (I008, 2026-12-01)

The user wants ECMWF IFS used in the forecast and judged live, not more backtests. So `matchedifs` is issued every
morning next to app / champion / matched from D = 2026-12-03 (live run 2026-12-02 09:10 UTC). It is a **shadow**: the
team forecast stays as it is. The smoke test below only checks that it is not broken; it is not a gate.

## What `matchedifs` is

`faithful_bt.py --rl-variant matchedifs` = `matched` plus IFS features in the residual-load (RL) boosters (wind,
solar, load), as arm B of I007 (`ICON_IFS.md`).

- **IFS features (15 columns, float64).** The app's `generation_features` aggregates computed on IFS weather:
  `ifs_wind_power_{onshore,north,south,offshore,linear}`, `ifs_wind_speed_max`, `ifs_radiation_{all,south}`,
  `ifs_temp_{all,south}`. IFS wind is at 100 m. Shortwave uses a clearness-index fill of the 3 h means (I007's
  rule). Temperature is at 2 m. Spread proxies, ICON minus IFS: mean 120 m − 100 m speed (onshore, north, offshore),
  mean |diff| onshore, and the `radiation_all` difference. The ICON side is the weather that booster set reads.
- **Two booster sets, each at the age it is used at:**
  - **k ≥ 2 slots:** the d2-trained boosters of `matched` (ICON d2 history from 2025-10-01), plus IFS **d2**.
  - **k = 1 slots:** in `matched` these use the app's boosters (store weather, cutoff − 540 d). `matchedifs` uses the
    same rows and store weather plus IFS **d1**.
  - The app's own boosters are still trained. They give `rlc_base_*`, and the harness checks the app RL against them.
- **Rows.** The same rows as `matched` / the app boosters: the row filter looks only at the app features (36,280 d2
  rows and 48,689 app rows for D = 10-14). IFS is NaN before the archive starts (~2026-08-29). It is also NaN on any
  hour whose IFS run was published (S3 `created_at`) after the limit. LightGBM takes its missing-value branch there.
  For D = 10-14, IFS covers 4,240 of the 36,280 d2 rows (12 %).
- **Prediction, backtest:** IFS d<k> per hour, with k from the grid staging. If that run was published after the gate,
  d<k+1> is used instead. The hours at the end of D+2 that d3 does not reach stay NaN; no slot of D is affected.
- **Prediction, live:** the newest IFS run (per valid time) whose `created_at` is before the morning's fetch time
  (`asof`). For the 09:10 run this is normally the 00Z run of D-1 (published ~07:40–08:00 UTC, lead 24–48 h on D).
  The live run is younger than the d1/d2 the boosters were trained on, exactly as `matched` reads younger ICON live.
  The run's init and `created_at` go to `ifs_live.json` and the input log.
- **Not trained:** the stored-only sets of `matched` (control, held-out loads). They are not fed, and skipping them
  saves time.
- **Unchanged:** `base` and every other variant. Every change is guarded by `variant == "matchedifs"`. Checked bit for
  bit below.

## IFS data (`team/I/ifs_live.py`, run with `SP/omvenv`)

- **Archive:** `SP/ifs_hist/` (`runs.parquet`, `ifs_vint.parquet`, `ifs_init.parquet`), seeded from I007's files.
  Each call appends the runs that are new on the bucket, reads their files (bounding-box reads, cached in
  `SP/s3cache/raw`) and recomputes d1..d3 for the trailing days. The recomputed overlap with I007's archive
  (11-24..11-27) is identical (max |diff| 0).
- **`live --day D --out OUT --asof T`:** writes `OUT/ifs_live.parquet` (hourly, D-2..D+3, latest-run mode of
  `s3_weather.fetch`, `created_at <= asof`) and `OUT/ifs_live.json`. Then it tops up the archive (best effort).
  A test for D = 12-02 with asof 12-01 09:11:31 UTC took 7 s. It chose run 12-01 00Z (created 07:59:21), 24/24 hours of
  D complete.

## Live wiring (`team/E/live_forecast.py`)

- **IFS step:** at the start, the IFS step runs as a background subprocess. It reads the S3 bucket, not Open-Meteo's
  API. Its budget is 300 s, and the forecast waits at most 420 s from its start.
  - `asof` is the script start, or with `--skip-fetch` the snapshot's `fetch_start_utc`.
- **Order:** app, champion and matched are launched first, exactly as before. Then `matchedifs` is launched, if
  `ifs_live.json` is ok and the d2 grid history is genuine (the same condition as matched).
- **Hard stop:** gate − 55 min, as matched. It is also never later than 22 min after the script start, so the
  scheduled `timeout 1500` cannot be reached because of it.
- **Failure handling:** if the IFS step or the run fails, the input log says so and the other three issue as before.
  The assembly of the matchedifs output is wrapped: a bad npz drops only its columns.
- **Outputs:**
  - `forecast_<D>_matchedifs.csv`;
  - `matchedifs_*` columns in `_all.csv`: members, RL, and the `ifsapp` / `matched` model sets;
  - the hash in `SHA256SUMS`;
  - an IFS line in the input log.
- **Team forecast:** unchanged.
- **Switch off:** `--no-matchedifs` disables the step and the shadow.

## Smoke test (pre-registered here before any score of the batch; 2026-12-01 ~16:25 UTC)

**What is compared.** RL-only runs (`FAITHFUL_RL_ONLY=1`: the day is staged, the DE RL models are trained, and their
components are stored; no price model). `matchedifs` is compared with the stored `matched` faithful runs on the same
days.

- **Wiring check (done):** an RL-only `matched` run on 10-14 reproduces the stored `rlc_sel_*`, `rlc_base_*` and
  `rlc_matched_*` bit for bit. So the stored `matched` is a valid paired reference.
- **Days:** stored days 2026-09-08..11-26: the 61-day window and fresh18. **All of them have been used before** (matched,
  I007 and the wind screens): this is not a held-out test. One pilot day, 10-14, was looked at while building:
  - matchedifs: wind 1.95, solar 0.55, load 1.14 GW MAE;
  - matched: wind 2.78, solar 0.34, load 1.10.
- **Budget:** one batch, 4 single-thread processes, at most 19.5 min each. Three processes take interleaved day lists
  from the 61 window and one takes fresh18 (`FAITHFUL_FRESH=1`). Whatever finishes is scored; nothing is rerun.
- **Metrics:** RL MAE in GW (load − wind − solar, D slots) and wind / solar / load MAE, per day, as matchedifs minus
  matched. Mean and a 90 % paired circular 7-day block bootstrap (`distill/common.py boot`). Splits: k = 1 vs k ≥ 2
  slots, the 61 window vs fresh18, and September vs October–November (how much IFS history the boosters have).
- **"Clearly broken"** (the shadow would then not go live): RL MAE worse than matched by more than 0.5 GW on average,
  or any NaN on D.

**Expectations, written before the batch.**
- The IFS columns exist on only 5–17 % of the training rows (the archive starts 08-29). Prediction rows always have
  IFS, and that is new to the trees. So the effect should be smaller than I007's thin-history gain (B − A −0.33 GW
  weekly, −0.09 on the daily check).
- **RL:** matchedifs − matched between −0.15 and +0.10 GW, interval including 0.
- **Wind:** −0.05 to −0.20 GW, more in October–November than in September (1–3 weeks of IFS rows there).
- **Solar:** about 0, ±0.05. The pilot day was worse by 0.2.
- **Load:** about 0.
- 11-19, the known IFS wind over-forecast, if it is in the batch: matchedifs worse there.
- Nothing near the 0.5 GW "broken" line.

## Results

### Bit identity (other variants unchanged)

Day 2026-10-14, full faithful runs (strict vintage, one thread), every array of the npz compared with `array_equal`:

| run | reference | arrays | identical |
|---|---|---|---|
| `base`, new code | `base`, HEAD code (`git show HEAD:faithful_bt.py`), same conditions | 32 + meta (except timings) | all |
| `matched`, new code | stored `SP/faithful/out_strict_rlmatched/2026-10-14.npz` | 48 | all |

(The stored `out_strict/2026-10-14.npz` base run predates the RL diagnostics and differs from HEAD as well, which is why
base is checked against a HEAD run.) The dry run below also reproduces the issued 12-02 champion (32 arrays) and
matched (48 arrays) bit for bit.

### Smoke test (27 days; all looked at before; RL level; not a gate)

One batch, 4 single-thread processes, 16:29–16:48 UTC (19.5 min cap, ~150 s per day): 21 days of the 61 window
(every 2nd day, interleaved; 09-08..11-05) and 6 of fresh18 (11-09, 11, 13, 17, 19, 23). Paired against the stored
`matched` faithful runs. The app boosters and truth are identical in both, up to 2e-11. Script and per-day table:
`SP/I008/smoke/score.py`, `score.md`, `per_day.csv`.

GW MAE, matched → matchedifs, difference [90 % block bootstrap]:

| set | days | RL | wind | solar | load | RL, k = 1 slots | RL, k ≥ 2 slots |
|---|---|---|---|---|---|---|---|
| **all** | 27 | 2.273 → 2.151, **−0.122 [−0.202, −0.042]** | 1.594 → 1.429, −0.165 [−0.239, −0.090] | 0.684 → 0.699, +0.015 [−0.022, +0.051] | 0.984 → 0.984, +0.000 [−0.028, +0.031] | 1.251 → 1.160, −0.091 [−0.144, −0.034] | 2.633 → 2.500, −0.133 [−0.233, −0.026] |
| 61 window | 21 | 2.131 → 1.975, −0.156 [−0.226, −0.090] | 1.532 → 1.343, −0.189 [−0.256, −0.125] | 0.681 → 0.706, +0.024 | 0.802 → 0.789, −0.013 | −0.065 | −0.188 |
| fresh18 | 6 | 2.770 → 2.766, −0.004 (too few days for an interval) | −0.084 | −0.018 | +0.047 | −0.182 | +0.059 |
| September | 9 | 2.226 → 2.134, −0.092 [−0.198, +0.014] | −0.267 [−0.348, −0.186] | +0.046 [+0.008, +0.083] | +0.038 | −0.034 | −0.112 |
| October–November | 18 | 2.296 → 2.160, −0.137 [−0.239, −0.032] | −0.115 [−0.185, −0.047] | −0.000 | −0.019 | −0.120 | −0.143 |

Bootstrap over the 27 days in date order. The sample takes every second day, so a 7-day block spans about two weeks.
The 61-window and fresh days are pooled in one sequence.

- **Other checks:** no NaN on D. matchedifs is better on RL on 15 of 27 days. RL bias: matched −0.76 GW,
  matchedifs −0.68 GW.
- **Largest days:** 10-06 −0.93, 10-22 −0.67, 09-12 −0.70; 11-19 +0.75, the known IFS wind over-forecast, as
  expected; 10-24 +0.39, 09-08 +0.25.

**Reading against the expectations.**
- RL −0.12 GW is inside the expected −0.15..+0.10. The interval excludes 0, which was not expected; it still does with
  the days in date order.
- Wind −0.17 is inside the expected −0.05..−0.20. Against expectation, the gain is larger in September than in
  October–November.
- Solar +0.015 and load 0 are as expected. September solar is +0.05.
- 11-19 is worse, as expected.
- Nothing is near the "broken" line (+0.5 GW).
- **What this does not show:**
  - The days were all used before, and one pilot day (10-14) was seen.
  - The 6 fresh days are flat (−0.004).
  - It is RL only: no price model was run in the smoke test.
  - Live, the IFS run is younger than the d1/d2 history it was trained on, the same caveat as `matched` with ICON.

### Dry run of the live pipeline (D = 2026-12-02, `--skip-fetch --dry-run`, snapshot of the 12-01 09:11 fetch)

`SP/live/dry/2026-12-02_I008/`. The IFS step took 8.9 s, with asof = the snapshot's fetch start, 2026-12-01 09:11:31
UTC. It chose run 12-01 00Z (created 07:59:21), with 24/24 D hours.

- **Runs:** all four ok; the team forecast is champion, as before.
- **Files:** `forecast_2026-12-02_matchedifs.csv`, 16 `matchedifs_*` columns in `_all.csv`, its hash in `SHA256SUMS`,
  and the IFS line in the input log.
- **Run times (s):** app 500, champion 403, matched 513, matchedifs 522; total 557.
  - On the live 12-02 run, with three processes, champion took 285 s and the forecast phase 424 s. This first dry run
    (not niced) suggested that a fourth process on 4 cores costs the others ~100–130 s, so matchedifs is now started
    with `nice -n 10`.
  - The final niced dry run took 425 s, against 406 s with three processes (the IFS-failure run). Two runs cannot tell
    how much of that is `nice` and how much is variance.
  - With a 10-min fetch the run still ends at ~19–20 min, under the scheduled `timeout 1500`, and matchedifs is
    capped at 22 min after the start in any case.
- **Peak memory:** 12.2 of 16 GB in use.
- **Blend means (ct/kWh):** app 22.63, champion 22.82, matched 23.23, matchedifs 22.92.
- **RL (trees) means:** champion 36.9, matched 38.8, matchedifs 37.5 GW.
- **Bit identity:** champion and matched are bit-identical to the issued 12-02 runs.

**IFS-failure branch** (`SP/live/dry/2026-12-02_I008_ifsfail/`). The same dry run, with the proxy pointed at a dead
port so the IFS step cannot reach S3.
- The step exited 1 after 8.6 s, and matchedifs was "NOT launched: no valid IFS frame". The input log says so.
- app, champion and matched issued in 406 s; champion and matched are bit-identical to the issued runs again.

**Final dry run, with the code frozen after it** (`SP/live/dry/2026-12-02_I008_final/`, md5s in
`SP/I008/frozen.md5`). This run already has matchedifs niced.
- All four runs ok, total 425 s: champion 262, matched 368, matchedifs 389 s inside the processes.
- Peak memory 9.6 GB.
- matchedifs is bit-identical to the first dry run, so the fit is deterministic.
- `score_live.py --part prices` on this dry directory lists matchedifs as a shadow row. This is a dry run of a past
  day, never a live score: blend app 1.340, champion 1.364, matched 1.219, matchedifs 1.276 ct/kWh.

## Status

**Live shadow from D = 2026-12-03** (the scheduled 09:10 UTC run on 12-02 runs `live_forecast.py` unchanged in its
call; matchedifs is on by default). Not the team forecast. It is judged on the live record, by price (`score_live.py
--part prices`, its own row) and by RL (`--part rl` scores every `_GW` column, including `matchedifs_rl_*`).
