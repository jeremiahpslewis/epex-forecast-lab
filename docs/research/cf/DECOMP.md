# CF-DECOMP: the common factor in the forecast errors (working document)

Status: v0, 2026-12-23. This version covers the live midnight-gate record only (14 days, post hoc). The backtest panel
from CF-PANEL replaces it as the main sample once it is ready. No prices or QH errors are in this repository. The code
under `lab/research/cf/decomp/` keeps them in scratch (`$CF_SCRATCH`).

## 1. Decomposition and estimators

e_{m,d,q} = f_{m,d,q} − y_{d,q} = α_d + β_{d,w(q)} + ε_{m,d,q}

- q is a local quarter hour of D.
- w(q) is one of A's five local windows: 00-06, 06-10, 10-16, 16-21, 21-24.
- All estimators are medians, so each oracle correction is the MAE-optimal one for the quantity it removes.

The estimators (`decomp.py`):

- **α_pool[d]**: the median over members m ∈ M and the quarter hours of d of e. The common daily level error.
- **α\*[d]**: the median over q of e_blend. This is the blend's own MAE-optimal level shift and the headline target.
- **β_pool[d,w]**: the median over m ∈ M and q ∈ w of (e − α_pool[d]).
- **β\*[d,w]**: the same as β_pool for the blend alone.
- **β per QH**: the median over m of (e − α_pool), taken QH by QH. It is near-tautological when the blend's components
  make up M, so it is reported for completeness only.

M is the three champion members (trees, Timestral, market), the components of the issued blend. An extended set with
the shadows, app and upstream will be reported on the panel.

The shares of the blend's absolute error are sequential: the drop in MAE when α is removed, then β. MAE is not
additive, so the order α → β is a convention.

## 2. Gate availability of the blend's own past errors (correction to the brief)

The forecast for D−1 was issued at D−2 00:00, and D−1's DE day-ahead prices clear on D−2 at about 12:45 CET (SDAC). The
champion's own snapshot for D already holds DE prices through D−1 23:45 (`docs/results/BIAS_DIAG_2026-12.md` §7;
`docs/DESIGN.md` §1a "Timing"). So **the full realised error of D−1, and of every earlier day, is gate-known for D.**
α_{D−1} is gate-known, not partly known.

This makes a null predictor that every candidate must beat. The scorer uses it as **M0**: the intercept-only LAD in the
same walk-forward harness, which tracks the blend's own median bias over the training window.

Prior evidence on M0-type corrections (TRIALS S005, C005, C008): rolling and expanding bias corrections of the blend
were flat walk-forward on Sep–Nov (best +0.018 [−0.020, +0.060]).

## 3. Live record, D = 2026-12-10..12-24 (in sample, post hoc, 14 days with the champion)

12-20 is excluded because the champion did not run. The intervals are 90 % circular 7-day block bootstraps over only
14 days, about two blocks, so read them as rough.

| oracle correction of the blend | blend MAE | gain |
|---|---|---|
| none | 2.071 | — |
| perfect α_pool | 1.332 | +0.739 [+0.659, +0.819] |
| perfect α* | 1.328 | +0.743 [+0.663, +0.823] |
| perfect β_pool (5 windows) alone | 1.784 | +0.287 [+0.180, +0.395] |
| α_pool + β_pool (windows) | 0.710 | +1.361 [+1.225, +1.497] |
| α* + β* (windows) | 0.658 | +1.413 [+1.249, +1.578] |
| α_pool + β per QH | 0.287 | (near-tautological) |

The sequential shares of the blend's |e| are α 36 %, β (5 windows) 30 % and the rest 34 %.

The correlation across days of the members' own level errors (median over QH) is trees–Timestral 0.36, trees–market
0.66 and Timestral–market 0.57. That is lower than the 0.75–0.9 of Sep–Nov in `docs/results/P/anatomy.md`, which
used means rather than medians.

The autocorrelation of α* at lags 1, 2, 3 and 7 is −0.35, −0.26, +0.18 and +0.22, which is noise at n = 14.

On these days most of α is a persistent positive bias: mean α* is +1.6 ct/kWh, the bias of `BIAS_DIAG_2026-12.md`.

- A trailing median of α* over the last k gate-known days gains +0.17 (k = 1), +0.38 (k = 3), +0.44 (k = 5) and
  +0.45 [+0.29, +0.61] (k = 7) on 13 days.
- M0 in the scorer (expanding, at least 4 training days) gains +0.55 on 10 days.
- These are post hoc, in a regime already diagnosed as biased, and contrary to the Sep–Nov evidence above. The panel
  decides whether M0 is worth anything in general.

