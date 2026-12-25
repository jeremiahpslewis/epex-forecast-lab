# Returning ICON to the live weather (prepared, not deployed), 2026-12-25

> **Outcome (2026-12-25 18:35 UTC):** both December screens failed (§7.1 and §7.3), and the return of ICON is
> abandoned for this winter. What remains recommended is merging the stopped-model guard and the regime labels with
> native ICON off (§6 item 1); with native ICON off, the change is a no-op for the live inputs (§4). Sections 1–6 are
> the preparation as written before the screens.

CF-REVISIONS, at the owner's request (via the coordinator): prepare the return of ICON to the live inputs. Nothing
here is deployed. The code is on branch `claude/cf-revisions`; main, `nightly.sh`, the policy and the scheduled tasks
are unchanged. Everything below that uses prices is scratch only; this document holds aggregates.

## 1. Summary and recommendation

- **Source:** native-grid ICON-EU from the Open-Meteo S3 bucket (`dwd_icon_eu_native`, `dwd_icon_eu_native_model_level`),
  read by the existing S3 reader. The HTTP API is not usable for the nightly run (§2).
- **Continuity with the old regular-grid ICON history** is good at the level of the models. In the full champion
  harness on 7 November days, native ICON instead of the regular-grid blend moved RL by +0.15 GW [−0.11, +0.49], the
  blend level by −0.02 ct/kWh and blend MAE by +0.02 [−0.07, +0.12] (§3). Grid wind at 120 m is about 0.9 km/h
  (4 %) higher in native ICON. With the change, `matchedifs`'s ICON−IFS spread features are non-degenerate again
  (§3.3).
- **The change package works** on the live code path. A real `live_fetch.py` weather fetch labelled every store `icon`.
  Replayed live-path forecasts for D = 12-23..12-25 ran for champion, matched and matchedifs. With ICON missing, the
  reader falls back to IFS and the night is labelled `ifs_fallback` (§4).
- **No MAE gain is shown, and December leans the other way.** On the two dry-run days that can be scored (12-23,
  12-24, both holiday days) native ICON was worse for the champion: +0.58 and +0.24 ct/kWh blend MAE. matchedifs was
  +0.38 and −0.08. The four December strict reruns of REVISIONS §4b also favoured IFS (2.43 vs 2.21). That makes 6
  December days, all small samples, with the sign against ICON; November (7 days) is neutral.
- **A bug fixed on the way.** Live nights 12-01..~12-07 were not IFS-only: the S3 blend took the stopped regular-grid
  ICON datasets' last forecast, issued 11-30, for days ahead of fresher IFS. The new stopped-model guard prevents that,
  and the same thing happening to native ICON (§2.4).

**Recommendation: merge the code change (native ICON is opt-in, off by default) and run the December screen in §6
before switching it on with `S3W_ICON_NATIVE=1`.** The stopped-model guard and the labels are worth having either way, because they fix a
live bug. The switch itself should wait for a 19-day December comparison on the strict panel (about two hours of
compute, no new data needed), with a pre-set rule: switch on if the champion's December blend ΔMAE (native − IFS)
has an upper 90 % bound below +0.10 ct/kWh.

**Strongest argument against waiting:** the models were designed and trained on ICON. `matchedifs` is being judged
live on a degenerate input for as long as IFS stays (REVISIONS §4e), and its live record keeps accruing. Six
holiday-season days with wide intervals are weak evidence against a design-consistent input.

## 2. Source choice: S3 native ICON-EU vs the HTTP API

### 2.1 Availability by the live fetch (about 21:30 UTC, gate 23:00 UTC)

These are publication times (S3 `meta.json` `created_at`) of the runs of 12-24 and 12-25:

| run | native single-level | native model-level (80/120/180 m wind) | IFS 0.25° |
|---|---|---|---|
| 00Z | 05:32–06:24 | 04:21–04:48 | 08:07–08:36 |
| 06Z | 09:44–10:45 | 09:26–10:00 | 13:05–13:14 |
| 12Z | 17:24 | 16:16 | 20:51 |
| 18Z | 22:34–23:29 (after the fetch) | 22:34 | 01:36 (next day) |

