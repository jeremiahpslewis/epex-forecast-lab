# P: is there a before-gate import ceiling for Germany? (diagnostic, 2026-12-03)

**Question.** Agenda step 3 (`STRUCTURAL_AGENDA.md`): a bounded import block, with its bound measured before the gate
instead of fitted. The candidate bound is JAO's Core flow-based maximum net position for DE (`maxNetPos`, minDE). It is
computed from the final domain of D−1 and published on the morning of D−1. Before scoring any forecast variant: does
this bound bind in tight hours?

**Answer: no.**
- **The maximum net position never binds:** Core imports in tight hours reach on average 31% of it, and in no hour 80%.
- **German imports are still constrained in tight hours:** Germany is the most expensive of six zones in 72% of tight
  hours, by 12–144 EUR/MWh against its neighbours. The binding limits are individual network elements, each loaded by
  a combination of zones. The single-zone maximum, which assumes all other zones accommodate, does not see them.
- **Decision:** a bounded import block cannot be built from this quantity, and no forecast variant was scored. The
  rule to score one only if the ceiling binds was set before running the diagnostic.

Scripts: `lab/market/jao_mnp.py` (fetch, with `--netpos` for net positions) and `lab/market/import_ceiling_diag.py`.
- **Data in scratch only:** JAO maxNetPos and netPos, 2024-03-01..2026-12-04, 1,009 days, complete; the app's price
  stores; THE gas.
- **Licence:** JAO terms unverified (`docs/DATA_LICENCES.md`), so this note gives aggregates only.
- **Neighbour prices:** only the CC BY zones NL, AT, BE, FR and DK1.

## Results

**Hours and definitions.**
- 24,189 hours.
- Tight hours: price above 2 L, L being the cost index of gas and carbon. There are 472 of them.
- Core import: −netPos(DE). Maximum import: −minDE.
- Utilisation: Core import divided by the maximum import.

| | ordinary hours | tight hours | 2026-12-03 |
|---|---|---|---|
| hours | 23,717 | 472 | 24 |
| Core import, mean (GW) | −0.1 | 5.5 | 9.0 |
| maximum import, mean / min (GW) | 17.1 / 6.2 | 17.6 / 10.9 | 23.8 / 20.5 |
| utilisation, mean / 90th percentile | −0.01 / 0.31 | 0.31 / 0.48 | 0.38 / 0.48 |
| share of hours with utilisation > 0.8 | 0.000 | 0.000 | 0.000 |
| DE price equal (±0.1) to all of NL, AT, BE, FR | 0.10 | 0.03 | 0.08 |
| DE highest of DE, NL, AT, BE, FR, DK1 | 0.26 | 0.72 | 0.46 |
| mean DE − NL / AT / BE / FR / DK1 (EUR/MWh) | +0.9 / −11.3 / +4.4 / +23.4 / +6.2 | +27.0 / +23.6 / +68.9 / +144.2 / +11.7 | +25.8 / +20.7 / +94.8 / +189.8 / +5.0 |
| active network elements per MTU (bulk days only) | 4.0 | 4.2 | — |

**Break in the series.** From 2026-06-10 the published domain includes virtual hubs for DE's links to NO2, DK1, DK2 and
SE4 (advanced hybrid coupling). The mean maximum import jumps from 17.2 GW in the 60 days before to 23.1 GW after.
Any later use of minDE must treat this as a change of definition.

## Reading

- **The single-zone maximum does not bind.** In flow-based coupling, the maximum net position assumes all other zones
  move to accommodate Germany. In practice the other zones have their own positions, and the binding elements are
  specific lines and transformers. They are typically loaded by flows from several zones at once (NL–BE–FR, the
  southern border to AT). Germany imports far less than its maximum and still pays more than its neighbours.
- **In tight hours Germany is the high-price zone,** not part of a converged region. On 2026-12-03 NL, AT and DK1 were
  high too (`SPIKE_2026-12-03.md`) but still 5–26 EUR/MWh below DE. FR and BE were far below. The scarcity was regional
  and Germany sat at its tightest point, behind binding network elements.
- **What a before-gate import limit would need:** the import Germany can get given the positions the other zones will
  take. That is a coupled-market computation over the whole flow-based domain, not a single published number. The
  final domains (PTDFs and RAMs per element, already in scratch for every second day from 2025-09-30) contain it. Using
  it means solving the coupled market with forecasts for every zone, the eleven-zone equilibrium of the earlier team
  work.

## Consequences

1. No bounded import block from maxNetPos.
2. The tight-day information sits in the neighbours' forecasts and in the network. The cheapest next step is the
   neighbours' day-ahead load and wind/solar forecasts, as residual loads, in the market route's import block.
   - These are not in the backtest frame for 2026-11-09..12-03, where they were set to their means. They have to be
     fetched as forecasts (ENTSO-E), not actuals.
   - The full step is the coupled-market solve on the final domain.
3. The 72% share is itself a usable fact. In tight hours the German price should be forecast above the regional level,
   not at it.
