# CF-MARKETS: gate-available predictors of the common error from cleared auctions and neighbouring markets

**Status 2026-12-24: final.** On the long panel (live_like D = 09-25..12-22, 89 days; strict D = 08-25..12-22,
120 days) no gate-available market signal improves the blend's MAE. The question was whether D-1's cleared day-ahead
prices, their levels, changes and trends, neighbour spreads, the Nordic level, the day-type change, or the gap between
D-1's cleared shape and our forecast shape add anything. None does, either beyond the intercept-only own bias (M0) or
beyond the slow baselines (day index t, weather regime).

- **Pre-registered test.** The one pre-registered test (CF-MARKETS-001, the 7-day price trend) is null on every
  criterion in both panel modes.
- **Exploratory features.** Every exploratory increment over M0, t or regime lies between −0.05 and +0.004 ct/kWh.
- **Shape.** The best in-sample rank correlation of a shape feature with the window shape error is 0.35, below the
  ρ ≥ 0.5 bar.
- **Intraday auctions.** IDA1/IDA2 for D-1 would be gate-available but have no reachable source here (ENTSO-E needs a
  key). That is the one market-side source left untested.

Status by layer:
- Mathematical verification: all scores come from CF-DECOMP's harness (`score.walk_forward` / `score.compare`) on
  CF-PANEL's panels.
- Correspondence with the intended model: every feature uses DA prices for days ≤ D-1, published by D-2 14:00 Berlin
  (evidence below).
- Economic significance: none found.
- Publication relevance: a negative result, that the shared level error is not in the cleared auctions.

Code: `lab/research/cf/markets/`. No prices are in this repository; all price series and errors stay in the session
scratch.
## Gate and what is known at it

The forecast for D is issued before D-1 00:00 Europe/Berlin. The following are known at that gate:

- Day-ahead (SDAC) results for D-1 and earlier, published 13:01–13:37 Berlin on D-2. The evidence is Nord Pool's
  data portal field `updatedAt` for GER, delivery days 2026-10-22 to 2026-12-24 (63 days; `np_pubtime.py`), which puts
  publication 10.4–11.0 h before the gate. The unauthenticated portal returns 401 for older days, so the history uses
  the documented lag "D-1 DA known by D-2 14:00 Berlin". The one-day-later sensitivity drops D-1 and uses D-2 and
  earlier.
- Our own forecast for D-1, issued at D-2 00:00 Berlin. Together with the line above, the blend's full error on D-1
  (level and shape) is known at D's gate, because the target is the cleared auction.
- The forecast for D itself.

The following are not known at the gate:

- The DA for D, which clears at noon on D-1.
- Continuous intraday statistics for D-1. Trading in them runs until delivery on D-1, after the gate, and the public
  aggregates (Nord Pool `IntradayMarketStatistics`) cover the whole session.

The intraday auctions for D-1 would be gate-available but have no reachable source. IDA1 runs at 15:00 CET on D-2 and
IDA2 at 22:00 CET on D-2, both before the gate. IDA3 runs at 10:00 on D-1, after it.

## Sources (probed 2026-12-23 from this network)

| source | reachable | content used | history | publication evidence |
|---|---|---|---|---|
| api.energy-charts.info `/price` | yes, with intermittent 503s from the server | DA prices for DE-LU, AT, BE, CH, CZ, DK1, DK2, FR, NL, NO2, PL, SE4 (CC BY, from SMARD) | backfilled 2025-01-01 to 2026-12-24 | none in the API; Nord Pool `updatedAt` above |
| api.energy-charts.info `/cbet` | yes | DE scheduled commercial exchanges per border | backfilled 2025-01 to 2026-12 | none; follows the DA |
| dataportal-api.nordpoolgroup.com `DayAheadPrices` | yes, about 2 months only (401 earlier) | `updatedAt` timestamps only | 2026-10-22 onwards | the timestamp itself |
| Nord Pool `IntradayMarketStatistics` | yes | not used (includes post-gate trades) | | |
| IDA prices | **no source found** | | | |
| www.epexspot.com | 403 from the site | | | |
| web-api.tp.entsoe.eu (carries SIDC IDA prices) | no connection, no key | | | |
| api.netztransparenz.de, data.nordpoolgroup.com, www.eex-transparency.com | proxy 403 | | | |

## Preliminary live-day check (12-10 to 12-24, team blend)

This is a backtest on 14–15 live days and not a forward result. The day-block bootstrap has only two blocks, so its
intervals are not reliable. The correction subtracts c from every quarter hour of D. Gains are in ct/kWh of daily MAE,
and negative means better.

