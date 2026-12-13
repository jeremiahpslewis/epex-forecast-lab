# Weekly procedure of the meta step (EPEX META), A version 2

This file is part of A (`docs/DESIGN.md` section 1b): changing it is a tier-2 change and starts a new A. It says what
the weekly run reads, how it decides and how it logs. The rules it applies to itself here are stricter than the
validator's bounds; the validator is the hard limit, this procedure is how the meta step chooses inside it.

## When

The weekly run starts on Sunday morning (Berlin) from a scheduled task. The policy it writes must be on the lab's `main`
before the next midnight run, at 00:00 Berlin on Monday, which issues D = Tuesday. A new policy therefore has
`first_delivery_day` = the Tuesday after the run, and `policy_id` = the Sunday's date. If the run cannot finish before
then, it commits nothing and the policy in force stays.

## What is read, in this order

1. **The record of the nightly run** for every D since the last weekly run: `docs/live/<D>.md` (input logs, which
   policy was resolved and whether a fallback was taken), `docs/live/eval_*.md` (DAILY's daily evaluations), and the
   data repository's `scores/scores.csv` and `scores/<D>/` (prices and residual-load scores per member). Missing days,
   fallbacks and late pushes are listed first, before any accuracy number.
2. **Last week's pre-registered criteria** in `docs/META_LOG.md`. They are scored before anything else is looked at,
   and the verdict is written down as it comes out.
3. **The top line**: `python lab/policy/topline.py <scores> --start <first D of this A version>` (columns as the
   scorer writes them), and the safety rule of section 1b (28-day mean of d_t above +0.10 ct/kWh, or the lower bound of
   the confidence sequence above 0, means the next policy is the champion policy).
4. **The fixed diagnostic set**, always the same tables, on the record at the midnight gate only:
   - MAE by window (00–06, 06–10, 10–16, 16–21, 21–24) for A, every source's blend and members, the champion, upstream
     and naive, over the last 28 and the last 56 scored days (or the whole record if shorter), as differences against
     A;
   - the same split by day type: working days, Saturdays, Sundays and public holidays (DE), each compared only with
     its own type; and, across those, TSO-fallback nights (the input log's `checks.TSO_fallback` set: D-1's TSO wind
     and solar were not published at the issue, and every run used figures through D-2) against full-input nights;
   - a robust view (MAE without each day's 5% largest absolute errors) and a tail view (the 5% largest errors alone),
     read separately; the top line stays the unadjusted MAE;
   - residual load against price: per day the residual-load MAE of each source (GW) next to its price MAE, and the
     split of days into input days (champion residual-load MAE above its 28-day median) and pricing days (the rest);
   - 7-day block means of every paired difference, never single days; the paired 7-day block bootstrap of
     `lab/harness/common.py` for intervals. A single day is noise (daily blend MAE ranges from about 0.4 to 3+ ct/kWh,
     and 18 ct/kWh on 2026-12-03); 96 quarter hours are 3–6 effective observations.
5. **The agenda** (`docs/AGENDA.md`), `docs/TRIALS.md` and the research results that changed since last week.

## How a tier-1 decision is made

The criteria below are fixed in this file, so a decision is the outcome of a rule written before the data, not of a
reading of the week. At most two windows change per week, and each by at most one step of 0.05.

**Moving weight towards a component c in window w** (from the component with the largest weight in w, normally
`champion.blend`) needs all of:

1. c's source has at least 28 scored days at the midnight gate, switched on without a break (the validator checks the
   days; this rule needs them scored);
2. on the last 56 scored days (or all, if fewer, but at least 28): the paired difference of window-w MAE, c minus the
   current team forecast, has a mean below 0 and a 90% paired 7-day block-bootstrap interval whose upper end is below 0;
3. it is negative in at least 3 of the last 4 complete 7-day blocks;
4. it stays negative with the single most favourable day for c removed;
5. it does not come from one day type only (negative on working days, and not positive beyond its interval on weekends),
   and it does not come from TSO-fallback nights only (negative on full-input nights);
6. for a residual-load variant (`matched`, `matchedifs`): its residual-load MAE over the same days is not more than 5%
   worse than the champion's; a price gain with worse inputs is noted and not acted on;
7. the criterion was pre-registered in `docs/META_LOG.md` at least one week earlier, naming c, w and the step.

**Moving weight back** by one step happens when the same statistic's interval has a lower end above 0 on the last 28
days, or when c's source failed on more than 5% of nights in the last 28. No pre-registration is needed to move towards
the champion.

**Reverting to the champion policy** in one step happens under the safety rule, after any night on which the policy
could not be resolved without a fallback twice in a row, or when the owner asks.

**Shadows.** A shadow that carries no weight is switched off only when it fails on more than 5% of nights or when its
compute is needed (the nightly run must finish well inside its window). Switching a shadow on needs the owner's yes if
it is not yet registered.

**Nothing else.** If no rule fires, the policy stays as it is and no new file is written. "No change" is the expected
outcome of most weeks.

## Pre-registration

Each weekly entry in `docs/META_LOG.md` ends with the criteria the next run will score: which component, window and
step each candidate decision concerns, which statistic, which days, and the threshold. They are written before the
week they will be scored on has happened, and they are committed with the entry. A criterion that is not
pre-registered can be noted as exploratory but does not move a weight.

## Research within the run

The run works the top item of `docs/AGENDA.md` as research: compute runs of at most 20 minutes each, at most 4
single-thread processes, no splitting of a long job into chained runs, on stored forecasts and scores where possible.
Each session ends in one of section 6's three outcomes (a proposed shadow, a dead end with its numbers, a sharper value
estimate) and is logged in `docs/TRIALS.md` with an `M` id. A proposed shadow is tier 2: the meta step writes the code
on a branch, sends it to the coordinator and asks the owner.

