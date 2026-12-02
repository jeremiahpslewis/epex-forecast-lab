# Design: a forecast lab that improves itself under a fixed budget

Status: draft, 2026-12-02. Owner: the user. This document describes what the lab is meant to become and the rules it
runs under. The current state (what exists today) is in `docs/MIGRATION.md`, `docs/SCOREBOARD.md` and
`docs/TRIALS.md`.

## 1. Purpose

The lab forecasts German day-ahead prices (96 quarter hours of day D, issued before the D-1 12:00 Berlin gate) and
improves that forecast over time on its own. Each day it spends a fixed research allowance (agent tokens and compute) on
an agenda of ideas. Ideas become candidate model components. Components are brought into service and taken out of
service by their forward record, through a fixed statistical rule, not by the judgement of the agent that built them.

Three properties matter more than any single model:

1. **Every claim is a forward claim.** A component's standing depends only on forecasts that were issued, hashed and
   stored before the gate. Backtests are used to reject ideas cheaply, never to promote them.
2. **The judge is separate from the contestants.** The research agent cannot change the harness, the scorer, the
   promotion rule or the stored record. Those change only through a pull request the user approves.
3. **Many candidates run at once.** Daily errors are noisy, so a single candidate needs weeks to be judged. The lab gets
   its learning rate from running many shadows in parallel, not from deciding faster.

## 2. What exists now (2026-12-02)

- **App** (`predictor/`): the deployed ensemble from the fork jeremiahpslewis/EpexPredictor. It has three members (a
  LightGBM tree model, Timestral and a market route) and an equal-thirds blend, built on upstream b3nn0/EpexPredictor.
  On the 79 stored days it is about 35% more accurate than upstream (`docs/UPSTREAM.md`).
- **Harness** (`lab/harness/faithful_bt.py`): reruns the app exactly as it would have run at the gate, with weather
  forecasts as they stood then.
- **Live cycle** (`lab/live/`): every morning it issues five forecasts for D+1:
  - the app;
  - the champion (the frozen harness configuration);
  - `matched` (the residual-load models trained on weather of the same age as at the gate);
  - `matchedifs` (`matched` plus ECMWF IFS inputs);
  - upstream.

  The forecasts are hashed before the gate and scored after the auction. The team forecast is the champion, or the app
  if the champion fails.
- **Record:** the forward record starts on D = 2026-11-28. Backtest evidence covers 79 days (2026-09-08..11-26), all of
  them already used for design.

## 3. Components and the registry

A **component** is anything that produces a forecast or changes one:

- a price member (trees, Timestral, market route, upstream);
- an input model (residual load: base, `matched`, `matchedifs`);
- a combination rule (equal thirds, the dynamic weights in section 5).

The registry (`lab/registry.yaml`) lists every component with:

| Field | Meaning |
|---|---|
| id | a short name |
| code reference | commit and entry point |
| introduction date | the date its forward record starts |
| status | `shadow`, `active` or `retired` |
| depends on | for example, the price members that consume a residual-load variant |
| compute cost | measured seconds per day |

Status changes are written by the promotion job only and recorded with their evidence.

A component enters as a **shadow**: it runs in the daily live cycle and builds a forward record, but carries no weight in
the issued forecast. The live cycle runs every non-retired component, within the compute limits in section 7. If the
limits bind, the oldest shadows whose evidence is still inconclusive are paused first.

## 4. Promotion and retirement: a sequential test on the forward record

**What is measured.** For a candidate c against the current team forecast T, the daily loss difference is

    d_t = MAE_t(c) - MAE_t(T)

with MAE in ct/kWh over the quarter hours of day t. Negative values mean the candidate is better.

**Dependence between days.** Neighbouring days share weather regimes and fuel prices, so the daily differences are
autocorrelated. The test therefore works on non-overlapping 7-day block means of d_t, which are close to independent at
the scale seen in the stored data. Each block mean is clipped to [-B, B] with B = 1.5 ct/kWh, which bounds the influence
of single crisis days. B is fixed now and not tuned.

**The test.** On the clipped block means the lab maintains an always-valid confidence sequence, a betting-style
(empirical-Bernstein) sequence at level 90%. It is updated after every completed block and may be inspected at any time
without a peeking penalty. This replaces the hold-out logic used so far: checking every day is legitimate by
construction.