At 21:30 UTC the newest native run is 12Z, published 4–5 h earlier. D (23:00 UTC on D−2 to 23:00 UTC on D−1) is
then at leads 11–35 h; runs have 93 steps, hourly to +78 h and 3-hourly to +120 h, so D..D+2 is covered. IFS 12Z
arrives 40 min before the fetch, so IFS has less margin than ICON. The HTTP API serves the same model runs with
similar latency; it answered with current ICON on 12-24 (REVISIONS §5).

### 2.2 Reproducibility and vintages

- **S3:** per-run files with their publication time (`data_run/<model>/<run>/`, from 2026-10-03 for native ICON),
  so strict vintages can be rebuilt and checked against the gate. Retention is 3 months ("at most one model run every
  3 hours is retained"), so a December vintage must be rebuilt before about March. The rolling series (`data/`, what
  the stores keep) is "preserved indefinitely", from 2026-10-05 for native ICON.
- **API:** `previous-runs-api` gives vintages by lead day but no publication time, and it is quota-limited.

### 2.3 Limits and terms for unpaid use

- **API, free tier** ("non-commercial use"): 600 calls a minute, 5,000 an hour, 10,000 a day, applied "by IP
  addresses and application". The lab's shared egress IP exhausts the daily quota by the evening (owner decision of
  2026-12-07; HTTP 429 on 12-23), which is why S3 is the standing live source.
- **S3 bucket:** no stated rate limit, anonymous access, CC BY 4.0. Attribution is required for both.

### 2.4 Variable coverage, and a bug fixed in passing

- **Coverage:** native ICON-EU has every variable the stores read. Model-level gives u/v at 80 m (zone wind) and
  120 m (grid wind). Single-level gives temperature 2 m, direct and diffuse radiation (shortwave and GTI as before),
  pressure MSL and humidity 2 m. 100 m is not needed: `matchedifs`'s IFS side is IFS 100 m, its ICON side the store's
  120 m, as designed. `ifs_live.py` is unchanged.
- **Lost:** ICON-D2 (2.2 km, the first 48 h at 49 of 58 grid points in the old history). Native ICON-EU is about 6.5 km.
- **Fixed in passing:** "first model with a value wins" combined with stopped datasets whose rolling series still
  reach days ahead. After 11-30, `dwd_icon` (180 h), `dwd_icon_eu` (120 h) and `dwd_icon_d2` kept supplying their
  11-30 forecasts until about 12-07, ahead of IFS. Rebuilding 11-30..12-26 with the old blend gives 30 % ICON; with
  the guard it gives 2 % (the hours of 11-30 itself). The guard: a model whose newest run is more than 36 h old
  (`S3W_STALE_H`) gives nothing after that run's init, in rolling mode (relative to now) and latest mode (relative to
  asof). Vintage mode is unaffected, because it already caps the lead.

**Choice: (a), S3 native.** It is equivalent in coverage, better in reproducibility, has no quota, and keeps the live
source on S3 as the owner decided.

## 3. Continuity with the regular-grid ICON history

### 3.1 Per variable, rolling series (what the stores keep), native − regular, 10-06..11-29

| store | variable | 10-06..10-31 bias / MAE / corr | 11-01..11-29 bias / MAE / corr |
|---|---|---|---|
| GRID | wind 120 m (km/h; mean 22–25) | +0.89 / 3.22 / 0.961 | +0.92 / 3.20 / 0.950 |
| GRID | radiation (W/m², daylight) | −2.3 / 28.2 / 0.943 | −7.4 / 22.6 / 0.920 |
| GRID | temperature 2 m (K) | +0.04 / 0.52 / 0.978 | +0.05 / 0.50 / 0.985 |
| DE zone | wind 80 m (km/h; mean 27–32) | −0.14 / 2.54 / 0.984 | −0.34 / 2.44 / 0.975 |
| DE zone | irradiance (W/m², daylight) | +3.5 / 26.2 / 0.939 | −1.7 / 19.4 / 0.919 |
| DE zone | temperature 2 m (K) | +0.01 / 0.46 / 0.976 | +0.00 / 0.41 / 0.989 |
| DE zone | pressure (hPa) | −0.15 / 0.30 / 1.000 | −0.19 / 0.31 / 1.000 |
| DE zone | humidity (%) | +0.8 / 3.1 / 0.914 | +0.7 / 3.2 / 0.916 |

