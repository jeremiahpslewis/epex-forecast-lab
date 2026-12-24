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

The forecast for D−1 was issued at D−2 00:00, and D−1's DE day-ahead prices are published on D−2 by about 13:40 Berlin (SDAC; Nord Pool updatedAt 13:01–13:37, MARKETS.md). The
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
- **Slow baselines** (rule adopted 2026-12-23 on CF-FUEL's proposal). On a window that contains a level step, any
  slowly moving feature beats a slow M0. On the 30-day panel, a day index gains +0.29 over M0 and an IFS dummy +0.31.
  So every candidate also reports, with `score.compare(P, X, baselines=('t', 'regime'), regime=1 − icon_share_DE)`:
  - `gain_vs_<B>`: X alone against the baseline B alone;
  - **`gain_nested_<B>`: X + B against B alone, which is the headline.**

  B is either `t` (the day ordinal) or `regime` (1 − `icon_share_DE` from `load_manifest`). The regime is gate-known:
  the run records which weather model it read.

  A feature that is constant on a training set, such as the regime dummy before the first IFS day, gets no slope in
  that fit, so it cannot extrapolate an arbitrary value.

  On the strict panel with the outlier days, the regime baseline is unstable. Its first IFS fits extrapolate from the
  mixed day 12-03 (MAE 6.5 on 22 days). Report it without those days.

  Example on the 30-day strict panel without the outlier days, for the own-error lag-1 feature (`min_train = 7`,
  17 days; reproducible from commit 722101e on):

  | comparison | gain |
  |---|---|
  | against M0 | +0.140 [+0.079, +0.203] |
  | nested over t | −0.016 [−0.043, +0.011] |
  | nested over regime | +0.025 [−0.016, +0.064] |

  The regime dummy alone beats M0 by +0.272. An earlier version of this example reported 18 days, and those figures
  did not reproduce.
- **Solver.** `lad_fit` solves the LP dual: p constraints, with bounded dual variables. It is about 40× faster than
  the primal and gives the same coefficients to machine precision, with and without λ. An intercept-only fit is the
  exact median.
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

## 6. Strict panel, D = 2026-11-23..12-22 (30 days; CF-PANEL, data main 6da8e40; backtest, post hoc)

The champion was run at the midnight gate on strict weather vintages, at least 48 h old at valid time.

- Weather regime is taken from the manifest's `icon_share_DE`: ICON through 12-02 (10 days), mixed on 12-03, and
  IFS-only from 12-04 (19 days).
- Every mean is given with and without the outlier days 12-03..12-06 (PANEL.md). On 12-03 every member missed by 18 to
  27 ct/kWh.
- Thirty days is too short for walk-forward fits with `min_train = 28`. The M0 rows use `min_train = 7`, and no spec
  is frozen on this sample.

### 6.1 Decomposition (champion blend; M = the three champion members)

| | all 30 | excluding 12-03..06 (26) | ICON (10) | IFS, excluding outliers (16) |
|---|---|---|---|---|
| blend MAE | 2.770 | 2.125 | 2.038 | 2.179 |
| perfect α\* | +0.736 [+0.547, +0.923] | +0.614 [+0.411, +0.833] | +0.700 [+0.379, +1.008] | +0.560 [+0.418, +0.705] |
| perfect β (5 windows) alone | +0.309 | +0.373 | | |
| perfect α\* + β\* | +1.730 | +1.300 | | |
| shares α / β / rest | 26 / 34 / 40 % | 29 / 31 / 40 % | 34 / 28 / 37 % | 25 / 32 / 42 % |
| α\* mean (sd) | −0.23 (4.50) | +0.40 (1.84) | **−1.08** (1.92) | **+1.32** (1.05) |
| member level-error correlation (trees–Timestral, trees–market, Timestral–market) | 0.96, 0.94, 0.96 | 0.79, 0.84, 0.82 | 0.90, 0.85, 0.86 | 0.36, 0.69, 0.59 |
| ACF of α\*, lags 1/2/7 | +0.12 / −0.07 / +0.11 | +0.51 / +0.29 / +0.46 | | |

- **Extended member set.** Adding `matched`, `matchedifs` and upstream to the pooled median barely changes the
  oracles: perfect α_pool gains +0.721 on all 30 days and +0.598 without the outliers.
- **Upstream is the least common member.** Its level error correlates 0.55–0.65 with the champion members, excluding
  the outliers.
- **The sample is dominated by four days.** The sd of α\* is 4.50 with them and 1.84 without them. Everything below
  uses the 26 days unless stated.

**matchedifs caveat (CF-REVISIONS §4e).** In the IFS-only regime matchedifs' ICON−IFS spread features are
degenerate, so its statistics after 12-03 are flagged. Removing it from the extended set on the IFS days 12-07..12-22
changes the pooled oracles by at most 0.02:

| panel | α_pool gain with / without matchedifs | β_pool gain with / without matchedifs |
|---|---|---|
| strict | 0.546 / 0.541 | 0.455 / 0.446 |
| live-like | 0.565 / 0.560 | 0.428 / 0.408 |

From now on the extended set leaves matchedifs out after 12-03.

### 6.2 Fidelity to the live record

On the 12 days that both the strict panel and the issued live record cover (12-10..12-22, champion present):

| | strict | live |
|---|---|---|
| blend MAE | 2.138 | 2.126 |
| shares α / β / rest | 34 / 32 / 34 % | 35 / 31 / 33 % |
| α\* mean (sd) | 1.66 (0.94) | 1.68 (0.94) |

The two α\* series correlate 0.88, and their days differ by 0.35 on average. On these days the strict panel
reproduces the live decomposition, and the staler strict weather explains almost none of α. The live_like panel will
test this properly.

### 6.3 The level bias changes sign with the regime

| regime | RL error, GW | α\* | RL channel at 0.25 / 0.11 | mapping α_adj at 0.25 / 0.11 |
|---|---|---|---|---|
| ICON (11-23..12-02) | −2.94 | −1.08 | −0.73 / −0.32 | **−0.42 / −0.75** |
| IFS (12-04..12-22, excluding outliers) | +1.27 | +1.32 | +0.32 / +0.14 | **+1.05 / +1.21** |

- The price-mapping error given the TSO's RL is negative in late November and positive in December. It is not a
  stable model bias.
- The native ICON December reruns (§3) put the December mapping bias at about +1.3 even with ICON weather. So the sign
  change follows the calendar, not the weather source, unless the zone weather matters more than the A/B found.
- **Lead for CF-MARKETS, post hoc and exploratory, not a candidate.** Over the 26 days, α\* correlates with the
  gate-known 7-day trend of the daily mean DE price at −0.44, and α_adj at −0.40. The trend is the price of D−1 minus
  the mean of D−8..D−2. Falling prices go with forecasts that are too high, as if the models lag the price level.
  - At 3 days the correlation is −0.21, and at 1 day −0.12.
  - At ρ ≈ 0.4 the partial-information curve gives about +0.06 of the +0.56 bound, below the ρ ≥ 0.5 bar.
  - The sample has a regime switch inside it, so this is a direction to test on the long panel and nothing more.

### 6.4 M0 / B0 on the panel

| | n | gain vs none |
|---|---|---|
| M0 expanding, all | 23 | −0.011 [−0.143, +0.115] |
| M0 expanding, excluding outliers | 19 | −0.022 [−0.154, +0.106] |
| M0 rolling 28 d | | about the same |
| own-error features (lag 1 + trailing-7 median), excluding outliers | 11 | +0.199 [+0.091, +0.308]; +0.067 [−0.032, +0.165] beyond M0 |
| M0 on the RL-adjusted target, excluding outliers (diagnostic) | | +0.107 [+0.041, +0.176] at 0.25; +0.060 [−0.020, +0.136] at 0.11 |

- Across the ICON→IFS switch, the expanding own-bias correction is worthless, because the bias changes sign.
- This agrees with S005 and C005 and with §2's warning. The live record's +0.55 was a within-regime result.

### 6.5 Partial information (26 days, net of M0)

The perfect residual is worth +0.56. A signal with ρ = 0.3, 0.5 or 0.7 recovers +0.024, +0.094 or +0.241 with
regression shrinkage, about 4 %, 17 % and 43 %. This repeats the live curve: weak signals are worth almost nothing.

## 7. Live-like panel and the staleness split (30 days, D = 11-23..12-22; data main 305804c; backtest, post hoc)

The live-like panel uses the newest S3 run published before the gate, the same path as live. It is the headline for
the S3 span, and strict (§6) is the robustness check. Its manifest puts 12 days in ICON (through 12-04) and 18 in IFS.

### 7.1 Decomposition (live-like)

| | all 30 | excluding 12-03..06 (26) | ICON, excluding outliers (10) | IFS, excluding outliers (16) |
|---|---|---|---|---|
| blend MAE | 2.765 | 2.053 | 1.900 | 2.148 |
| perfect α\* | +0.734 [+0.556, +0.912] | **+0.587 [+0.383, +0.787]** | +0.595 [+0.266, +0.922] | +0.582 [+0.461, +0.694] |
| perfect β (5 windows) alone | +0.291 | +0.325 | | |
| perfect α\* + β\* | +1.765 | +1.290 | | |
| shares α / β / rest | 26 / 36 / 38 % | 28 / 33 / 39 % | 31 / 31 / 38 % | 27 / 33 / 40 % |
| α\* mean (sd) | −0.13 (4.69) | +0.52 (1.84) | −0.89 (1.98) | +1.40 (1.06) |
| member level-error correlation | | | 0.92, 0.90, 0.89 | 0.41, 0.70, 0.64 |
| ACF of α\*, lags 1/2/7 | | +0.50 / +0.25 / +0.31 | | |

| own-bias models, excluding outliers | n | gain |
|---|---|---|
| M0 expanding | 19 | +0.040 [−0.067, +0.146] |
| own-error lag 1 + trailing-7 median | 11 IFS days only | +0.242 [+0.153, +0.329] vs none; +0.151 beyond M0 |

The second row is a within-regime result; see §6.4 and the slow-baseline rule in §4.

On the RL-adjusted target, excluding outliers, α_adj is +0.52 (sd 1.51) at 0.25 ct/kWh per GW. M0 against it gains
+0.110 [+0.040, +0.178].

### 7.2 Staleness: strict minus live-like on the same days

| days | n | blend MAE strict → live-like | ΔMAE | α\* mean strict / live-like | mean abs. difference in α\* | correlation of the two α\* series | trees' mean abs. RL error strict → live-like |
|---|---|---|---|---|---|---|---|
| all | 30 | 2.770 → 2.765 | +0.005 [−0.087, +0.088] | −0.23 / −0.13 | 0.35 | 1.00 | 2.49 → 1.74 GW |
| excluding outliers | 26 | 2.125 → 2.053 | **+0.072 [+0.012, +0.128]** | +0.40 / +0.52 | 0.29 | 0.98 | 2.50 → 1.71 GW |
| ICON, excluding outliers | 10 | 2.038 → 1.900 | +0.137 [+0.041, +0.241] | −1.08 / −0.89 | 0.29 | 0.98 | 2.94 → 1.88 GW |
| IFS, excluding outliers | 16 | 2.179 → 2.148 | +0.031 [−0.040, +0.105] | +1.32 / +1.40 | 0.29 | 0.92 | 2.22 → 1.61 GW |

**Reading.** Staler weather costs the blend about 0.07 ct/kWh of MAE, and about 0.14 with ICON, and it adds about
0.8 GW to the trees' absolute RL error. It leaves the common daily level almost unchanged: the two α\* series correlate
0.92–0.98, and the share of var(α\*_strict) explained by staleness is about 0 (−0.06 to +0.01).

So the common level error is not a weather-staleness effect. Fresher weather fixes the days' RL and shape errors, not
their level. This agrees with §3 and §6.3: the level error sits in the price mapping, and its sign changes with the
calendar.

### 7.3 Staleness in the ICON era, D = 09-25..11-22 (live-like 89-day panel, data main 53802f1; backtest, post hoc)

CF-PANEL found the two modes differ about three times as much in the ICON era as in December. The split below
redoes §7.2 on that span, with the same estimator (α\* = daily median of the champion blend's QH errors). d = α\*_strict
− α\*_live-like.

| days | n | blend MAE strict → live-like | ΔMAE | α\* mean s / l | d mean (sd) | mean abs. d | corr(α\*_s, α\*_l) | var(d) / var(α\*_s) | 1 − var(α\*_l)/var(α\*_s) | perfect α\* strict / live-like |
|---|---|---|---|---|---|---|---|---|---|---|
| ICON era, 09-25..11-22 | 59 | 1.872 → 1.761 | **+0.112 [+0.007, +0.221]** | −0.42 / −0.34 | −0.08 (0.52) | 0.40 | 0.94 | 0.12 | +0.14 | +0.488 [+0.353, +0.616] / +0.432 [+0.305, +0.560] |
| 11-23..12-02 | 10 | | +0.137 | | −0.19 (0.35) | | 0.98 | 0.03 | | +0.700 / +0.595 |
| IFS, 12-07..12-22 | 16 | | +0.031 | | −0.09 (0.42) | | 0.92 | 0.16 | | +0.560 / +0.582 |
| all, excl. 12-03..06 | 85 | 1.950 → 1.850 | +0.100 [+0.023, +0.177] | | −0.09 (0.48) | | 0.96 | 0.08 | | +0.526 [+0.422, +0.622] / **+0.479 [+0.377, +0.582]** |

Reconciliation with CF-PANEL's figures (MAE 1.872 / 1.761, mean |QH difference| 0.72, d_alpha +0.146, sd 0.62): I
reproduce all of them on 09-25..11-22 when the daily level is the *mean* error and the sign is live-like − strict
(strict − live-like: −0.146, sd 0.622). With the median, which is the MAE-consistent level used throughout this
document, the difference is −0.082 (sd 0.52). There is no disagreement, only two estimators and two sign conventions.

**Restated reading for §7.** Staleness matters more for the level in the ICON era than in December, but it is still a
minor part of α. With ICON, staler weather explains about 12–14 % of var(α\*) and the two series correlate 0.94. In
December it explains about 0–3 %. The perfect-α oracle is about 0.06 smaller in live-like (+0.43 against +0.49 in the
ICON era; +0.48 against +0.53 over the 85 days), so roughly a tenth of the strict panel's α bound is an artefact of the
strict mode's staler weather and is not available live. Most of the MAE gain from fresher weather (+0.11) sits in the
RL and shape errors, not the common level. The conclusion of §7.2 stands in direction and is qualified in size: the
common level error is mostly not weather staleness, and the headline bound for 09-25..12-22 is the live-like one,
+0.48 [+0.38, +0.58].

## 8. Strict panel, 89 days, D = 2026-09-25..12-22 (data main e1530cc; backtest, post hoc)

Prices were missing because energy-charts returned 503 for about 30 minutes, so the scratch price cache was seeded
from SMARD (BNetzA chart_data 4169, DE-LU, quarter hours). SMARD is identical to energy-charts on the 5,088 quarter
hours where both are held (maximum absolute difference 0.0). 12-20, which is missing on SMARD, was taken from
energy-charts.

The regimes are ICON on 69 days, IFS on 19 and mixed on 1 (12-03). "Excl." leaves out 12-03..06, giving 85 days.

### 8.1 Decomposition (champion blend)

| | all 89 | excl. (85) |
|---|---|---|
| blend MAE | 2.175 | 1.950 |
| perfect α\* | +0.571 [+0.463, +0.676] | **+0.526 [+0.422, +0.622]** |
| perfect β (5 windows) alone | +0.343 | +0.364 |
| perfect α\* + β\* | +1.257 | +1.104 |
| shares α / β / rest | 26 / 30 / 44 % | 26 / 28 / 45 % |
| α\* mean (sd) | −0.36 (2.87) | −0.17 (1.67) |
| ACF of α\*, lags 1/2/3/7 | +0.10 / −0.07 / −0.03 / +0.06 | +0.24 / +0.09 / +0.17 / +0.05 |
| member level-error correlation | 0.90, 0.90, 0.91 | 0.74, 0.79, 0.79 |

By month, excl.:

| month | n | blend MAE | α\* mean | α\* sd | perfect-α\* gain |
|---|---|---|---|---|---|
| Sep (from 09-25) | 6 | 1.48 | −0.34 | 0.61 | 0.14 |
| Oct | 31 | 1.86 | −0.46 | 1.57 | 0.56 |
| Nov | 30 | 2.02 | −0.55 | 1.82 | 0.55 |
| Dec | 18 | 2.13 | **+1.03** | 1.29 | 0.55 |

The oracle is about 0.55 in every full month. October and November run slightly low and December high.

### 8.2 Walk-forward baselines (`min_train = 28`, excl.; 39 common scored days, 10-27..12-22)

| model | gain vs none |
|---|---|
| M0 expanding | +0.019 [−0.009, +0.042] |
| M0 rolling 28 d (`min_train = 20`) | +0.031 [−0.025, +0.087] |
| M0 rolling 14 d (`min_train = 14`) | +0.046 [−0.040, +0.144] |
| day index t | +0.021 [−0.059, +0.094] |
| regime dummy | +0.071 [−0.001, +0.162] |
| own α lag 1 | +0.038 [−0.007, +0.088] |
| own trailing-7 median | +0.020 [−0.018, +0.055] |
| own lag 1 + trailing-7 median | +0.033 [−0.023, +0.091] |

Nested increments (`score.compare`, excl.):

| | n | vs M0 | nested over t | nested over regime |
|---|---|---|---|---|
| own lag 1 | 55 | +0.038 [−0.000, +0.080] | +0.027 [−0.005, +0.064] | +0.009 [−0.005, +0.026] |
| own trailing-7 median | 49 | +0.008 | −0.023 | −0.009 |
| both | 49 | +0.034 | −0.005 | −0.006 |

With the outlier days the regime baseline breaks down (MAE 3.8), because the mixed day 12-03 drives its first IFS fit.
Every own-error and slow baseline is then within ±0.02 of zero.

**Reading.** On 89 days nothing in the blend's own past errors predicts the next day's level beyond about
0.04 ct/kWh, and no interval excludes zero at that size.

- The live record's +0.55 for M0 was a December-only result (abandon list).
- The regime dummy's +0.07 is one level step, fitted after it happened.
- The 0.75 ct/kWh bound of the brief is about 0.53 on this panel without the outliers, and the gate-known own-error
  information captures under a tenth of it.

### 8.3 Partial-information bar (excl., net of walk-forward M0; bound +0.588)

| ρ (signal vs residual α) | R² | gain with regression shrinkage | best λ (optimistic) |
|---|---|---|---|
| 0.3 | 0.09 | +0.024 | +0.043 |
| 0.5 | 0.25 | +0.093 | +0.114 |
| 0.7 | 0.49 | +0.233 | +0.243 |
| 0.9 | 0.81 | +0.438 | +0.439 |

The bar is unchanged from the short samples. A predictor needs ρ ≥ 0.5 against α net of M0 to be worth 0.1 ct/kWh,
and ρ ≈ 0.3 is worth about 0.02. For comparison, the best blending lever under study (AGENDA item 1) is worth 0.054.

## 9. Strict panel, 120 days, D = 2026-08-25..12-22 (data main cb724ec; backtest, post hoc)

The days 08-25..09-24 add API weather (`weather_vintage_source = api`, 31 days) to the S3 span of §8. Their prices came
from SMARD, as in §8. matchedifs is not used on 08-25..09-24 or after 12-03, because it had little IFS history at
first and its spread features are degenerate later. "Excl." again leaves out 12-03..06.

| | all, excl. (116) | API days (31) | S3, excl. (85; §8) |
|---|---|---|---|
| blend MAE | 1.914 | 1.816 | 1.950 |
| perfect α\* | **+0.481 [+0.400, +0.563]** | +0.358 [+0.268, +0.448] | +0.526 [+0.422, +0.622] |
| perfect β (5 windows) alone | +0.366 | +0.369 | +0.364 |
| perfect α\* + β\* | +1.053 | +0.914 | +1.104 |
| shares α / β / rest | 25 / 28 / 47 % | 19 / 28 / 52 % | 26 / 28 / 45 % |
| α\* mean (sd) | −0.13 (1.61) | −0.03 (1.45) | −0.17 (1.67) |
| ACF of α\*, lag 1 | +0.23 | +0.17 | +0.24 |
| member level-error correlation | 0.73, 0.79, 0.80 | 0.72, 0.82, 0.88 | 0.74, 0.79, 0.79 |

On the API days the level part is smaller than the window shape part.

CF-PANEL's source check (PANEL.md) settles whether that comes from the weather source. The champion was run on
09-25..10-07, 13 days, with API vintages in place of S3:

| | value |
|---|---|
| shift in α\* | −0.045 (sd 0.17) |
| correlation of the daily α\* series | 0.987 |
| share of var(α\*) | 2.7 % |

The weather source is therefore not what makes the level part smaller on the API days; the season is the more likely
cause. API and S3 days are pooled without a source dummy, which resolves the source to about ±0.1.

Walk-forward at `min_train = 28`, excl., on 70 common scored days (09-26..12-22). The API span alone is too short.

| model | gain vs none |
|---|---|
| M0 expanding | +0.011 [−0.010, +0.030] |
| M0 rolling 28 | +0.009 |
| M0 rolling 14 | −0.001 |
| day index t | −0.014 |
| regime dummy | +0.041 [−0.003, +0.098] |
| own α lag 1 | +0.016 [−0.017, +0.046] |
| own trailing-7 median | +0.001 |

For own α lag 1 (86 days), the nested increments are +0.027 [+0.001, +0.054] over t and +0.009 [−0.013, +0.029] over
the regime dummy.

Partial-information bar (bound +0.537 net of M0): ρ = 0.3 / 0.5 / 0.7 recover +0.020 / +0.081 / +0.206.

**Reading.** On 120 days the conclusions of §8 hold, slightly weaker:

- The level oracle is about 0.48 ct/kWh.
- Gate-known own-error information is worth at most about 0.02–0.04, and nothing beyond the regime step.
- A new predictor needs ρ ≥ 0.5 against α net of M0 to reach about 0.08.

## 10. Synthesis table, in progress (candidates scored with `score.compare`; strict 120-day panel, excl. 12-03..06)

`min_train = 28`, expanding window, daily refit, 88 scored days. Each row gives the gain over M0 and nested over the
day index t and over the regime dummy, all with 90 % 7-day block bootstrap intervals. The last two columns are a
diagnostic against the RL-adjusted target (0.25 ct/kWh per GW) and the fragility check (every feature one day later).

**CF-FUEL** (`lab.research.cf.fuel.run_tests.feats`; THE final of gas day D−3 and EEX auctions on D−2 or earlier,
FUEL.md). H-FUEL-1 was rejected in CF-FUEL's own pre-registered run, and this table is for completeness only, as a
closed line.

| features | vs M0 | nested over t | nested over regime | RL-adjusted vs M0 | fragile vs M0 |
|---|---|---|---|---|---|
| co2ratio_gap | −0.002 [−0.027, +0.024] | +0.030 [−0.007, +0.076] | −0.013 [−0.032, +0.004] | −0.005 | −0.003 |
| dgas540 | +0.011 [−0.021, +0.048] | +0.033 [−0.007, +0.081] | −0.011 [−0.029, +0.005] | +0.000 | +0.006 |
| dgas7 | +0.028 [−0.006, +0.061] | +0.013 [−0.012, +0.038] | −0.000 [−0.023, +0.021] | +0.004 | +0.013 |
| dgas28 | +0.032 [−0.006, +0.077] | +0.005 [−0.017, +0.027] | −0.006 [−0.020, +0.008] | +0.006 | +0.021 |
| deua7 | +0.019 [−0.033, +0.065] | +0.006 [−0.037, +0.044] | −0.002 [−0.048, +0.037] | +0.010 | +0.001 |
| dsrmc7 | +0.028 [−0.007, +0.063] | +0.014 [−0.013, +0.040] | −0.000 [−0.024, +0.022] | +0.005 | +0.013 |

No fuel feature adds anything beyond the regime step, and none clears +0.035 against M0. The same holds against the
price-mapping target, where every row is within ±0.01. The line stays closed. EUA auction data in scratch end on
2026-12-14.

**CF-MARKETS:** pending its pre-registered run.

## 11. Live-like panel, 89 days, D = 2026-09-25..12-22: headline (data main 53802f1; backtest, post hoc)

This is the headline for 09-25..12-22, per §7.3. The strict panel (§8, §9) is the robustness check. Champion blend,
M = the three champion members, excluding 12-03..06 (85 days).

| | value |
|---|---|
| blend MAE | 1.849 |
| perfect α\* | **+0.479 [+0.377, +0.582]** (α_pool +0.474) |
| perfect β (5 windows) alone | +0.325 [+0.262, +0.391] |
| perfect α\* + β\* (5 windows) | +1.051 [+0.880, +1.221] |
| shares α / β / rest | 26 / 29 / 45 % |
| α\* mean (sd) | −0.08 (1.60) |
| ACF of α\*, lags 1/2/7 | +0.29 / +0.02 / +0.11 |
| member level-error correlation | 0.77, 0.83, 0.82 |

By month the oracle is +0.09 (6 September days), +0.42 (October), +0.58 (November) and +0.54 (December, 18 days),
with α\* means −0.19, −0.29, −0.57 and +1.15.

**Walk-forward**, `min_train = 28`, expanding unless stated, 39 common scored days (10-27..12-22), MAE without
correction 2.125:

| model | gain vs none |
|---|---|
| M0 expanding | +0.016 [−0.007, +0.035] |
| M0 rolling 28 | +0.034 [−0.023, +0.089] |
| M0 rolling 14 | +0.039 [−0.045, +0.134] |
| slow baseline t | +0.022 [−0.046, +0.084] |
| slow baseline regime | +0.068 [+0.002, +0.154] |
| own error lag 1 | +0.037 [−0.010, +0.088] |
| own error lag 1 + trailing-7 median | +0.044 [−0.031, +0.124] |
| own trailing-7 median | +0.030 [−0.027, +0.088] |

| own-error model (`score.compare`) | vs M0 | nested over t | nested over regime |
|---|---|---|---|
| lag 1 | +0.049 [−0.002, +0.105] | +0.038 [−0.006, +0.088] | +0.003 [−0.011, +0.020] |
| trailing-7 median | +0.018 [−0.036, +0.081] | −0.030 [−0.081, +0.018] | −0.011 [−0.043, +0.020] |
| lag 1 + trailing-7 median | +0.041 [−0.025, +0.114] | −0.002 [−0.047, +0.045] | −0.007 [−0.051, +0.035] |

The regime dummy itself is worth +0.13 to +0.15 over M0 on these days. That is the ICON→IFS step entering the model
after the fact, and it is not a forward candidate: its value comes from a single in-sample break.

**Partial-information bar**, net of walk-forward M0 (MAE after M0 2.038, bound +0.577 on the scored days): a
predictor whose correlation with the residual level is ρ gains +0.087 at ρ = 0.5 (best shrinkage +0.102), +0.022 at
ρ = 0.3 and +0.219 at ρ = 0.7. The curve is convex, so a gate-available feature needs ρ ≥ 0.5 against the
post-M0 residual level to be worth about +0.1. Nothing scored so far comes near.

**Reading.** On the headline panel the picture of §8–9 holds, slightly smaller. About a quarter of the blend's MAE
would go with a perfect daily level, but the level is weakly persistent (ACF +0.29 at lag 1, near zero beyond), and the
gate-known own-error models gain at most +0.05 over M0, which vanishes nested over the regime step.

**Replay noise in the trees member (CF-PANEL, PANEL.md).** Rebuilding only the ~47 pre-gate store rows moves the
trees' December forecasts by 0.24–1.11 ct/kWh, against 0.03–0.16 for timestral and market. Trees-only per-QH
statements on the panels therefore carry about ±0.5 ct/kWh of replay noise. Every headline figure in this document is
on the champion blend, and these are robust. The figures that involve the trees member alone (its row in the
member level-error correlations, and α_pool through its trees component) should be read with that noise in mind.
SYNTHESIS.md will carry the same note.

## Results to abandon (running list)

- *"M0/B0 own-bias tracking is worth about +0.5"* (live record, §3): it does not survive a regime change. On the strict panel across ICON→IFS it gives −0.02 [−0.15, +0.11] (§6.4). Kept only as the null model, not as a candidate.
- *"The common level error is largely weather staleness"*: not supported. Strict and live-like α\* correlate 0.92–0.98 in December, where staleness explains about 0 of var(α\*) (§7.2), and 0.94 in the ICON era, where it explains about 12–14 % (§7.3). Weather revisions are a minor lever for α (about a tenth of the strict bound) and a larger one for RL and shape.
- *Fuel and carbon features (gas and EUA changes over 7/28/540 days, SRMC change, co2ratio_gap) as level predictors*: closed. H-FUEL-1 was rejected pre-registered (FUEL.md), and on 120 days every set is ≤ +0.03 against M0 and ≤ 0 nested over the regime dummy (§10).
- *Frame B's transfer assumption (IFS ≈ +0.7 in December, carried over from the November A/B)*: rejected by the native ICON-EU December reruns, which give +0.31 (§3).
- *Claim (f42a776): "the IFS switch's contribution to December's α\* is bounded by the wind part, +0.18 to +0.28; CF-REVISIONS double-counts."* Withdrawn 2026-12-23: it measured against the truth where the question is about the ICON counterfactual (§3, two frames).
