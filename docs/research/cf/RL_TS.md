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