Script: `lab/research/cf/revisions/icon_continuity.py`. The MAEs are mostly the grid change (D2 at 2.2 km against
EU at about 6.5 km), not a level shift. The one level shift worth noting is grid wind, +0.9 km/h (about 4 %).

### 3.2 Effect on the champion (full harness, strict midnight gate, D = 11-17..11-23)

These are native ICON-EU vintages against the regular-grid ICON blend (the `ab_icon` arm of REVISIONS §4). Code,
training and days are the same; only the forecast-window weather changes.

| quantity | native − regular [95 % day bootstrap] |
|---|---|
| RL (trees) | +0.15 GW [−0.11, +0.49] |
| wind / load / solar components | −0.06 / +0.11 / +0.02 GW |
| blend level | −0.02 ct/kWh [−0.15, +0.13] |
| blend MAE | 1.374 → 1.390, +0.02 [−0.07, +0.12] |
| trees / Timestral / market MAE | −0.07 / +0.02 / +0.06 |

The champion does not notice the change of ICON grid in November. This is smaller than the −0.64 GW of the k2
booster substitution in REVISIONS §4b. That was a cruder design (grid vintages only, one lead), and the harness
figure is the one that applies to the live forecast. The panel days before 11-30 are ICON-era, so this is the
"ICON-era panel days" check. A 7-day sample cannot exclude effects of about 0.1 ct/kWh.

### 3.3 `matchedifs` spread features (km/h, hourly 5 / 50 / 95 %)

| | spread_onshore | spread_north | spread_offshore | absdiff_onshore |
|---|---|---|---|---|
| Nov, regular ICON (d2, 11-15..11-25) | −2.06 / +1.99 / +9.75 | −3.63 / +3.86 / +9.78 | −7.52 / +1.20 / +9.88 | +3.76 / +5.68 / +11.33 |
| Nov, native ICON (d2) | −1.31 / +2.22 / +9.92 | −3.02 / +4.24 / +9.98 | −7.27 / +0.99 / +9.22 | +3.83 / +5.67 / +12.03 |
| Oct, native ICON (d2, 10-06..10-31) | −0.82 / +1.95 / +6.09 | −1.61 / +4.30 / +9.33 | −4.63 / +1.78 / +9.82 | +0.32 / +4.94 / +7.29 |
| served after the change (D 12-23..25) | +1.15 / +3.52 / +6.42 | +0.17 / +2.83 / +8.45 | −5.71 / +1.53 / +8.90 | +3.63 / +5.30 / +7.50 |
| served now, IFS-only (D 12-23..25) | +0.44 / +0.70 / +1.08 | +0.43 / +0.68 / +1.16 | +0.63 / +0.90 / +1.55 | +0.44 / +0.70 / +1.08 |

- After the change, 93 % of D-hours have `absdiff_onshore` inside the November ICON 5–95 % range; IFS-only serving
  has 0 %. Script: `lab/research/cf/revisions/spread_served.py`.
- The October regular-grid reference did not finish in time (the regular-grid data_run reads are slow); native
  October is shown. Its low 5 % point comes from the few early-October hours where native runs were missing and IFS
  filled in.

## 4. The change package (branch `claude/cf-revisions`, commit 3976206 plus the doc commit)

**What changes**
- `lab/inputs/s3_weather.py`:
  - `BLEND` = regular-grid ICON-D2, ICON-EU, ICON, then **native ICON-EU (model level, then single level)**, then IFS.
    For any day before 11-30 the regular models still win, so replays of the history are unchanged.
  - Native cells are the nearest native cell centre (`nearest_native`, coordinates cached in `s3cache`).
  - Native ICON is opt-in: `S3W_ICON_NATIVE=1` switches it on, and unset or `0` keeps the old blend.
  - The stopped-model guard (§2.4).
  - The log gains per-day fill counts per model, and `vintage_frame` now keeps its log.
- `lab/live/live_fetch.py`:
  - `weather_regime_D` per store and for the grid vintages in `fetch_log.json`: ICON share on D's UTC date, labelled
    `icon` (≥ 0.95), `ifs_fallback` (≤ 0.05) or `mixed`, plus a one-line summary per night.
  - The native datasets are added to the model-run log.
  - No other behaviour changes.
