# ICON + ECMWF IFS weather for the DE residual-load boosters (I007, 2026-12-01)

Question: does adding ECMWF IFS 0.25 grid weather to the DWD ICON grid weather lower the DE residual-load (RL) error
of the `matched` boosters on D, enough (>= 0.15 GW RL MAE, interval excluding 0) to be worth building into the price
models? Offline, RL level only; no price model is run.

Scripts: `ifs_build.py` (S3 reader, `SP/omvenv`), `icon_ifs_lab.py` (features, walk-forward fits, scores; `SP/tsvenv`).
Arrays and logs in `SP/team/I/ifs/` (nothing in the repo).

## Pre-registration (written 2026-12-01 ~14:55 UTC, before any fit or error number of the arms)

### Data

- **IFS:** `data_run/ecmwf_ifs025` runs on the S3 bucket. Retention has rolled: the oldest run is now 2026-08-28 18Z
  (not 08-25). Per run: u/v 100 m, shortwave (3-hourly backward mean), temperature 2 m, 3-hourly steps, read at the
  nearest 0.25° cell of each of the 58 grid points. Vintages d1..d3 by the reader's rule (newest run with
  init <= t − 24k h that reaches t, lead < 24(k+1) h), hourly: wind and temperature by Open-Meteo's hermite
  interpolation; radiation by a clearness-index fill (3 h mean ÷ the window's mean sin(sun elevation) × the hour's
  mean sin(sun elevation)) instead of the reader's flat fill, so the 3 h step is not an IFS handicap in solar.
- **ICON:** as now: Open-Meteo previous-runs vintages d1..d3 of the default blend (`dense/prev.parquet`,
  `fresh_data/grid_prev.parquet`), wind 120 m, shortwave, temperature.
- **Targets:** stored TSO day-ahead wind, solar, load (`fresh_data/stores/generation_v1_DE_LU`).
- **Gate:** each eval slot uses vintage k = the harness's stored `rlc_k` (1 or 2 on D) for ICON and IFS alike. It is
  asserted that the IFS run behind each scored (slot, k), and behind the next hour used for interpolation, was
  published (bucket `created_at`) no later than the gate, D-1 12:00 Europe/Berlin.

### Arms (fixed list; all boosters: app LightGBM settings, 400 rounds, lr 0.05, 31 leaves)

| arm | features |
|---|---|
| A (control) | app `generation_features` on ICON vintage weather |
| B | A + IFS aggregates through the same function (wind_power onshore/north/south/offshore/linear, wind_speed_max, radiation_all/south, temp_all/south) + spread proxies: mean ICON 120 m − IFS 100 m speed (onshore, north, offshore), mean abs difference onshore, ICON − IFS radiation_all |
| C (reference) | app `generation_features` on IFS vintage weather (100 m wind in place of 120 m) |
| deployed `matched` (reference, no fit) | the stored `rlc_sel_*` of the faithful runs: d2-trained boosters from 2025-10-01 on k = 2 slots, app boosters on k = 1 slots |

- **Age matching, all arms alike:** k = 1 slots use boosters trained on d1 history, k = 2 slots on d2 history.
- **Same rows for every arm:** training rows from 2026-09-01 00:00 UTC (IFS d2 complete) to the cutoff
  (D-1 23:45 local), where every arm's features and all three targets are finite. So A is **not** the deployed
  `matched` model: it has 1–12 weeks of history instead of 11–14 months. The first eval day trains on 7 days.
- **Refit cadence:** daily (one fit set per D) if a timed fit allows the whole walk-forward in one run of
  <= 20 min; else weekly (Monday cutoff) for all arms, with the caveat from I005 that weekly screens can mis-rank.
- **Sanity check:** A refit with the deployed history (d2 from 2025-10-01, `windlab/F_d2.parquet`) on 4 days should
  reproduce the stored `rlc_matched_*` on k = 2 slots (|diff| ~0, up to thread nondeterminism).

