# CF panel: midnight-gate backtest of the member forecasts

Status: **in progress** (CF-PANEL, 2026-12-23). This note is updated as tranches land. Code and operator steps:
`lab/research/cf/panel/README.md`. The loader for users: `lab/research/cf/panel/load_panel.py`.

## What the panel is

One forecast per member, delivery day D and local quarter hour, made as the deployed configuration would have made it
at the midnight gate (D-1 00:00 Europe/Berlin), by `lab/harness/faithful_bt.py --gate midnight` (and
`lab/upstream/upstream_bt.py` for upstream). Prices, TSO figures and gas are cut at D-1 23:45 local; every model is
retrained on [cutoff − 540 d, cutoff] (upstream: 180 d); weather before the gate is the persisted archive, weather from
the gate to D+2 is replaced by previous-runs vintages under the harness's strict rule (a run initialised 24 h · k before
the valid time is used only if it was out by gate − 6 h).

| member | what | columns |
|---|---|---|
| champion | 37978d1, rl base: the frozen champion | trees, timestral, market, blend, rl_trees_GW, rl_mixed_GW, grid_k |
| matched | shadow, rl matched (FAITHFUL_RL_LEAN=1: stored-only boosters skipped, fed RL unchanged) | as champion |
| matchedifs | shadow, rl matched + IFS features (I008) | as champion |
| upstream | 9c0c17c on the champion's staging | blend |
| naive | same local QH, D-7 | computed by the loader, never published |

`app` is not in the panel: there is no backtest path for it (`lab/live/app_run.py` runs on a fetched snapshot and does
not cut gas). On the live days 2026-12-10..12-22 (12 days with both) app and champion blends differ by 0.170 ct/kWh
mean absolute; their live MAEs are 2.054 (app) and 2.126 (champion). That is not negligible, so the earlier statement that
app tracks the champion within ~0.02 was wrong. A backtest of app is possible on the live-like snapshots below (with gas
cut at gas day D-1); it is not built yet.

## Span and why

- **Lower bound, structural:** the weather archive in the data repository and the store bootstrap start 2025-03-01, and
  the champion trains on 540 days, so D = 2026-08-25 is the first day with a full training window.
- **Weather vintages after the gate:** two sources, labelled per day in `manifest_<D>.json` (`input_vintages`):
  - S3 data_run vintages (`lab/inputs/s3_weather.py vintage`), D = 2026-09-25 .. 2026-12-22. The bucket keeps runs from
    2026-09-21 (runs of 09-20 are partly deleted: reading them fails), which with the k = 3 lookback makes 09-25 the
    first day. Same source family as the training archive and as live since 2026-12-07; no quota.
  - Open-Meteo previous-runs API (`lab/inputs/fetch_vintages.py`), D = 2026-08-25 .. 09-24, fetched 2026-12-24
    00:03..02:43 UTC (`weather_vintage_source: api`; `weather_model_mix_DE` is null because the API's best-match
    choice of model is its own). The source effect is measured below.
- **matchedifs** starts 2026-08-31: the IFS archive starts 2026-08-29 and on 08-25..08-30 no IFS run covers any hour of
  D, so the member would be matched with NaN IFS features. Those days list it in `missing_members` with a
  `missing_reasons` entry. On 08-31 to late September it trains on days to weeks of IFS history only; treat it as
  weaker there.
- Current span: strict 2026-08-25..12-22 (120 days; matchedifs 114); live_like 2026-09-25..12-22 (89 days).

## Does the switch of weather source on 2026-09-25 move the error? (API vs S3 overlap)

The champion was re-run on 2026-09-25..10-07 (13 days; 10-08 hit the 20-minute budget and is not in the comparison)
with the API vintages instead of the S3 ones, everything else identical. Scratch: `$LAB_SP/cf_panel/source_overlap.csv`.

