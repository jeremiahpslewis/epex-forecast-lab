# CF-FUEL: fuel and carbon predictors of the shared level error (working draft)

Status 2026-12-23: sources and features built; results below are **preliminary, in-sample, on 15 live days**
(12-10 to 12-24) and only bound what the backtest panel can show. Nothing here is a frozen spec.

## Sources

| series | source (host) | reachable here | history | publication vs gate (D-1 00:00 Berlin) | revised? | used as |
|---|---|---|---|---|---|---|
| THE gas, final VTP daily average | api.tradinghub.eu `PricesEnergyImbalance` | yes | 2023-01-01 → (final of a gas day seen by ~13 h after it ends; probe of 2026-12-23 19:10 local had finals to gas day 12-22) | gas day D-3 ended D-2 06:00, final out by D-2 ~19:00 → ≥5 h before the gate; forward probe running every 3 h to confirm | history is final only | predictor (`gas`, D-3 final; lag variant D-4) |
| THE gas, preliminary (yesterday / today / tomorrow) | api.tradinghub.eu `PricesEnergyImbalancePreliminary` | yes | now only (no archive) | gas day D-1 "tomorrow" value present at 19:10 local on D-2 | replaced by final; the "yesterday" preliminary equalled the final in the 12-23 probe | members' own input; not a predictor (no history) |
| EUA, EEX primary-market auctions | public.eex-group.com `eua-auction-report/…-<year>-data.xlsx` | yes | 2023-01-09 → 2026-12-14 (871 auctions; none from mid-December to early January) | auctions close 11:00 local, results timestamped to the ms; use auctions on D-2 or earlier (≥13 h margin); lag variant D-3 | clearing prices are not revised | predictor (`eua`) |
| TTF day-ahead / front month, Brent, API2 coal | query1/query2.finance.yahoo.com, fred.stlouisfed.org, stooq.com, ice.com | **blocked** | – | – | – | not requested; TTF tracks THE closely, coal and oil are second order for the DE level |
| EU gas storage | agsi.gie.eu | **blocked** | – | – | – | not requested |

EEX and THE licences for redistribution are unclear, so the fetched values stay in scratch; only the fetch code
(`lab/research/cf/fuel/fetch_fuel.py`) is committed.

## Mechanisms and features (`lab/research/cf/fuel/features.py`)

- The **market route** prices carbon at a constant 75 EUR/t (`marketroute.CARBON_PRICE`), but its supply shift is
  re-levelled on the last 7 days, so a constant carbon error cancels; only EUA moves within about a week can matter
  (`deua7`, p90 |change| 2.2 EUR/t ≈ 0.08 ct/kWh at CCGT intensity). Bound: negligible.
- The **trees** carry no carbon. Half of the trees forecast is a model of price/gas, which implicitly assumes the
  training window's mean EUA/gas ratio. `co2ratio_gap` = 0.37·(EUA − gas·mean₅₄₀(EUA/gas)), EUR/MWh of CCGT cost.
  It was −16 to −25 on the live days (gas far above its 540-day mean), which by this mechanism alone would push the
  trees about +1 ct/kWh too high in gas-marginal hours. This is the one fuel mechanism with a plausible size.
  It is collinear with `dgas540` (gas level against the training window) and the two cannot be told apart.
- Gas momentum `dgas7`, `dgas28`; SRMC changes `dsrmc*` (1.85·gas + 0.37·EUA, the market route's cost index);
  `gas_out_of_range` (gas outside the training window's range; zero on the live days).
- Oracle diagnostics, **not gate-available**: gas day D final minus gas day D-1 final (`oracle_gas_D_minus_used`).

## Preliminary results (live days, in-sample, team blend, n = 13–15 days)

alpha_d = median over QH of the team blend's error. Mean alpha +1.56 ct/kWh, positive on 13 of 15 days; members are
all similar (trees +1.82, Timestral +1.43, market +1.57).

| in-sample LAD correction of alpha_d | MAE gain, ct/kWh (7-day block 95 % CI) |
|---|---|
| oracle alpha_d (bound) | −0.724 |
| constant only (look-ahead: the period's median) | −0.606 [−0.692, −0.463] |
| constant + oracle gas surprise (slope −0.143 ct/kWh per EUR/MWh) | −0.631 [−0.677, −0.486] |
| constant + `dgas7` | −0.660 [−0.724, −0.487] |
| constant + `co2ratio_gap` | −0.615 [−0.706, −0.475] |

Reading: on these days the level miss is almost all a persistent offset. Even perfect knowledge of the next gas day
adds 0.025 beyond a constant. The oracle slope (−0.14 ct/kWh per EUR/MWh) is close to the CCGT heat-rate value
(0.185), so the mapping is economically sensible, but the gas surprise D vs D-1 is not predictable at the gate. Any
fuel predictor must therefore work through the **persistent** component (training-window level effects such as
`co2ratio_gap` / `dgas540`), and must be tested as marginal to a gate-available trailing bias correction, not to zero.
Fifteen days of one regime cannot separate those two.

## Tests planned on the backtest panel

1. Ceiling: in-sample LAD of alpha_d on the oracle gas surprise. If the oracle adds < 0.03 over a constant on the
   panel, close the short-run gas line.
2. Main test: walk-forward LAD (`score.py`, fit on d ≤ D-2, 365-day window) of alpha_d on `co2ratio_gap` and on
   `dgas540`, against (a) no correction and (b) a trailing-median bias correction alone. Gain with 7-day block CI.
3. Falsification of the trees mechanism: the trees' own alpha should load on `co2ratio_gap` more than Timestral's.
   If it does not, the mechanism is wrong even if the blend regression shows a gain.
4. Regimes (16–21 local, high/low residual load) and the one-day-later timestamp shift.

## Abandoned
- EUA through the market route's frozen carbon (bounded at ~0.08 ct/kWh by the 7-day re-levelling).
