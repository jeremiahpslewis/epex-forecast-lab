# CF-REVISIONS: forecast revisions and shared inputs as sources of the common level error (2026-12-23)

Session 5 of the common-factor study. Code: `lab/research/cf/revisions/`. Prices and errors were used in scratch only.
This file holds aggregates over days, residual-load figures in GW, and input statistics. Every result below is
**preliminary**: it comes either from the live days 2026-12-10 to 12-24 (14 scored days, with 12-20 missing because
the champion did not run) or from a November input test. Nothing here is a frozen spec, and none of it has been scored
with CF-DECOMP's walk-forward code yet.

## 1. What is gate-available in this area, and how that is known

| input | gate-available for D? | evidence |
|---|---|---|
| TSO day-ahead load / wind / solar **for D** | **no** | published on the morning of D-1 (RUNBOOK; the harness refuses the `published` variants at the midnight gate). Used here only as an oracle. |
| TSO day-ahead figures for D-1 | usually | published on D-2; `docs/live/tso_pubtime.csv` (probes) shows late days such as 12-09 and 12-11. Labelled per day. |
| members' own RL forecast for D-1 (from D-1's issued file) | yes | issued before D-2 00:00 Berlin (file header `issued`). |
| Open-Meteo S3 runs, per run | yes, per `meta.json` `created_at` | real publication time on the bucket. Retention: `ecmwf_ifs025` from 2026-09-20, `ecmwf_ifs_europe_ensemble` from 2026-10-31 (00Z and 06Z only), DWD ICON only to 2026-11-30 (§2). |
| grid previous-runs d1/d2/d3 histories (`grid_d2`, `grid_prev_hist`) | approximately | previous-runs API semantics (run issued k days before the valid time), with no publication timestamp. A conservative lag is needed. |

## 2. Input-regime finding: since about 2026-12-02 every live member has run on IFS weather only

The S3 bucket has received no DWD ICON run since 2026-11-30. The evidence:

- `data/dwd_icon_d2/static/meta.json`: last run initialised 2026-11-30 15:00 UTC, `data_end_time` 2026-12-02 16:00.
- `dwd_icon_eu` ends 12-05 13:00 and `dwd_icon` ends 12-08 01:00.
- No `data_run/dwd_icon*/2026/12/` exists.
- Every December input log shows it. `docs/live/<D>.md` lists "dwd_icon_d2: 2026-11-30T15:00". For D = 12-22, `fetch.weather.<store>.s3_models` in the input log has `dwd_*` null in every store, so the values came from `data/ecmwf_ifs025` only.

The live grid and zone weather of every member is therefore ECMWF IFS 0.25. Its time steps are 3-hourly, and the 120 m and 80 m wind are
derived from the 100 m wind by a 1/7 power law (`lab/inputs/s3_weather.py:375`). The training history (the S3 rebuild up to 11-30) is
ICON-first. The matched shadows' S3 grid previous-runs file uses the same blend order and has been IFS-only since 12-01.

**Substitution test** (`rl_substitution.py`; mathematically a clean A/B, since only the weather model differs). The
champion's residual-load boosters were trained as in `predictor/model/residualload.py` on the archived grid store from
2025-09-01 to 2026-11-09. They were then fed the same valid hours (11-10 to 11-30, 21 days) from S3 vintage k = 2 (the
lead D has at the midnight gate), once from the ICON blend and once from IFS only:

| daily mean, GW (21 days) | ICON input | IFS input | IFS − ICON |
|---|---|---|---|
| wind forecast | 21.95 | 19.08 | **−2.87** [−3.48, −2.26] (lower on 17 of 21 days) |
| load forecast | | | +0.10 |
| solar forecast | | | +0.16 |
| residual load | | | **+2.81** [+2.17, +3.43] |

