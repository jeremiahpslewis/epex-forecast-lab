# Design: a forecast lab that improves itself under a fixed budget

Status: draft, 2026-12-02; section 1a proposed 2026-12-03 and decided in part on 2026-12-07 (section 1b, the charter of A).
Owner: the user. This document describes what the lab is meant to become and the rules it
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
3. **Many candidates run at once.** Daily errors are noisy, so a single candidate needs months to be judged. The lab gets
   its learning rate from running many shadows in parallel, not from deciding faster.

## 1a. The lab as one algorithm (proposed 2026-12-03, decided in part 2026-12-07)

Status: proposed by the user on 2026-12-03. On 2026-12-07 the owner decided the parts that section 1b turns into the
charter of A: the forecast is issued at 00:00 Berlin on D-1 by a nightly run, A is the issued team forecast under a
policy that a meta step sets once a week (not daily), bounded levers may change the issued forecast without passing
section 4 first, and the frozen comparators keep running. Where this section and section 1b differ, 1b is in force.
The rest of this section (the brief, tail multipliers, an LLM member) stays a proposal. Sections 4–9 stand as they are
except where 1b says otherwise.

**The claim.** The lab is judged as a single forecasting algorithm. Each morning a history-dependent policy A maps
everything observed up to the gate, H_{1:t−1}, and the day's inputs x_t to the issued forecast ŷ_t for the 96 quarter
hours of D. The members, the combination weights, a daily meta-step, the research loop and the promotion rule are all
parts of A. Their internals may change every day; A's standing is its cumulative forward loss, measured the same way
whatever happens inside it. This is prequential (test-then-train) evaluation: every issued day is a new out-of-sample
test, and nothing about A is scored on a day it has already seen.

**Where it sits in existing theory.**
- *Prequential evaluation and online learning.* Fixed-rule online combiners such as Hedge (multiplicative weights)
  carry regret guarantees against the best fixed mixture. Section 5's Dirichlet weights are a rule of that kind,
  exponential weighting of the blend's MAE over the simplex, shrunk towards equal thirds.
- *Language critiques as update steps.* TextGrad, DSPy and Reflexion treat a model's natural-language critique of its
  errors as an update direction. A daily meta-step that reads the residuals and rewrites a brief or proposes a
  bounded change is online optimisation with such steps. Unlike Hedge it carries no guarantee, which is why it has
  to be judged forward and bounded.
- *History-dependent policies.* However much the inside of A mutates, A is one (possibly stochastic) mapping from
  history to forecast. It can therefore be compared fairly with static models issued on the same days.

**Boundary: what belongs to A and what does not.** A is everything that produces the issued team forecast: members,
weights, meta-step, research loop and promotion rule. The scorer, the stored record, the hashing and the frozen
comparators are outside A. Principle 2 of section 1 is unchanged: no part of A may change how A is judged.

**Two speeds of change.**
- *Bounded levers* act on the next day's forecast without a test. This departs from the present design, in which
  nothing reaches the issued forecast before passing section 4. It is acceptable only because A as a whole is tested
  (below) and the levers are typed and bounded.
- *New components* (members, input models, combination rules) still enter as shadows and pass section 4.

**The meta-step's action space.** The meta-step writes a structured proposal that a deterministic validator checks
for syntax, bounds and sanity before the forecast cycle reads it. Candidate levers:
1. *A brief:* a short text on the current regime (tightness, neighbours, renewable uncertainty) for an LLM member,
   if one is ever registered. No LLM member exists today.
2. *Window weights:* shifts of the blend weights within the five windows of section 5 (00–06, 06–10, 10–16, 16–21,
   21–24). The rate limit has to match section 5's measured noise: there, moving a weight by 0.1 takes about a month
   of consistent evidence, and equal thirds beat about 150 learned weightings on the stored days. A limit of ±0.05 per
   day, as first proposed, is about fifteen times faster than that and would chase noise.
3. *Tail multipliers:* asymmetric widening of prediction intervals when scarcity or curtailment risk is high. The
   issued files carry point forecasts only (`team_forecast_<D>.csv`: trees, Timestral, market, blend), so this lever
   needs a quantile output first.

Any change to the meta-prompt, the validator's bounds or the underlying model version makes a new A, with a record
that starts from zero, as for components in section 3.

**Top-line test.** A is compared with frozen comparators issued forward on the same days: the champion (37978d1, rl
base), upstream and the naive forecast. The daily difference d_t = MAE_t(A) − MAE_t(champion) goes through section 4's
confidence sequence (7-day blocks, clipping at B, always valid). Today the team forecast *is* the frozen champion, so
from the day A starts to move, the champion must keep running as a separate frozen forecast, or the comparison is
lost. Effects are reported shrunk, as in section 4. By section 4's table (measured durations, 2026-12-13), even a 10%
gain of A takes the better part of a year to show; the top-line test does not shorten that.