| component | MAE api | MAE s3 | mean abs(api − s3) | daily mean error: diff api − s3, mean (sd) | corr of daily mean error |
|---|---|---|---|---|---|
| blend | 1.382 | 1.424 | 0.301 | −0.045 (0.170) | 0.987 |
| trees | 1.537 | 1.610 | 0.542 | −0.055 (0.275) | 0.978 |
| timestral | 1.377 | 1.379 | 0.276 | +0.040 (0.205) | 0.983 |
| market | 1.607 | 1.627 | 0.239 | −0.118 (0.151) | 0.992 |

The residual-load forecast differs by 0.78 GW mean absolute between sources (bias −0.08 GW); its error against the
realised residual load is 2.18 GW (api) and 2.25 GW (s3).

Reading, with its limits:
- **Mathematical:** on 13 days the blend's daily mean error moves by −0.045 ct/kWh on average (t = −0.95), and the
  variance of the day-to-day change is 2.7% of the variance of the daily mean error itself. The blend MAE is 0.043
  lower with API vintages (t = −1.04; API better on 8 of 13 days). Neither is distinguishable from zero.
- **For the decomposition:** a level shift in alpha at 09-25 caused by the source is not visible at this resolution;
  the panel can be pooled across 09-25 without a source dummy. The source does add idiosyncratic noise (0.30 mean
  abs on the blend, mostly within-day), which is of the same order as the strict-vs-live gap, so per-QH comparisons
  across the boundary carry about 0.3 ct/kWh of source noise.
- **What it does not show:** the overlap is in the ICON era and in autumn only; it says nothing about the December IFS
  regime. Thirteen days can detect a shift of about 0.1 ct/kWh in alpha (two standard errors), not smaller.

## A regime change in the weather source: no DWD ICON on S3 after 2026-11-30

The regular-grid ICON datasets the lab reads (`data/dwd_icon_d2`, `dwd_icon_eu`, `dwd_icon`, `dwd_icon_d2_15min`)
have their last run on 2026-11-30 (15Z for D2, 12Z for EU and global; `static/meta.json`
`last_run_initialisation_time`, and no `data_run/dwd_icon_d2/2026/12/`). ICON continues on the bucket only as native-grid
datasets (`dwd_icon_d2_native`, `dwd_icon_d2_ruc_native`, `dwd_aicon_global_native`). `s3_weather.BLEND` takes the first
model with a value, so from about 2026-12-02 every S3 value is ECMWF IFS 0.25. This holds for the panel's December
vintages, for the December part of the persisted weather archive, and for the live forecasts (S3 is the live source from
2026-12-07; the live input logs list `dwd_icon_d2: 2026-11-30T15:00` as the newest run). Training history before
December is ICON-led, December inputs are IFS-only. CF sessions looking at a December level or shape error should test
this break before anything else.

## Weather model mix per day

The S3 frames carry no per-row model tag, so `model_mix.py` reconstructs which model supplied each hour of D for the
DE points from run listings and meta.json (the first model in BLEND order with a run the picker would choose). The
result goes into each manifest (`weather_model_mix_DE`) and `load_manifest()` (`icon_share_DE`, `share_<model>`).

| D | strict | live_like |
|---|---|---|
| 09-25 .. 12-02 | ICON-D2 0.24–0.25, rest ICON-EU | ICON-D2 0.71–0.88, rest ICON-EU |
| 12-03 | ICON-EU 0.75, IFS 0.25 | ICON-EU 1.0 (run 11-30 12Z) |
| 12-04 | IFS 1.0 | ICON-EU 1.0 (run 11-30 12Z, 3–4 days old) |
| 12-05 .. 12-22 | IFS 1.0 | IFS 1.0 |

On 12-03 and 12-04 the live-like weather is staler than the strict weather, because s3_weather's blend takes the
first model with any run that reaches t, not the freshest run. Live's rolling reads have the same property. Spatial
coverage is not checked, so for grid points outside the ICON-D2 domain the ICON shares are an upper bound.

## Outlier days

