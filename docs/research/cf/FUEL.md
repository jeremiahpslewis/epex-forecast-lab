# CF-FUEL: fuel and carbon predictors of the shared level error (working draft)

**Status 2026-12-24: H-FUEL-1 rejected by its pre-stated one-shot test (strict panel, 08-25..11-22, 90 days). No
fuel or carbon feature survives the slow-baseline rule on any window. Recommendation: close the fuel line and freeze
no CF-FUEL spec.** The sections below run in chronological order: live days, the 30-day panel, the final test.

## Verdict (one-shot test, run once on 2026-12-24 at 07:3x UTC; `hfuel1_final.py`, strict, prices from SMARD)

Panel check before the run: champion blend MAE on ICON days 1.896 (CF-PANEL published 1.895). Days 08-25..11-22, all
ICON weather; `co2ratio_gap` covers −40.4 to −17.3 EUR/MWh, a wider range than the 30-day window.

| criterion (pre-stated) | result | verdict |
|---|---|---|
| (i) b_trees < 0, 90 % CI below 0 (predicted −0.025 to −0.05) | +0.015 [−0.033, +0.050] | **fail** |
| (ii) b_trees − b_timestral < 0, CI below 0 | +0.026 [−0.022, +0.072] | **fail** |
| (iii) `co2ratio_gap` beats M0 and adds to `t` (62 scored days, min_train 28) | vs M0 −0.021 [−0.045, +0.001]; nested over `t` −0.009 [−0.022, +0.004] | **fail** |
| lag+1 | b_trees −0.014 [−0.062, +0.024]; diff +0.007; vs M0 −0.019; nested over `t` −0.012 [−0.025, −0.001] | no support |
| RL-adjusted targets (diagnostic), sens 0.25 / 0.11 | vs M0 −0.012 / −0.017; nested over `t` −0.014 / −0.013 | no support |
| ρ(`co2ratio_gap`, alpha − M0) | Spearman 0.08, Pearson 0.12 (n = 62) | below the ρ ≈ 0.3 at which CF-DECOMP's curve gives +0.01 |

On this span M0 itself does not beat no correction (1.917 against 1.913), and neither does `t`. Sep–Nov has no
persistent level error for a slow variable to track, in line with S005, C005 and I002.

**Status of each claim:**
- **Mathematics:** the scorer is CF-DECOMP's (LAD, protocol v1), and the panel reproduces the published MAE.
- **Correspondence with the model:** the mechanism was read off the code (`pricepredictor.py`: half of the trees
  model price/gas, and there is no carbon input), but the tests find no trace of it in the trees' errors.
- **Economic significance:** none detectable. The implied bound on b_trees from (i) is about ±0.05 ct/kWh per
  EUR/MWh. Over the panel's 23 EUR/MWh range of the gap, that caps the channel at about 1 ct/kWh in the trees, and
  at about 0.5 in the blend, at the edge of the interval.
- **Publication relevance:** none as a positive result. The chain of measured publication times, the oracle bound on
  the gas surprise and this pre-stated null could go into a negative-results note.

**Why the mechanism probably fails.** The absolute half of the trees sees gas directly. Any 540-day ratio bias is
then a slow level offset, which the other two members do not share and the blend averages down, and which is small
next to the error in residual load.

## Robustness: live_like 09-25..11-22 (data 53802f1; 59 days, 31 scored)

The rule stated in advance: the verdict is overturned only if the predicted sign appears with a CI clear of 0. It
does not.

| test | live_like result |
|---|---|
| (i) b_trees | +0.029 [−0.020, +0.066] (lag+1 +0.013) |
| (ii) b_trees − b_timestral | −0.005 [−0.055, +0.065] (lag+1 +0.010) |
| (iii) vs M0 / nested over `t`, deployable | −0.006 [−0.027, +0.014] / −0.024 [−0.065, +0.012] |
| (iii) RL-adjusted 0.25 / 0.11 (diagnostic), vs M0 | −0.013 [−0.026, −0.001] / −0.010 [−0.023, +0.002] |
| ρ(`co2ratio_gap`, alpha − M0) | Spearman 0.25, Pearson 0.16 (n = 31) |

The live_like panel confirms the strict verdict. **The fuel line is closed.**

## Final summary

- **Question.** Can gate-available fuel or carbon prices predict the blend's shared daily level error alpha_d?
- **Sources.** All are gate-timed and labelled with their evidence (table above). THE gas uses the final of gas day
  D-3. EEX EUA uses the primary auctions on D-2 or earlier, which are timestamped and never revised. TTF, Brent,
  API2 and AGSI are blocked here and were not requested.