### Scoring

- D slots of 2026-09-08..11-07 (61 days) and 11-09..11-26 (fresh 18): **both windows have been looked at before**
  (matched, oracle and wind screens); this is not a held-out test.
- RL = load − wind − solar per arm. MAE and bias of RL, wind, solar (GW); paired per-day B − A, C − A and
  B − deployed with a circular 7-day block bootstrap, 90% (`distill/common.py` `boot`).
- **Primary:** all 79 days, B − A RL MAE. Splits: weather age (k = 1 vs k = 2 slots); history length (09-08..09-28,
  <= 4 weeks of training, vs 09-29..11-26); the two windows.
- **Worst ICON wind-miss days**, fixed now from the stored deployed `matched` wind error (not from any arm):
  10-23, 10-18, 10-28, 09-09, 09-21, 11-23, 10-08, 10-09, 10-16, 09-24.
- **Bar:** B − A <= −0.15 GW RL MAE on all 79 days with the 90% interval below 0. Only then is step 4 (blend value via
  the I001 true-RL sensitivity) estimated.

### Expectations (before fitting)

- A on short history is clearly worse than deployed `matched` (RL MAE 2.29 / 2.15): +0.2 to +0.5 GW on all 79 days,
  much worse on the first 3 weeks.
- **B − A RL MAE: −0.05 to −0.15 GW** (wind −3 to −8 %), more on k = 2 slots and on the worst wind days (−0.2 to
  −0.4 GW there), about 0 on the first 3 weeks (too few rows for the extra features). A second NWP mostly helps by
  averaging independent errors; at 1.5–2 days lead ICON and IFS wind errors are correlated, so the gain is moderate.
  I expect the 0.15 GW bar **not** to be met.
- Solar: B − A about 0 to −0.05 GW. Load: about 0 (temperature is the only weather input).
- C − A: about 0 (±0.1); IFS alone is roughly as good as ICON at this lead, worse in solar (3 h steps).

### Additions before any arm was scored (2026-12-01 ~15:14 UTC)

- **Gate check:** one IFS run (11-10 00Z) reached the bucket 11.4 h after init, 27 min after the gate of D = 11-11;
  its 6 hours (D 11-11, k = 1) take IFS d2 instead. After that every scored hour's IFS run was published by the gate
  (latest: 28 min before it). Median IFS lag init → bucket 7.7 h.
- **Cadence:** one fit takes ~1.5–3 s at full rows (4 threads), so the daily walk-forward (1,422 fits) does not fit in
  one 20-minute run. The main screen refits **weekly** (cutoff of the Monday on or before D), all arms alike, plus a
  **daily check** on the 8 fixed days of I005 (09-10, 09-24, 10-08, 10-22, 11-05, 11-12, 11-19, 11-26), all arms. If
  the daily check flips the sign of B − A, the weekly screen is not used to rank.
- **Sanity check result:** A trained on the deployed history does **not** reproduce the stored `rlc_matched_*` exactly
  (4 days, k = 2 slots: wind mean |diff| 0.26–0.68 GW, solar 0.11–0.25, load 0.14–0.20), although the training row
  counts agree (36,280 for 10-14) and the fits are deterministic across thread counts. The I004/I005 wind lab had the
  same gap (V0 daily vs stored: 0.33–1.0 GW mean). Cause not found (candidates: the harness's aux/generation store
  copies, the d1/d2 hour mix at the vintage boundary). So "B − deployed" compares against the stored model, not
  against a bit-exact rebuild; B − A is internally consistent.

### Addition after the weekly scores were seen (2026-12-01 ~15:27 UTC)