- `lab/live/icon_backfill.py` (new, not called by `nightly.sh`):
  - A one-off. It replaces the rows from 11-30 on in the 9 weather stores (rolling, native first) and in
    `dense/grid_prev_hist.parquet` (strict vintages, labelled `s3-native-backfill` in its sources file).
  - Dry run by default; `--apply` keeps the old files as `*.pre_icon_backfill.*`.
  - It sets `S3W_ICON_NATIVE=1` for its own reads; `S3W_ICON_NATIVE=0` rebuilds IFS-only, which is how the control
    arm below was made.
- `tests/test_icon_return.py` (8 tests, offline): blend order, opt-in and rollback, the native cell map, the IFS fallback and
  its label, label edge cases, the vintage log, and the stopped-model guard. The full suite passes (332).

**No-op check: with `S3W_ICON_NATIVE` unset, the change does nothing to tonight's inputs (2026-12-25, 16:20–16:45 UTC).**
1. **Reader level.** Main's `lab/inputs/s3_weather.py` and the branch's ran back to back with the same arguments,
   switch unset. All 20 output pairs are byte-identical parquet files (identical values, NaN pattern, index and
   columns). Scripts: `lab/research/cf/revisions/noop_pair.sh`, `noop_compare.py`.
   - **D = 12-27:** the live window (rolling mode, now − 1 d .. now + 8 d) for all 9 stores, plus the grid vintages
     D−8..D+1.
   - **D = 12-20:** the gate-time window (latest mode, asof = the 12-18 23:00 UTC gate) for all 9 stores, plus the
     grid vintages. The 12-20 night itself read the rolling series at its own fetch time, which cannot be re-read
     now, so the as-of-gate replay is its closest reproducible equivalent.
2. **Live fetch level.** `live_fetch.py --only weather --weather-source s3` for D = 12-27, run at the same time from a
   checkout of main and from the branch, each in its own copy of the scratch stores.
   - All 21 store files have identical (decompressed) content, and so do `grid_prev_live.parquet` and
     `dense/grid_prev_hist.parquet`.
   - `fetch_log.json` differs only by the new `weather_regime_D` fields, which read `ifs_fallback` for every store,
     as they should with native off.
   - Fetch time: 190 s on main, 191 s on the branch.

**Fallback.** If native ICON is missing at the fetch, the blend falls through to IFS per point and hour, as it does
now. A stopped native dataset is cut by the guard after 36 h, and the night is labelled `ifs_fallback` (or `mixed`)
in `fetch_log.json`. CF-PANEL's manifests count `dwd_icon*` as ICON, so they pick up the native names unchanged.

**Dry run (scratch, live code path)**
- **`live_fetch.py --only weather --weather-source s3` for D = 12-27**, real network, run on 12-25 at about 15:00 UTC:
  - every store and the grid vintages were labelled `icon` with ICON share 1.00;
  - the weather fetch took 287 s;
  - the d2 history accumulated as before.
  The script's final summary print fails with `--only` when the log has no `gas` entry. That is pre-existing and
  only affected my stub log; the fetch log is written before it.
- **Replays of D = 12-23, 12-24 and 12-25** at the gate, with `replay_stores.py`, which uses the reader's blend.
  - Two arms:
    - after the change: native on (as with `S3W_ICON_NATIVE=1`), stores and d2 history backfilled from 11-30;
    - IFS-only control: `S3W_ICON_NATIVE=0`, stores refreshed IFS-only from 11-30.
  - Champion, matched and matchedifs ran on `FAITHFUL_LIVE=1`, the nightly code path: 18 runs, all completed.
  - The backfill reported ICON share 1.00 in every store, 549 grid-store rows replaced, and 195 d2-history rows
    replaced plus 453 added.

| member | D | blend level native − IFS (ct/kWh) | blend MAE native / IFS | RL native − IFS (GW) | wind error vs TSO native / IFS (GW) |
|---|---|---|---|---|---|
| champion | 12-23 | +0.43 | 1.68 / 1.10 | +0.9 | +0.28 / +0.98 |
| champion | 12-24 | +0.24 | 2.62 / 2.38 | +1.2 | −1.03 / −0.35 |
| champion | 12-25 | −0.99 | not yet scorable | −6.3 | — |
| matched | 12-23 / 12-24 | +0.63 / −0.02 | 1.59 / 1.06, 2.50 / 2.51 | +3.2 / −1.0 | as champion |
| matchedifs | 12-23 / 12-24 | +0.35 / −0.08 | 1.52 / 1.14, 2.29 / 2.37 | +0.9 / −1.1 | +0.79 / +1.14, −0.17 / −0.23 |