- **Ceiling.** On the live days, knowing the next gas day exactly would add 0.025 ct/kWh beyond a constant. The gas
  surprise moves the level by −0.14 ct/kWh per EUR/MWh, close to the CCGT heat-rate value, but it cannot be known at
  the gate.
- **H-FUEL-1.** The trees carry no carbon, so a 540-day EUA/gas ratio bias was the one channel with a plausible
  size. It was pre-stated and rejected on strict 08-25..11-22 (b_trees +0.015 [−0.033, +0.050], predicted
  −0.025 to −0.05), and live_like 09-25..11-22 confirms the rejection.
- **All six features** (`co2ratio_gap`, `dgas540`, `dgas7`, `dgas28`, `deua7`, `dsrmc7`) bring no gain over M0 on
  08-25..11-22. On 11-23..12-22 their apparent gains over M0 were a proxy for the level step, beaten by a day index
  or a regime dummy, and they add nothing to the regime baseline (|gain| ≤ 0.012 on both panels).
- **Method lesson.** On a window that contains a level step, any variable that moves steadily over time beats a slow
  M0. Candidates must be scored nested over `t` and a regime dummy (DECOMP.md §4).
- **Code.** `lab/research/cf/fuel/`: `fetch_fuel.py` (THE + EEX, with a forward probe), `features.py`
  (gate-timed X), `run_tests.py`, `run_compare.py`, `hfuel1_final.py`, `smard_prices.py` (price fallback into
  scratch), `live_errors.py`. No fuel or price values are committed.
- **Not done, and not worth doing given the above.** TTF and coal for a dark spread; a forward probe of THE's
  final-publication time over more than a day (one probe point only: finals present by about 19:10 local on the day
  after the gas day ends).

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

## Live days, walk-forward with CF-DECOMP's scorer (preliminary, 9 scored days)

`lab/research/cf/decomp/score.py`: walk_forward with form='level', expanding window, min_train=5 (lowered from 28 so
that the live days can be scored at all), and known_lag=1, on champion.blend for 12-10..12-24. Gains are given as
MAE(none) − MAE(candidate), so positive means better. Intervals are 90 % 7-day block bootstrap intervals.