2026-12-03 (mean DE price 55.8 ct/kWh) is missed by every member and by naive (MAE 18–27 ct/kWh). Upstream then
overshoots on 12-04..12-06 (bias +22, +24, +10 ct/kWh; champion +1, +4, +1). Live upstream did the same on 12-05 and
12-06 (+23.5, +9.7), so this is upstream's behaviour and not a panel artefact. These four days dominate upstream's
30-day MAE (4.87 vs champion 2.77); means over the span should be checked without them.

## The panel's weather is staler than live's

The strict rule works in whole days: on D at the midnight gate it uses previous_day2 and previous_day3, runs initialised
at least 48 h before each valid time. The live run reads the newest run published before its fetch (for D = 2026-12-21:
IFS 12Z of 12-19, published 20:07 UTC, about 35 h before D's first quarter hour). All members read the same weather, so
the extra staleness of the panel lands in the shared components alpha_d and beta_{d,h}, mostly in the evening
(`docs/results/MIDNIGHT_GATE.md`). The live-like variant measures it (below).

## Agreement with live

Not bit-identical by construction (weather staging differs, see above). The panel's harness itself is deterministic:
champion on 2026-12-21 and 12-22 run in two scratch directories gave identical MAEs (4.229 and 2.823 ct/kWh blend).

Live days usable for the comparison are 2026-12-10..12-22 at the midnight gate (days up to 12-07 were issued at the
noon gate; 12-08 and 12-09 have no live forecast); matched and matchedifs have 11 of those days, champion and upstream
12. Values in ct/kWh, means over days of the per-day mean over quarter hours. Script: `/tmp/lab_sp/cmp_live2.py`
(scratch, reads prices).

| member | component | days | mean abs(panel − live) | mean (panel − live) | MAE panel | MAE live | corr |
|---|---|---|---|---|---|---|---|
| champion | blend | 12 | 0.480 | −0.005 | 2.138 | 2.126 | 0.984 |
| champion | market | 12 | 0.462 | 0.003 | 2.121 | 2.113 | 0.980 |
| champion | timestral | 12 | 0.545 | −0.199 | 1.725 | 1.909 | 0.981 |
| champion | trees | 12 | 0.747 | 0.180 | 2.673 | 2.471 | 0.973 |
| matched | blend | 11 | 0.376 | 0.118 | 2.200 | 2.117 | 0.988 |
| matchedifs | blend | 11 | 0.391 | 0.080 | 2.274 | 2.222 | 0.986 |
| upstream | blend | 12 | 0.801 | 0.089 | 2.171 | 2.118 | 0.940 |

The gap is about a fifth to a third of the MAE and roughly level-neutral for the blends; the trees run higher in the
panel and the timestral lower, which fits staler weather acting mainly through the weather-heavy trees.

What matters for the decomposition is whether the panel's errors split the way live errors do. On the 11 days with all
four members (D, QH, member cells; script `/tmp/lab_sp/cmp_common.py`):

| | mean square | share alpha_d | share alpha_d + beta_{d,h} |
|---|---|---|---|
| panel error | 8.81 | 0.531 | 0.903 |
| live error | 8.23 | 0.533 | 0.893 |
| panel − live gap | 0.60 | 0.151 | 0.527 |

The common component (member mean per D and QH) of panel and live errors correlates at 0.965 (rms 2.82 vs 2.71); the
member residual eps at 0.836 (rms 0.92 vs 0.94). About half of the panel–live gap is common to all members, which is
the shared-weather effect expected from the staleness above. Limits: 11 days, all in the IFS-only weather regime, all
in December; whether the same holds in the ICON era cannot be checked against live (no live midnight-gate days then).

## Live-like variant

`replay_stores.py` rebuilds for day D what a live fetch at the gate would have seen (archive before the gate, then per
model the newest S3 run with `created_at` <= gate; IFS for matchedifs via `ifs_live.py --asof gate`; grid previous-runs
with every not-yet-genuine value removed), and `wave.py --weather-mode live_like` runs the harness on its live path
(`FAITHFUL_LIVE=1`). The IFS check passed: the values for D in `ifs_live.parquet` come only from runs created before the
gate (D = 12-18: newest run 12-16 12Z, created 20:06 UTC, gate 23:00); the archive top-up `ifs_live.py` reports
touched rows from 12-21 on only, after D and after the training cutoff. Published separately as
`research/backtest_midnight_live_like/` (manifest `weather_mode: live_like`).

Three-way comparison on the live midnight-gate days 2026-12-10..12-22 (12-20 has no live member files), mean
abs difference to live in ct/kWh, and MAE (script `/tmp/lab_sp/cmp_3way.py`, scratch):

| member | component | days | strict − live | live_like − live | live_like closer (days) | MAE strict | MAE live_like | MAE live |
|---|---|---|---|---|---|---|---|---|
| champion | blend | 12 | 0.480 | 0.219 | 11 | 2.138 | 2.123 | 2.126 |
| champion | market | 12 | 0.462 | 0.218 | 11 | 2.121 | 2.033 | 2.113 |
| champion | timestral | 12 | 0.545 | 0.243 | 12 | 1.725 | 1.805 | 1.909 |
| champion | trees | 12 | 0.747 | 0.451 | 12 | 2.673 | 2.605 | 2.471 |
| matched | blend | 11 | 0.376 | 0.181 | 10 | 2.200 | 2.165 | 2.117 |
| matchedifs | blend | 11 | 0.391 | 0.194 | 10 | 2.274 | 2.223 | 2.222 |
| upstream | blend | 12 | 0.801 | 0.523 | 10 | 2.171 | 2.122 | 2.118 |

Decomposition shares on the 11 days with all four members (as in the table above):

| | mean square | share alpha_d | share alpha_d + beta_{d,h} | corr. common comp. with live | corr. eps with live |
|---|---|---|---|---|---|
| strict error | 8.81 | 0.531 | 0.903 | 0.965 | 0.836 |
| live_like error | 8.51 | 0.528 | 0.888 | 0.992 | 0.925 |
| live error | 8.23 | 0.533 | 0.893 | | |
| strict − live | 0.60 | 0.151 | 0.527 | | |
| live_like − live | 0.21 | 0.075 | 0.331 | | |

Live-like halves the distance to live and removes about two thirds of the mean-square gap; what remains is mostly
member-specific (alpha + beta carry a third of it). The trees keep the largest residual gap (0.45), as on 12-21 alone; see the next subsection. The decomposition shares hardly move between the three, so for share-type statements the
strict panel is already a fair proxy; for levels (how large alpha is) live_like is the closer one. The same limits as
above: 11–12 December days, all IFS-only.

### The trees' residual gap to live (December): input sensitivity, not the harness

On the 12 December days the live_like trees differ from live by 0.451 ct/kWh mean absolute (blend 0.219). Checks
(scratch: `$LAB_SP/cf_panel/trees_gap_*.{csv,parquet}`, `$LAB_SP/cf_panel/tg/`):
- Same code path and training window: live and live_like both run `faithful_bt.py` on the live path, with 51,841
  stage-1 rows ending at the cutoff, and the harness is deterministic (bit-identical re-run).
- Same forecast weather for D: live and the replay read the same IFS runs (for D = 12-21: 12-19 00Z/06Z/12Z, the 12Z
  created 20:05 UTC, before live's 21:39 fetch). Rebuilding the replay with live's store-update rule (below) leaves
  every row from the gate onwards unchanged.
- Residual-load input: live_like's rl_trees differs from live's by 0.78 GW (strict: 1.78). Regressing the per-QH
  trees difference on the rl_trees and rl_mixed differences explains 17% of its variance (23% with day effects). The
  trees difference is nearly uncorrelated with the timestral (0.02) and market (0.11) differences.
- Sensitivity test on 12-16, 12-21 and 12-22: live's fetch overwrites its weather stores from D-3 00:00 UTC onwards
  with S3 values as of the fetch time, while the replay keeps the 2026-12-23 archive up to the gate. Rebuilding the
  replay that way changes 174 of 188 pre-gate rows per store (about 0.4% of the training rows, plus the inputs of
  the residual-load model's latest fit). Its forecast moves by 0.32–0.38 GW, and the trees move against live_like by
  0.24, 0.98 and 1.11 ct/kWh, the same size as their gaps to live (0.20, 1.09, 0.99). The trees are not
  systematically closer to live (12-21 worse, 12-22 better). The blend moves by 0.09–0.39; timestral and market by
  0.03–0.16.

Reading: the trees component reacts to small pre-gate input differences about as strongly as its whole remaining
gap to live. Live's per-day stores are not in either repository (the data repo's `inputs/weather` archive ends
2026-12-06), so the gap cannot be closed from the repositories. It is not a harness difference: DAILY's control run
of 12-21 on its kept live snapshot reproduced the live trees to 5e-5. For the
decomposition: per-QH statements about the trees component alone carry about ±0.5 ct/kWh of replay noise. The blend
(0.22 to live) and the timestral and market components are robust. DAILY keeps every issued live snapshot, with the stores
exactly as the run read them, in its scratch for at least 30 days. An exact replay of a live day (for example, swapping
the live stores into a panel run to split the trees gap by store) can be requested through the coordinator within that
window.

Ruled out: that the replay's data_run reads of D's forecast differ from live's rolling read (identical from the gate on).

### Live-like in the ICON era (2026-09-25..11-22, 59 days)

There is no live forecast to compare with here, so this is strict against live_like only, mean over days, ct/kWh;
d_alpha is the live_like minus strict daily mean error (scratch npz, both modes):

| member | MAE strict | MAE live_like | mean abs(live_like − strict) | d_alpha mean (sd) | live_like better (days of 59) |
|---|---|---|---|---|---|
| champion | 1.872 | 1.761 | 0.719 | +0.146 (0.622) | 37 |
| matched | 1.846 | 1.733 | 0.713 | +0.239 (0.589) | 38 |
| matchedifs | 1.793 | 1.709 | 0.651 | +0.196 (0.537) | 37 |
| upstream | 2.749 | 2.595 | 1.040 | −0.071 (0.684) | 35 |

The two modes differ about three times as much here as in December (0.72 against 0.22–0.48 ct/kWh on the champion).
That fits the model mix: in the ICON era live_like takes ICON-D2 for 71–88% of D's hours from the freshest run out by
the gate, while the strict rule (run out by gate − 6 h, at 24·k h before the valid time) leaves ICON-D2 at about 25% and
falls to ICON-EU; in December both read the same IFS runs. Live_like is 6% better in MAE on every member.

For the decomposition this matters in two ways. The day-to-day change in alpha_d between modes has an sd of 0.54–0.68, about three to four times the API/S3
source effect (0.17), so the day effects are mode-dependent in the ICON era. And it shifts the mean of
alpha by +0.15 to +0.24 for the three lab members (t ≈ 1.8 champion, 3.1 matched, 2.8 matchedifs on 59 days, treating
days as independent) but not for upstream. The live_like panel is the better stand-in for what live would have done
before December; the strict panel understates how fresh the live weather was. Neither has a live benchmark for these
days, so "closer to live" is an inference from the December check, not a measurement.

## Known gaps

- `app` has no backtest path and is not in the panel. It is not a near-copy of the champion live (mean abs difference
  0.170 ct/kWh, MAE 2.054 vs 2.126 over 12 days), so its absence is a real omission for the decomposition.
- `naive` (same local QH at D-7) is a price series and is never published; `load_panel.py` builds it from prices.
- Span start: S3 data_run retention (runs from about 2026-09-21; 09-20 partly deleted) puts the S3 start at 09-25;
  2026-08-25..09-24 use previous-runs API vintages, labelled per day in the manifest. The source switch has no
  detectable effect on alpha (section above).
- matchedifs is missing on 2026-08-25..08-30 (no IFS cover).
- No DWD ICON on S3 after 2026-11-30: the panel has an ICON era and an IFS-only era, and so does live. Any
  decomposition across the span should allow a break there.
- The agreement with live is measured on 11–12 December days only.
