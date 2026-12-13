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