Intervals: 7-day block bootstrap over the 21 days. TSO wind on those days averaged 20.95 GW. On the input side, IFS onshore 120 m wind is 5.5 % below ICON, and the boosters'
cubic `wind_power` feature is 15 % lower. Offshore is unchanged. This reconstruction's absolute RL level is not the
champion's: it shows an RL bias of −3.0 GW with ICON, against −1.4 GW in the 27-day Sep–Nov midnight backtest of
`BIAS_DIAG_2026-12.md`. So only the difference column should be read.

**What the live record shows.** The champion's wind bias averaged −1.07 GW on the 11 December days with IFS inputs,
against +0.54 GW in the Sep–Nov ICON backtest. Its trees' RL bias averaged +2.3 GW (load +1.65, wind −0.73). The gate
change (12-08) and the holiday load calendar are confounded with the weather change, so the live record alone does not
separate them.

## 3. Does residual-load error explain the common daily level? (live days, preliminary)

The blend's daily level error alpha_d is the median of the QH errors. On the 14 live days:

- alpha_d was positive on 12 days, with a mean of +1.58 ct/kWh.
- Removing it would cut the blend's MAE from 2.07 to 1.33 (the oracle, 0.74).
- The members' alphas correlate 0.77–0.99 with the blend's, and upstream's only 0.30.
- **Across days, alpha_d is unrelated to the champion's same-day RL error.** The correlation is 0.05, and LAD gives a slope of 0.17 ct/kWh per GW with an intercept of 1.28. That is so although the RL error is an oracle quantity, not available at the gate.
- The lagged (gate-available) RL error of D-1 shows no useful relation either (n = 12).

So in this sample the shared level error is mostly a persistent December offset, not day-to-day variation that RL or
revision information could track. This agrees with DAILY's split of 12-21: most of the trees' miss remained with the
correct residual load. One caveat: the price models also read IFS-sourced zone weather of DE and its neighbours. A
"price-mapping" residual measured with only load, wind and solar corrected can therefore still contain the weather
substitution (§4 shows that channel is small: about 7 % of the effect).

For scale only (CF-DECOMP's and CF-MARKETS's territory, post hoc, 11 days): subtracting the trailing 7-day median of the
blend's own alpha would have lowered blend MAE by **0.53 [0.33, 0.73]** ct/kWh (7-day block bootstrap). That uses only
prices through D-1, which cleared on D-2. It works because the December offset persists. In Sep–Nov the bias had no
consistent sign (anatomy.md: −0.3), so this is regime-dependent and must be frozen and scored forward before it counts.

## 4. Full-harness A/B: the champion at the midnight gate with ICON-first vs IFS-only weather (2026-12-23)

This was run at the coordinator's request, in scratch only. Scripts: `s3_arm.py` builds the vintages and `ab_summary.py` summarises the arms. The runs use the
37978d1 harness (`faithful_bt.py --gate midnight --rl-variant base`, strict vintage, 6 h latency) on D = 2026-11-17 to
11-23, 7 days. Every arm takes its forecast-window weather from S3 `data_run` vintages (k = 1..3), so the source path is
the same in each:

- **ICON-first**: the reader's blend, icon_d2 > icon_eu > icon > ifs, for every store.
- **IFS-only**: every store (`--vintage-extra`, `FAITHFUL_VINTAGE_EXTRA_ONLY=1`).
- **Grid-only**: ICON zone stores with an IFS 58-point grid.

The training history, the ICON-first archive, is the same in all arms, which is the live situation. No day failed, and no weather cell was missing or
fell back.

IFS-only minus ICON-first. Intervals are a bootstrap over days, resampled iid because 7 days is a single 7-day block.