Partial information (`decomp.partial_info`) on these days is dominated by the mean bias. A signal of zero correlation
with α* still "gains" +0.57, because the in-sample mean of α* is itself an oracle. On the panel the curve is computed on
α* minus its walk-forward M0 prediction, the part that M0 does not already remove.

**Splitting December's α\* into input errors and the remainder (2026-12-23; 14 live days, post hoc).**

The champion's RL inputs are compared with the TSO day-ahead figures for D, which are an oracle: the forecast is scored
against them, and they are not gate-known. The errors are mean GW per day; the price channel is converted at a fixed
sensitivity rather than fitted on December.

| | mean error, GW | price channel at 0.25 ct/kWh per GW | at 0.39 (trees' sensitivity) |
|---|---|---|---|
| load | +1.65 | +0.41 | +0.64 |
| wind (forecast − TSO, enters RL with −) | −0.73 | +0.18 | +0.28 |
| solar | +0.05 | −0.01 | −0.02 |
| trees' RL in all | +2.32 | +0.58 | +0.91 |
| **α\* (blend)** | | **+1.58** | **+1.58** |
| remainder (price mapping, given the RL error) | | **+1.00** | **+0.67** |

- The 0.25 ct/kWh per GW is the blend's response to a weather-driven RL shift in CF-REVISIONS' full-harness A/B
  (`REVISIONS.md` §4). A LAD fit within December gives 0.17, which would leave a remainder of +1.18.
- Across days, α\* is unrelated to the same-day RL error: the correlation is 0.05, and 0.02 with the load error.
  So the RL channel explains at most part of December's mean offset, and none of its day-to-day variation.
- **Two frames, the same arithmetic.** The first version of this note (f42a776) claimed that CF-REVISIONS
  double-counted, and that the IFS switch could contribute at most the wind part (+0.18 to +0.28). **That claim is
  withdrawn.** It confused an error measured against the truth with a change measured against the ICON
  counterfactual. Both frames are given here.
  - **(A) Against the truth: which errors exist in December.** The RL inputs carry +0.58 (load +0.41, wind +0.18),
    and the price models given their inputs carry +1.0. This is the table above.
  - **(B) Against the ICON counterfactual: what the IFS switch changed.** The A/B shift of +2.88 GW RL is taken to
    transfer to December. On ICON, December's RL error would then have been 2.32 − 2.88 ≈ −0.56 GW, and α\* about
    1.58 − 0.72 = +0.86. The switch added about **+0.7**. Under ICON the boosters would have over-forecast wind by
    about 2.2 GW (−0.73 + 2.9), and the resulting too-low RL, worth about −0.55, partly offset the price models'
    positive level bias. IFS removed that offset.
  - The split in frame B under that assumption is IFS +0.7, holiday load +0.41, and a remainder of +0.45, the +1.0
    price bias less the −0.55 from ICON's wind. *Superseded by the measurement below: IFS +0.3.* It rests on the November A/B transferring
    to December; the native ICON-EU rerun of December days is the direct test. The strongest doubt about the transfer: the 27-day Sep–Nov midnight backtest on ICON had a wind bias of only +0.54 GW (`BIAS_DIAG_2026-12.md` §3), so a +2.2 GW ICON wind over-forecast in December is an assumption, not an observation. If ICON's December wind bias was nearer +0.5, the IFS part shrinks to about +0.3.
- **The mechanism is not a mapping calibrated to ICON's errors.** The price models never see ICON's RL errors in
  training. `ResidualLoad.get_data` (`predictor/model/residualload.py`) "delivers the published figure where there is
  one and its own forecast everywhere else". Every training day before the cutoff has published TSO figures, so the
  trees are trained on published RL. Timestral's RL covariate history is published as well
  (`timestralblend.py`, "as published and forecast"), and the market route's shift is computed "with the published
  residual load" (`marketmodel.py`). The offset in frame B is two errors cancelling: ICON's wind over-forecast and the
  price models' level bias. It is not calibration.
- **Measured (CF-REVISIONS, native ICON-EU December reruns, 2026-12-23).** The champion was rerun at the midnight gate
  on 12-12, 12-14, 12-18 and 12-21, once with native ICON-EU and once with IFS. These four days settle the transfer
  question, and frame B with the measured size is the reading.

  | IFS minus native ICON, 4 days | value |
  |---|---|
  | trees' RL | +2.74 GW (the November RL substitution reproduces) |
  | blend level | **+0.31** ct/kWh (frame B assumed +0.7) |
  | blend MAE | 2.43 with ICON, 2.21 with IFS (IFS better on these days) |
  | blend median bias | +1.33 with ICON, +1.80 with IFS |
  | RL bias against TSO | −1.35 GW with ICON, +1.39 GW with IFS |

  The IFS part of December's α\* is therefore about **+0.3**, the caveat case above. With load at +0.41, the
  remainder in the price mapping is about **+0.9**.
  - The blend's response to RL is weaker in December: 0.31 / 2.74 ≈ 0.11 ct/kWh per GW, against 0.25 in the November
    A/B.
  - At 0.11, frame A's RL channel would be about +0.26 and the mapping part about +1.3. `decomp.RL_SENS` stays at 0.25
    (the A/B value) as the default, and results are also reported at 0.11 where it matters.
  - Even with ICON, the blend ran +1.33 too high on these days while RL was −1.35 GW too low.
- **Reading.** Most of December's offset sits in the price models' level given their inputs, with holiday load second.
  B0's December gain is therefore not mainly compensating the weather artefact. The mapping bias does not depend on
  the weather source, and it is the target for gate-known fuel or market signals. December stays a separate regime in
  every panel result.

**RL-adjusted α (the price-mapping target).**

`decomp.rl_adjusted(P)` replaces the blend by blend − 0.25 · (trees' RL − TSO day-ahead RL for D), QH by QH. The
median error of that series is the price-mapping error given the TSO's RL. It is an oracle target, because the TSO
figures for D are published after the gate, so gains scored against it are diagnostic, never deployable.

On the 14 live days:

| quantity | value |
|---|---|
| α\* | +1.58 |
| RL channel | +0.58 |
| mapping α_adj, mean | +1.04 |
| mapping α_adj, sd | 1.11 (α\*'s own sd: 1.01) |
| ACF of α_adj, lags 1/2/7 | +0.03 / −0.42 / +0.39 |
| M0 against α_adj | +0.11 [−0.10, +0.32] (against α\*: +0.55) |

Once the RL channel is removed, the remaining level error is noisier from day to day, and own-bias tracking captures
much less of it.

**Weather regime.** All 14 live days fall in the IFS-only regime. The S3 bucket has had no ICON since 11-30, so the
live weather has been IFS-only from about D = 12-10 (CF-REVISIONS, via the coordinator). The live-record numbers above
are therefore conditional on that regime. `decomp.weather_regime` flags each day, and every panel result will be
split by the flag where both regimes occur.

## 4. Protocol v1 (`lab/research/cf/decomp/score.py`)

- **Candidate.** A day-level feature table X, indexed by delivery day D. Each column is gate-available for D, and its
  spec documents how that is known.
- **Model.**
  - `level`: f' = f − (b0 + x_D'b), one LAD fit on all QH rows of the training days.
  - `window`: one such fit per window of A.
  - The fit minimises Σ_d Σ_q |e_{d,q} − b0 − x_d'b| + λ‖b‖₁. This is the MAE of the corrected forecast, so the
    estimator is the conditional median. Features are z-scored on each training set and the intercept is not
    penalised.
- **Walk-forward.**
  - train(D) = {d ≤ D − known_lag}, with known_lag = 1 by default (§2), optionally limited to a rolling window.
  - A day needs at least `min_train` training days, 28 by default; days without enough history are not scored.
  - The model is refitted every `refit` days, daily by default.
  - Features of D and later never enter a fit for D. Purging beyond known_lag is not needed for a day-ahead target
    whose outcome is fully observed by the next gate.
- **Score.**
  - The headline is the mean over scored days of the daily blend MAE.
  - Gains are reported against no correction and against M0, each with a 90 % circular 7-day block bootstrap.
  - **The increment over M0 is the value of the features.** M0 is the null the brief calls B0 (confirmed by the
    coordinator, 2026-12-23). For reference, the rolling 7-day median form of B0 is also computed (`own_error_features`,
    `alpha_med7`).
- **Fragility.** `fragile(X)` uses x_{D−1} for D, as if every feature were published a day later. A gain that
  disappears is reported as fragile.

## 5. Spec registry

`docs/research/cf/specs/`:

- `schema.json` documents the fields.
- `lab/research/cf/decomp/spec_validate.py` validates them: structure, publication-time evidence per feature, protocol
  version, known_lag ≥ 1, and a forward window of at least 28 days.
- With `--freeze-check` it also verifies that the spec and its code commit are on `origin/main`, that the spec was added
  there before the gate of `forward.start_day`, and that it has not changed since. An amendment needs a new spec_id.
- `EXAMPLE-CF-DECOMP-000.json` is a template and is never scored.

## Results to abandon (running list)

- *Frame B's transfer assumption (IFS ≈ +0.7 in December, carried over from the November A/B)*: rejected by the native ICON-EU December reruns, which give +0.31 (§3).
- *Claim (f42a776): "the IFS switch's contribution to December's α\* is bounded by the wind part, +0.18 to +0.28; CF-REVISIONS double-counts."* Withdrawn 2026-12-23: it measured against the truth where the question is about the ICON counterfactual (§3, two frames).