This is a functional check, not an evaluation. There are two scored days, both in the holiday period, and the arms
also differ in their last 27 days of training weather. Both days still go against ICON for the champion, which is
why §1 recommends the screen before switching on. On 12-25 native ICON forecasts about 5.8 GW more wind than IFS;
which was right will be known once the 12-25 TSO and price data are in.

## 5. Risks

1. **No demonstrated MAE gain** (§1, §4). This is the main risk. The switch is justified by design consistency, not
   by measured accuracy.
2. **Open-Meteo could stop the native datasets too**, as it stopped the regular grid. The guard falls back to IFS
   within 36 h and the label shows it. `matchedifs` would then be degenerate again.
3. **Mixed history:** the regular grid (ICON-D2-first) before 11-30, native ICON-EU after it. That is 4 % more grid
   wind, which in November had no measurable effect on the champion (§3.2).
4. **Fetch time:** native reads add to the S3 weather fetch (287 s in the dry run, inside the existing 15-minute
   fetch limit). A late 12Z run leaves the 06Z run in use, with leads 6 h longer.
5. **Retention:** native data_run files live for 3 months. The backfill's strict vintages for December must be
   built before about March. The live d2 history keeps accumulating regardless.
6. **The guard changes replays** of 12-01..~12-07 in the latest and rolling modes: CF-PANEL's `live_like` days in
   that window would differ if rebuilt (now IFS rather than stale ICON). Strict vintages are unchanged.
7. **Not run in the dry run:** the full `live_forecast.py` driver (its checks, the upstream member, export). The
   pieces it calls were run.

## 6. What the owner must approve, and the rollback

At most three decisions:

1. **Merge the code change to main.** Native ICON is off by default, so this deploys only the stopped-model guard
   and the labels; the live weather stays IFS-only, and no nightly setting changes.
   - Recommendation: yes.
   - The strongest argument against: it touches the live reader during a frozen period. The guard changes nothing on
     nights where every model is current, which has been every night since about 12-07.
2. **Run the December screen.**
   - The strict CF-PANEL champion for D = 12-04..12-22, rerun with native ICON-EU vintages from S3 (available from
     10-03) against the existing IFS panel.
   - Pre-set rule: switch native on if the blend ΔMAE (native − IFS) has an upper 90 % bound below +0.10 ct/kWh. If
     the bound is above +0.10 with no RL gain, keep IFS and record the ICON return as abandoned for this winter.
   - Recommendation: yes. It resolves the existing December uncertainty rather than adding a new one.
   - The strongest argument against: `matchedifs` stays degenerate for another few days.
3. **If the screen passes: switch native on and run the backfill once.**
   - Set `S3W_ICON_NATIVE=1` where the nightly environment is defined (this session may not edit it), then run
     `icon_backfill.py` (dry run, check the report, then `--apply`) before the next nightly, outside 21:30–23:30 UTC.
   - Label the `matchedifs` live record 12-04..switch as "IFS-only input (degenerate spreads)" and the live nights
     12-01..~12-07 as "stale 11-30 ICON".

**Rollback**
- Weather source: remove `S3W_ICON_NATIVE=1` (or set it to `0`), effective at the next fetch, or revert the commit.
- Backfill: copy the `*.pre_icon_backfill.*` files back over the stores and `grid_prev_hist.parquet`, and remove the
  `s3-native-backfill` entry from `grid_prev_hist.sources.json`.
- Neither touches prices, the policy or the models' code.

## 7. December screen, pre-registered (written 2026-12-25 before any screen run; the commit hash is in the git log)

**Question:** does serving native ICON-EU instead of IFS change the champion's December accuracy?