**Record.** Each day's brief, the meta-step's proposal, the validator's verdict and the resulting settings are stored
and hashed before the gate with the forecast (section 8). An LLM member or meta-step is not deterministic, so unlike a
pipeline shadow it cannot be rerun later on the frozen snapshot. What was issued is the only record.

**Knowledge cutoff.** An LLM that has seen the period being replayed knows its outcomes: prices, regime changes and
scarcity events. Historical replays of an LLM member or meta-step before the model's training cutoff are therefore
contaminated, and masking dates does not remove what the model knows about a recognisable episode. Such parts of A
can be judged forward only. This strengthens principle 1 of section 1 rather than changing it.

**What the market's structure means for A.**
- *96 errors a day are not 96 observations.* Within-day errors are strongly dependent; section 5 expects 3–6
  effectively independent errors per day. Diagnostics should be read by window and over weeks; "three days of
  under-forecasting the evening" is well within noise by this lab's numbers.
- *Fat tails.* MAE is already the scoring loss, and section 4 clips block means at B, so a single spike cannot move a
  decision. The meta-step should read a robust view (MAE on ordinary quarter hours) and a tail view (pinball loss, once
  quantiles exist) separately, while the top line stays the unadjusted MAE of the issued forecast.
- *Day types.* Weekends and holidays shift the whole curve. Meta diagnostics compare matched day types, not the
  previous calendar day.
- *Price error and input error.* The daily residual-load score (`score_live.py --part rl`) separates "the weather and
  load inputs were wrong" from "the price models mispriced correct inputs". The meta-step should always read both.
- *What is known at the morning run.* D−1's prices (cleared on D−2) and most of D−2's realised generation and load
  are known. Not everything is: several neighbours' wind and solar forecasts for D are published only after the gate
  (`docs/results/P/HEADROOM_REGIME.md`, the morning timing log), and outage notices are revised after the gate.