| | level shift (mean forecast change) | MAE ICON → IFS | ΔMAE | median bias ICON → IFS |
|---|---|---|---|---|
| trees' residual load, GW | **+2.88** [+0.28, +5.35] | | | −1.75 → +1.13 |
| of which wind, GW | −2.96 [−5.49, −0.34] | | | |
| trees, ct/kWh | **+1.12** [+0.19, +2.01] | 1.323 → 1.721 | +0.40 [−0.02, +0.93] | +0.07 → +1.09 |
| Timestral | +0.48 [−0.42, +1.29] | 1.645 → 1.738 | +0.09 [−0.45, +0.58] | +0.49 → +0.82 |
| market route | +0.52 [−0.40, +1.42] | 1.524 → 1.451 | −0.07 [−0.43, +0.30] | +0.00 → +0.41 |
| **blend** | **+0.71** [−0.25, +1.49] | 1.374 → 1.497 | +0.12 [−0.38, +0.64] | +0.21 → +0.74 |

The other two RL components move little: load +0.09 GW and solar +0.17 GW.

By day, as (RL shift in GW, blend level shift in ct/kWh):

| day | RL | blend level |
|---|---|---|
| 11-17 | +7.3 | +2.48 |
| 11-18 | +4.8 | +1.39 |
| 11-19 | −2.8 | −1.53 |
| 11-20 | +1.6 | +0.43 |
| 11-21 | +0.4 | +0.43 |
| 11-22 | +1.7 | +0.23 |
| 11-23 | +7.1 | +1.54 |

The shift is largest on windy days. The blend moves about 0.25 ct/kWh per GW of RL, and the trees about 0.39.

**The grid-only arm reproduces about 93 % of the effect**: blend +0.66 [−0.23, +1.48], trees +1.01. So the effect runs
through the residual-load boosters' grid weather. The price models' zone weather contributes little, which fits the zone
inputs: 80 m wind means differ by less than 1 km/h in DE, BE and DK1.

**Size relative to December (superseded by §4b).** On November days alone, the artefact looked like 40–50 % of
December's +1.58 blend alpha. The December reruns below put it at about 20 %.

## 4b. December reruns: native ICON-EU vs IFS-only (2026-12-23)

**Reader.** The native ICON-EU reader `native_s3.py` is research-only; `lab/inputs` is unchanged. It assigns each point
its nearest native cell: up to 5.4 km on the grid and 4 km in the zones. It takes model-level u/v wind at 80 and 120 m,
and radiation, t2, pmsl and rh from `dwd_icon_eu_native`. Everything else, including run choice by `created_at`, is
`s3_weather.py`'s.

**Validation against regular-grid ICON** at k = 2 on 11-10 to 11-30 (21 days, 480 hours; the full 10-03 to 11-30 range
was not read, because of the cost):

| variable | bias, native − regular | MAE | correlation |
|---|---|---|---|
| grid 120 m wind | +0.38 km/h | 1.67 | 0.975 |
| shortwave | −0.25 W/m² | | 0.986 |
| t2 | +0.02 K | | 0.994 |

Through the same RL boosters, native minus regular ICON gives wind +0.67 GW [+0.57, +0.77] and RL −0.64 GW
[−0.72, −0.54]. For comparison, IFS minus regular ICON gives RL +2.81. So native ICON-EU closes about 80 % of the IFS gap.

**Reruns.** The champion ran at the midnight gate on D = 12-12, 12-14, 12-18 and 12-21. All stores came from native
ICON-EU in one arm and from IFS only in the other. The store history was the same in both arms, as it was live (S3
rolling, IFS-filled after 12-02). 12-14 and 12-21 are the coordinator's pair (calm and windy); 12-12 and 12-18 were added
as windy days, because the November effect came from windy days.

IFS-only minus native ICON-EU:

| day | RL shift (GW) | blend level (ct/kWh) | blend MAE native → IFS | blend median bias native → IFS |
|---|---|---|---|---|
| 12-12 | +3.06 | +0.43 | 1.39 → 1.74 | +0.82 → +1.69 |
| 12-14 | +0.79 | −0.56 | 3.07 → 2.50 | +2.63 → +2.04 |
| 12-18 | +6.03 | +1.39 | 1.55 → 0.91 | −1.08 → +0.87 |
| 12-21 | +1.08 | −0.01 | 3.70 → 3.69 | +2.94 → +2.59 |
| mean | **+2.74** | **+0.31** | 2.43 → 2.21 | +1.33 → +1.80 |

