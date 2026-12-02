# I006: supply tightness and pivotal suppliers vs the blend's level miss (2026-11-28)

**Question.** Regulators and an ifo study find that the largest generators are pivotal in many hours and price above
competitive levels when supply is tight. Does a gate-known measure of that explain the blend's day-by-window level
miss **beyond the forecast residual load (RL)**? The error anatomy (S/LEVERS.md, P/anatomy.md) puts the miss in a
shared daily/window level error, concentrated at RL ≥ 50 GW, 18–21 h and Mondays.

**Answer: no.** No tightness feature improves a walk-forward linear correction on either set. Recommendation:
**drop it; do not build it into the price trees.** Details and caveats are below.

**Both day sets have been looked at before** (61 = 09-08..11-07, fresh18 = 11-09..11-26). The test is a linear
walk-forward proxy, as in I002, so it cannot rule out a nonlinear effect inside the trees.

## 1. Data (all cached under `$SP/team/I/pivotal/`, nothing in the repo)

| source | what | use |
|---|---|---|
| ENTSO-E A80, DE_LU (`pivotal_fetch.py`) | unavailability of generation units: document mRID, version, `createdDateTime`, status (A05 active / A09 cancelled), planned (A53) / forced (A54), unit EIC and name, plant EIC and name, production type, nominal and available MW per period | outages; 2,600 documents overlapping 08-24..11-30, 1,627 of them lignite / hard coal / gas |
| ENTSO-E A80 by mRID | **all versions** of the 941 fossil documents whose latest version was created after a gate they cover | gate-time reconstruction (see 2) |
| ENTSO-E A68, DE_LU 2026 | installed capacity per production type | supply side of the extended pivotal flag; cross-check |
| SMARD power-plant list (`$SP/ext/smard/blocks.json`, BNetzA Kraftwerksliste based) | 1,956 units: unit EIC, plant EIC, fuel, net MW, status, **company** | market fleet and **owner mapping** |

- **Paging.** The A80 query returns at most 200 documents per answer; every 7-day chunk needed a second page
  (`offset`). The earlier files in `$SP/entsoe/*unavail*` are not used: `unavail_gen_DE_LU.parquet` drops rows that
  share a creation-time index, and neither file holds version history.
- **Owner mapping: possible.** The A80 messages carry no owner field: the sender is the transparency platform.
  Ownership comes from the SMARD list, matched by unit EIC, then plant EIC, then name.
  - Matching is by unit EIC, then plant EIC. The name fallback in the script never matches, because SMARD names are
    register IDs.
  - 83 of the 96 fossil A80 units are matched (36.2 GW nominal).
  - 3 are in SMARD only as non-operating or reserve (Zolling, Völklingen HKV and MKV; 0.86 GW).
  - 10 are unmatched (4.4 GW) and are ignored:
    - Bergkamen, Bexbach, Weiher and Herne 4 (2.6 GW) are network-reserve hard-coal plants (a name check against
      SMARD), so they are rightly out of the market fleet;
    - the other ~1.9 GW may be market units that are missed: Staudinger 5, Farge, GKM AG Amprion (a traction-current
      block), Nossener Brücke, HKW Nord Leipzig, Mittelsbüren 4.
    - The list is in `unit_match.csv`.
- **Owner groups:**
  - RWE = RWE Power + RWE Generation;
  - LEAG = Lausitz Energie Kraftwerke;
  - EnBW;
  - Uniper = Uniper + GKW Irsching + Datteln 4;
  - Vattenfall: no German fossil unit remains in the list (its Berlin and Hamburg plants went to BEW and Hamburger
    Energiewerke);
  - joint plants (GKM Mannheim, Irsching) are given to one owner or to "other".
- **Market fleet.** SMARD units "In Betrieb" (reserves excluded): lignite 14.83, hard coal 8.67, gas 26.10 GW
  (A68: 14.81 / 15.31 / 35.68, which includes reserves and small CHP).
  - By owner: RWE 8.83, LEAG 5.98, EnBW 4.75, Uniper 3.90, other 25.5 GW.
  - **RWE is the largest owner by available capacity on 99–100% of quarter hours**, so "largest owner" means RWE
    throughout.