**Design (backtest, strict midnight gate, latency 6 h)**
- Champion 37978d1 (`faithful_bt.py --rl-variant base`) on D = 2026-12-04 .. 2026-12-22 (19 days).
- Two arms in one harness setup, with the same stores, training and code. Only the forecast-window weather vintages
  differ (`--vintage-extra`, `FAITHFUL_VINTAGE_EXTRA_ONLY=1`):
  - **native:** `s3_arm.py --arm native` (ICON-EU native first, IFS only where ICON lacks a value);
  - **ifs:** `s3_arm.py --arm ifs` (IFS only, as served since about 12-07).
- The existing runs of 12-12, 12-14, 12-18 and 12-21 (`ab_dnative`, `ab_difs`, REVISIONS §4b) are reused; they are
  the same design.
- Training history is the store as it is (IFS and stale ICON after 11-30) in both arms. This screens the serving
  input, not the backfill.

**Primary statistic:** the mean over days of the daily blend MAE difference, native − ifs (ct/kWh). Its upper bound
is the 95th percentile of 10,000 iid day-bootstrap resamples (the upper end of a two-sided 90 % interval), seed 0.

**Decision rule, on all 19 days**
- upper bound < +0.10: **pass**, recommend switching native on (§6, item 3);
- upper bound ≥ +0.10 and RL MAE not lower for native (its two-sided 90 % interval does not lie below 0):
  **abandon** the ICON return for this winter;
- upper bound ≥ +0.10 and RL MAE lower for native: **inconclusive**, report to the owner with no recommendation to
  switch.

**Reported but not used for the decision**
- The same statistics without 12-04..12-06 (outlier days).
- RL MAE (rl_trees against TSO) per arm.
- The trees, Timestral and market member MAEs.
- matched and matchedifs in both arms, with the matchedifs − matched blend MAE difference per arm.

### 7.1 Result (backtest, 2026-12-25 18:15 UTC): the pre-registered rule says ABANDON, but the screen tested the wrong counterfactual

**Champion, D = 12-04..12-22 (n = 19), native − ifs**

| quantity | native | ifs | difference [90 % day bootstrap] |
|---|---|---|---|
| blend MAE (ct/kWh) | 2.414 | 2.321 | **+0.093 [−0.149, +0.331]** |
| RL MAE (GW) | 3.94 | 3.03 | +0.91 [+0.07, +1.81] |
| trees / Timestral / market MAE | | | −0.11 / +0.20 / +0.24 |
| wind error vs TSO, bias / MAE (GW) | +2.57 / 3.40 | −0.66 / 2.48 | |
| solar / load MAE (GW) | 0.30 / 1.70 | 0.42 / 1.66 | |

- **Rule:** the upper bound is +0.331, which is ≥ +0.10, and RL MAE is not lower for native, so the pre-registered
  outcome is **ABANDON**.
- **Without 12-04..12-06 (secondary):** +0.059 [−0.208, +0.316]; RL MAE +1.24 GW.
- **Per day:** the blend difference changes sign from day to day: native is better on 8 of 19 days and worse on 11.

**Why I don't think the result answers the deployment question.**
- **The whole RL loss is native wind being too high:** +2.6 GW of bias against −0.7 GW for IFS.
- **It is not in the input itself.** In November, with an ICON-trained history, native ICON changed the wind
  component by −0.06 GW (§3.2).
- **It grows through December.** The native wind bias is +0.4 GW on average over 12-04..12-07 and +2.5 to +3.4 GW on
  most later days.
- **It tracks how much of the training window is IFS.** From 11-30 the weather stores, and so the wind model's
  training rows, are IFS. December IFS 120 m wind is 7 % below native ICON (23.4 against 25.0 km/h, d2 grid
  vintages), and the RL models weight recent rows more (`rlc_decay`). A model fitted on increasingly IFS-based recent
  history and then served native ICON should overforecast wind, increasingly with time.
- **The screen leaves out a step the deployment includes.** §7 says it screens serving, not the backfill, while the
  deployment in §6 item 3 includes the backfill, which removes exactly this mismatch.
- **Conclusion:** the screen shows that switching native on *without* the backfill would be harmful. That is useful
  for the rollout order but is not the decision the screen was meant to inform. The design error is mine: I wrote
  the counterfactual into §7 without seeing that it differs from the deployment.

