# RL_TS: the residual-load boosters without the `ts` feature (pre-registration, CF-PANEL, 2026-12-25 20:55 UTC)

Status: **pre-registered, not run.** Committed before any arm is run; the results are appended below this
section, and nothing above it changes after the runs.

## Question and what it decides

`predictor/model/residualload.py: generation_features` gives the DE residual-load boosters (tso_wind, tso_solar,
tso_load) the raw timestamp `ts`. D lies beyond the last training timestamp, so every tree routes D through its last
`ts` segment, which is fitted to the final training days (HOLD_12-27.md: a one-day TSO hold moves D = 12-21's wind
from 7.5 to 31.7 GW; with `ts` constant, from 6.0 to 6.8). This test asks whether removing that time dependence
changes the champion's forecast quality, not only its robustness to a corrupted store.

- **Decides:** whether CF-PANEL recommends to META a change to the champion's residual-load features.
- **Failure:** blend not better by the margin below. That outcome is informative too: the `ts` hazard then remains a
  robustness concern for live (guarded by the TSO completeness check), not a quality lead.

## Arms

- **(0) baseline:** the existing live_like champion runs (`$LAB_SP/cf_panel/runs_live_like/champion`), unchanged.
- **(1) ts constant:** the same harness command on the same replay snapshots, run through the scratch wrapper
  `$LAB_SP/cf_panel/hold/run_nots.py`, which sets `ts = 0` in `generation_features` for training and prediction rows.
  Only the residual-load boosters read `generation_features`; prices, Timestral and market inputs are untouched.
- **(2) ts capped at the training end: dropped, identical to (0) by construction.** LightGBM's split thresholds lie
  inside the training range, so any prediction value above the training maximum takes the same branch as the
  maximum. Capping prediction rows at the training end therefore gives bit-identical predictions to (0).

No repository code changes; the champion code on main stays as it is. Each run is one day and one process (< 20 min).

## Panel

live_like, champion:
- **IFS regime:** 18 days, 2026-12-05..12-22.
- **ICON regime:** 20 days, 2026-11-03..11-22.

38 days in all. Actual prices come from the strict npz of the same days (scratch).

## Metrics

**Primary: blend MAE (`issued`).**
- **Raw gain:** gain = MAE(0) − MAE(1) per day; mean over days, with a 90% interval from a circular 7-day block
  bootstrap (`lab/research/cf/decomp/decomp.py: block_boot`, as `score.compare` uses).
- **Pools:** reported pooled and per regime.
- **Nested, per score.compare:** each arm's blend is corrected in `score.walk_forward` (protocol v1 defaults) by
  each slow baseline B ∈ {t, regime}, and the gain is MAE(0 + B) − MAE(1 + B) on the common scored days, with the
  same bootstrap. This is pooled only, since the regime baseline needs both regimes.

**Secondary:**
- residual-load MAE (rl_trees vs the realised TSO residual load, GW);
- wind MAE and bias (rlc_base_tso_wind vs the realised TSO wind, GW);
- component MAEs (trees, timestral, market).

## Rule (set by the coordinator before any run)

Recommend to META only if all of these hold:
- pooled blend gain ≥ +0.05 ct/kWh;
- its lower 90% bound > 0;
- no regime with a point gain below −0.05.

The rule is applied to the raw gain; the nested gains are reported next to it and must not reverse its sign for a
recommendation.

---

## Results (appended 2026-12-25 21:40 UTC; the section above is unchanged)

All 38 arm-1 runs completed (one process per day, none at the budget). Gains are MAE(0) − MAE(1), so positive means
`ts` constant is better. ct/kWh, mean over days, with the 90% block-bootstrap interval.

| pool | days | blend MAE (0) | blend MAE (1) | blend gain | trees | timestral | market |
|---|---|---|---|---|---|---|---|
| pooled | 38 | 2.154 | 2.104 | **+0.050 [−0.077, +0.159]** | −0.014 [−0.261, +0.193] | +0.034 [−0.018, +0.085] | +0.053 [−0.031, +0.126] |
| ICON (11-03..11-22) | 20 | 2.123 | 2.023 | +0.101 [+0.013, +0.186] | +0.057 | +0.027 | +0.106 [+0.043, +0.171] |
| IFS (12-05..12-22) | 18 | 2.188 | 2.194 | −0.005 [−0.224, +0.188] | −0.093 | +0.043 | −0.006 |

Nested, per score.compare (walk_forward on the full live_like panel, scored on the 38 days; corrections for arm 1 are
fitted on a history that is arm 0 before the test days, a limitation):

| baseline B | MAE(0+B) | MAE(1+B) | gain |
|---|---|---|---|
| t | 2.135 | 2.065 | +0.069 [−0.063, +0.183] |
| regime | 2.017 | 1.994 | +0.023 [−0.078, +0.113] |

Secondary (GW, MAE against the realised TSO figures):

| | wind (0 → 1) | solar | load | residual load (rl_trees) | wind bias |
|---|---|---|---|---|---|
| ICON | 1.72 → 1.67 | 0.55 → 0.49 | 1.21 → 1.60 | gain +0.14 [−0.17, +0.45] | +0.44 → −0.40 |
| IFS | 1.89 → 2.09 | 0.38 → 0.35 | 1.77 → 2.41 | gain −0.54 [−1.06, −0.05] | −0.85 → −1.58 |

Mean absolute blend move between arms: 0.45 ct/kWh.

### Verdict under the rule: **not recommended.**

- **Mathematical:** the pooled gain is +0.0504, at the +0.05 threshold. Its lower 90% bound is −0.077, so the rule's
  "lower bound > 0" fails. No regime loses more than 0.05 (IFS −0.005), so that condition holds. The nested gains
  (+0.069 and +0.023) keep the sign but also include zero.
- **Correspondence with the intended change:** removing `ts` makes the residual-load forecast worse, not better.
  Load MAE rises in both regimes (1.21 → 1.60 and 1.77 → 2.41 GW): `ts` carries a slow drift in load level that the
  weather and calendar features cannot see. Wind is about unchanged (ICON) or worse (IFS), and the wind bias moves
  down by about 0.8 GW.
- **The strongest trivial reading:** the ICON-era blend gain (+0.10, mostly through the market component) comes with
  a residual-load forecast that is no better. It is therefore a change in how the price models map a different RL
  input, not a better input. On 20 days that is as likely a re-draw as an improvement, and it does not carry over to
  the IFS regime.
- **What stands:** the robustness finding of HOLD_12-27.md. With `ts`, D's residual-load forecast follows the last
  training days' TSO targets, so a corrupted or repeated TSO value at the end of the store carries straight into D. The
  live TSO completeness check is what guards against it.
- **Not tested:** removing `ts` from the wind booster only, keeping it for load. The wind MAE above gives no reason to
  expect an accuracy gain from that; its only case would be robustness, and the check already provides that.

Record: **abandoned as a quality change** (`ts` removal from the generation boosters). Scratch: `$LAB_SP/cf_panel/rlts/`
(`analyse.py`, `days.csv`, `summary.json`; the arm-1 npz in `runs/`).
