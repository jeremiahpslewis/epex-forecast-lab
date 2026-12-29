# Meta log (EPEX META)

One entry per weekly run, newest last, in the form of `docs/META_PROCEDURE.md` ("Logging"). The policy files are in
`lab/policy/` (`active.json`, `history/`); the charter is `docs/DESIGN.md` section 1b.

## 2026-12-07: initial policy

**A version 1 starts.** The owner decided on 2026-12-07 that the forecast is issued at 00:00 Berlin on D-1 by a nightly
run, and that A is the issued team forecast under a weekly policy (`docs/DESIGN.md` section 1b). The record of A at the
midnight gate starts with the first D it issues; the validator assumes D = 2026-12-09
(`MIDNIGHT_GATE_FIRST_D`, to be confirmed by the coordinator).

**Evidence available.** Nine scored days at the old 11:00 UTC gate (D = 2026-11-28 to 12-07, 11-30 not issued),
`docs/SCOREBOARD.md`: mean blend MAE champion 4.087, app 4.013, `matched` 4.033, naive 9.029 ct/kWh; without the
12-03 spike champion 2.310, app 2.222, `matched` 2.222. Nine days are about one block and a third, at a different gate;
they are context, not evidence for a weight. The data repository (`scores/scores.csv`, `scores/<D>/`) could not be
read from this session (access to `epex-forecast-data` was not granted), so these numbers come from the scoreboard.

**Decision.** Policy `2026-12-07`, from D = 2026-12-08: the team forecast is `champion.blend` in every window; shadows
`matched` and `matchedifs` on, `tuned` off (not implemented) at its defaults. SHA-256 of the canonical JSON:
`c292481d9cc9572d4816caa7b7eddd0f883b8676e4460f4b99834632e0201683`. Rule: the charter's starting point. No other
policy is possible yet: no source has 28 days of record at the midnight gate, and the scorer does not yet score the
team forecast (`TEAM_SCORED = False`).

**Top line.** No scored day of A version 1 yet.

**Questions to the owner.** None this week; phase 1 goes to the coordinator for review first.

**Pre-registered for the run of 2026-12-13.** Operational only, since no weight can move before 2027-01-06:
1. every night from the first midnight issue resolved the policy with provenance `active` and no fallback;
2. `team_forecast_<D>.csv` equals `champion_blend` on every night (A = champion while the policy is the champion
   policy);
3. the shadows `matched` and `matchedifs` issued on every night; any failure is counted towards the 5% rule.

### 2026-12-08: TEAM_SCORED switched on

The scorer scores the issued team forecast since lab `main` 94fd727 (`team_blend` and `policy_id` in `scores.csv`; the
nightly run builds A through `lab/policy/apply.py` in `lab/live/policy_run.py`). `TEAM_SCORED` in the validator is now
`True`, a tier-2 commit through the coordinator. It does not make a new A (section 1b) and changes no policy: the
policy in force is still `2026-12-07` (champion), and the 28-day record rule still blocks every other source.

### 2026-12-08: first midnight-gate day confirmed

The first forecast issued at the midnight gate is D = 2026-12-10: `forecasts/2026-12-10/` with
`policy_2026-12-10.json` is on the data repository's `main` at aa2842e, committed 21:52:55 UTC, before the 23:00 UTC
deadline (confirmed by the coordinator). `MIDNIGHT_GATE_FIRST_D` is now 2026-12-10 (it was assumed 2026-12-09), and
`topline.py` counts the blocks of A version 1 from that day. No source can carry weight before D = 2027-01-07. This
corrects a constant to the fact it was meant to hold and does not make a new A.

## 2026-12-13: weekly run