**Strongest trivial interpretation.** Native ICON does not help in December, the mismatch story is post hoc, and the
blend difference (+0.09, crossing zero) would be noise either way.
- A backfilled arm can tell these apart. If the mismatch is the cause, native wind bias should fall to about IFS's
  and RL MAE should be at least no worse.
- I have not run it. It needs its own pre-registration (§7.2) and the coordinator's yes, so that the first rule is
  not replaced after seeing its result.

### 7.2 Second screen, with the backfill: post-result, pre-run

This section was written after the §7.1 result was known and before any run of this screen. It was committed in the
same commit as that result (fff765b), so it is **post-result, pre-run**, not pre-registered in the sense of §7. The
§7.1 ABANDON remains the recorded outcome of the pre-registered screen. The coordinator agreed to the run on
2026-12-25 at 17:39 UTC, on the conditions added below.

**Design**
- Same champion, days, gate and IFS arm as §7; the IFS arm's existing runs are reused unchanged.
- New arm **native+backfill**: the forecast-window vintages as in the native arm, and the training history the
  backfill would produce: the 9 weather stores and `dense/grid_prev_hist.parquet` with rows from 11-30 rebuilt from
  native ICON by `icon_backfill.py`, as in the dry run (§4).
- Training rows remain limited to before each D's gate, as in every harness run.

**Primary statistic and rule:** as in §7.
- Upper 90 % bound of the blend ΔMAE (native+backfill − ifs) < +0.10: **pass**.
- ≥ +0.10 with RL MAE not lower: **abandon** for this winter.
- Otherwise: **inconclusive**.

**Mechanism check, stated in advance:** native+backfill wind bias vs TSO within ±1 GW of the IFS arm's −0.66 GW.
- If it is not, the mismatch explanation of §7.1 is wrong, and I will say so whatever the blend result.
- The result of §7 stands as recorded: native without the backfill is harmful.

**Cost:** 19 champion runs, about 30 minutes, using the backfilled stores already built for the dry run.

