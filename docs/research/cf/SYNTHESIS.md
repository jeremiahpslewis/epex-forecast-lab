# CF synthesis: how much of the common daily level error is gate-available (final)

CF-DECOMP, 2026-12-24. Every number below is a backtest on the CF-PANEL replay panels, read post hoc, except
CF-MARKETS-001 and H-FUEL-1, which were pre-registered and are null. Sources: DECOMP.md (§ references below),
MARKETS.md, FUEL.md, REVISIONS.md, PANEL.md. Intervals are 90 % circular 7-day block bootstrap. "Excl." means
without 12-03..12-06.

## 1. The bound

The blend's QH error is split as e = α_d + β_{d,window} + ε, with α\* the daily median error (the MAE-consistent
level) and β on five local windows (DECOMP §1).

| sample | days | blend MAE | perfect α\* | perfect β | α / β / rest share |
|---|---|---|---|---|---|
| live record, 12-10..12-24 (§3) | 14 | | +0.74 | | 36 / 30 / 34 % |
| **live-like panel, 09-25..12-22, excl. (headline, §11)** | 85 | 1.849 | **+0.479 [+0.377, +0.582]** | +0.325 | 26 / 29 / 45 % |
| strict panel, same days (§7.3) | 85 | 1.950 | +0.526 [+0.422, +0.622] | | 26 % α |
| strict panel, 08-25..12-22, excl. (§9) | 116 | | +0.481 [+0.400, +0.563] | | 25 / 28 / 47 % |

The ~0.75 in the brief is the 14-day live-record figure. December is a high-level-error month. Over 85–116 days the
bound is about 0.48 ct/kWh, roughly a quarter of the blend's MAE.

Strict-mode weather staleness accounts for about a tenth of the strict bound: +0.53 strict against +0.48 live-like.
Staleness explains 12–14 % of var(α) in the ICON era and about 0 in December (§7.2–7.3). This is why the live-like
figure is the headline.

## 2. What is available at the gate

The gate is D−1 00:00 Berlin. α of D−1 and of every earlier day is known at the gate, because D−1's day-ahead cleared
by about 13:40 Berlin on D−2 (Nord Pool updatedAt 13:01–13:37, MARKETS.md; DECOMP §2). Every feature below has a documented publication time before the gate.

All rows are walk-forward with `min_train = 28`, expanding window and daily refit, on the live-like panel, excl.
(39 scored days, 10-27..12-22, §11), unless stated otherwise.

| predictor | gain vs none | vs M0 | nested over regime step | status |
|---|---|---|---|---|
| M0, intercept-only own bias (the null) | +0.016 [−0.007, +0.035] | — | | null model |
| M0 rolling 14 days | +0.039 [−0.045, +0.134] | | | not tested forward |
| own α lag 1 | +0.037 [−0.010, +0.088] | +0.049 [−0.002, +0.105] | +0.003 [−0.011, +0.020] | exploratory |
| own α trailing-7 median, lag 1 + median | ≤ +0.044 | ≤ +0.041 | ≤ −0.007 | exploratory |
| fuel/carbon, six sets (strict 120 days, §10) | | ≤ +0.033 | ≤ 0 | **closed**, H-FUEL-1 pre-registered null |
| trend7 (CF-MARKETS-001) | −0.020 [−0.048, +0.006] | −0.016 [−0.027, −0.005] | −0.008 [−0.019, +0.003] | **closed**, pre-registered null |
| regime step 1 − ICON share (in-sample) | +0.068 [+0.002, +0.154] | +0.13 [+0.01, +0.26] | — | not a forward candidate |

The trend7 row is CF-MARKETS' registered run on 57 live-like days. I reproduced it with independent feature code built
from my own DE price cache, and got the same verdict on both panels:

| panel | vs M0 | nested over t | nested over regime | vs M0 at lag+1d |
|---|---|---|---|---|
| live-like | −0.003 [−0.018, +0.014] | −0.012 | −0.010 [−0.019, −0.002] | −0.002 |
| strict 120 | −0.003 [−0.022, +0.017] | −0.003 | −0.016 [−0.034, −0.002] | −0.002 |

Over the long samples, corr(trend7, α\*) is −0.16 (live-like, 85 days) and −0.13 (strict, 116 days), against −0.44 on
the 26 days where the lead was found. My point estimates are up to 0.013 closer to zero than CF-MARKETS', which is
within noise.

The regime step is the ICON→IFS weather switch on 12-03/04. It is worth +0.13 over M0, but its value comes from one
break seen after the fact. A forward analogue would have to detect breaks from data available at the gate. Fast-adapting
own-bias tracking (rolling M0, own lag 1) is that analogue, and on these days it recovers at most a third of the step,
with intervals that include 0.

**CF-MARKETS exploratory features** (MARKETS.md, "Long panel, exploratory"; not pre-registered; excl.; both panel
modes; at lag 0 and one day later). These are D−1's level (`lvl1`), its change (`dlvl`), the forecast's move from
it (`move`), the Nordic level (`nordic`) and the day-type change (`wd_change`). Every increment over M0, over t and
over regime lies between −0.046 and +0.004. The largest is `dlvl` in strict at +0.004 [−0.011, +0.020], which turns
negative one day later.

