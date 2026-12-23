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

**Size relative to December.** The live blend alpha averaged +1.58 on 12-10 to 12-24, so the IFS artefact plausibly
accounts for roughly 40–50 % of it. The holiday load error (+1.65 GW of RL on average, at about 0.25 ct/kWh per GW about
+0.4) is a second, separate input-side part, which leaves about +0.4–0.5 unexplained. As a crude, post hoc illustration
that assumes the November shift transfers, subtracting a constant 0.71 from the live blend lowers its 14-day MAE from 2.07 to 1.67.
It follows that the trailing own-bias correction B0 works in December largely because it compensates this artefact,
which fits its being flat in Sep–Nov.

## 5. What a fix at source would need (feasibility only; `lab/inputs` unchanged)

- **Open-Meteo HTTP API**: could not be checked on 12-23, because the quota was spent (HTTP 429, remaining 0). To be checked after
  01:30 UTC, outside CF-PANEL's window.
- **opendata.dwd.de** is reachable. DWD has reorganised its tree: `/weather/nwp/icon-d2/grib/` answers 404, and the models
  are under `/weather/nwp/v1/m/<model>/p/<VAR>/` (aicon, icon, icon-d2, icon-d2-ruc, icon-eu and the eps variants). This
  is the likely reason the regular-grid Open-Meteo datasets stopped.
- **Native-grid ICON on S3 is current.** `dwd_icon_d2_native`, `dwd_icon_eu_native` and their `*_model_level` sets
  have `data_run` from 2026-10-03. The model-level sets carry u/v wind at 80, 120 and 180 m, the app's heights. The plain native sets carry
  direct and diffuse radiation, temperature_2m, pressure_msl and relative_humidity_2m. ICON-D2 runs have 49 hourly steps and cannot cover all of D at the midnight gate,
  so the source for D would be ICON-EU (long runs at 00/06/12/18Z; the 3/9/15/21Z runs have 31 steps). Using it needs a
  nearest-cell map onto the icosahedral grid (`static/coordinates.om`) and a 1-D [cell, time] reader in `s3_weather.py`,
  checked against the regular-grid ICON on the 10-03 to 11-30 overlap.
- **Retraining the boosters on IFS**: S3 holds IFS runs from 2026-08-28 (about 4 months). `ICON_IFS.md` found IFS-trained
  boosters about as good as ICON-trained ones at this lead. The 540-day window cannot be IFS throughout, though.

## 6. Status, reported separately

- **Mathematical verification:**
  - The A/B is clean: same code, training and days, with only the forecast-window weather source changed.
  - The live aggregates are recomputed from the issued files.
  - Not yet run: CF-DECOMP's scoring code.
- **Correspondence with the intended model:**
  - The A/B is close to live but not identical. Live also has IFS in the store's last few days before the gate, and its winds and season differ.
  - The earlier booster-only reconstruction (§2) used 15 months of training and is superseded by §4 for the price effect.
- **Economic significance:**
  - A blend level shift of +0.7 ct/kWh in November.
  - For comparison, about 0.054 for the best blending lever and about 0.75 for the whole-day level oracle.
- **Publication relevance:** low. That a model is biased when fed a different NWP model than it was trained on is
  known. The value is operational: it identifies and sizes an input artefact that can be fixed at source.

## 7. Next steps proposed

1. Owner decision (tier 2): how to restore a consistent weather source (§5).
2. If wanted: rerun 1–2 December days with native ICON-EU through a scratch reader, to size the artefact in December
   directly.
3. Weather revisions and ensemble spread: deprioritised, as agreed with the coordinator. Revisit them on CF-PANEL's
   live-like panel only if CF-DECOMP's staleness report shows alpha moving with weather.

## Abandoned or not pursued

- "Members' RL forecast vs the TSO figures for D" as a predictor: not gate-available (§1).
- Lagged RL error of D-1 as a predictor of alpha: no relation on the live days (§3); not pursued further.