**Conditions added by the coordinator before the run (2026-12-25 17:39 UTC)**
- **Reopening the question needs both conditions.** It reopens only if the blend rule as written passes *and* the
  mechanism check holds (native+backfill wind bias within ±1 GW of the IFS arm's).
  - Mechanism holds, blend rule fails: serving ICON does not help this December, and the return is parked for the
    winter.
  - Blend rule passes, mechanism fails: the result is unexplained, and deployment is not recommended.
- **The stores are used exactly as `icon_backfill.py --apply` produced them for the dry run** (`dry2/live/stores`,
  report of 2026-12-25 15:22 UTC), with no tuning.
  - Only the weather stores change between the arms. In backtest mode the harness takes its d2 history from
    `dense/hist.parquet` and the shared `dense/prev.parquet`, not from `grid_prev_hist.parquet`, so the backfilled
    grid history plays no part here.
- **Also reported:** RL MAE, and the wind bias by week.
- **Power of the rule.** With n = 19 and day-to-day differences of about ±0.6 ct/kWh, the 90 % interval is about
  ±0.24 wide. The upper bound is below +0.10 only if the mean difference is below about −0.14, so the rule in
  effect requires ICON to be clearly better.

### 7.3 Result of §7.2 (backtest, 2026-12-25 18:35 UTC): both conditions fail; the return is abandoned for this winter

**Champion, D = 12-04..12-22 (n = 19), native+backfill − ifs**

| quantity | native+backfill | ifs | difference [90 % day bootstrap] |
|---|---|---|---|
| blend MAE (ct/kWh) | 2.482 | 2.321 | **+0.161 [−0.113, +0.439]** |
| RL MAE (GW) | 3.81 | 3.03 | +0.78 [−0.01, +1.62] |
| trees MAE | | | −0.10 [−0.34, +0.13] |
| wind bias vs TSO (GW) | +1.60 (no backfill: +2.57) | −0.66 | gap +2.26 |
| wind MAE (GW) | 3.08 | 2.48 | |

Wind bias vs TSO by week, in GW (backfill / IFS / native without backfill), with RL MAE in GW (backfill vs IFS):

| week | n | wind bias | RL MAE |
|---|---|---|---|
| 11-30..12-06 | 3 | +0.56 / +0.68 / +0.24 | 1.50 vs 2.05 |
| 12-07..12-13 | 7 | +2.39 / −1.33 / +2.87 | 4.43 vs 2.70 |
| 12-14..12-20 | 7 | +1.74 / −0.89 / +3.54 | 4.46 vs 3.83 |
| 12-21..12-22 | 2 | −0.11 / +0.48 / +1.65 | 2.84 vs 2.88 |

**Outcome under the conditions**
- **Blend rule:** fails (upper bound +0.439 ≥ +0.10).
- **Mechanism check:** fails (gap +2.26 GW against ±1 GW).
- **The question is not reopened.** The §7.1 ABANDON stands, and the ICON return is **abandoned for this winter**.

**What this says about §7.1's explanation.** The train/serve mismatch is real but small. The backfill removes about
1 GW of the +2.6 GW wind bias, mostly in the third week. The rest belongs to native ICON-EU in December: against the
TSO outturn it forecasts more wind than IFS, and more than the models trained on regular-grid ICON-D2 history expect.

**Strongest trivial interpretation, now the leading one.** Native ICON-EU at 120 m runs 7 % windier than IFS in
December (§7.1). A booster trained on ICON-D2-first history turns that into a GW-scale wind overforecast. November
did not show it (§3.2), perhaps because November winds were in a range where the two grids agreed better, perhaps by
chance over 7 days. Neither screen can tell these apart, and resolving it would need a recalibration study, which is
not proposed.

**Status, reported separately**
- **Mathematical verification:** both screens ran on all 19 days, 57 champion runs in all, every one completed (two
  runs killed for lack of memory were rerun). The bootstrap and the rules are as written in §7 and §7.2.
- **Correspondence with the intended model:** §7.2 matches the deployment (serving plus backfill). §7.1 did not.
- **Economic significance:** +0.09 to +0.16 ct/kWh in blend MAE, with intervals spanning zero. The RL and wind
  errors are clearly worse (about +0.8 to +0.9 GW). Native ICON does not help in December.
- **Publication relevance:** low as a result about ICON. It is relevant to the study's design as a negative result:
  the champion's ICON-designed inputs are not recovered by swapping in another ICON product.

**What remains recommended from this package:** merging the stopped-model guard and the labels with native ICON off
(§6 item 1; the no-op check is in §4). The guard fixes the stale-tail bug, and it keeps native ICON available for a
later attempt without code changes.

**Abandoned results (record)**
- ICON return to live for winter 2026/27, via native ICON-EU, with or without backfill: abandoned (§7.1, §7.3).
- The explanation that the §7.1 loss is a train/serve mismatch: rejected as the main cause (it accounts for about
  40 % of the wind bias).

### 7.4 Secondary members (backtest, not used for any decision; the §7 arms, without the backfill), n = 19

| member | blend ΔMAE native − ifs [90 %] | blend MAE native / ifs | RL MAE native / ifs (GW) | trees ΔMAE [90 %] |
|---|---|---|---|---|
| champion (from §7.1) | +0.093 [−0.149, +0.331] | 2.414 / 2.321 | 3.94 / 3.03 | −0.11 [−0.37, +0.17] |
| matched | −0.058 [−0.345, +0.226] | 2.354 / 2.411 | 4.75 / 3.62 | −0.38 [−0.71, −0.05] |
| matchedifs | −0.039 [−0.287, +0.205] | 2.338 / 2.378 | 4.49 / 3.52 | −0.28 [−0.56, −0.00] |

**matchedifs − matched blend MAE**
- native arm: −0.016 [−0.060, +0.033];
- IFS arm: −0.034 [−0.067, +0.001].

**Reading**
- **The same pattern runs across all three members.** With native ICON the trees member improves (clearly for
  matched and matchedifs), while RL gets about 1 GW worse, from the wind overforecast in §7.3. The blend lands near
  zero.
- **This is the one hint in favour of native ICON.** It enters the price trees directly as a feature and helps there,
  while it hurts through the RL path. It is an unplanned secondary comparison across three related members and is
  not evidence for deployment.
- **Restoring the ICON−IFS spreads does not widen matchedifs's edge over matched in December:** −0.016 with ICON
  against −0.034 with degenerate spreads. The spread features are therefore not a reason to bring ICON back. That
  weakens the main argument against waiting in §1, which no longer matters after §7.3.