**Decisions**, each logged with the sequence at the time it is taken:

| Decision | Rule |
|---|---|
| Promote (shadow → active) | the upper bound of the sequence is below 0 |
| Retire (shadow → retired) | the lower bound is above -δ with δ = 0.02 ct/kWh (it cannot be meaningfully better), or no decision after 26 blocks (about 6 months) |
| Demote (active → retired) | the same test is applied to each active component's marginal contribution: the team forecast with the component, against the team forecast with it removed and the remaining weights renormalised. The component is retired when that contribution's lower bound is above 0 |

**What this costs in time.** From the stored days, the daily difference between two good variants has an effective
standard deviation of about 0.20 ct/kWh. A fixed-length test would need about 45 days to detect a 0.05 ct/kWh gain (3%).
An always-valid sequence costs roughly 1.5–2 times that, so about 2–3 months. A 0.17 ct/kWh gain (10%) shows up in about
3–4 weeks. This is why the lab runs many shadows at once.

**Multiplicity.** Each candidate is tested against T, at level 90%. With many shadows some false promotions will happen.
They are caught by the demotion test, which keeps running on every active component. The promotion log reports the
number of tests run, so the false-promotion rate can be read off.

## 5. Combination: dynamic Bayesian weights

The active price members are combined with **dynamic model averaging**: weights that are posterior probabilities with
forgetting (Raftery, Kárný and Ettler, 2010), mixed with a share of equal weights.

**Daily update** for active members k = 1..K:

    prior_t(k) ∝ w_{t-1}(k) ^ α                          (forgetting, 0 < α ≤ 1)
    post_t(k)  ∝ prior_t(k) · L_t(k) ^ τ                 (tempered likelihood)
    w_t(k)     = (1 - ε) · post_t(k) + ε / K             (shrinkage to equal weights)
    forecast   = Σ_k w_t(k) · f_k

- **Likelihood.** L_t(k) is the Laplace likelihood of the realised day under member k, with a scale equal to that
  member's trailing 28-day MAE. The Laplace form matches the MAE loss.
- **Tempering.** The 96 quarter hours of a day are strongly dependent: member errors correlate 0.8–0.9 within a day,
  because most of the error is a shared daily level miss. A raw 96-point likelihood would therefore be wildly
  overconfident. The likelihood is tempered by τ = 1 / n_eff, with n_eff set to the effective number of independent
  observations per day, estimated from the stored errors (expected around 3–6).
- **Shrinkage.** The ε share of equal weights is a fixed-share mix (Herbster and Warmuth). It keeps a member that has a
  bad month from being written off for good, and it means that with weak evidence the blend stays at equal thirds.
  On the stored days, equal thirds beat about 150 learned weighting schemes, so equal thirds is the prior the weights
  must overcome.
- **Tuning.** α, ε and n_eff are fitted once on the 79 stored days by maximising the tempered predictive score, then
  frozen. They are re-tuned only by a user-approved change.
- **New members.** When a component is promoted, it enters the pool with weight ε / K and must earn the rest.

**The weights must earn their place too.** The dynamic blend is introduced as a shadow combination rule and promoted by
the same test in section 4, against the equal-thirds team forecast. Until it passes, its weights are computed and
reported daily but not used.

**Time-of-day weights** are a planned later candidate. Members differ by hour: the market route is weaker in the evening
ramp, trees in the morning. The same update would run per window (00–06, 06–10, 10–16, 16–21, 21–24) with weights
shared across windows through a hierarchical prior. That candidate also enters as a shadow.

## 6. The research loop and its budget

**Daily allowance.** Operations come first and are fixed: fetch, forecast, hash, issue before the gate, score, update the
record and the weights, commit the data. After that, one research session runs on the agenda's top item, with a fixed
allowance:

- one agent session of at most N_tokens (to be set by the user);
- compute runs of at most 20 minutes each;
- at most 4 single-thread processes;
- no heavy CPU in the hour before the gate.

**Agenda.** `docs/AGENDA.md` is a ranked list of levers. Each lever carries:

- a **value estimate**: a hindsight bound on what it could be worth, times the probability that it works. Examples of
  bounds already measured: perfect residual load is worth at most about 0.07 ct/kWh beyond `matched`; removing the
  shared daily level miss would be worth about 0.75 ct/kWh.
- a **cost estimate** in sessions;
- **status**.

The ranking is value per unit of cost. A Fable-class supervisor reviews the ranking, the trials log and the promotion log
once a week. It may reorder the agenda and close levers, but it cannot change the judge.

**Outcomes.** Every research session ends in exactly one of three ways, logged in `docs/TRIALS.md`:

1. **A new shadow** is registered. It must pass a backtest screen first: it must not be clearly worse than the champion
   on the stored days, and it must produce sane forecasts with no gaps.
2. **A dead end**, recorded with its numbers.
3. **A sharper value estimate** for a lever, which re-ranks the agenda.

The research agent never edits `lab/harness/`, `lab/scoring/`, `lab/promotion/` or the data repository's history.

## 7. Compute and operations

- **Compute per day.** The live cycle has to finish within the scheduled 25-minute window, and today's five forecasts take
  about 7 minutes. The shadow budget is whatever fits between that and a safety margin of 10 minutes. Each component's
  measured cost is in the registry.
- **Scheduling.** Each daily task should run as a fresh cloud session per firing (forecast 09:10 UTC, scoring 13:45
  Berlin, research after scoring). Each session reads its state from the two repositories, not from a long-lived
  session's scratch space. This needs a cloud environment with a setup script that builds the Python environments
  (LightGBM, Timestral, the Open-Meteo file reader), and network access to:
  - energy-charts;
  - Open-Meteo and its S3 bucket;
  - Bright Sky;
  - ENTSO-E, with the key stored as an environment secret, never in a repository.
- **Fail-safe.** A failing shadow never delays the issued forecast. If the active configuration fails, the forecast falls
  back to the previous day's configuration, then to the plain app. Each fallback is logged.

## 8. Storage

- **epex-forecast-lab** (this repository): code, registry, agenda, docs, trials and promotion logs.
- **epex-forecast-data:** one commit per day, from the scoring run. It holds:
  - the issued forecast files with their SHA-256 sums and input logs;
  - per-day scores per component;
  - the daily weights;
  - the logged inputs that cannot be fetched again later: the MOSMIX station forecasts, and the ECMWF IFS vintages on
    the 58 grid points, since the public bucket keeps only about 3 months.

  The commit timestamps make the record tamper-evident.
- **Not stored:** realised EPEX prices (the scorer refetches them) and raw weather files (rebuildable caches). The
  ENTSO-E key and EPEX rules documents go in neither repository.

## 9. Governance

- **Data commits:** the lab may commit daily data without asking.
- **Code commits:** the lab may commit research code to branches. Merging to `main` needs the weekly supervisor review.
- **Changes to the judge** (harness, scorer, promotion rule, combination hyperparameters) need a pull request approved
  by the user.
- **Changes to the app that users run** (the fork's `predictor/`) reach the fork only as pull requests the user approves.
  Each such PR states the forward record of the change.
- **Weekly report:** the user gets the scoreboard, promotions, retirements, the agenda changes and the budget spent.

## 10. Roll-out

| Phase | Content | Exit condition |
|---|---|---|
| 0 | Migrate code and data into the two repositories (no history) | Lab reproduces the fork's forecasts bit for bit |
| 1 | Move the scheduled live cycle to the lab; data commits daily | One week of issued forecasts from the lab |
| 2 | Registry, scorer per component, the sequential test running on the five existing forecasts (reporting only) | Test output reviewed by the user |
| 3 | Dynamic weights as a shadow combination rule; the promotion rule switched on | First decision logged |
| 4 | Research loop on a daily budget; weekly supervisor review | Running unattended for a month |

## 11. Open decisions for the user

- the daily token allowance N_tokens and the weekly supervisor allowance;
- whether the scoring session may store realised prices in the private data repository (currently no);
- the cloud environment for fresh daily sessions: hosts, the setup script, and the ENTSO-E secret;
- whether the team forecast may switch automatically on a promotion, or should first notify the user for a set period.