- **Not obtained:**
  - **Net import capacity.** DE is in flow-based Core and has no gate-known scalar import capacity, so it is omitted.
  - **A77** (production units, plant level). It would double-count the unit-level A80 and was not fetched.

## 2. Gate-time handling

- **The rule.** For day D, a document counts with its **latest version created strictly before D's gate**. The gate
  is `meta["gate"]` of the stored npz: D-1 10:00 UTC, which is 12:00 Europe/Berlin. If that version is cancelled
  (A09), the document is dropped. Later versions are unseen. Documents first published after the gate (including
  forced outages announced on D-1 afternoon or on D) are unknown.
- **Why the history is needed.** The bulk query returns only the latest version of each document. Using it alone
  would leak where a revision came after the gate, and would lose the pre-gate version.
  - Example: Niederaußem H, forced outage, version 22 created 10-30. On 10-15 the version in force at the gate is
    version 4.
  - So all versions of the 941 affected fossil documents were fetched by mRID. All 941 answered (two transient 599
    errors were retried).
- **Unavailable MW.** Per unit and quarter hour, the unavailable MW is the largest (nominal − available) over the
  documents in force, capped at the unit's fleet MW, so overlapping messages are not double counted.
- **Change against the previous week.** D-7 is evaluated as known at **D-7's own gate**, so both sides are ex ante.
  When D-7 was seen with D's later knowledge, the change was +3.6 GW on average, because realised forced outages
  were included.
- **Effect of the history.** Without the version history, lignite availability sat at the full 14.83 GW on most days.
  With it, the median is 13.4 GW and the minimum 9.7 GW (61) / 8.5 GW (fresh).

## 3. Features (`pivotal_features.py`): per day and window (00–06, 06–10, 10–16, 16–21, 21–24), window means