- A full **daily** walk-forward (all 79 days, all arms, the pre-registration's preferred cadence) is attempted as one
  run with 4 single-thread worker processes, after the weekly results below were seen. If it finishes within the
  20-minute limit it becomes the headline; the bar and splits stay as pre-registered.

## Results (I007; weekly walk-forward, all 79 days, D slots; looked-at windows)

Data built: 365 IFS runs (2026-08-28 18Z .. 11-27 18Z, all 4 variables), 1,460 files read from S3 in three runs of
<= 17 min (bounding-box reads, cached under `SP/s3cache/raw`); vintages d1..d3 hourly for 08-29..11-27
(`SP/team/I/ifs/ifs_vint.parquet`, `ifs_init.parquet`). Training rows: 09-01 to each Monday cutoff, 5.3k–8.3k
(15-min) rows for k = 2, the same for every arm. Full tables: `SP/team/I/ifs/lab/score_weekly.md`.

RL MAE (GW), paired per day, 90% block bootstrap:

| set | A | B | C | deployed `matched` | B − A | C − A |
|---|---|---|---|---|---|---|
| **all 79 days (primary)** | 3.968 | 3.639 | 3.548 | 2.258 | **−0.330 [−0.514, −0.113]** | −0.420 [−0.708, −0.129] |
| 61 days | 4.111 | 3.640 | 3.531 | 2.290 | −0.471 [−0.598, −0.331] | −0.580 [−0.894, −0.262] |
| fresh 18 | 3.485 | 3.633 | 3.604 | 2.148 | +0.148 [−0.306, +0.664] | +0.119 [−0.325, +0.608] |
| k = 1 slots | 2.505 | 2.463 | 2.344 | 1.450 | −0.042 [−0.394, +0.322] | −0.161 |
| k = 2 slots | 4.483 | 4.052 | 3.971 | 2.542 | −0.431 [−0.640, −0.195] | −0.512 |
| 09-08..09-28 (<= 4 weeks history) | 5.443 | 5.068 | 4.918 | 2.200 | −0.375 [−0.591, −0.137] | −0.526 |
| 09-29..11-26 | 3.435 | 3.121 | 3.052 | 2.279 | −0.314 [−0.542, −0.037] | −0.382 |
| 10 worst ICON wind days | 5.554 | 4.425 | 4.246 | 4.034 | −1.129 [−1.477, −0.781] | −1.308 |

Components, all 79 days (A / B / C / deployed; B − A): wind 2.482 / 2.134 / 2.146 / 1.670, −0.348 [−0.522, −0.132];
solar 1.081 / 1.035 / 1.066 / 0.680, −0.046 [−0.075, −0.018]; load 1.896 / 1.925 / 1.916 / 1.005, +0.029
[−0.003, +0.059]. RL bias A −1.73, B −1.69, C −1.49, deployed −0.26.

**Daily check (8 fixed days, daily refit, all arms):** RL A 3.616, B 3.527 (B − A −0.09), C 3.721; wind A 2.352,
B 2.430 (+0.08), C 2.500. Weekly on the same 8 days: RL A 5.491, B 5.213 (−0.28), C 4.927; wind −0.18. Weekly
staleness costs the short-history arms ~1.9 GW RL here, and the IFS arms lose less of it; with daily refits the RL
gain shrinks to −0.09 and the wind gain flips sign. Per-day B − A is dominated by a few days (10-08 −2.9, 11-19
+5.1 GW). By the pre-registered rule (wind flips sign) the weekly screen is not a valid ranker for wind.

Post hoc (not pre-registered, exploratory): averaging the deployed `matched` wind with an arm's wind, paired vs
deployed, RL MAE: with A +0.27 [+0.11, +0.44], with B +0.08 [−0.11, +0.31], with C +0.03 [−0.13, +0.21]
(61 days −0.08 [−0.20, +0.04], fresh 18 +0.38 [−0.03, +0.89]). No usable gain on top of the deployed models.

**Daily walk-forward attempt:** the full daily run (1,422 fits, 4 single-thread workers, one invocation) was stopped by
its 19.5-minute timeout before finishing; nothing from it is used. The weekly screen stays the only full-window result.

**11-19 (one day carries the fresh-18 sign and the daily-check shrink):** B − A RL +3.7 GW weekly, +5.1 daily.
It is a real IFS miss, not an artefact: IFS (runs 11-17 00Z..11-18 00Z, all published before the gate) forecast far
more wind than came; wind bias A +4.8 / B +8.9 / C +9.9 GW weekly (daily: +2.0 / +7.5 / +9.4), deployed +0.7. The
spread and IFS features on that day lie inside their training range. Without 11-19, fresh 18 is about −0.06 instead
of +0.15, and the daily-check B − A is about −0.83 on the other 7 days instead of −0.09.

**Sanity-check cause found (mostly):** the lab (and the earlier wind lab) stores features as float32. Rebuilding the
d2 features in float64 for 10-14 brings the A-with-deployed-history wind forecast to mean |diff| 0.06 GW from the
stored `matched` (float32: 0.31). The rest (max 2.8 GW on single slots) is probably the d1/d2 hour mix at the vintage
boundary. The float32 rounding touches every arm alike; the screen was not rerun.

## Reading

- **The pre-registered bar is met on the weekly screen**: B − A −0.33 GW RL MAE [−0.51, −0.11] on all 79 days, more
  than expected (−0.05 to −0.15), mostly wind (−0.35 GW), also solar (−0.05). It is **unconfirmed**: the daily
  walk-forward did not fit in one 20-minute run, and the 8-day daily check (−0.09 RL, wind +0.08) hinges on 11-19.
- **It is met in a regime the app does not run in:** every arm has 1–12 weeks of history, is 1.3–1.7 GW RL worse than
  deployed `matched` (mostly load: 1.9 vs 1.0 GW, RL bias −1.7 GW) and is refit weekly. How much of the gain
  survives at deployed level (11+ months of history, daily refits) is not shown.
- **No evidence of complementarity in this setup:** C (IFS only) is as good as B, so here the gain is "IFS fits a thin,
  stale booster better than ICON vintages". With long history this may differ; it is untested. The worst ICON wind
  days show the largest gain (−1.1 GW), as expected, but they were selected by the deployed model's error, so any
  comparison with the deployed model on them is biased toward the challenger.
- **Fresh 18 (+0.15) and the daily check rest on one day (11-19), a genuine IFS over-forecast of wind.** A second
  NWP fed as features can import that model's misses on thin history.
- Post hoc, averaging IFS-arm wind into the deployed wind gives nothing (C: RL +0.03 [−0.13, +0.21]).
- **Step 4, sizing (the bar is met, so it is estimated):** I001 puts the blend room left beyond `matched` at about
  0.07 ct/kWh for removing all of the 2.29 GW RL error (9 days). The champion → `matched` step was −0.061 ct for
  0.27 GW (61 days). If the full 0.33 GW carried over to deployed level, it would be worth 0.01–0.07 ct (the lower
  value is 0.33/2.29 of the room; the upper value is capped by the whole room). That is under S's 0.10 ct bar even
  in the best case.

## Verdict and recommendation

**Do not build IFS into the price models now.** The main reason is the size: at most about 0.07 ct on the blend,
under the 0.10 ct bar. The second reason is that nothing shows the gain at deployed level. The RL-level signal is
real on the weekly screen (bar met) and worth keeping alive:

- **Start archiving IFS now.** The bucket keeps about 3 months: the oldest run has already moved from 08-25 to
  08-28 18Z. The 1,460 files read here sit only in the session scratchpad (`SP/s3cache/raw`), so they need a durable
  home. Each day, run `ifs_build.py fetch` with `END` set to the latest run: about 4 new runs, 16 files, ~20 s. With
  6+ months of history, rerun the screen with daily refits, and add an arm with deployed-length ICON history plus
  IFS (NaN before the archive starts).
- A gate-run IFS feature is fresher than the fixed-lead d2 used here: the 00Z run of D-1, lead 22–47 h, published
  around 07:40 UTC. This screen does not cover it.
- Store lab features in float64 next time (see the sanity check).