Level shifts by member, 4-day means: trees +0.50, Timestral +0.13, market +0.31. On 12-21 the trees' bias is +6.0 with
native ICON and +4.5 with IFS, so the weather does not explain that day. The RL bias against the TSO figures averages
−1.35 GW with native ICON and +1.39 GW with IFS. Neither input is right in level, because the boosters are trained on
short-lead archive weather and served 2-day forecasts.

**Errors against the TSO day-ahead figures** (GW, mean over the days; the question CF-DECOMP's two frames turn on):

| arm | wind | load | solar | RL (trees) |
|---|---|---|---|---|
| Nov, ICON-first (7 days) | +1.37 | −0.51 | −0.14 | −1.75 |
| Nov, IFS-only | −1.59 | −0.42 | +0.04 | +1.13 |
| Dec, native ICON-EU (4 days) | **+2.69** | +1.49 | +0.14 | −1.35 |
| Dec, IFS-only | **−0.06** | +1.56 | +0.22 | +1.39 |

By day, the native-ICON wind error is +2.55, +2.79, +2.37 and +3.06 GW on 12-12, 12-14, 12-18 and 12-21. So in December
ICON over-forecast the wind against the TSO figure by about 2.7 GW, about 0.7 GW of which is native ICON-EU being windier
than the regular-grid ICON (validation above). IFS wind was about unbiased. The premise of frame B, that ICON
over-forecast December wind by about 2 GW, holds for RL.

The price response is smaller than November's, though. The blend level moves +0.31 for +2.74 GW (about 0.11 ct/kWh per
GW), against +0.71 for +2.88 GW in November (0.25). In price terms the IFS share of December's alpha is therefore about
0.3, which is close to CF-DECOMP's frame A. Against the truth, IFS is the better wind input in December. The mismatch
sits in the boosters, which were trained on ICON-first short-lead history, not in IFS being a worse forecast.

**What holds and what does not** (7 November days and 4 December days, all tentative):

- The substitution's effect on residual load is robust: +2.9 GW in November, +2.7 GW in December.
- Its effect on the price level is modest and variable: blend +0.71 in November, +0.31 in December.
- Its effect on MAE is not established: November +0.12 [−0.38, +0.64]; December −0.22 over 4 days, which favours IFS.
- December's blend bias stays at about +1.3 with ICON inputs. The weather artefact therefore accounts for roughly 0.3
  of the live +1.58 (about 20 %), not the 40–50 % the November days suggested.
- The rest of the December offset sits in the price mapping (trees and Timestral) and in the holiday load error. That
  agrees with §3 and with DAILY's 12-21 split.
- So the trailing own-bias correction B0 does **not** work in December mainly by compensating the weather artefact.
  Its December gain is a regime level that this area's inputs do not explain.

## 4c. 30-day check on the CF-PANEL strict panel (2026-12-23, live forecasts, not a backtest)

Champion as issued, D = 11-23..12-22; the panel manifest gives the DE ICON share as 1.00 through 12-02, 0.75 on 12-03
and 0 from 12-04. Errors are forecast minus TSO outturn, daily means in GW; alpha is the daily median blend error in
ct/kWh. Intervals are an iid day bootstrap (the regimes are too short for 7-day blocks to mean much). Script:
`lab/research/cf/revisions/panel_regimes.py`.

