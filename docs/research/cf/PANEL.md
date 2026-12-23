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
  - Open-Meteo previous-runs API (`lab/inputs/fetch_vintages.py`), D = 2026-08-25 .. 09-24, fetched after the 00:00 UTC
    quota reset; an overlap of about ten days is run on both sources to measure the source effect. (pending)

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

## The panel's weather is staler than live's

The strict rule works in whole days: on D at the midnight gate it uses previous_day2 and previous_day3, runs initialised
at least 48 h before each valid time. The live run reads the newest run published before its fetch (for D = 2026-12-21:
IFS 12Z of 12-19, published 20:07 UTC, about 35 h before D's first quarter hour). All members read the same weather, so
the extra staleness of the panel lands in the shared components alpha_d and beta_{d,h}, mostly in the evening
(`docs/results/MIDNIGHT_GATE.md`). The live-like variant measures it (below).

## Agreement with live

Not bit-identical by construction (weather staging differs, see above). The panel's harness itself is deterministic:
champion on 2026-12-21 and 12-22 run in two scratch directories gave identical MAEs (4.229 and 2.823 ct/kWh blend).

(table of |panel − live| per member and component on 2026-12-10..12-22: pending)

## Live-like variant

`replay_stores.py` rebuilds for day D what a live fetch at the gate would have seen (archive before the gate, then per
model the newest S3 run with `created_at` <= gate; IFS for matchedifs via `ifs_live.py --asof gate`; grid previous-runs
with every not-yet-genuine value removed), and the harness runs on its live path (`FAITHFUL_LIVE=1`). (results pending)

## Known gaps

(pending)