| correction c | n | gain | 95 % block bootstrap |
|---|---|---|---|
| oracle alpha_D | 15 | −0.72 | [−0.84, −0.59] |
| alpha_{D-1} | 14 | −0.25 | [−0.54, +0.03] |
| alpha_{D-2} (one-day-later timestamp) | 13 | −0.31 | [−0.65, +0.01] |
| median(alpha_{D-1..D-3}) | 14 | −0.38 | [−0.57, −0.17] |
| 0.5 · alpha_{D-1} | 14 | −0.32 | [−0.46, −0.18] |

The gain comes from a persistent December bias: mean alpha is +1.56, and alpha is positive on 13 of 15 days. The
day-to-day rank correlation of alpha_D with alpha_{D-1} is −0.11. The trivial reading, a rolling intercept for a
regime in which the blend runs high, explains the whole result. In the Sep–Nov midnight backtest
(`docs/results/BIAS_DIAG_2026-12.md`) the bias had the opposite sign (−0.73). The panel question is therefore whether a
rolling median bias tracks these regime changes without lagging them, and whether the market features (move from D-1's
level, level change, neighbour spreads, day-type change) add anything beyond it.

## Live days in CF-DECOMP's harness (score.py, preliminary)

This uses `score_markets.py live --min-train 5` on the live record 12-10..12-24, with champion.blend, the level form
and an expanding window. Each feature model is scored on 6–9 days, against M0 (intercept-only own bias) and with the
one-day-later timestamp (fragile). In this table positive means better, which is the harness's sign. M0 against no
correction is +0.51 [+0.29, +0.72] on 9 days. No market feature adds to M0. The best is `move` (mean forecast for D
minus D-1's cleared mean) at +0.016 [−0.06, +0.09], which turns −0.007 under the one-day-later timestamp. Neighbour
spread levels are −1.06 against M0, overfitting with 4 regressors on fewer than 9 training days. Changes of the level,
of the spreads and of the Nordic level are −0.04 to −0.07. With this few days, the table shows only that the code runs
and that nothing is large. The panel decides. The wf_lad.py cross-check on the same days agrees in sign and size
(intercept-only −0.48 in its convention).

### Against the RL-adjusted target (diagnostic, not deployable)

The run is `score_markets.py live --min-train 5 --rl-adjusted`. The target is `walk_forward(P, X, target=run_panel.rl_offset(P))`, which is identical to `decomp.rl_adjusted(P)`, the blend
minus 0.25·(trees RL − TSO RL for D). TSO RL for D is published after the gate, so the target is diagnostic only. The
features are unchanged and come from the issued forecast. With RL removed, M0 against no correction is +0.03
[−0.17, +0.24], so the own-bias gain is mostly the RL channel. The one feature with a positive point estimate over M0
is `move` at +0.065 [−0.003, +0.133] on 9 days, and it turns −0.04 under the one-day-later timestamp. That makes it
**fragile**, and with 9 days it is not evidence. Under the one-day-later timestamp `wd_change` is +0.13 and it is −0.01
at lag 0. A sign that flips with the timestamp marks noise. The level, its change, the spreads, the Nordic level and
the own-error lags are all ≤ 0 against M0.

## Strict panel, first 30 days (scored before the scorer's constant-feature fix, 0d9d1d7; the binary `wd_change` is affected and will be rescored on the long panel with the nested t / regime baselines)

### Table (D = 11-23..12-22; code and direction check only)

The run is `score_markets.py panel --min-train 10`, using CF-PANEL's strict midnight-gate panel (lab cfb3fa2, data
6da8e40), champion.blend, the level form and an expanding window. 16–20 days are scored. Positive means better. With
min_train 10 and fewer than 21 scored days, no spec may be frozen on this. Only a handful of the scored days fall in
the ICON regime (D ≤ 12-02), so I don't report the regimes separately yet. The IFS-only days dominate.

Increment over M0 (intercept-only own bias), deployable score, lag 0 / one-day-later:

| feature | all scored days | without 12-03..12-06 |
|---|---|---|
| move (F_D mean − DA_{D-1} mean) | −0.100 [−0.151, −0.041] / −0.035 | −0.102 [−0.153, −0.051] / −0.047 |
| lvl1 | −0.106 / −0.146 | −0.097 / −0.161 |
| dlvl | −0.050 / −0.206 | −0.016 / −0.024 |
| spread levels (FR, NL, AT, PL) | −0.167 / +0.090 | +0.031 / −0.104 |
| spread changes | −0.357 / −0.257 | −0.345 / −0.336 |
| nordic | −0.076 / +0.002 | −0.095 / −0.016 |
| wd_change | −0.077 / −0.153 | −0.178 / −0.121 |
| a1 (own error D-1) | +0.016 / −0.008 | +0.045 [+0.030, +0.060] / −0.133 |
| a_med7 (own 7-day median) | +0.092 [−0.08, +0.26] / +0.000 | +0.191 [+0.099, +0.292] / +0.143 |