| regime | n | wind | load | solar | RL | blend alpha | blend MAE |
|---|---|---|---|---|---|---|---|
| ICON 11-23..12-02 | 10 | +2.32 [+0.87, +4.23] | −0.63 [−1.16, −0.11] | −0.01 | −2.94 [−4.52, −1.67] | −1.08 [−2.23, +0.07] | 2.04 |
| IFS 12-04..12-22 | 19 | −0.65 [−1.57, +0.30] | +0.34 [−0.40, +1.10] | +0.23 | +0.77 [−0.36, +1.97] | +1.36 [+0.91, +1.87] | 2.31 |
| IFS 12-07..12-22 (without 12-03..12-06) | 16 | −0.90 [−1.97, +0.24] | +0.55 [−0.35, +1.38] | +0.18 | +1.27 [+0.06, +2.48] | +1.32 [+0.83, +1.81] | 2.18 |
| IFS 12-07..12-13 (before the holiday weeks) | 7 | −1.34 [−2.52, −0.23] | −0.98 [−1.88, −0.23] | +0.23 | +0.12 [−0.80, +1.22] | +0.96 [+0.25, +1.77] | 2.13 |
| IFS 12-14..12-22 | 9 | −0.56 [−2.11, +1.23] | +1.74 [+1.00, +2.38] | +0.13 | +2.17 [+0.27, +3.90] | +1.59 [+1.01, +2.17] | 2.22 |

The ICON regime contains no outlier day, so its row is the same with and without 12-03..12-06 (12-03, with alpha
−22, belongs to neither regime). IFS (without outliers) minus ICON: wind −3.22 [−5.35, −1.36], load +1.18 [+0.19, +2.15],
RL +4.21 [+2.40, +6.23], alpha +2.39 [+1.19, +3.64].

Reading:
- The wind shift between regimes (−3.2 GW) matches the controlled substitution (−2.9 GW, §2) and the A/B arms (§4, §4b).
  The four-day result is therefore confirmed on the component it was about.
- The RL shift is larger (+4.2 GW) because load error also moves by +1.2 GW, almost all of it in the holiday weeks.
  Load is not weather-model driven to first order, so about 1 GW of the RL shift is season, not IFS.
- The live ICON regime was itself biased: RL −2.9 GW, from wind +2.3 GW. Under IFS the wind bias is −0.9 and in the
  pre-holiday week RL is +0.1. In absolute terms the IFS regime is no worse for wind than the ICON regime it replaced.
  That weakens the train/serve argument for (b): the "consistent" regime was not unbiased in this window either.
- The alpha difference (+2.4 ct/kWh) cannot be attributed to the weather switch from this panel. The A/B work, which
  holds everything else fixed, puts the IFS share at about 0.3–0.7. The remainder coincides with season, the holiday
  load error and the price-mapping level found in §3 and §4b.
- Within each regime, daily alpha correlates positively with daily RL error (0.53 ICON, 0.42 IFS, n = 10 and 16), the
  expected sign. This is stronger than the 0.05 found on 14 days in §3; with these sample sizes neither is a firm figure.

The deployable score in this area remains P; the RL-adjusted targets at sensitivity 0.25 and 0.11 were not used here.

## 4d. 89-day strict panel, 09-25..12-22 (2026-12-24, backtest replay, strict vintages)

Data main e1530cc, loader at lab b144f51. There are 69 ICON days (DE ICON share 1), 19 IFS days and 12-03 (mixed,
outlier). Intervals are an iid day bootstrap. Scripts: `lab/research/cf/revisions/panel_regimes89.py`, plus a paired
MAE difference computed inline from the same panel.

Champion, forecast minus TSO, GW (base booster set):

| window | n | wind | load | RL (trees) | alpha ct/kWh | MAE |
|---|---|---|---|---|---|---|
| ICON 09-25..10-31 | 37 | +0.89 [+0.06, +1.74] | +0.00 | −1.09 [−2.01, −0.09] | −0.44 | 1.80 |
| ICON 11-01..12-02 | 32 | +1.02 [+0.22, +1.90] | −0.62 | −1.73 [−2.48, −0.99] | −0.60 | 2.00 |
| ICON all | 69 | +0.95 [+0.37, +1.58] | −0.29 | −1.39 [−1.99, −0.77] | −0.51 | 1.90 |
| IFS without 12-03..12-06 | 16 | −0.90 [−1.94, +0.22] | +0.55 | +1.27 [+0.06, +2.51] | +1.32 | 2.18 |
| IFS all | 19 | −0.65 | +0.34 | +0.77 | +1.36 | 2.31 |

