# Agenda (kept by EPEX META, `docs/DESIGN.md` sections 1b and 6)

Ranked by value per unit of cost. Value is a hindsight bound times a rough probability that the lever works, in ct/kWh
of daily blend MAE; cost in weekly research sessions (each within the 20-minute compute rule). Tier says what the
outcome needs: tier 1 the meta step can apply, tier 2 needs the owner's yes. Re-ranked every week; closed items move to
the bottom with their result.

Last update: 2026-12-20 (holiday-period load added; matched's lead shrank to −0.07 over 9 days).

| rank | item | value (bound × chance) | cost | tier | status |
|---|---|---|---|---|---|
| 1 | **Midnight-gate record of `matched` and `matchedifs`.** The only tier-1 lever that could move before spring: shift weight towards `matched.blend` in the windows where its residual-load gain sits (backtest 61 days: 16–21 −0.148, 21–24 −0.100; fresh18 21–24 −0.275 but 16–21 +0.068). Pooled 79-day blend gain −0.054 [−0.091, −0.015] at the old gate on strict-vintage weather; at 0.05 weight that is worth about 0.003 per step, so this is about building a record, not about the gain of one step. At the new gate (`docs/results/MIDNIGHT_GATE.md`, 14 rebuilt-input backtest days, post hoc for this purpose): `matched` −0.076 [−0.138, −0.013] and `matchedifs` −0.095 [−0.182, −0.009] against the champion, the same lead as at noon; the champion's gate cost (+0.131) sits in 16–21 and 21–24, where the shadows lose less. The forward record decides; the backtest only sets the order of windows to pre-register (16–21, 21–24 first). Earliest weight D = 2027-01-07; 9 scored shadow days (12-10 to 12-19): `matched` −0.07, `matchedifs` −0.06 against the champion (without 12-10: −0.02), and in 21-24 `matched` is +0.13. Pre-registered 2026-12-13: `matched.blend` in 16-21 and 21-24, scored from the run of 2027-01-10. | 0.054 × 0.4 ≈ 0.02 at full weight | 1 per week of reading (fixed diagnostics) | 1 | waiting for 28 days of record |
| 2 | **Shared daily level miss.** Removing the whole-day level error of the blend is worth about 0.75 (section 6). The live days 12-04 to 12-07 show it: high flat nights and trees carrying the previous days' level (12-05 trees 8.6, market 1.4). A gate-known level signal (D-1's cleared prices, neighbours, gas) used to choose member weights by day is a tier-1 window-weight question only if it is a fixed rule; a level correction is a new member (tier 2). First step: on stored and live arrays, how much of the level miss is predictable at 00:00 on D-1. | 0.75 × 0.1 ≈ 0.08 | 2–3 | research, then 2 | open |
| 3 | **Holiday-period load calendar.** The champion's load component was over-forecast on the working days before Christmas (+1.0 to +3.4 GW, 12-14 to 12-18; weekends near zero), and every member and shadow shares that input. The load model sees public holidays only, not 24/31 December or the working days between the holidays, and its 540-day window holds one earlier Christmas. Tier 1 cannot help. About 10 working days a year × 1–2 ct/kWh ≈ 0.03–0.05 ct/kWh of annual MAE; too late for this year. Pre-registered check on 2027-01-03 (META_LOG 2026-12-20). | 0.04 × 0.3 ≈ 0.01 | 2 + DAILY's work | 2 | waiting for the 2027-01-03 check |
| 4 | **Member weights by window at the new gate.** Whether a fixed tilt between trees, Timestral and market route by window beats equal thirds at the midnight gate (the 24–48 h horizon is longer than the old 13–37 h, which may favour the market route and Timestral over trees). Earlier work: about 150 weightings, none better at the old gate. Needs the midnight-gate record; the stored backtest days can screen with a 00:00 cutoff. | 0.03 × 0.2 ≈ 0.006 | 1–2 | 1 | open |
| 5 | **Tuned shadow.** Implement the `tuned` member in the live run (training window and Timestral context as bounded parameters), so that tier 1 can tune them. Value unknown; the app's 540 days and 8192-step context were never tuned for the live gate. | unknown | 2 + DAILY's work | 2 | open |
| 6 | **Quantile output** for the tail lever of section 1a. | unknown | 3+ | 2 | parked |

## Closed

| item | result |
|---|---|
| Scorer scores A | done by DAILY, lab `main` 94fd727 (`team_blend`, `policy_id`); `TEAM_SCORED` on 2026-12-08 |
| Section 4's timing | owner approved correcting the table (2026-12-13); section 4 now holds the measured durations. B, bet sizing and the 39-block timeout stay open for the owner (section 11) |
