# CF-REVISIONS: forecast revisions and shared inputs as sources of the common level error (interim, 2026-12-23)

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
substitution (§5).

For scale only (CF-DECOMP's and CF-MARKETS's territory, post hoc, 11 days): subtracting the trailing 7-day median of the
blend's own alpha would have lowered blend MAE by **0.53 [0.33, 0.73]** ct/kWh (7-day block bootstrap). That uses only
prices through D-1, which cleared on D-2. It works because the December offset persists. In Sep–Nov the bias had no
consistent sign (anatomy.md: −0.3), so this is regime-dependent and must be frozen and scored forward before it counts.

## 4. Status, reported separately

- **Mathematical verification:**
  - The substitution delta is a direct A/B on identical boosters.
  - The live aggregates are recomputed from issued files and energy-charts prices.
  - Not yet run: CF-DECOMP's scoring code.
- **Correspondence with the intended model:** partial. The reconstruction trains on 15 months, not the champion's 540 days, and it does not use the harness, so the absolute RL level differs (§2).
- **Economic significance:**
  - If the trees respond to RL at about 0.9 ct/kWh per GW and the blend at about 0.5 (the 12-21 split), a +2.8 GW RL shift is roughly +1.4 ct/kWh at the blend. That is the size of the December offset.
  - This is an inference, not a measurement.
- **Publication relevance:** low. "A model fed a different NWP model than it was trained on is biased" is known. The value is operational: it is a candidate cause of the largest common component, and it can be fixed at source.

## 5. Next steps proposed

1. **Full-harness A/B** (needs the harness and stores): the champion at the midnight gate on about 6–8 November backtest days, with every weather store from IFS only versus ICON-first, everything else equal. It measures the price-level shift directly, including the zone-weather channel.
   - Decision it informs: whether the December alpha is mostly an input artefact, to be fixed at source (retrain on IFS history, which S3 holds from 08-28, or restore an ICON source). That is a tier-2 decision for the owner.
   - Failure: a level shift below 0.2 ct/kWh.
2. Weather revisions and ensemble spread (the original candidates of this area): deprioritised, because the cross-day relation of alpha to the oracle RL error is already about zero on the live days. Revisit them on CF-PANEL's backtest, where the level error varies more.

## Abandoned or not pursued

- "Members' RL forecast vs the TSO figures for D" as a predictor: not gate-available (§1).