- **Wind bias by regime:** on the long baseline, ICON-regime wind bias is +0.95 GW, smaller than the +2.3 GW in the
  10-day window of §4c and stable across the two halves. The regime shift in wind is therefore about −1.85 GW on the
  panel, below the controlled −2.9 GW (§2, §4).
- **Bias magnitude:** the two regimes have roughly equal and opposite bias, and their mean absolute daily wind error
  is about equal (1.87 vs 1.99 GW). The ICON-trained boosters running on IFS are no worse for wind in absolute terms
  than on ICON. That is what §4c suggested, and it now holds on 69 days.
- **Price level:** alpha moves from −0.5 to +1.3. As in §4c, season and holiday load are confounded with the switch.

**`matchedifs` loses its gain in the IFS regime.** Paired daily blend MAE differences:

| | ICON (69) | IFS (19) | IFS without 12-03..12-06 (16) |
|---|---|---|---|
| matchedifs − matched | −0.053 [−0.076, −0.030] | +0.061 [+0.006, +0.143] | +0.065 [+0.002, +0.156] |
| matchedifs − champion | −0.093 [−0.137, −0.052] | +0.047 [−0.060, +0.191] | +0.053 [−0.075, +0.224] |
| matched − champion | −0.040 [−0.085, +0.005] | −0.014 | −0.012 |

- **Gain on ICON days:** the IFS-feature gain is clear (`matchedifs` vs `matched` is a paired comparison within day,
  so the gain is net of season).
- **Reversal on IFS days:** the gain reverses, and the interval just excludes zero. A likely mechanism is that five of
  matchedifs' 15 features are ICON-minus-IFS spreads, and its "ICON side" is the store weather. In the IFS-only regime
  that side is IFS too, so the spreads collapse to about zero (or to the power-law 120 m − 100 m difference), which is
  outside anything seen in training. I have not checked this against the served feature values. Season remains a
  rival explanation, but it would have to act on the IFS features specifically.
- **Bearing on §5:** this is the first evidence that the regime costs MAE, and it costs it in the shadow rather than
  the champion. It favours (a) (serve ICON again) over (b): (b) retrains the boosters on IFS only and has no ICON
  side, while (a) restores the input `matchedifs` was designed around. Judged live in the IFS regime, `matchedifs`
  is being evaluated on a degenerate input.

## 4e. Are matchedifs' spread features degenerate in the IFS-only regime? (2026-12-24)

**Mechanism, from the code.** `faithful_bt.ifs_features` computes the spreads as store 120 m wind minus IFS 100 m wind.
In the IFS-only regime, `s3_weather.stored_vars` builds the store's 120 m wind as IFS 100 m × 1.2^(1/7). The served
spread is therefore 0.0264 × IFS w100 at every point: positive, about 0.3–1.0 km/h, and identical in signed and
absolute form. This holds for panel and live alike, because both read the same store. The live npz files are not in
this session's scratch, so live values were not read; the panel and the code fix them.

**Values.** These come from the A/B arms' grid vintages (`lab/research/cf/revisions/spread_check.py`), hourly, in
km/h, at lead d2 (d1 is similar):

| feature | ICON regime, Nov 15–25 (5/50/95 %) | what native ICON would give, Dec 10–23 | served in Dec (IFS-only) |
|---|---|---|---|
| spread_onshore | −2.06 / +1.99 / +9.75 | −1.18 / +3.19 / +6.39 | +0.30 / +0.64 / +0.92 |
| spread_north | −3.63 / +3.86 / +9.78 | −0.64 / +4.90 / +11.88 | about the same as onshore |
| spread_offshore | −7.52 / +1.20 / +9.88 | −6.35 / +2.49 / +11.57 | about the same as onshore |
| absdiff_onshore | +3.76 / +5.68 / +11.33 | +3.96 / +5.78 / +8.36 | +0.30 / +0.64 / +0.92 |

