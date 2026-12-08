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