**Evidence so far for the proposed LLM member.** Its first proposed use is reading outage filings to anticipate
scarcity. The lab tested the structured version of that signal: gate-known ENTSO-E outage notices (the version in force
at the gate) gave −0.003 [−0.012, +0.005] ct/kWh beyond the curve's shape on FIT, and did not explain the tight days
(`docs/results/P/OUTAGES.md`). That is one model form, not a test of reading text, but it is a weak prior for the idea.
On normal days the price follows the merit-order arithmetic closely; on the tight days the gate-known structural
inputs tested so far (neighbours' residual loads, import ceilings, heat-bound CHP, outages) explain only part of the
miss (`docs/results/P/`).

**Meta-overfitting is already visible.** A single day, 2026-12-03, prompted twelve trials on the market route,
and most of them rescored HELD (`docs/TRIALS.md`, P series). Each test was pre-registered, but HELD is now exploratory.
A meta-step that reacts to single days would do the same thing faster and without the log. The guard is the one used
here: rolling windows, fixed criteria before scoring, a complete trials log, and the forward test as the only judge.

## 1b. Charter of A (in force from 2026-12-07; amended 2026-12-13, A version 2)

Written by EPEX META, the weekly meta forecaster, on the owner's decision of 2026-12-07. The coordinator reviews it
and merges it; changes to it after that are tier 2 (below).

**The gate and the run.** The forecast for delivery day D is issued at 00:00 Europe/Berlin on D-1, 24 to 48 hours
ahead, by a nightly cloud session (EPEX DAILY). The same session scores and evaluates the previous forecasts once D's
auction results are out (`docs/live/eval_*.md`). Everything known at 00:00 on D-1 may be used, and nothing later.
Records made at the old 11:00 UTC gate (D = 2026-11-28 to 2026-12-07 and the days until the switch) belong to a
different gate. They are context for the meta step, not part of any record at the midnight gate.

**A.** A is the issued team forecast: `team_forecast_<D>.csv`, column `blend`, 96 quarter hours of D (92 or 100 on
the clock-change days) in ct/kWh, as written by the nightly run before 00:00 Berlin on D-1 and hashed with the other
files. The nightly run produces it from the members it has computed that night under the policy in force for D
(`lab/policy/active.json`), which it reads only through `lab/policy/validate.py` (`resolve`) and applies only through
`lab/policy/apply.py`. A is the composition of the members, the policy, the validator, the meta procedure
(`docs/META_PROCEDURE.md`, together with the scheduled prompt that starts the weekly run) and this charter. Weekly
policy changes made within tier 1 are steps of A, not new algorithms.

**Identity of A.** `A_VERSION` in `lab/policy/validate.py` names the version of A. It changes, and the record of A
restarts from zero as in section 3, when any of the following change: this charter, the validator's types, bounds,
constants or rules, the meta procedure, the scheduled prompt of the weekly run, or the model that runs the meta step
(as far as it is pinned; a change forced by the platform is logged in `docs/META_LOG.md` with the date). The record of
an earlier version stays as it was and is reported next to the new one. A change that does not alter any decision the
validator would accept (a fix to a message, a comment, a test) does not make a new A. Flipping `TEAM_SCORED` (below)
does not either, because it only switches on what this charter already allows.

**Versions and test numbers** (amended 2026-12-13 with the owner's yes). A version of A that never issued a forecast
different from the champion policy's (team weight 1 on `champion.blend` in every window on every issued day) has
d_t = 0 on every day, so its test can never reject and it spends no α. It is reported with its days and makes no
claim. The test number k of a version is 1 plus the number of earlier versions that did depart from the champion
policy on at least one issued day; it is fixed on the first day the version departs. Versions so far:

| version | first D | why it started | departed from the champion | test number |
|---|---|---|---|---|
| A1 | 2026-12-10 | the charter (first midnight-gate day) | no (D = 2026-12-10 to 12-14) | none |
| A2 | 2026-12-15 | this amendment, and TSO-fallback nights as a fixed day type in `docs/META_PROCEDURE.md` | not yet | 1 when it departs |

**Frozen comparators.** They keep running every night at the midnight gate on the same snapshot as A, whatever the
policy says, and the policy cannot switch them off:

| comparator | what | stored as |
|---|---|---|
| champion | the faithful harness at 37978d1, `--rl-variant base`, on the night's inputs: trees, Timestral, market route, equal thirds | `forecast_<D>_champion.csv` |
| upstream | b3nn0/EpexPredictor 9c0c17c on the champion's staging | `forecast_<D>_upstream.csv` |
| naive | the same local quarter hour one week earlier | computed by the scorer |

The app (`forecast_<D>_app.csv`) also keeps running: it is the deployed code and the champion's fallback. It may be
a source of A but is not a comparator.

**Top-line test.** The daily difference is d_t = MAE_t(A) − MAE_t(champion), in ct/kWh over the quarter hours of D,
both scored by the scorer from the issued files. It goes through section 4's confidence sequence unchanged:
non-overlapping 7-day blocks counted from the first delivery day of the current A version, block means clipped to
[−0.35, +0.35], an always-valid empirical-Bernstein confidence sequence, failed days excluded and logged. Versions of A
are tested like candidates: a version with test number k (above) is tested at α_k = 0.10 · 6 / (π² k²) (0.061 for
k = 1). Reported effects
are shrunk towards zero. A is better than the champion once the upper bound is below 0, worse once the lower bound is
above 0; until then the result is "undecided", and the meta step reports the running bounds every week
(`lab/policy/topline.py` is the meta step's reader; an official implementation under `lab/scoring/` wins where it
exists).

How long this takes is in section 4's table, measured by simulation (it was corrected on 2026-12-13; the earlier
table was three to five times too optimistic). At A's level α_1 = 0.061, with the default bet cap of 0.5 (A has no
backtest to size its bets from), the median is about 30 blocks for a gain of 0.17 ct/kWh and 52 for 0.10, and a gain
of 0.05 is not decided within 80. So the top line will say "undecided" for most of the first year unless A is much
better or much worse than the champion.

**Safety rule inside A.** If the mean of d_t over the last 28 scored days exceeds +0.10 ct/kWh, or the confidence
sequence's lower bound is above 0, the meta step's next policy is the champion policy. This is a decision of A, taken
on A's own record; it does not change how A is judged.

**Tier 1: levers the meta step applies without asking, through the policy file.** Each is typed and bounded in
`lab/policy/validate.py`; the JSON schema is `lab/policy/schema.json`.

| lever | type and bounds | rate and record rules |
|---|---|---|
| team forecast by window | for each window of D's local clock (00–06, 06–10, 10–16, 16–21, 21–24, section 5): convex weights over components `<source>.<member>`, source in {champion, app, matched, matchedifs, tuned}, member in {trees, timestral, market, blend}; each weight in (0, 1] on a 0.005 grid, summing to 1. Upstream and naive are comparators and are never components. "Which member is the team forecast" is the special case of weight 1 on one component | per window, the total variation distance (half the sum of absolute weight changes, with `x.blend` counted as thirds of x's members) is at most 0.05 against the previous policy and at most 0.10 against the policy in force 28 days earlier. A source carries weight only with at least 28 days of record at the midnight gate, switched on without a break |
| registered shadows on or off | booleans for `matched`, `matchedifs`, `tuned` | a shadow that carries weight cannot be switched off; switching one off and on restarts its record for the 28-day rule |
| tuned shadow's parameters | `rl_variant` in {base, matched, matchedifs}; `train_days` in 360–720 in steps of 30 (the app's 540 is the default); `timestral_context` in {4096, 6144, 8192} quarter hours (default 8192) | any change restarts the tuned shadow's record; not usable until the live run implements the tuned shadow (`TUNED_IMPLEMENTED`, a tier-2 change), so until then it stays off at its defaults |
| cadence | at most one policy per week: a new policy starts at least 6 days after the previous one | a reversion to the champion policy (weight 1 on `champion.blend` in every window) is always allowed, at any time and of any size |