- `absdiff_onshore` is out of range. Every served December hour is below the ICON regime's 5th percentile (0.00
  within, 1.00 below).
- The signed spreads stay inside the range but are pinned near zero with almost no variance. A model that learned
  from a spread of median +2 to +4 km/h therefore sees "the models agree" on every hour.
- The comparison is with 11 November days, not 540-day quantiles. The IFS features are NaN on about 88 % of training
  rows, since the IFS archive starts around 08-29, so the populated training rows are the ICON-regime autumn this
  window represents.

**Day by day.** The matchedifs − matched MAE gap does not track the size of the lost spread: the correlation with the
lost `absdiff_onshore` is −0.27 over 13 days. The 19 IFS days give:
- mean +0.061 [+0.004, +0.138] and median +0.015;
- without 12-21 (+0.646): +0.028 [−0.004, +0.063];
- also without 12-03..12-06: +0.026 [−0.006, +0.063].
On ICON days the mean is −0.053, the median −0.041, and no day exceeds +0.18. The gap is positive on 68 % of IFS days
against 26 % of ICON days.

**Verdict:**
- **Mathematical verification:** the degeneracy is exact, by construction.
- **Model correspondence:** the shadow is being judged live on an input it was not designed for.
- **Economic significance:** the reversal is consistent in sign (median, share of days), but its size rests mainly on
  one day. The robust statement is that matchedifs lost its ICON-day gain of about 0.05 and now sits near +0.02. A
  loss of about 0.06 is not robust.
- **Publication relevance:** the live record of `matchedifs` from 12-04 does not measure the I008 design and should
  be labelled as such.

## 4f. Correction to §2: the first live nights after 11-30 used stale ICON, not IFS (2026-12-25)

The S3 blend takes the first model with a value. After the regular-grid ICON datasets stopped, their rolling series
still held the 11-30 runs' forecasts up to about 12-07 (ICON 180 h, ICON-EU 120 h, ICON-D2 48 h), and those came
ahead of IFS. Rebuilding 11-30..12-26 with the old blend gives 30 % ICON. So the live nights of about 12-01..12-07
read ICON forecasts issued on 11-30, at leads of several days, rather than IFS. This fits the panel's ICON share of
0.75 on 12-03. From about 12-07 the live weather was IFS-only, as §2 says. The stopped-model guard prepared in
`ICON_RETURN.md` §2.4 removes this behaviour. The return of ICON itself is prepared and documented in
`docs/research/cf/ICON_RETURN.md`.

## 5. Fix options at source, for the owner (effort and risk)

None of the three has a demonstrated MAE gain (§4, §4b). The case for each is train/serve consistency of the
residual-load inputs, which removes a known +2.8 GW RL shift.

| option | what | effort | risks | expected effect |
|---|---|---|---|---|
| (a) serve native ICON-EU from S3 | port `native_s3.py`'s nearest-cell map into `s3_weather.py` for rolling and vintage reads (`dwd_icon_eu_native_model_level` for wind, `dwd_icon_eu_native` for the rest); optionally backfill `grid_prev_hist`'s IFS-labelled December rows with native vintages (available from 10-03) | about 1–1.5 days, plus a dry run | low to moderate: native ICON-EU is about 0.6 GW windier in RL terms than the ICON-D2-first history; its rolling series starts 2026-10-05, so the 540-day history stays regular-grid; Open-Meteo has changed its dataset layout once already | RL back to the training regime; blend level −0.3 to −0.7; MAE effect uncertain |
| (b) retrain the RL boosters on IFS (train and serve on the same model) | the S3 rolling IFS series reaches back to 2024-01, so a 540-day IFS-only grid store can be built (`bootstrap_stores.py --parts weather-s3` with an IFS-only blend); run it as a new shadow or champion variant | about 1 day, plus backtest re-qualification; tier 2, because the champion is frozen | moderate: IFS's 3-hourly steps are weaker for solar; 120 m wind comes from 100 m by a power law; training is still short-lead history served with 2-day forecasts, as now | `ICON_IFS.md` arm C: IFS-trained boosters about as good as ICON-trained ones at this lead; removes the mismatch for as long as IFS is published |
| (c) DWD opendata directly | GRIB2 on the icosahedral grid under the new `/weather/nwp/v1/m/<model>/p/<VAR>/` tree; eccodes; many per-step files each night | 3–5 days | high: paths already moved once; nightly bandwidth and time budget; a new host dependency | as (a), but independent of Open-Meteo |