M0 against no correction is −0.016 [−0.16, +0.13] on all days and +0.04 to +0.10 without the outlier days.

Against the RL-adjusted target (diagnostic, post-gate TSO figures), without the outlier days, the increment over M0 is
as follows. At sensitivity 0.25: move −0.062, lvl1 −0.083, dlvl −0.001, spreads −0.11, spread changes −0.24, nordic
−0.08, wd_change −0.08, a1 +0.008, a_med7 −0.002. At sensitivity 0.11: move −0.078, lvl1 −0.084, dlvl −0.006, spreads
−0.04, spread changes −0.31, nordic −0.08, wd_change −0.14, a1 +0.025, a_med7 +0.077 [+0.007, +0.147]. M0 against no
correction on that target is +0.17 (0.25) and +0.13 to +0.15 (0.11).

Reading:

- **Market features.** None of the market features adds to M0, on either the deployable or the diagnostic target, at
  either sensitivity, with or without the outlier days. All of them are worse than M0 by 0.0 to 0.35. They also fall
  far short of CF-DECOMP's bar (rho ≥ 0.5 for about +0.04).
- **Own-error features.** The only positive increment comes from an own-error feature, the trailing 7-day median of
  the blend's daily error, and only once 12-03..12-06 are removed. That is B0 under another name. The trivial reading
  is that an expanding-window M0 lags the December regime and a recency-weighted bias catches up with it. It belongs to
  CF-DECOMP's B0 question, not to the market channel. TRIALS S005 found the same family flat on Sep–Nov.

## Pre-registration CF-MARKETS-001: 7-day DE price trend (committed before the long panel)

Origin: CF-DECOMP's lead (DECOMP.md §6), found post hoc on 26 strict-panel days. α* correlates −0.44 with the trend
and the mapping α −0.40, with a regime switch inside that sample. This entry fixes the test before the long panel
(D = 08-25..11-22) is seen. Nothing below may be tuned on that panel. If CF-DECOMP's documents change the horizon,
that is a new spec, not this one.

- **Feature:** `trend7_D` = mean DE-LU day-ahead price of D-1 minus the mean of the seven daily means of D-8..D-2,
  in ct/kWh, with local Berlin days and all quarter hours (`features.build`, lag 0). Source: energy-charts `/price`,
  bzn DE-LU (SMARD, CC BY).
- **Gate-availability:** D-1's DA is published 13:01–13:37 Berlin on D-2 (Nord Pool `updatedAt`, 63 days), so it is
  known by 14:00 on D-2, 10 h before D's gate. All other inputs are older.
- **Horizon:** 7 days, fixed. The 3-day and 1-day versions (ρ −0.21, −0.12) are not tested as alternatives.
- **Model:** `score.walk_forward(P, X, form='level', window=None (expanding), min_train=28, known_lag=1, lam=0,
  standardise=True)`, champion.blend, with LAD fitted on all QH rows of the training days.
- **Comparisons:**
  - no correction, which is the bar alongside M0, because M0 across the regime switch is −0.01 on the panel;
  - M0, intercept-only, in the same harness;
  - CF-FUEL's `dgas7` alone, as the competitor (its own definition and timestamps, `lab/research/cf/fuel/features.py`);
  - `trend7 + dgas7`;
  - each one also with `fragile(X)`, every feature one day later.
- **Targets:** the deployable score on P, plus the RL-adjusted target as a diagnostic at sens 0.25 and 0.11
  (`run_panel.rl_offset`, post-gate TSO figures).
- **Subsets reported:** all scored days; without 12-03..12-06; ICON regime (D ≤ 12-02); IFS regime (D ≥ 12-04).
- **Script:** `lab/research/cf/markets/score_trend7.py`, run once on the panel that contains 08-25..11-22, in both panel modes, with live_like reported first as the headline and strict as the robustness check (coordinator, 12-24; `--mode`). This is a reporting change, not a change to the test.
- **Success:**
  - The deployable gain vs no correction **and** vs M0 has a 90 % block-bootstrap interval above 0, on all scored days
    and without the outlier days.
  - The point estimate stays positive under `fragile`.
  - The sign agrees in the ICON and IFS regimes.
  - Below that, the result is reported as null. If `dgas7` scores the same or better, the trend adds nothing over gas.