| candidate | gain vs none | gain vs M0 |
|---|---|---|
| M0 (intercept only, the blend's own trailing bias) | +0.507 [+0.293, +0.722] | – |
| + `co2ratio_gap` | +0.400 [+0.271, +0.529] | −0.107 [−0.225, +0.002] |
| + `dgas7` | +0.487 [+0.223, +0.751] | −0.021 [−0.134, +0.094] |

Correlation with the remainder, alpha_d minus the M0 correction of the same day (Spearman / Pearson, 9 days):
`co2ratio_gap` +0.28 / +0.13 (H-FUEL-1 predicts a negative sign), `dgas7` +0.43 / +0.24, `deua7` +0.14 / +0.08.
CF-DECOMP's calibration says that at ρ = 0.3 a signal is worth about +0.01 and at ρ = 0.5 about +0.04.

On these 9 days the fuel features only add noise to M0. My stand-in scorer agreed with this one on M0 (0.49 on 8
days) and has been removed in favour of it.

### All features, deployable and vs the RL-adjusted target (live record, `run_tests.py --live --min-train 5`)

Gain vs M0 (ct/kWh, 90 % block CI; positive = better). Under lag+1 every feature is one day later, and one fewer day
is scored. The RL-adjusted column is diagnostic only, because it uses TSO figures published after the gate.

| feature | deployable, gate | deployable, lag+1 | RL-adjusted, gate | RL-adjusted, lag+1 |
|---|---|---|---|---|
| `co2ratio_gap` | −0.107 [−0.225, +0.002] | −0.121 [−0.169, −0.074] | −0.013 [−0.237, +0.200] | −0.228 [−0.408, −0.047] |
| `dgas540` | −0.072 [−0.164, +0.019] | −0.092 [−0.138, −0.047] | −0.005 [−0.209, +0.193] | −0.176 [−0.323, −0.030] |
| `dgas7` | −0.021 [−0.134, +0.094] | −0.078 [−0.157, +0.002] | −0.107 [−0.318, +0.108] | −0.029 [−0.100, +0.041] |
| `dgas28` | −0.023 [−0.103, +0.049] | −0.083 [−0.109, −0.058] | +0.048 [−0.139, +0.192] | −0.106 [−0.186, −0.026] |
| `deua7` | −0.073 [−0.105, −0.041] | +0.001 [−0.028, +0.030] | −0.039 [−0.092, +0.014] | +0.044 [−0.010, +0.098] |
| `dsrmc7` | −0.036 [−0.153, +0.086] | −0.080 [−0.174, +0.014] | −0.131 [−0.354, +0.098] | −0.030 [−0.115, +0.055] |

No feature improves on M0 in any of the 24 cells: every point estimate is negative or has an interval that spans 0.
The one positive deployable-or-diagnostic cell at the gate (`dgas28` against the RL-adjusted target, +0.048) changes
sign under lag+1. On 9 days of one regime this shows only that no fuel feature carries a large signal; the panel
decides.

## Strict panel, first 30 days (D = 11-23..12-22; code and direction check only, no spec)

Loader `lab/research/cf/panel/load_panel.py` (data main 6da8e40). Weather: ICON to 12-02, mixed on 12-03, IFS-only
from 12-04. `run_tests.py --min-train 10` scores 20 days (19 under lag+1). Full table: scratch `fuel/panel30_tests.txt`.

**H-FUEL-1, member slopes (in-sample LAD, 30 days, 90 % block CI).** b_trees = **+0.293** [−0.143, +0.384],
b_timestral = +0.084 [−0.009, +0.282], difference +0.209 [−0.209, +0.263]. The prediction was −0.025 to −0.05, so
falsification criteria 1 and 2 both fail, with the wrong sign. Without the outlier days 12-03..12-06: b_trees
+0.268, difference +0.184 [−0.039, +0.282]. The slope is confounded with the weather regime. Inside the regimes
(ICON ≤ 12-02, n = 10; IFS ≥ 12-07, n = 16) the slopes are −0.34 and +0.14 for the trees, −0.21 and +0.03 for
Timestral, −0.33 and +0.31 for the market route, so the sign is not stable and all members share it. Mean alpha: ICON
period trees −1.46, Timestral −0.78, market −0.99; IFS period +1.53, +1.07, +1.24.
**Status: rejected on these 30 days. The one remaining test is the 08-25..11-22 span (below).**

**Walk-forward, gain vs M0 (ct/kWh; positive = better).** Several fuel features seem to beat M0 here, for example
`co2ratio_gap` deployable +0.180 [+0.054, +0.305], `dgas540` +0.183, `deua7` +0.055 [+0.017, +0.093]. Many are
better under lag+1 than at the gate (`dgas7` +0.027 → +0.131), which is a sign of a trend proxy, not of fuel
information. Direct check, same harness:

| feature(s) | all 20 days, deployable | all, RL-adj 0.11 | without 12-03..06 (16 d), deployable |
|---|---|---|---|
| day index `t` (pure trend) | +0.294 [+0.168, +0.426] | +0.132 [+0.031, +0.242] | +0.398 [+0.242, +0.542] |
| IFS dummy (D ≥ 12-04) | +0.308 [+0.188, +0.428] | +0.151 [+0.049, +0.256] | +0.368 [+0.258, +0.472] |
| `co2ratio_gap` | +0.180 [+0.054, +0.305] | +0.081 [+0.006, +0.162] | +0.244 [+0.109, +0.385] |
| `co2ratio_gap` + IFS dummy | +0.279 [+0.190, +0.368] | +0.120 [+0.049, +0.197] | +0.340 [+0.228, +0.450] |

A trend or a regime dummy beats every fuel feature, and `co2ratio_gap` adds nothing to the IFS dummy. In 30 days
with one level step of about 2.5 ct/kWh (alpha about −1 before 12-04 and +1.3 after), any variable that is
monotone in time beats an M0 that adapts slowly. **These gains are not evidence for fuel.** The step coincides with
the switch to IFS weather, the fall in gas and the start of December, and 30 days cannot separate the three.
(CF-REVISIONS puts the IFS artefact at only about +0.3 of the December level, so the dummy is a proxy for the step,
not an explanation of it.)

**Slow-baseline rule (DECOMP.md §4, scorer fix 0d9d1d7; `run_compare.py`, min_train 10).** Nested gain = MAE(B)
− MAE(X + B) on the same days. The regime baseline (1 − ICON share) is used without 12-03..06, as the rule asks.

| feature | nested over `t`, all 20 d | nested over `t`, 16 d | **nested over regime, 16 d** | regime, 16 d, RL-adj 0.11 |
|---|---|---|---|---|
| `co2ratio_gap` | +0.063 [+0.017, +0.112] | +0.048 [+0.009, +0.089] | **−0.028 [−0.037, −0.020]** | −0.036 [−0.050, −0.022] |
| `dgas540` | +0.058 [+0.011, +0.110] | +0.036 [−0.006, +0.077] | **−0.029 [−0.044, −0.015]** | −0.032 [−0.050, −0.015] |
| `dgas7` | +0.005 [−0.011, +0.022] | +0.008 [+0.003, +0.013] | **+0.005 [−0.001, +0.011]** | +0.003 [−0.002, +0.007] |
| `dgas28` | +0.046 [−0.005, +0.098] | +0.025 [−0.014, +0.063] | **−0.030 [−0.052, −0.009]** | −0.027 [−0.036, −0.018] |
| `deua7` | −0.049 [−0.094, −0.010] | −0.019 [−0.059, +0.017] | **+0.001 [−0.000, +0.001]** | +0.010 [−0.007, +0.027] |
| `dsrmc7` | +0.003 [−0.010, +0.016] | +0.008 [+0.004, +0.012] | **+0.006 [+0.001, +0.012]** | +0.002 [−0.003, +0.006] |

Over the regime baseline the slow fuel variables (`co2ratio_gap`, `dgas540`, `dgas28`) make the forecast worse by
about 0.03. The fast ones (`dgas7`, `dsrmc7`, `deua7`) add between 0 and +0.01, below the +0.01 that CF-DECOMP's
curve gives for ρ = 0.3, so they are economically nil. The positive values nested over `t` come from a linear trend
fitting a step badly: the slow fuel variables bend with the step, and the regime dummy does that job better. On
this window nothing in fuel survives the rule.

**Live_like panel (headline for the S3 span; data 305804c, `run_compare.py --mode live_like`).** Nested over the
regime baseline, without 12-03..06 (16 days):

| feature | deployable | RL-adj 0.11 (diagnostic) |
|---|---|---|
| `co2ratio_gap` | −0.009 [−0.024, +0.003] | −0.028 [−0.044, −0.014] |
| `dgas540` | −0.012 [−0.042, +0.016] | −0.025 [−0.044, −0.007] |
| `dgas7` | −0.004 [−0.012, +0.004] | −0.001 [−0.007, +0.005] |
| `dgas28` | −0.010 [−0.023, +0.003] | −0.020 [−0.032, −0.009] |
| `deua7` | +0.010 [−0.001, +0.021] | +0.017 [−0.000, +0.035] |
| `dsrmc7` | −0.004 [−0.012, +0.004] | −0.002 [−0.007, +0.004] |

The strict run reads the same. The one positive, `deua7` (+0.010), has an interval that touches 0, sits at the
level of ρ ≈ 0.3, and is +0.001 on the strict panel, so it does not replicate. Nested over `t`, the slow variables
again show +0.03 to +0.07, the same step-fitting artefact. **On the 30-day window no fuel feature survives on
either panel.**

**Pre-stated before the 08-25..11-22 span is seen.** That span is all ICON. `co2ratio_gap` goes from −18 to −31 and
gas rises from 67 to 92, so the fuel variable moves without the weather switch. H-FUEL-1 survives only if, there,
(i) b_trees < 0 with its 90 % CI below 0, (ii) b_trees − b_timestral < 0, and (iii) `co2ratio_gap` beats M0 in the
walk-forward and still adds to the day index `t` (increment over `t` with a CI above 0). I002 found nothing for gas
or EUA on 09-08..11-07, so my prior is low.

## Pre-stated hypothesis H-FUEL-1 (written 2026-12-23, before any panel day was seen)

**Mechanism.** The trees (`pricepredictor.py`) average an absolute model and a model of price/gas, and neither sees
a carbon price. The gas-relative half therefore prices CCGT at roughly gas × (1.85 + 0.37·r̄), where r̄ is the
540-day training mean of EUA/gas. When EUA/gas is below r̄ (gas high relative to its training window), the trees
overprice gas-marginal hours. Timestral and the market route do not have this channel: Timestral sees no gas, and
the market route re-levels its supply shift weekly.

**Variable.** `co2ratio_gap` = 0.37·(EUA − gas·r̄), EUR/MWh, from gas = THE final of gas day D-3 and EUA = the last
auction on D-2 or earlier (lag variant: D-4 / D-3). On the panel period (2026-08-25 → 12-22) its monthly mean runs
−18 (Aug), −23, −28, −31 (Nov), −23 (Dec), with a within-month s.d. of 1–5. It correlates −0.98 with `dgas540`, so a
pass would mean "gas level relative to the training window", not carbon specifically.

**Predicted sign and size.** In a LAD regression of the trees' own alpha_d (median over QH of the trees' error) on
the variable, the slope b_trees < 0. The mechanism alone gives b ≈ −0.5·s/10 ct/kWh per EUR/MWh, where s is the share
of gas-marginal QHs: about −0.025 to −0.05, or −0.05 when the target is restricted to 16–21 local. Between November
and August that is a difference of about 0.3–0.7 ct/kWh in the trees' level.