**Recommendation: (b) as a shadow.** Draft spec: `docs/research/cf/specs/CF-REVISIONS-001-draft.md`. It is the durable option and depends on nothing that has already broken.
**The strongest argument against it:** the measured MAE effect of the mismatch is close to zero, so this is
housekeeping with low priority for MAE. The December level error is mostly elsewhere.

The Open-Meteo HTTP API was checked once, at 2026-12-24 01:41 UTC, with a single `/v1/forecast` request for Berlin
(52.5, 13.4), 100 m and 120 m wind, models icon_d2, icon_eu and ecmwf_ifs025, over 3 days. It answered HTTP 200 (the
per-minute rate-limit headers showed about 598 of 600 remaining). ICON-D2 returned 49 hourly values,
24-12 00:00..26-12 00:00, which fits a 00Z run of 12-24; ICON-EU and IFS returned all 72 hours. The ICON values differ
from IFS (120 m at +0/+24/+48 h: D2 34.0/20.7/18.4, EU 36.0/26.7/21.1, IFS 34.3/24.0/17.8 km/h), so the API is serving
current ICON rather than a fallback. Only the S3 regular-grid datasets stopped at 11-30; the API still has ICON.
This adds a fourth option: read ICON from the HTTP API in the live reader. The single request does not show whether the
API's daily quota, which ran out on 12-23, would cover nightly serving for every point, or whether it gives matching
vintages for training. I have not costed that option, and the recommendation in this section is unchanged. opendata.dwd.de is
reachable; `/weather/nwp/icon-d2/grib/` returns 404, and the models now sit under `/weather/nwp/v1/m/`.

## 6. Status, reported separately

- **Mathematical verification:**
  - The A/B designs are clean: same code, training and days, with only the forecast-window weather source changed.
  - The native reader is validated against regular-grid ICON over 21 days.
  - Not yet run: CF-DECOMP's scoring code. No predictor from this area reached the point of being scored.
- **Correspondence with the intended model:**
  - Close for the reruns: the frozen champion's harness at the midnight gate.
  - The December store history after 12-02 is S3 rolling, which is IFS-filled, as it was live.
- **Economic significance:**
  - RL shift +2.7 to +2.9 GW.
  - Blend level shift +0.3 to +0.7 ct/kWh.
  - MAE effect indistinguishable from zero in 11 days.
  - For comparison, the whole-day level oracle is about 0.75, and B0 gives +0.44 on the live days.
- **Publication relevance:** low. The finding is operational: a silent change of weather source, sized and shown to be a
  minor part of the common level error.

## 7. Results to abandon or not pursue

- "Members' RL forecast vs the TSO figures for D" as a predictor: not gate-available (§1).
- The lagged RL error of D-1 as a predictor of alpha: no relation on the live days (§3).
- "The IFS artefact explains 40–50 % of the December offset" (commit 14a20d1, §4): superseded by §4b. Read it as about
  20 %, with no demonstrated MAE effect.
- Weather revisions and ensemble spread as predictors of alpha: deprioritised. The same-day oracle RL error has about
  zero cross-day relation to alpha (§3), and the weather source itself moves the blend level by only +0.3 to +0.7.
  Revisit them on CF-PANEL's live-like panel only if CF-DECOMP's staleness report shows alpha moving with weather.