The rate limit follows section 5's measured noise. There, κ is set so that moving a weight by about 0.1 takes about a
month of consistent evidence, and equal thirds beat about 150 learned weightings on the stored days. A weekly step of
0.05 with a 28-day cap of 0.10 keeps the average speed at section 5's 0.1 per month while letting a weekly decision
be made in one step instead of fractions. The 28-day record rule means no weight moves before 2027-01-07 at the
earliest, and only to sources whose record at the new gate has 4 complete blocks.

Before the scorer scored the issued team forecast itself, the validator accepted only the champion policy
(`TEAM_SCORED`). The scorer scores `team_forecast_<D>.csv` since lab `main` 94fd727 (`team_blend` and `policy_id` in
`scores.csv`), and `TEAM_SCORED` was switched on on 2026-12-08; this did not make a new A.

**Tier 2: only with the owner's explicit yes to one of the weekly questions.**
- code changes to `predictor/`, the harness, the live run or the policy code (including implementing the tuned shadow);
- new members, new shadows, new data sources;
- changes to the validator's bounds, constants or rules, to this charter, or to the meta procedure (each makes a new A);
- anything else not in the tier-1 table.

Code the meta step writes for tier 2 goes on a branch and to the coordinator for review. It reaches `main` only with
the owner's yes and the coordinator's merge. New components still enter as shadows and are judged by section 4.

**Questions to the owner.** At most three per week, asked in the weekly session, each standing on its own: the
evidence in one or two sentences and a recommended option first. A question not answered by the end of that week's
session counts as "no" for that week. The meta step does not ask about anything tier 1 already allows.

**What the meta step never does.** It does not change how A is judged: the scorers, the comparators, the stored record
in the data repository, this test, the hashing. It does not write to the data repository. It puts no EPEX price data
into either repository. It does not react to single days: every decision reads rolling 4–8 week windows, matched day
types and the residual-load scores, against a criterion written down before the outcome is looked at
(`docs/META_PROCEDURE.md`).

**Record of the meta step.** Each policy is committed to the lab's `main` before the midnight run that first uses it,
as `lab/policy/active.json` and a copy in `lab/policy/history/<policy_id>.json`, with the week's evidence, the
pre-registered criteria, the decision and the questions in `docs/META_LOG.md`. The nightly run writes the policy id,
its SHA-256 and the resolver's provenance (`active`, `history`, `fallback:previous` or `fallback:champion`, with any
validation errors) into the input log of D, which is hashed and pushed with the forecast.

## 2. What exists now (2026-12-02)