## Questions to the owner

At most three per week, in one AskUserQuestion call where possible. Each question stands on its own: what is asked,
the evidence in one or two sentences, and the recommended option first. Only tier-2 matters are asked. An unanswered
question counts as "no" for that week and may be asked again a later week if the evidence has changed.

## Writing the policy

```
# edit lab/policy/active.json (new policy_id, first_delivery_day = Tuesday, log_ref to the week's META_LOG entry)
python lab/policy/validate.py                     # must print "valid"
cp lab/policy/active.json lab/policy/history/<policy_id>.json
python lab/policy/validate.py --chain             # every history entry valid
python lab/policy/validate.py --resolve <Tuesday> # provenance "active"
python -m pytest --noconftest tests/test_policy.py
git add lab/policy docs/META_LOG.md docs/AGENDA.md && git commit && git push origin HEAD:main
```

## Logging

Every weekly entry in `docs/META_LOG.md` has the same parts: the record of the week (nights issued, fallbacks), the
verdicts of last week's pre-registered criteria, the top line (blocks, mean d, bounds), the diagnostic tables in short,
the decision (policy id and sha256, or "no change") and the rule that produced it, the research done, the questions
asked with the answers or "no answer", and the criteria pre-registered for next week. The summary sent to the
coordinator is the decision, the questions and the top line, in a few sentences.

## Interface with the nightly run

Agreed through the coordinator; DAILY implements it in `lab/live/`.

- **Reading the policy.** For delivery day D, the nightly run calls `validate.resolve(D)` (or `team_forecast(all_df, D)`
  in `lab/policy/apply.py`, which calls it) and never reads `active.json` directly. The resolver returns the newest
  valid policy whose `first_delivery_day` is on or before D; if `active.json` is invalid or unreadable, the policy in
  force from `lab/policy/history/`; if there is none, the built-in champion policy. It never raises on bad policy files.
- **Building A.** `apply.team_forecast(all_df, D)` takes the night's `forecast_<D>_all.csv` (read with `comment="#"`)
  and returns the 96 values of A and a log dict. A component that failed that night is dropped and the window
  renormalised if at least half its weight remains; otherwise the window uses `champion.blend`, then `app.blend`.
- **Writing.** `team_forecast_<D>.csv` keeps its layout; `blend` is A, `source` is `policy:<policy_id>`, and the
  member columns are the champion's. The input log of D gets a `policy` block: `policy_id`, `policy_sha256`, the
  resolver's provenance (with errors), the weights used per window and the fallbacks taken.
- **Checking out the policy.** The nightly run uses the lab's `main` as it stands when the run starts; it does not
  pull during the run.
- **Scoring A.** The scorer must score `team_forecast_<D>.csv` itself (a `team_blend` column and the policy id in the
  score row) before any non-champion policy is accepted. That is a change of the judge, by pull request the owner
  approves; the validator's `TEAM_SCORED` is switched on with it. Done: the scorer scores the team file since lab
  `main` 94fd727, and `TEAM_SCORED` is on since 2026-12-08.
