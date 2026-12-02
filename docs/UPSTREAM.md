> Migrated from the fork at 489a6b8 (deleted 2026-12-02; provenance in `docs/MIGRATION.md`), `research/coupled-auction/io_min/team/E/UPSTREAM.md`: verbatim, except that the fork session's scratch path is written `$SP`. Paths and commands inside refer to the fork's layout and scratch; `docs/MIGRATION.md` maps them to this repository.

# Fork vs upstream: how much better is the deployed app than the project it came from? (E, neutral scorer)

Upstream = commit 9c0c17c (2026-11-05, last non-Claude commit): two-stage LightGBM price model only (8 stage-1
zones as cross features, DE stage 2), `TRAINING_DAYS = 180`, DE weather at the 6 original points, gas price feature
(BNetzA "THE Future M+1" page), no residual load, no Europe-weather features, no gas-relative model, no Timestral, no
market route. Fork = deployed app (predictor/ at 37978d1), faithful champion `--rl-variant base`, and its `matched`
residual-load variant.

## Expectations (written 2026-12-01 about 16:40 UTC, before any upstream forecast was run or scored; the header's time
was a placeholder and was corrected after the runs; the first upstream forecast is logged at 16:45 UTC)

- Upstream should land in the same order of magnitude as the champion trees member (1.787 on the 61, 2.205 on
  fresh18) and worse than it: the fork's trees add the residual-load feature, 11 DE weather points, Europe weather,
  540 training days and a gas-relative second model. My prior: upstream 2.0-2.6 on the 61 days and 2.4-3.0 on fresh18,
  i.e. champion blend about 20-35% better than upstream, `matched` a few points more. Naive is 7.5 / 8.3, so anything
  above about 3.5 would point to a harness/adapter fault, and anything below the champion trees member to a leak or a
  column mismatch until shown otherwise.
- Paired intervals: with 61 days the champion-minus-upstream interval should exclude 0 clearly if the gap is above
  about 0.2 ct/kWh; fresh18 alone is noisy (18 days, 3 blocks) and may not.