- **App** (`predictor/`): the deployed ensemble, carried over from a fork that has since been deleted. It has three members (a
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

The registry (`lab/registry.yaml`, to be created in phase 2) lists every component with:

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

**Identity.** A shadow is pinned to a commit. Any change to its code or settings makes a new component with a new id
and a record that starts from zero.

**Two kinds of shadow.**

- **Free shadows** are computed from forecasts that are already stored: combination rules, corrections and member
  subsets. They cost nothing, so there can be many.
- **Pipeline shadows** need their own model run, for example a new input model or a new member, and are limited by
  compute (section 7).

**Frozen inputs.** Pipeline shadows do not have to finish before the gate. The forecast cycle writes a snapshot of all
inputs as they stood at the gate and pushes its SHA-256 before the gate, together with the team forecast. A shadow is
then run on that frozen snapshot with a pinned commit. The harness is deterministic given both, which has been verified
bit for bit for every component except the app's wall-clock-dependent path. So a shadow run in the afternoon is as much
a forward forecast as one issued at 11:00. The team forecast is issued and hashed first, and shadows never delay it.

**Plug-in interface (phase 2).** Today the residual-load variants are `--rl-variant` flags inside
`lab/harness/faithful_bt.py`, which the research agent may not edit. Before the research loop starts, components move
behind an interface outside the harness, so that adding a shadow never touches the judge.

## 4. Promotion and retirement: a sequential test on the forward record

**What is compared.** A candidate is never compared alone with the team forecast. The test compares the team forecast
with the candidate included against the team forecast as it stands (T). The inclusion rule is fixed in the registry
when the candidate is registered, by component type:

| Type | "T with c" means |
|---|---|
| Input model (for example a residual-load variant) | the full pipeline with the input swapped in |
| Price member | the current combination with c added: weight 1/(K+1) under equal weights, or the prior weight under dynamic weights |
| Combination rule | the rule applied to the active members |

This matters because a member that is worse than the blend on its own can still improve the blend. On 2026-12-02 all
three members scored 1.46–1.59 ct/kWh and their blend 1.36.

Every member forecast is stored, so "T with c" and T are recomputed for each day from stored forecasts, using the T that
was in force on that day. When T changes after a promotion or demotion, the running sequences carry on against the new
T. The estimand is the running average of the daily conditional improvement over whichever T was in force. Promotions do
not reset other candidates' records.

**Daily loss difference.**

    d_t = MAE_t(T with c) - MAE_t(T)

MAE is in ct/kWh over the quarter hours of day t, and negative values mean the candidate helps.

Missing days are handled as follows:

- **The whole cycle failed** (for example 11-30): the day is excluded for every component and logged.
- **The candidate failed and T was issued:** the candidate is scored as what its own fallback would have produced (the
  base input for an input model; T itself for a member or a combination rule, so d_t = 0).
- **Frequent failure:** a candidate that fails on more than 5% of days is retired, whatever its score. Failing on hard
  days therefore cannot help a record.

**Blocks and clipping.** Neighbouring days share weather regimes and fuel prices, so the test runs on non-overlapping
7-day block means of d_t. For each block the lab reports the lag-1 autocorrelation of the block means. If it exceeds 0.3
on the first 12 blocks, the lab switches to 14-day blocks for all components.

Block means are clipped to [-B, B], and the estimand is the mean of the clipped block means. B is fixed now at 4 block
standard deviations, as measured on the stored days. The daily difference between two good variants has an effective
standard deviation of about 0.20 ct/kWh, which gives about 0.08 per 7-day block, so B = 0.35 ct/kWh. A larger B only
costs power: an earlier draft used B = 1.5, about 20 block standard deviations, which would have made a 3% gain
undetectable for years.

**The test.** For each candidate the lab maintains an always-valid empirical-Bernstein confidence sequence (Waudby-Smith
and Ramdas) on the clipped block means. It is updated after every completed block and may be inspected at any time
without a peeking penalty.

- **Bet size.** The bet size of the underlying betting process is a predictable choice. It is set from the candidate's
  backtest estimate, which costs no validity and puts the stored days to legitimate use.
- **Spending α across the stream.** Candidates are numbered in order of registration, and candidate k gets level
  α_k = α · 6 / (π² k²), with α = 0.10. That keeps the overall chance of any false promotion below 10% however many
  shadows are tried.

**Decisions.** Each decision is logged with its sequence.

| Decision | Rule |
|---|---|
| Promote (shadow → active) | upper bound below 0 |
| Retire for futility | lower bound above -δ, with δ = 0.05 ct/kWh: the candidate cannot be worth δ |
| Retire for timeout | 39 blocks (9 months) without a decision |
| Demote (active → retired) | the same sequence, run on the active component's contribution (T against T without it), shows harm (lower bound above 0) or futility (lower bound above -δ after at least 26 blocks) |

Demotions happen one component at a time.

**Cost of demotion checks.**

- **Price members and combination rules:** the leave-one-out comparison can be computed after the fact from stored
  forecasts. With dynamic weights, renormalising the remaining weights is an approximation, and the log says so.
- **Input models:** they have no after-the-fact counterpart. After a swap, the replaced input keeps running as a
  reference shadow for 26 blocks so that its contribution can be measured.

**Reported effects.** Effects of promoted components are reported shrunk towards zero (the selection bias of winners),
not as raw means.

**What this costs in time.** With block standard deviation 0.08, B = 0.35 and α_k = 0.02, measured by simulation on
2026-12-13 (`lab/policy/topline.py`, the empirical-Bernstein sequence with predictable plug-in bets, 200 simulated
records per row, normal block means; the owner approved replacing the earlier, hand-estimated table the same day). The
bet cap is 0.5 by default and 0.75 when the bet size is set from a backtest estimate:

| True gain | Share of the blend's MAE | Blocks to a decision, median (interquartile range), cap 0.5 | cap 0.75 |
|---|---|---|---|
| 0.17 ct/kWh | 10% | 40 (38–42), about 9 months | 27 (26–29), about 6 months |
| 0.10 ct/kWh | 6% | 68 (63–72), about 16 months | 48 (44–51), about 11 months |
| 0.05 ct/kWh | 3% | not within 120 blocks in 86% of records | 102 (90–115), about 2 years |

The earlier table gave 6–8, 12–15 and 25–35 blocks. The difference comes from the range: a confidence sequence that is
valid for every distribution on [−B, B] cannot bet more than the range allows, so with B at about 4 block standard
deviations it needs tens of blocks even for a large gain. One consequence is not settled here: the timeout of 39 blocks
in the decision table above retires most candidates with a real 6% gain before they can be promoted. That, and whether
B or the bet sizing should change, are open questions for the owner (section 11).

Even a 10% improvement takes the better part of a year to prove forward. Two things follow:

- **The agenda favours large-effect levers,** such as the shared daily level miss (section 6), over small refinements.
- **The lab runs as many candidates as its compute allows** (section 7). Throughput comes from width.

## 5. Combination: dynamic Bayesian weights over convex blends

The combination is Bayesian, and it is placed directly on the blend weights, not on which single member is "true".
Posterior model probabilities (classical dynamic model averaging) tend to concentrate on one member. Here the gain comes
from diversification: equal thirds beat every single member and about 150 learned weighting schemes on the stored days.
A posterior over the simplex of convex combinations competes with the best blend instead.

**Model.** The weights w for the K active members lie on the simplex.

- **Prior:** Dirichlet(κ/K, …, κ/K), centred on equal weights. κ sets how much evidence is needed to move away from
  them.
- **Likelihood:** a Laplace likelihood of the realised quarter-hour prices under the blend Σ_k w_k f_k.
  - The scale b is common to all candidate weightings: the trailing 28-day MAE of the current blend.
  - It is tempered by τ = n_eff / 96, where n_eff is the effective number of independent observations per day.
- **Forgetting:** the log-likelihood of a day s contributes with factor α^(t−s), so old days fade (a power prior).

The resulting log-posterior on day t is

    log p_t(w) = log Dirichlet(w; κ) - (τ / b_t) · Σ_{s<t} α^(t−s) · Σ_q |y_{s,q} − Σ_k w_k f_{k,s,q}|

This is exponential weighting of the blend's own MAE over all convex combinations, shrunk towards equal weights. The
issued weights are the posterior mean. With K ≤ 6, a quasi-Monte Carlo sample of the simplex (about 20,000 points)
computes it in well under a second.

**Timing.** The weights for day D use realised days up to D−1 only. Prices for D−1 are published on D−2, so they are
known before the D−1 gate. The scale b also uses days up to D−1 only.

**Fixed settings, not tuned.**

- α = 0.97, an effective memory of about 33 days.
- n_eff is measured, not tuned: it is the effective sample size of a day's 96 errors, from the within-day autocorrelation
  of the stored errors. It is expected around 3–6, so τ ≈ 0.03–0.06.
- κ = 30 · τ · 96 / K, so moving a weight by about 0.1 takes roughly a month of consistent evidence.

These are frozen before the live record counts. Choosing them with the stored days in mind costs power but not validity,
because the forward test in section 4 gates adoption.

**Adoption.** The dynamic weights enter as a shadow combination rule against equal thirds.

The expected gap is small, around 0.01 ct/kWh, which the section 4 test would take years to show. Dynamic weights are
worth having for robustness when a member degrades (a new data source, a regime change), not for average accuracy. The
honest options are therefore:

1. adopt them under a non-inferiority rule: the upper bound of the sequence falls below +0.02 ct/kWh after at least 12
   blocks;
2. keep them as a monitored shadow that is switched on only when a member is demoted.

This is an owner decision (section 11). Until it is made, the weights are computed and reported daily but not used.

**New members.** A promoted member enters the prior with the weight it was tested at (1/(K+1)), consistent with the
inclusion rule in section 4. It keeps or loses weight from there on the posterior.

**Later candidates.**

- **Time-of-day weights:** the same posterior per window (00–06, 06–10, 10–16, 16–21, 21–24) with a hierarchical
  Dirichlet tying the windows together.
- **Classical dynamic model averaging:** as a comparison shadow.

Both are shadows like any other.

## 6. The research loop and its budget

**Daily allowance.** Operations come first and are fixed: fetch, forecast, hash, issue before the gate, score, update the
record and the weights, commit the data. After that, one research session runs on the agenda's top item, with a fixed
allowance:

- one agent session of at most N_tokens (to be set by the user);
- compute runs of at most 20 minutes each;
- at most 4 single-thread processes;
- no heavy CPU in the hour before the gate.

**Agenda.** `docs/AGENDA.md` (to be created in phase 2) is a ranked list of levers. Each lever carries:

- a **value estimate**: a hindsight bound on what it could be worth, times the probability that it works. Examples of
  bounds already measured: perfect residual load is worth at most about 0.07 ct/kWh beyond `matched`; removing the
  shared daily level miss would be worth about 0.75 ct/kWh.
- a **cost estimate** in sessions;
- **status**.

The ranking is value per unit of cost. A Fable-class supervisor reviews the ranking, the trials log and the promotion log
once a week. It may reorder the agenda and close levers, but it cannot change the judge.

**Outcomes.** Every research session ends in exactly one of three ways, logged in `docs/TRIALS.md`:

1. **A new shadow** is registered. It must pass a backtest screen first: it must not be clearly worse than the champion
   on the stored days (the upper end of its paired 90% interval against the champion must be below +0.05 ct/kWh), and
   it must produce sane forecasts with no gaps.
2. **A dead end**, recorded with its numbers.
3. **A sharper value estimate** for a lever, which re-ranks the agenda.

The research agent never edits `lab/harness/`, `lab/scoring/`, `lab/promotion/` or the data repository's history.
(`lab/scoring/` and `lab/promotion/` are to be created in phase 2; until then the scorers live in `lab/live/`
(`score_live.py`, `score_cache.py`, `naive.py`), and they are covered by the same rule.)

## 7. Compute and operations

- **Issue time (owner decision, 2026-12-07).** The lab issues its forecast for D at D-1 00:00 Europe/Berlin, a 24-48 h
  horizon, instead of before the D-1 12:00 auction gate. Every gate rule of the harness now reads that issue time
  (`faithful_bt.py --gate midnight`, the default): weather vintages from it (the slots of D become d2/d3), the leak
  checks, the IFS publication limit. Prices, TSO figures and gas keep the D-1 23:45 cut, since all three are published on
  D-2. The frozen champion runs at the new gate as the comparator, alongside upstream and naive; the old gate stays in
  the code (`--gate noon`) for replays and the bit-identity check. Expected cost of the earlier issue time
  (`docs/results/MIDNIGHT_GATE.md`, rebuilt inputs): the champion's daily MAE rises by +0.131 ct/kWh [+0.045, +0.236]
  on 27 stored days (1.904 → 2.035, about 7 %), almost all of it in the evening windows, whose weather becomes 3 days
  old; `matched` and `matchedifs` lose about +0.06 and keep their lead over the champion at the new gate.
  **The frozen champion from 2026-12-08 on** is the 37978d1 code (rl base) at the midnight gate, trained on the S3-rebuilt weather history (the fork's API archive was lost) and fed S3 weather every night. Its forward record from the first midnight issue (D = 2026-12-10) is therefore not comparable with its record up to 2026-12-07 (noon gate, API-sourced weather); the same holds for every shadow and for upstream. Comparisons of the lab's forecast A with the champion stay valid, since both are issued under the same conditions each day.
- **Compute per day.** The live cycle has to finish within the scheduled 25-minute window (`timeout 1500`), and today's
  five forecasts take about 7 minutes. The shadow budget is whatever fits between that and a safety margin of 10
  minutes. Each component's measured cost is in the registry (phase 2).
- **Scheduling (from 2026-12-07).** One nightly cycle in a Claude cloud session (EPEX DAILY), fired by a scheduled task at
  about 22:37 Berlin on D-2: MOSMIX log, live forecast for D, push before D-1 00:00 Berlin (section 8), then the price
  score of D-1 (cleared at noon that day), the residual-load score of the day that is ending, and the evaluation. A
  separate weekly session (EPEX META) adjusts the policy on Sunday mornings. Nothing runs on a local machine; the
  systemd timers of `install/` (09:10 UTC forecast, 09:44 MOSMIX, 13:45 Berlin scoring) are obsolete. Commands in
  `docs/RUNBOOK.md`.

  Research runs after scoring, in Claude sessions only, never from a timer.
- **Persistent state (from 2026-12-07).** Cloud containers start with an empty `$LAB_SP`. The price, TSO and gas
  history is refetched into scratch on every cold start (`bootstrap_stores.py`, about 12 minutes) and is never
  persisted. The weather history the run cannot refetch at night is persisted in the data repository's `inputs/`
  (section 8): the app's weather stores, the grid d2 histories, the IFS vintages and MOSMIX. The Open-Meteo API quota
  on the shared egress IP is spent by the evening, so the nightly weather comes from the S3 bucket. The backtest-only
  vintages are rebuilt on demand after the 00:00 UTC quota reset and kept in scratch.
- **Environment.** `lab/setup_env.sh` builds the three Python environments (LightGBM, Timestral, the Open-Meteo file
  reader). The Timestral weights must be in the Hugging Face cache of the user that runs the lab before the first run,
  because the harness sets `HF_HUB_OFFLINE=1` (`lab/setup_env.sh --weights`). Network access is needed to:
  - energy-charts;
  - Open-Meteo and its S3 bucket;
  - Bright Sky;
  - GitHub (the pre-gate push; upstream 9c0c17c once);
  - ENTSO-E, with the key stored as a secret in `$LAB_SP/entsoe/key` or the environment's secret store, never in a
    repository.
- **Fail-safe.** A failing shadow never delays the issued forecast. If the active configuration fails, the forecast falls
  back to the previous day's configuration, then to the plain app. Each fallback is logged.

## 8. Storage

- **epex-forecast-lab** (this repository): code, registry, agenda, docs, trials and promotion logs, and the daily note
  `docs/live/<D>.md` (hashes and input log of each issued forecast).
- **epex-forecast-data:** the record. It holds:
  - the issued forecast files with their SHA-256 sums and input logs (`forecasts/<D>/`);
  - per-day scores per component (`scores/`);
  - the daily weights (phase 3);
  - the logged inputs that cannot be fetched again later: the MOSMIX station forecasts, and the ECMWF IFS vintages on
    the 58 grid points in monthly partitions, since the public bucket keeps only about 3 months;
  - from 2026-12-07, the weather history a fresh container cannot refetch within the nightly window
    (`inputs/weather/`: the app's zone and grid weather stores and the grid d2 histories, monthly partitions, lossless
    integer encoding), written by `export_data.py --part weather`.

  Files are copied from scratch by `lab/live/export_data.py`, by allow-list only.
- **Order of commits, and what makes the record tamper-evident.**
  1. **Forecast task, before the issue time:** commit and push the lab's `docs/live/<D>.md` and the data repository's
     `forecasts/<D>/` (with `SHA256SUMS`, the policy record `policy_<D>.json`, plus the day's MOSMIX and IFS inputs) to
     the remote **before D-1 00:00 Berlin** (until 2026-12-07: before the D-1 12:00 Berlin gate). If the push fails or
     lands late, the forecast still stands, but it is marked as not pushed before the issue time in the record.
  2. **Scoring task, after the auction:** commits scores only (`scores/<D>/`, `scores/scores.csv`); it never touches
     `forecasts/`.

  The record is tamper-evident only through the pre-gate pushes together with branch protection on `main` in both
  repositories that forbids force-pushes (to be set by the owner). Commit timestamps alone prove nothing: they are set
  by the committer.
- **Not stored:** realised EPEX prices (the scorer refetches them), the app's price, TSO and gas stores (scratch,
  section 7) and raw weather files (rebuildable caches; the weather stores' settled history is stored, see above). The ENTSO-E key and EPEX rules documents go in neither repository.

## 9. Governance

- **Data commits:** the lab may commit daily data without asking.
- **Code commits:** the research agent commits to branches only. `main` is protected:
  - no force-push and no direct pushes;
  - a CODEOWNERS entry naming the user for `lab/harness/`, the scorers, the promotion code, the registry schema and
    this document;
  - merges of other code after the weekly supervisor review.
- **Live runs** use `main` only. A shadow's pinned commit must be reachable from `main` or from a tagged research branch.
- **The judge** (harness, scorers, promotion rule, combination settings) changes only through a pull request the user
  approves.
- **The app** (`predictor/`) is the code Home Assistant users run, and this repository is now its home. Changes reach
  `main` by pull request with their forward record.
  - Changes to `predictor/` that alter forecasts are components like any other: shadow first, then promotion.
  - Pure fixes (security, robustness) must leave every forecast bit-identical, checked by a replay.
- **Credentials:** the data repository is written with its own credentials (a deploy key with write access to that
  repository only). The ENTSO-E key lives in the scratch directory or in a secret store, never in either repository or
  the session environment.
- **Alerting:** if the team forecast is not issued 30 minutes before the gate, the user is notified.
- **Weekly report:** the user gets the scoreboard, promotions, retirements, the agenda changes and the budget spent.

## 10. Roll-out

| Phase | Content | Exit condition |
|---|---|---|
| 0 | Migrate code and data into the two repositories (no history) | Lab reproduces the fork's forecasts bit for bit (except the app's wall-clock-dependent path, checked within the same quarter hour) |
| 1 | Move the scheduled live cycle to the lab; data commits daily | One week of issued forecasts from the lab |
| 2 | Registry, scorer per component, the sequential test running on the five existing forecasts (reporting only) | Test output reviewed by the user |
| 3 | Dynamic weights as a shadow combination rule; the promotion rule switched on | First decision logged |
| 4 | Research loop on a daily budget; weekly supervisor review | Running unattended for a month |

## 11. Open decisions for the user

- the proposal in section 1a: decided on 2026-12-07 (section 1b) that A is the issued team forecast under a weekly
  policy, that bounded levers may change it without passing section 4 first, which levers and rate limits apply, and
  that the champion, upstream and naive keep running as frozen comparators. Still open:
  - whether an LLM member is registered at all, given the forward-only constraint and the weak prior from the
    outage test;
  - whether quantile outputs are added, which the tail lever needs;
  - whether B, the bet sizing or the 39-block timeout of section 4 should change, now that its table holds the measured
    durations (corrected 2026-12-13 with the owner's approval);
- the daily token allowance N_tokens and the weekly supervisor allowance;
- whether the scoring session may store realised prices in the private data repository (currently no);
- the cloud environment for fresh daily sessions: hosts, the setup script, and the ENTSO-E secret;
- whether the team forecast may switch automatically on a promotion, or should first notify the user for a set period;
- adopting the dynamic weights: non-inferiority rule or monitored shadow (section 5);
- the licence for `lab/`, `docs/` and `install/` (currently all rights reserved);
- the open harness changes listed in `docs/MIGRATION.md` (the growing d2 training history of `matched` and
  `matchedifs`, the emergency weather fill, the long-format score table, price-store overwrites).