**The window-shape test** compares D−1's cleared window shape with the forecast's shape, scored against β rather
than α:
- −0.074 (live_like) and −0.079 (strict) against no correction;
- −0.065 against the window-form M0.

As an in-sample upper bound, the best Spearman correlation with β_{d,w} is −0.35, in the 16-21 window, below the
ρ ≥ 0.5 bar. So the gate-available market information tested reaches neither α nor β.

**Untested:** the intraday auctions IDA1/IDA2 for D−1, which clear at 15:00 and 22:00 CET on D−2, before the gate.
They need an ENTSO-E key for web-api.tp.entsoe.eu, which is the owner's decision. The prior is low. An IDA−DA spread
measures a revision of D−1, and the blend's own D−1 error does not predict D's level beyond the slow baselines.

## 3. The realistic gate-available share

The best gate-available result is own-error tracking at +0.02 to +0.05 over no correction, with intervals that include
0. That is **0–10 % of the +0.48 bound** (point estimate about 5–10 %, lower end 0). Every external feature tested
(fuel, carbon, the 7-day price trend, D−1 level, change and move, Nordic level, day type, neighbour spreads, and the
D−1 cleared shape for β) adds nothing over M0 or over the slow baselines.

The partial-information curve (§11) explains why this is the expected outcome. Net of M0, with the bound at +0.577 on
the scored days, a predictor with correlation ρ to the residual daily level gains:

| ρ | gain |
|---|---|
| 0.3 | +0.02 |
| 0.5 | +0.09 (+0.10 with shrinkage) |
| 0.7 | +0.22 |

The tested features have |ρ| ≤ 0.16. The level error is weakly persistent: its ACF is +0.29 at lag 1 and about 0
beyond.

## 4. Specs to recommend for freezing

**I recommend freezing none for deployment.** No candidate has a backtest interval above 0 against both M0 and the
regime baseline. A forward test of 28 days has interval half-widths of about ±0.05, so it could not detect a true
effect of +0.03 to +0.05 either.

There is one option worth the owner's decision, not a recommendation:

- **Spec:** a forward monitor of rolling-14 M0, CF-DECOMP-001. It is a daily median of the blend's last 14 known errors,
  needs no new data, and its expected gain is +0.04.
- **Argument for:** it is the only gate-available mechanism that targets the one effect with a visible footprint, fast
  adaptation after a regime break. The IFS switch was such a break, and it is worth +0.13 in sample.
- **Argument against:** it is underpowered at any horizon the programme can wait for, and M0-type corrections gave
  −0.02 across the one break we observed live (§6.4).

## 5. Status by dimension

- **Mathematical verification:**
  - The LAD dual solver reproduces the primal coefficients.
  - The oracles are exact identities on the panels.
  - The staleness split reproduces CF-PANEL's figures to the third decimal (§7.3).
  - trend7 reproduces CF-MARKETS' verdict with independent feature code.
- **Correspondence with the intended model:**
  - The median level and LAD fits are MAE-consistent.
  - The panels replay the champion at its gate: live-like with the S3 run before the gate, strict with the run of the
    issue day.
  - Trees-only per-QH figures carry about ±0.5 ct/kWh of replay noise (CF-PANEL, PANEL.md). All figures here are on
    the blend, which is robust.
  - API weather before 09-25 differs from S3 by season, not by source (§9).
- **Economic significance:**
  - The level error is large: 0.48 ct/kWh, a quarter of MAE.
  - It is essentially unpredictable from public information available at the gate.
  - Its December size and sign change come from the price mapping and the weather source (§3, §6.3), not from fuel or
    the recent price trend.
- **Publication relevance:** modest. The strongest deflationary reading is a forecast-efficiency result: a
  well-calibrated day-ahead forecast's common level error is unforecastable from public gate information, which is the
  Mincer–Zarnowitz expectation. What is new is:
  - the MAE-consistent decomposition, with an explicit gate-available bar (ρ ≥ 0.5);
  - two pre-registered nulls;
  - a quantified weather-staleness share.

  This is a short methods note or a section in a larger paper, not a standalone result.

## 6. Results to abandon (consolidated)

- "M0/B0 own-bias tracking is worth about +0.5" (live record): it does not survive a regime change (DECOMP §6.4).
- "The common level error is largely weather staleness": about 0 in December, 12–14 % in the ICON era (§7.2–7.3).
- Fuel and carbon features as level predictors: H-FUEL-1 null, closed (FUEL.md, §10).
- CF-MARKETS-001, the 7-day DE price trend: pre-registered null, reproduced independently (MARKETS.md, §2 here).
- Neighbour spread levels and changes: worse than M0 everywhere tried (MARKETS.md).
- D−1 level, its change, the forecast's move from it, Nordic level and day-type change as level corrections, and the D−1
  cleared shape as a β correction: exploratory nulls on the long panel (MARKETS.md).
- Frame B's transfer assumption, IFS ≈ +0.7 in December: rejected by the native ICON rerun, which gives +0.31 (§3).
- The f42a776 double-counting claim: withdrawn (§3).
- The ~0.75 bound as the programme's target: it is a 14-day December figure. Over 85–116 days the bound is about 0.48.