**Falsification.** Any one of these rejects the mechanism:
1. The 90 % day-block (7-day) bootstrap interval of b_trees does not lie below zero.
2. The interval of b_trees − b_timestral (the same days, paired) does not lie below zero. A shared loading means a
   common level effect, not this channel, even if the blend correction gains.
3. The result changes sign under the lag variant.

**Blend test.** Walk-forward LAD (fit on d ≤ D-2) of the blend's alpha_d on the variable, reported against zero and
as an increment over B0 (the trailing 5–7-day median of the blend's level error). The increment passes if its 95 %
interval lies below zero.

**What this adds to earlier tests.** I002 (09-08..11-07) tested gas and EUA, level and change, as linear walk-forward
corrections of the blend's day×window miss, against zero, and found nothing. Over 61 days the 540-day training mean
hardly moves, so I002's gas level is close to this variable for the blend. My prior that the blend test passes is
therefore low. The new parts are (a) the member-level falsification test, which no earlier trial ran, (b) the
comparison with B0, and (c) the LAD target. S005 and C005 found trailing bias corrections flat, so B0 itself is not
known to help in the backtest.

**Strongest case that this is trivial.** `co2ratio_gap` moves slowly. B0, or any slow level correction, absorbs
whatever it explains, except at turning points such as the November→December fall in gas. A blend gain over B0 is
then confined to a handful of days and will not be significant on 120 days.

**A check against CF-DECOMP's RL-adjusted bias (DECOMP.md §3, added before the panel was seen).** With residual load
priced at the TSO figure, the price models' level bias is about +0.65 ct/kWh in November and +1.0 in December.
H-FUEL-1 predicts the opposite direction. `co2ratio_gap` went from −31 (Nov) to −23 (Dec), so the mechanism would
lower the trees' overpricing by about 0.2–0.4 ct/kWh in December. In month means this is a second sign against
H-FUEL-1. A plain "falling gas, lagging models" story fits the rise better: gas fell from 88 to 73. But that story is
about the speed at which the members adapt (`dgas7`, `dgas28`), not about the training-window level. The panel will
score both against raw alpha and against alpha net of the RL channel.

## Tests planned on the backtest panel

1. Ceiling: in-sample LAD of alpha_d on the oracle gas surprise. If the oracle adds < 0.03 over a constant on the
   panel, close the short-run gas line.
2. Main test: walk-forward LAD (`lab/research/cf/decomp/score.py`, known_lag=1, expanding) of alpha_d on `co2ratio_gap` and on
   `dgas540`, against (a) no correction and (b) a trailing-median bias correction alone. Gain with 7-day block CI.
3. Falsification of the trees mechanism: the trees' own alpha should load on `co2ratio_gap` more than Timestral's.
   If it does not, the mechanism is wrong even if the blend regression shows a gain.
4. Targets: raw alpha_d and alpha_d net of the RL channel (CF-DECOMP's target). For every test, also report ρ against alpha net of M0, alongside the slope.
5. Regimes (16–21 local, high/low residual load) and the one-day-later timestamp shift.

## Abandoned
- **H-FUEL-1 (trees carbon-ratio channel): rejected by its pre-stated test on 2026-12-24.**
- Every fuel and carbon level or momentum feature as a daily level correction of the blend (`co2ratio_gap`, `dgas540`, `dgas7`, `dgas28`, `deua7`, `dsrmc7`): no gain over M0 on 08-25..11-22 and none over the regime baseline on 11-23..12-22.
- Asking for the blocked hosts (TTF, Brent, API2, AGSI): not worth it given the above.
- H-FUEL-1 on the 30-day panel (wrong sign; confounded with the weather regime). Final verdict waits for 08-25..11-22.
- Reading any fuel walk-forward gain on a window that holds a level step as fuel information; always compare with `t` and a regime dummy.
- EUA through the market route's frozen carbon (bounded at ~0.08 ct/kWh by the 7-day re-levelling).