**Record of the week.** The midnight run issued D = 2026-12-10 to 12-14 (five nights), all pushed before their
deadlines. Four are scored (12-10 to 12-13). The policy resolved from `active` (policy `2026-12-07`, sha256
c292481d9cc9) with no fallback on all five nights. D = 12-11 and 12-12 were issued with TSO wind and solar through
D-2 only (`checks.TSO_fallback`: energy-charts published D-1's figures late), the same reduced inputs for every run.
On 12-13 both shadows, `matched` and `matchedifs`, failed: a stored-only diagnostic needed TSO rows for 12-11 that were
never published. DAILY fixed this in 57e680c (the diagnostic is skipped and logged). The data repository is now
readable from this session (attached 2026-12-13).

**Pre-registered criteria of 2026-12-07, verdicts.**
1. Policy resolved from `active` with no fallback every night: met, 5 of 5 nights.
2. `team_forecast_<D>.csv` equal to `champion_blend`: met, identical on all 5 nights (largest absolute difference 0.0).
3. Shadows issued every night: not met, 4 of 5 nights. One failure in the first 28-night window is 3.6%, under the 5%
   rule; two more before 2027-01-07 would breach it.

**Top line.** A version 1, D = 2026-12-10 to 12-13: 4 scored days, d_t = 0 on every day (A is the champion), no
complete block. A1 never departed from the champion policy, so under the amended charter it spends no α.

**Diagnostics** (4 scored days, 3 for the shadows; MAE ct/kWh, difference against the champion on the same days):

| run | day | 00-06 | 06-10 | 10-16 | 16-21 | 21-24 |
|---|---|---|---|---|---|---|
| team = champion | 1.946 | 1.533 | 2.080 | 2.309 | 2.116 | 1.583 |
| `matched` (3 days) | −0.183 | −0.023 | −0.119 | −0.451 | −0.161 | −0.088 |
| `matchedifs` (3 days) | −0.163 | +0.019 | −0.144 | −0.381 | −0.167 | −0.112 |
| app | +0.014 | −0.020 | −0.037 | +0.053 | +0.053 | +0.008 |
| upstream | +0.637 | +0.189 | −0.275 | +0.467 | +1.818 | +1.125 |

Most of the shadows' lead comes from 12-10 (−0.48 and −0.40); on 12-11, a TSO-fallback night, they were worse by
+0.08. On 12-10 the champion's tree residual load was 2.72 GW too high and `matched`'s almost unbiased, and on 12-12
every model set overestimated the residual load (champion trees +2.19 GW) with prices too high by about 1.6. Three
days are not evidence; this only sets the pre-registrations below.

**Decision.** No change of weights: no source has 28 days of record at the midnight gate (earliest D = 2027-01-07),
so no rule of the procedure can fire. Policy `2026-12-13` from D = 2026-12-15 carries the same weights as
`2026-12-07` and exists only because the charter changed (A version 2, below). SHA-256
`118ac249c94c881cb066e44e2e42395c00d28c1a1c072f6f7c48b1ffd7a82345`.

**Questions to the owner** (two asked, both answered):
1. Section 4's timing table was three to five times too optimistic. Answer: correct the table, keep B and the test.
   Done on the same branch: section 4 now holds the measured durations at α = 0.02 (median 40 blocks for 0.17 ct/kWh
   and 68 for 0.10 with the default bet cap; 27 and 48 with bets sized from a backtest). It also notes that the
   39-block timeout would retire most candidates with a real 6% gain; whether B, the bet sizing or the timeout
   should change is left open in section 11.
2. Whether a version of A that never departed from the champion policy may spend no α and pass its test number on.
   Answer: yes. Charter section 1b is amended ("Versions and test numbers"), and A version 2 starts at D = 2026-12-15.
   It also adds TSO-fallback nights as a fixed day type to `docs/META_PROCEDURE.md` (diagnostics and decision rule 5),
   which costs no test power under the amendment. Validator: `A_VERSION = 2`, and history entries of earlier
   versions stay valid for the fallback chain.

**Research.** Agenda item 5 (section 4's timing) was worked this week through the simulation above, and is closed as
far as the meta step goes. Other items wait for the midnight-gate record.

**Pre-registered for the run of 2026-12-20.**
1. Every night from D = 2026-12-15 resolves policy `2026-12-13` from `active` with no fallback, and
   `team_forecast_<D>.csv` equals `champion_blend` (D = 12-14 used policy `2026-12-07`; so does any night before this
   policy is merged, which is harmless because the weights are the same).
2. The shadows issue on every night; the count of failures in the 28-night window from D = 2026-12-10 is reported
   (the 5% rule breaches at the second failure).
3. First weight candidates, to be scored only from the run of 2027-01-10 onward, with the rules of
   `docs/META_PROCEDURE.md` on the scored midnight-gate days up to that run: (a) `matched.blend` in window 16-21, step
   0.05 from `champion.blend`; (b) `matched.blend` in window 21-24, step 0.05 from `champion.blend`. `matchedifs` is
   not pre-registered: its window differences were close to `matched`'s on all three days, and one candidate per
   window keeps the number of comparisons small.

## 2026-12-20: weekly run

**Record of the week.** The midnight run issued D = 2026-12-15 to 12-21 (seven nights), each resolving policy
`2026-12-13` from `active`; D = 12-14 resolved `2026-12-07`, as intended. Six nights are scored (12-14 to 12-19 in
full; 12-20 for the app only). On D = 12-20 the champion, both shadows and upstream failed because the NL prices of D-1
were missing (DAILY added a labelled hold of a neighbour zone's missing prices from D-2, 8865356). The team forecast
fell back to `app.blend` in every window, as `apply.py` prescribes. No night was a TSO-fallback night.

**Pre-registered criteria of 2026-12-13, verdicts.**
1. Policy `2026-12-13` from `active` with no fallback, and team equal to `champion_blend`: resolution met on all
   seven nights; no fallback and team equal to the champion met on six of seven (bit-identical on 12-15 to 12-19 and
   12-21). Not met on 12-20, where the champion did not issue and the window fallback to the app was taken.
2. Shadows issue every night: not met. They failed on 12-13 (their own diagnostic) and 12-20 (the common failure
   above), 2 of the 11 nights from D = 12-10. The 5% rule of the procedure is breached, as pre-registered. Its only
   consequence in the procedure is permission to switch a shadow off; I do not use it, because the shadows carry no
   weight, cost no needed compute, and the 12-20 failure hit the champion as well. Failures that also hit the champion
   are counted separately from here on.
3. Weight candidates (`matched.blend` in 16-21 and 21-24): not due before the run of 2027-01-10.

**Top line.** A version 2, D = 2026-12-15 onward: 5 scored days (12-15 to 12-19), d_t = 0 on every one, no complete
block. D = 12-20 is excluded and logged: the comparator did not issue, so d_t is not defined. A2 has not departed from
the champion policy. Its weights stayed at 1 on `champion.blend`, and the 12-20 fallback is the champion policy's own
fallback, so A2 still makes no claim and spends no α.

**Diagnostics** (the midnight record, D = 12-10 to 12-19: 10 champion days, 9 shadow days; window MAE difference
against the champion on the same days, ct/kWh):

| run | day | 00-06 | 06-10 | 10-16 | 16-21 | 21-24 | days better |
|---|---|---|---|---|---|---|---|
| champion (MAE) | 1.861 | 1.165 | 1.794 | 1.968 | 2.755 | 1.635 | |
| `matched` | −0.071 | −0.026 | −0.066 | −0.105 | −0.207 | +0.127 | 6 of 9 |
| `matchedifs` | −0.055 | −0.008 | −0.083 | −0.074 | −0.161 | +0.104 | 5 of 9 |
| app | −0.005 | +0.011 | −0.001 | +0.025 | −0.070 | +0.009 | 4 of 10 |
| upstream | +0.219 | +0.253 | −0.064 | +0.177 | +0.147 | +0.734 | 5 of 10 |

`matched`'s day lead shrank from −0.18 (3 days) to −0.07 (9 days); without 12-10 it is −0.02. In 21-24, one of the two
pre-registered windows, it is now worse than the champion (+0.127). That is no decision: there are no 28 days and no
complete blocks, and the criteria are scored from 2027-01-10 as registered.

**Residual load against price.** The champion's residual-load load component, against the TSO day-ahead load (GW,
bias): −0.30 (Thu 12-10), −0.32 (Sat 12-12), −1.37 (Sun 12-13), then on working days +1.84 (Mon 12-14), +1.01, +2.02,
+3.36, +2.82 (Fri 12-18), and −0.25 on Sat 12-19. Wind was the other part (−3.4 to −2.5 GW on the windy days 12-10 to
12-13, +0.03 on 12-17). The price bias followed: positive on nine days in a row through 12-18, near zero on 12-19
(`docs/results/BIAS_DIAG_2026-12.md`, DAILY's evaluations). The bias is shared by all three members and by both
shadows, whose load component is the same model. A weekday-only rise through the week before Christmas fits falling
industrial load that the load model does not see.

**Research: the load model's calendar** (agenda, new item). The app's residual-load and Timestral models see
`weekday`, `holiday` (the share of German states with a public holiday), `ts`, `slot` and the sun's position
(`predictor/model/auxdatastore.py`, `residualload.py`). Nothing marks 24 and 31 December or the working days between
Christmas and New Year, which are not public holidays. The sun's position near the solstice is almost the same on
12-15 and 12-29. The 540-day training window holds a single earlier Christmas (2025), so even a new calendar feature
would learn from one example. Conclusion (a sharper value estimate, section 6): tier 1 cannot help, because every member
and both shadows share the load input, and no weight can move before 2027-01-07. A holiday-period calendar for the
load model is a tier-2 change worth about 10 working days a year; if the bias on those days is 1–2 ct/kWh, that is
roughly 0.03–0.05 ct/kWh of annual MAE. It could not be built, screened and registered as a shadow in time for this
Christmas, so it goes on the agenda, and the question waits for the evidence below. The champion is the comparator
and has the same blind spot, so the top line is not affected.

**Decision.** No change. No source has 28 days of record at the midnight gate, so no rule can fire, and no new policy
file is written.

**Questions to the owner.** None. The only tier-2 matter (a holiday-period load calendar) cannot affect this Christmas,
and its evidence is one week; it is pre-registered below and goes to the owner on 2027-01-03 if the criterion holds.

**Pre-registered for the runs of 2026-12-27 and 2027-01-03.**
1. Holiday load (diagnostic; scored on 2027-01-03): the champion's load bias (`champion_rl_base_tso_load_GW`, forecast
   minus TSO) averages above +2 GW over the working days D = 12-21, 12-22, 12-23, and above +3 GW over D = 12-28,
   12-29, 12-30. If both hold, the holiday-period calendar moves to rank 2 on the agenda and is put to the owner as a
   tier-2 question on 2027-01-03. If neither holds, it is closed for this year as unsupported.
2. Operational, each night: the policy resolves from `active` with no fallback, and the team forecast equals
   `champion_blend` whenever the champion issues. Shadow failures are counted in two groups: their own, and those
   shared with the champion.
3. The weight candidates of 2026-12-13 stand unchanged, scored from 2027-01-10.

## 2026-12-27: weekly run (completed on 2026-12-29)

The run started on 2026-12-27 at 08:45 UTC. It was cut off by a restart of this session's worker while its two owner
questions were open. Neither question reached an answer, so for that week both count as "no" and nothing depended on
them. The evidence was read on 12-27; this entry was written on 12-29 and adds what came in between, marked as such.
No policy change was due either way.

**Record.** The nightly run issued D = 12-21 to 12-25 and, after the outage, D = 12-29 and 12-30. Every one resolved
policy `2026-12-13` from `active` with no fallback, all five runs succeeded, and the team forecast was bit-identical
to `champion_blend`. D = 12-30 was a TSO-fallback night. Not issued, because energy-charts was unreachable (503s, then
connection resets): D = 12-26, 12-27, 12-28 and, added on 12-29, 12-31. Per section 4 these whole-cycle failures are
excluded for every component and are not counted as shadow failures. Energy-charts failed on 6 of the 7 issue evenings
from 12-23 to 12-29 (`docs/live/missed_2026-12-31.md`).

**Pre-registered criteria of 2026-12-20, verdicts.**
1. Holiday load, first part (D = 12-21, 12-22, 12-23; threshold +2 GW): the champion's load bias was +2.60, +2.55 and
   +4.08 GW, mean +3.08, so the first part is met. It is confounded, though. DAILY's counterfactual of 12-21 put most
   of the trees' 06-10 miss (+10.6 of +14.2 ct/kWh) on the price mapping, not on load. CF-PANEL found that the
   residual-load boosters extrapolate the raw timestamp, so D's residual load follows the last TSO training rows.
   The second part (D = 12-28 to 12-30) has lost 12-28 to the outage and has 12-30 on reduced TSO inputs. It is
   scored on 2027-01-03, as registered, on the days that exist.
2. Operational: met on every issued night (resolution, no fallback, team equal to the champion, no shadow failures).
3. Weight candidates: not due. Procedure rule 1 needs 28 scored days of `matched` at the midnight gate. With five
   nights lost to outages, that will not be reached by the run of 2027-01-10, so the candidates are scored at the first
   run where it holds.

**Top line.** A version 2: 11 scored days (12-15 to 12-25 and 12-29, without 12-20), d_t = 0 on every one. There are
two complete blocks (from 12-15, 6 days; from 12-22, 4 days) and the confidence sequence is [−0.350, +0.350]:
undecided, with no claim, because A2 has not departed from the champion policy.

**Diagnostics** (14 champion days, 13 shadow days, D = 12-10 to 12-24; window MAE difference against the champion,
ct/kWh): `matched` −0.040 for the day (8 of 13 days better), by window +0.005 / −0.058 / +0.080 / −0.251 / +0.006;
`matchedifs` +0.049; app −0.033; upstream +0.281. `matched`'s day differences range from −0.58 to +0.65, so there is
no evidence in either direction yet.

**Labels.** `matchedifs`' live record since D = 12-04 does not measure its design. Five of its 15 features are
ICON−IFS spreads, and on the IFS-only store they are a fixed fraction of the wind speed (`docs/research/cf/REVISIONS.md`
§4e). The ICON return is abandoned for this winter (`ICON_RETURN.md` §7). `matchedifs` is kept out of every weight
decision and pre-registration until it runs on the inputs it was designed for. I did not switch it off through the
policy: the nightly run does not read the policy's `shadows` field (it runs both shadows unless a command-line flag
says otherwise). A switch-off in the policy would therefore record something that does not happen. Wiring that field
in is a tier-2 change for the live run.

**Agenda changes.** The second TSO source moves to rank 1: four issues were lost in a week, and the residual-load
models must not be fed filled TSO rows. The shared daily level miss is re-estimated from `docs/research/cf/SYNTHESIS.md`:
the oracle bound is 0.479 ct/kWh over 85 live-like days, and gate-known signals capture 0–10% of it, so its value is
about 0.02. The ts-free residual-load boosters are closed as a dead end (`RL_TS.md`: blend +0.050 [−0.077, +0.159] over
38 days, load worse in both regimes). The ICON return is closed for this winter.

**Decision.** No change. No source has the record that the procedure requires, and no new policy file is written.

**Questions to the owner.** Asked on 12-27; unanswered because of the restart: (1) a second TSO source plus the
validated multi-day neighbour-price fill; (2) making the nightly run honour the policy's shadow switches. Both are
asked again on 12-29 within the same week's budget. Their answers are recorded below when they come.

**Pre-registered for the run of 2027-01-03.** (1) The holiday-load second part as registered on 2026-12-20, scored on
the issued days of 12-29 and 12-30, with 12-30 marked as a TSO-fallback night. (2) Operational, as before; whole-cycle
misses are counted separately from shadow failures. (3) The weight candidates are unchanged and scored from the first
run at which `matched` has 28 scored midnight-gate days.