- `avail_lig`, `avail_coal`, `avail_gas`, `avail_disp` (their sum): fleet minus pre-gate reported unavailability, GW.
- `d7_avail_disp`: `avail_disp` on D minus that on D-7, each at its own gate.
- `rsi_top`: residual-supply index of the largest owner = (`avail_disp` − the owner's available capacity) /
  forecast RL. RL is floored at 5 GW, since it is near 0 or negative at midday, and the index is capped at 3.
- `tight_top`: RL / (`avail_disp` − largest owner). This is the bounded inverse of `rsi_top`.
- `pivotal`: share of quarter hours with forecast RL > dispatchable capacity of all others. It uses fossil capacity
  only, as specified.
- `pivotal_ext`: the same with the A68 capacity of the other controllable types added to the supply side (biomass,
  coal gas, oil, pumped storage, run-of-river, reservoir: 29.6 GW).
- Forecast RL = `rl_trees` (the champion's tree RL, gate-known).

**Descriptive statistics:**

| | 61 | fresh18 |
|---|---|---|
| mean available fossil | 41.9 GW (lignite 13.2, coal 6.7, gas 22.0) | 44.4 GW (12.9 / 7.3 / 24.3) |
| sd over day × window, `avail_disp` | 2.6 GW | 2.7 GW |
| sd over day × window, RL | 14.6 GW | 13.9 GW |
| `d7_avail_disp` mean (sd) | +0.6 (2.4) GW | −0.1 (3.7) GW |
| `pivotal` share, mean | 0.35 | 0.40 |
| `pivotal_ext` | never fires | never fires |

**The sizing statement:** available fossil capacity moves about 2.6 GW, against 14 GW of RL. Gate-known tightness is
therefore almost entirely the RL itself, and outages add little independent variation.

## 4. Test (`pivotal_test.py`): exactly as I002

- **Target:** e[d, w] = window mean of (issued blend − actual).
- **Models**, causal walk-forward OLS on all days strictly before d:
  - M0 = window fixed effects;
  - M1 = M0 + RL;
  - M2 = M1 + x.
- **Scoring:** the correction is subtracted from the issued blend and MAE is taken over all quarter hours.
  - 61: 14-day warm-up, 47 days scored.
  - fresh18: trained on the 61 plus earlier fresh days.
- **Intervals:** 90% 7-day block bootstrap (`distill/common.py` `boot`) on the per-day differences. The fresh18
  intervals are weak (18 days, under 3 blocks).

**Reference rows**

| | 61 (47 d) | fresh18 (18 d) |
|---|---|---|
| champion blend | 1.607 | 2.173 |
| M0 intercept-only | 1.636 (+0.030 [−0.005, +0.066]) | 2.126 (−0.047 [−0.126, +0.042]) |
| M1 RL-only | 1.703 (+0.066 [+0.017, +0.126] vs M0) | 2.154 (+0.028 [+0.011, +0.045] vs M0) |

**M2 = M1 + feature (MAE change; negative = better)**

| feature | corr with e, 61 / fresh | partial corr given window and RL, 61 / fresh | 61: vs M0 | 61: vs M1 | fresh18: vs M0 | fresh18: vs M1 |
|---|---|---|---|---|---|---|
| avail_disp | −0.09 / −0.15 | −0.12 / −0.04 | +0.072 [+0.001, +0.146] | +0.005 [−0.037, +0.061] | +0.023 [−0.037, +0.077] | −0.005 [−0.053, +0.036] |
| avail_lig | −0.02 / −0.13 | −0.04 / −0.02 | +0.078 [+0.023, +0.138] | +0.011 [−0.008, +0.034] | +0.051 [+0.020, +0.083] | +0.023 [+0.003, +0.044] |
| avail_coal | −0.05 / −0.15 | −0.07 / −0.07 | +0.075 [+0.015, +0.141] | +0.008 [−0.010, +0.028] | +0.029 [−0.019, +0.069] | +0.001 [−0.031, +0.027] |
| avail_gas | −0.11 / −0.11 | −0.12 / −0.02 | +0.086 [+0.004, +0.167] | +0.019 [−0.051, +0.094] | +0.041 [−0.043, +0.141] | +0.013 [−0.062, +0.106] |
| d7_avail_disp | −0.05 / −0.05 | −0.06 / +0.05 | +0.071 [+0.007, +0.141] | +0.005 [−0.020, +0.028] | +0.051 [+0.031, +0.070] | +0.023 [+0.012, +0.035] |
| rsi_top (= rsi_RWE) | +0.01 / +0.09 | +0.14 / −0.13 | +0.066 [+0.019, +0.121] | −0.000 [−0.030, +0.032] | +0.057 [+0.029, +0.088] | +0.029 [−0.002, +0.061] |
| tight_top | +0.04 / −0.15 | +0.13 / +0.13 | +0.085 [+0.032, +0.143] | +0.019 [−0.014, +0.052] | +0.034 [−0.079, +0.127] | +0.006 [−0.088, +0.085] |
| **pivotal** | +0.08 / −0.11 | +0.13 / +0.08 | +0.050 [−0.004, +0.113] | **−0.016 [−0.038, +0.004]** (25/47 days) | +0.014 [−0.013, +0.042] | **−0.014 [−0.046, +0.021]** (10/18) |
| pivotal_ext | (constant 0) | | +0.066 [+0.017, +0.126] | 0 | +0.028 [+0.011, +0.045] | 0 |
| avail_disp + pivotal | | | +0.061 [−0.007, +0.130] | −0.005 [−0.044, +0.040] | +0.011 [−0.034, +0.052] | −0.017 [−0.052, +0.017] |
| tight_top + d7_avail_disp | | | +0.117 [+0.036, +0.216] | +0.050 [−0.009, +0.115] | +0.048 [−0.071, +0.147] | +0.020 [−0.082, +0.109] |
| avail_lig + avail_coal + avail_gas | | | +0.113 [+0.037, +0.190] | +0.046 [−0.016, +0.111] | +0.100 [−0.049, +0.285] | +0.072 [−0.066, +0.250] |

`margin` (= `avail_disp` − RL) is the same regressor as `avail_disp` once RL is in the model, and is not listed.

**Post-hoc sensitivity (not in the brief).** Because the linear RL term itself hurts, each feature was also tried
without RL (M0 + x vs M0):

| feature | 61 | fresh18 |
|---|---|---|
| pivotal | +0.028 [−0.015, +0.077] | +0.022 [−0.010, +0.057] |
| avail_disp | +0.030 [+0.011, +0.048] | +0.015 |
| tight_top | +0.059 | +0.022 [+0.015, +0.030] |

All of them are worse.

**Descriptive** (mean blend miss e in ct/kWh, issued − actual):

| | 61 | fresh18 |
|---|---|---|
| windows with `pivotal` > 0.5 | −0.12 (n 103) | −1.39 (n 35) |
| other windows | −0.38 (n 202) | −0.86 (n 55) |
| windows with RL ≥ 45 GW | +1.15 (n 26) | −2.31 (n 21) |
| other windows | −0.43 | −0.69 |

## 5. Reading

1. **Nothing beats the intercept-only correction, and no feature beats the RL-only correction by more than noise.**
   - The best is the `pivotal` flag: −0.016 [−0.038, +0.004] on 61 and −0.014 [−0.046, +0.021] on fresh18, against
     M1.
   - It is still worse than M0, because the linear RL term it sits on costs +0.066 / +0.028.
   - That is 1% of MAE, the interval straddles 0, and it sits on looked-at days. It falls far short of S's 0.10 bar.
2. **Why there is nothing to find linearly.** Gate-known supply moves about 2.6 GW, against 14 GW of RL, so every
   tightness measure is mostly RL in disguise.
   - The extended flag, with storage, hydro, biomass and oil at installed capacity, never fires: on paper RWE is never
     pivotal over RL once the other controllable capacity counts, even before imports.
   - The fossil-only flag fires in 35–40% of windows, mainly because it leaves those resources out. Read it as a
     high-RL indicator, not as a market-power measure.
3. **The `pivotal` signal points the wrong way for the hypothesis.** e = issued − actual, so a mark-up when supply is
   tight (an under-forecast) predicts a negative relation. The partial correlation of `pivotal` given window and RL
   is positive in both sets (+0.13 / +0.08). The small gain against M1 therefore comes from correcting the forecast
   down when "pivotal", not up, which is the opposite of the hypothesis.
4. **The high-RL miss changes sign between the sets**: +1.15 on 61, −2.31 on fresh18 at RL ≥ 45 GW.
   - The sign of the pivotal-window miss also differs relative to the other windows.
   - A stable mark-up effect (always under-forecast when tight) would have the same sign in both. This is the main
     evidence for "drop", more than the MAE rows.
   - The split is descriptive only, and no new candidates were added after seeing it.
5. **Caveats:**
   - the linear proxy cannot exclude a nonlinear effect inside the trees;
   - owner shares in joint plants are approximate;
   - net imports are not modelled;
   - outages first announced after the gate (most short forced outages) are by construction not in the features.

**Recommendation: drop.** Do not add outage-based supply or pivotal features to the price trees. If revisited, the only
variant worth a pre-registered tree test is `pivotal` (or `avail_disp`) as a tree input on unscreened days, since that
is the nonlinear form the linear screen cannot test. The prior from this screen is that the gain is under 0.02 ct.

## Scripts (in this folder; data under `$SP/team/I/pivotal/`)

- `pivotal_fetch.py SP [MAXREQ]`: A80 chunks with paging, plus A68. `MODE=hist` fetches the version histories (6 in
  parallel; the API takes about 10 s per mRID query). Resumable: raw answers are cached. The key is read from
  `$SP/entsoe/key` and never printed.
- `pivotal_parse.py SP`: writes `a80.parquet` (one row per version and capacity step).
- `pivotal_features.py SP`: writes `features.parquet` and `unit_match.csv`.
- `pivotal_test.py SP`: walk-forward test; writes `results.csv`. Runtime under 10 s.