- Days won: the champion blend should beat upstream on most days (my guess 70-85%), with upstream winning some calm days.
- Gas source (decided before any result): the headline run feeds upstream's gas feature from the harness's own gas
  store (THE VTP daily index, the fork's source), cut at the cutoff exactly as for the champion. Upstream's own source
  (BNetzA page, THE Future M+1) can only be fetched after the fact today; it is not used for the headline. A BNetzA
  sensitivity is optional, on a small subset, cut at D-2, and labelled as such.
- Training window: upstream keeps its own 180 days (part of what is being compared); retrained in full every day as
  the champion is.

## Method

- Code: `git archive 9c0c17c predictor` extracted to `$SP/upstream/predictor` (nothing written in the repo tree),
  imported under the alias `upredictor`. Adapter `team/E/upstream_bt.py`; scorer `team/E/upstream_score.py`; independent
  check `team/E/upstream_manual.py`. Outputs (per-day npz, logs, score.md) in `$SP/team/E/upstream/`.
- Staging is the champion harness itself, not a re-implementation: `faithful_bt.py` pinned at 37978d1 (copied to
  `$SP/team/E/upstream/faithful_bt_37978d1.py`; the working-tree file, `live_forecast.py` and `score_live.py` were not
  touched), `Harness.setup()` + `stage_day(d)`, then its staged frames are handed to upstream's stores: prices of the 8
  zones and gas cut at the cutoff (D-1 23:45 local) and hidden by `horizon_cutoff`; weather = archive before the
  D-1 12:00 Berlin gate, strict previous-runs vintages from the gate to the end of D+2, DE restricted to upstream's 6
  points (columns `_0`..`_5`), other zones identical layout (asserted). All upstream fetches off, no network.
- Model: upstream's wiring (8 stage-1 models, DE stage 2 with all 8 as cross predictors), upstream's
  `TRAINING_DAYS = 180`, retrained in full every day (as the champion), prediction from cutoff - 14 d as the harness.
- Checks, every day (all 79 passed): price store ends at the cutoff, price NaN on D in the model frame, no NaN feature
  on D (47 features: 30 weather, 8 calendar/sun/trend
  (`holiday`, `weekday`, `sunelevation`, `azimuth`, `sr_influence`, `ss_influence`, `slot`, `ts`), gas, 8 cross prices
  including DE's own stage-1 forecast), training rows end at the cutoff;
  stored `idx`/`actual` and the DE weather vintage per slot (`weather_k_DE`) equal the champion's npz of that day, and the
  weather staging statistics of all 9 stores equal the champion's meta.
- Manual check: an independent clean process (upstream's real `predictor` package, no fork code, upstream's own
  `DataStore.load()` from files dumped in upstream's format) reproduces the stored forecast exactly (max |diff| 0.0 ct/kWh)
  on 2026-10-14 (MAE 3.5853) and 2026-11-09 (MAE 7.5188). Timing-test reruns of 4 days are bit-identical to the main run.
- Compute: 2 runs per configuration (61 days 410 s, fresh18 295 s), at most 2 processes, each pinned to one core with
  `OMP_NUM_THREADS=1`, started after the other agent's 4 runs had finished (16:49 UTC). Sensitivity: 2 more runs
  (414 s, 133 s). All 79 days, no subsampling. Also run: a 1-day test (2026-10-14, 179 s, while the other agent's 4
  processes were still active, hence slow), a 3-day timing test (40 s) and the two manual-check processes (~25 s each).
- Scoring: MAE ct/kWh over all quarter hours of the day vs the stored published DE prices (`actual`), mean of daily MAE;
  paired circular 7-day block bootstrap of `distill/common.boot`, 90 %, reseeded per interval. Reference numbers
  reproduced from the stored arrays: blend 1.648 / `matched` 1.587 (61), 2.173 / 2.141 (fresh18; SCOREBOARD 2.142),
  trees 1.787 / 2.205, naive 7.528 / 8.276, `matched` - champion -0.061 [-0.103, -0.019] on the 61.

### Deviations (unavoidable or deliberate)

1. **Gas source.** Upstream read BNetzA "THE Future (M+1)" (an HTML page). It can only be fetched after the fact today,
   so the headline feeds upstream's `gasprice` from the harness's gas store (THE VTP daily index, the fork's source), cut
   at the cutoff exactly as for the champion. Sensitivity with upstream's own source (snapshot of 2026-12-01 parsed by
   upstream's own code; the 1,205 values it shares with a 2026-11-12 snapshot are identical, so no revisions; cut at
   D-2; run on all 79 days rather than the subset the expectations allowed, since a day costs ~6 s): upstream improves
   by 0.050 [-0.091, -0.008]; the gap to the fork shrinks by that much (Robustness below). The sensitivity changes two
   things at once (the source and a one-day-earlier cut), so the -0.050 is not the source alone. It is outside the
   "no after-the-fact data" rule and is labelled a sensitivity only.
2. **No ENTSO-E key**, as for the champion: upstream's base set is the same 8 energy-charts zones and no ENTSO-E load
   forecast is read. Upstream with a key would add zones (SE1-3, ES, PT) and load forecasts for some neighbours; not
   tested.
3. Stage 1 is trained sequentially instead of with `asyncio.gather` (single core); each model is independent, so the
   result is the same up to LightGBM thread nondeterminism.
4. Gas and prices are cut at D-1 23:45 for both sides (the harness rule); a gas value for D-1 may only be out after the
   gate. Same treatment for upstream and champion, so it does not bias the difference.
5. Both windows were already used for the fork's design (61 post hoc, fresh18 looked at); upstream was not tuned on them.

## Results (2026-12-01, all 79 days)

Upstream headline (harness gas). "minus upstream" < 0 = better than upstream.

| forecast | 61: MAE | 61: minus upstream [90%] | 61: rel. | 61: days better | fresh18: MAE | fresh18: minus upstream [90%] | fresh18: rel. | fresh18: days better |
|---|---|---|---|---|---|---|---|---|
| upstream (9c0c17c) | 2.540 | | | | 3.291 | | | |
| champion trees member | 1.787 | -0.753 [-1.010, -0.507] | -29.7% | 46 / 61 | 2.205 | -1.085 [-1.915, -0.292] | -33.0% | 14 / 18 |
| champion blend | 1.648 | -0.892 [-1.132, -0.656] | -35.1% | 51 / 61 | 2.173 | -1.118 [-1.969, -0.306] | -34.0% | 13 / 18 |
| `matched` trees member | 1.693 | -0.846 [-1.083, -0.620] | -33.3% | 54 / 61 | 2.218 | -1.073 [-1.857, -0.319] | -32.6% | 14 / 18 |
| `matched` blend | 1.587 | -0.952 [-1.175, -0.733] | -37.5% | 50 / 61 | 2.141 | -1.149 [-1.979, -0.376] | -34.9% | 13 / 18 |
| naive (D-7) | 7.528 | +4.988 | +196% | 8 / 61 | 8.276 | +4.986 | +152% | 1 / 18 |

Pooled 79: upstream 2.711 (rMAE vs naive 0.352); champion blend 1.768, -0.943 [-1.227, -0.684], -34.8%, better on 64 of
79 days; `matched` blend 1.714, -0.997 [-1.266, -0.748], -36.8%, 63 of 79; champion trees 1.882, -0.829
[-1.121, -0.556], -30.6%, 60 of 79. `matched` minus champion blend (for scale): -0.054.

By month (pooled; blend MAE):

| month | n | upstream | champion trees | champion blend | `matched` blend | naive | champion - upstream | `matched` - upstream | champion blend wins |
|---|---|---|---|---|---|---|---|---|---|
| 2026-09 | 23 | 2.733 | 1.781 | 1.656 | 1.629 | 7.099 | -1.076 | -1.103 | 22 of 23 |
| 2026-10 | 31 | 2.636 | 1.880 | 1.704 | 1.618 | 7.651 | -0.932 | -1.017 | 25 of 31 |
| 2026-11 (61 part, 11-01..07) | 7 | 1.481 | 1.389 | 1.375 | 1.312 | 8.395 | -0.106 | -0.169 | 4 of 7 |
| 2026-11 (fresh18) | 18 | 3.291 | 2.205 | 2.173 | 2.141 | 8.276 | -1.118 | -1.149 | 13 of 18 |
| 2026-11 (all 25) | 25 | 2.784 | 1.977 | 1.949 | 1.909 | 8.310 | -0.835 | -0.875 | 17 of 25 |

Robustness:
- One outlier: 2026-11-12, upstream 10.09 vs champion blend 1.45 (upstream +10 ct/kWh bias, peaks of 35-40 vs actual
  ~20; the champion trees member was biased the same way, +2.6; with upstream's own BNetzA gas the day is 9.96, so it is
  not a gas-source effect). Without it: fresh18 upstream 2.891, champion blend
  -0.675 [-1.084, -0.271] (-23.4%), `matched` -0.700 [-1.054, -0.350] (-24.2%); pooled 78 days champion -0.845
  [-1.063, -0.640] (-32.3%), `matched` -0.897 [-1.100, -0.705] (-34.3%).
- Median daily difference champion blend - upstream: -0.763 (61), -0.487 (fresh18), -0.675 (pooled).
- Upstream with its own gas source (BNetzA, cut at D-2): 2.499 (61), 3.212 (fresh18), 2.661 pooled; champion blend
  - upstream -0.851 [-1.091, -0.611] (-34.0%) on 61, -1.039 [-1.952, -0.161] (-32.4%) fresh18, -0.894 [-1.187, -0.624]
  (-33.6%) pooled; `matched` -0.947 [-1.229, -0.691] (-35.6%) pooled.

Against expectations: the size of the gap (about 35% on the blend) is at the top of the 20-35% prior; upstream on fresh18
(3.29) is above the prior range (2.4-3.0), mostly because of 11-12 (2.89 without it). Upstream is above the champion
trees member, as expected, and well below naive. Days won (81% pooled) is within the 70-85% guess. The early-November
week is the exception: there the fork is only 0.11 better (4 of 7 days).

**Verdict.** Under identical as-of-gate rules (strict weather vintages, same price and gas history, daily retraining),
the deployed fork is clearly better than the upstream project it came from: the champion blend's day-ahead MAE is about
35% lower (pooled 79 days 1.77 vs 2.71 ct/kWh, -0.94 [-1.23, -0.68]), and the `matched` variant about 37% lower
(-1.00 [-1.27, -0.75]); the intervals exclude 0 on the 61 days, on fresh18 alone and pooled, and the fork wins on about 4
days in 5. Most of the gain is already in the fork's own trees member (-0.83, about 31%); what differs there is the
residual-load feature, more weather points, Europe weather, 540 training days and the gas-relative model, and nothing
here measures which of them produces the gain. Timestral and the market route add about 0.11 on top, and `matched`
about 0.05 more. fresh18 rests heavily on one day (11-12): without it the fresh18 gain is -0.675 [-1.084, -0.271]
(-23%) instead of -34%. The conclusion holds without that day (pooled -32%) and with upstream's own gas source (-34%). Caveats: both windows were seen during the fork's design (post hoc), upstream is run without an
ENTSO-E key (as the fork), and with the fork's gas source in the headline.