- **Expected size if true:** about +0.06 (CF-DECOMP's partial-information curve at ρ 0.4), which is below the
  ρ ≥ 0.5 bar. Even a pass is a candidate for a forward spec only and not a deployable result.
- **Amendment 1 (2026-12-23; authoritative timestamp = lab main merge 84a57c1; still before the long panel; the coordinator's slow-baseline rule,
  DECOMP.md §4, lab 0d9d1d7):**
  - Every set is also scored with `score.compare(P, X, baselines=('t', 'regime'), regime=1 − icon_share_DE)`.
  - The headline becomes `gain_nested_t` and `gain_nested_regime` (X + B against B alone, same scored days). The regime
    comparison is read without 12-03..12-06.
  - The success rule adds: the nested gain over **both** t and regime has a 90 % interval above 0. trend7 is itself a
    trend proxy, so a gain that only beats M0 counts as null.
  - The scorer's constant-feature fix (slope 0) is in the harness used.
- **Decision on the span (2026-12-24, written before any run on a panel longer than 30 days):** CF-MARKETS-001 is
  scored once, on the full span including the API days (D = 08-25..12-22, or as far as the panel then reaches). It is
  not run on the interim 89-day strict span (09-25..12-22). The registered span is 08-25..11-22, so a run on 89 days
  followed by a second run on the full span would be two looks at one test.
  - To keep the test clean I also defer every other market-feature run on panels longer than 30 days until
    CF-MARKETS-001 has run. `dlvl` and `move` are correlated with the trend, so scoring them first would be a partial
    look at it.
  - The order on the full span: (1) score_trend7.py with live_like (if it covers the span) and strict; (2) the
    exploratory market table with nested t / regime baselines; (3) the window-shape test.
- **Smoke test:** run on the 30-day panel, where it scores 1–2 days at min_train 28. That only checks that the code
  runs. The numbers were not read beyond the day counts.

## Result CF-MARKETS-001 (one run, 2026-12-24 ~12:20–13:05 UTC; lab 0f366d8, data 53802f1): **null**

The test was run once as registered and amended: live_like (D = 09-25..12-22, 89 days) and strict (08-25..12-22,
120 days), min_train 28, expanding window, champion.blend. Positive means better, and intervals are 90 % 7-day block
bootstrap.

The run was split into restartable chunks (`--part`, `--targets`, `--nested-subsets`, `--sets`) to respect the
20-minute rule. The computation is deterministic, so this is still one run. The nested comparisons for the RL-adjusted
diagnostic targets were stopped unfinished for time. The success rule is defined on the deployable score, and the
flat diagnostic table is complete.

**Headline, deployable, without 12-03..12-06, trend7 at lag 0 (lag+1d in brackets):**

| | live_like (57 days) | strict |
|---|---|---|
| vs no correction | −0.020 [−0.048, +0.006] (−0.041) | −0.019 [−0.047, +0.008] (−0.025), 88 days |
| vs M0 | −0.016 [−0.027, −0.005] (−0.038) | −0.009 [−0.023, +0.004] (−0.017), 88 days |
| nested over t | −0.020 [−0.040, −0.004] (−0.034) | −0.008 [−0.022, +0.005] (−0.024), 57 days |
| nested over regime | −0.008 [−0.019, +0.003] (−0.009) | −0.016 [−0.032, −0.004] (−0.017), 57 days |

The strict nested comparisons cover 57 days rather than 88 because `score.compare` uses the days common to all of its
baselines.

On all scored days the picture is the same: live_like 61 days, trend7 vs none −0.021 and vs M0 −0.012; strict 92
days, −0.024 and −0.011.

By regime:
- ICON: vs M0 −0.013 (live_like, 41 days) and −0.014 (strict, 72 days).
- IFS (19 days): −0.011 and −0.002.

The sign agrees in both regimes, and in both it is negative.

The competitor `dgas7` (CF-FUEL) scores, without the outlier days:
- live_like: +0.024 [−0.005, +0.050] vs none, +0.027 vs M0, nested over t −0.004, nested over regime −0.002;
- strict: +0.016 vs none, +0.026 vs M0, nested over t +0.017, nested over regime −0.005.

Its only interval above 0 is vs M0 in the IFS regime (+0.07 to +0.11 on 19 days), and that does not survive the
nested baselines. `trend7 + dgas7` is no better than `dgas7` alone. All three diagnostic targets agree: on the
RL-adjusted target at 0.25 and 0.11, trend7 vs M0 lies between −0.019 and −0.011 in every subset.

**Verdict under the registered rule:** null. Not one criterion is met, and the point estimates are negative against
every comparator in both modes. The post-hoc correlation of −0.44 on 26 days does not carry over to 89–120 days.
CF-DECOMP's lead is closed. The 7-day trend goes on the abandon list. `dgas7` is CF-FUEL's to report, and here it does
not beat the slow baselines either.

## Long panel, exploratory (after CF-MARKETS-001; not pre-registered)

The runs are `score_markets_nested.py` and `score_shape.py`, on the deployable score without 12-03..12-06, with
min_train 28 and an expanding window. Positive means better, and intervals are 90 % block bootstrap.

Level features, `score.compare` increments at lag 0 (lag+1d in brackets):

| feature | live_like vs M0 | nested t | nested regime | strict vs M0 | nested t | nested regime |
|---|---|---|---|---|---|---|
| move | −0.017 (−0.011) | −0.018 (−0.008) | −0.010 (−0.004) | −0.017 (−0.007) | −0.016 (−0.011) | −0.022 (−0.002) |
| lvl1 | −0.019 (−0.024) | −0.028 (−0.046) | −0.014 (−0.013) | −0.006 (−0.012) | −0.006 (−0.037) | −0.013 (−0.018) |
| dlvl | −0.007 (−0.013) | −0.007 (−0.008) | −0.003 (−0.004) | +0.004 (−0.011) | −0.002 (−0.008) | +0.001 (−0.013) |
| nordic | −0.010 (−0.020) | −0.020 (−0.036) | −0.013 (−0.019) | −0.003 (−0.001) | −0.009 (−0.019) | −0.013 (−0.022) |
| wd_change | −0.011 (−0.006) | −0.012 (−0.004) | −0.005 (−0.003) | −0.007 (−0.005) | −0.007 (−0.004) | −0.013 (−0.005) |

The largest is dlvl in strict at +0.004 [−0.011, +0.020], and it turns negative one day later. Neighbour spreads were
not rerun because they are on the abandon list.

Shape (`form='window'`):
- **Feature:** `shp_w` = (DA_{D-1,w} − mean DA_{D-1}) − (F_{D,w} − mean F_D) for the five windows of A, with one LAD
  per window on all five.
- **Against no correction:** live_like −0.074 [−0.132, −0.016], strict −0.079 [−0.118, −0.040].
- **Against the window-form M0 (a rolling shape bias):** −0.065 and −0.064, with the same signs one day later.
- **Overfitting check:** five regressors per window overfit, so I checked the signal itself as an in-sample upper
  bound. The Spearman correlation of `shp_w` with the window shape error β_{d,w} (window median error minus the daily
  median) is −0.24 / +0.02 / +0.04 / −0.35 / −0.07 (live_like, 85 days) and −0.20 / +0.10 / −0.04 / −0.23 / −0.10
  (strict, 116 days), for 00-06 / 06-10 / 10-16 / 16-21 / 21-24.
- **Reading:** the sign means the actual shape leans towards yesterday's cleared shape where our forecast departs from
  it, but no window reaches the ρ ≥ 0.5 bar. A restricted own-window model for 16-21 is not worth a spec, at about
  +0.02 of that window's share by CF-DECOMP's curve.

## Results to abandon

- Continuous intraday as a D-1 revision signal. It is not gate-available from public aggregates.
- D-1 level, its change, the forecast's move from it, the Nordic level and the day-type change as level corrections:
  null on the long panel against M0, t and regime, in both panel modes.
- The D-1 cleared shape against the forecast shape: below the bar (max |ρ| 0.35).
- CF-MARKETS-001, the 7-day DE price trend: null on the registered test in both panel modes (above).
- Neighbour spread levels and spread changes as level predictors. They are worse than M0 on every subset and target
  tried, and with four regressors they overfit at this sample size. I won't retest them on the longer span except as
  a single summary spread, if at all.

## What is left open

- IDA1/IDA2 prices for D-1, the market's own post-DA revision, cleared at 15:00 and 22:00 CET on D-2, before the
  gate. They need an ENTSO-E key with the proxy injecting it for web-api.tp.entsoe.eu; that is the owner's decision,
  already with the coordinator. Given everything above, the prior is low. An IDA−DA spread for D-1 measures a revision
  of D-1, and the blend's D-1 error itself does not predict D's level beyond the slow baselines (CF-DECOMP §8).
