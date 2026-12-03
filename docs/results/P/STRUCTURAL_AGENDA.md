# P: a supply-and-demand model for the tight days (design note, 2026-12-03)

**Purpose.** The market route treats demand as residual load that does not react to price, and puts everything it
does not model into one supply shift that it forecasts. Three backtests today (`SCARCITY_CURVES.md`,
`RECAL_CURVES.md`, `ROUTE1_TIMESTRAL.md`) show the limit of that design. The curve's slope has to stay flat to keep
the level error from turning into price error, so the model cannot produce a spike.

This note sets out how a market model could do better on days with high residual load, out of sample. It proposes the
pieces and the order in which to test them. Nothing here has been run.

## 1. Demand: identify the elasticity on load, with supply shifters as instruments

Residual load is the wrong variable for the demand side. Load minus wind and solar mixes the demand curve with a
supply block that has zero cost. A regression of price on residual load traces neither curve.

The economic set-up:

- **Demand** is the quantity bought at the auction at price p:

      Q_d(p) = L0 − b·g(p) + X(p)

  - **L0:** the load that does not react to price, driven by temperature, calendar, daylight and industry activity.
    The TSO day-ahead load forecast is a direct pre-gate estimate of it.
  - **b·g(p):** the price response: industrial curtailment, flexible processes, heat pumps and electric boilers that
    switch to gas, batteries and pumped storage when they stop charging, and demand-side bids at high prices.
  - **X(p):** net exports. These are demand from Germany's side, and they fall as German prices rise relative to the
    neighbours'.
- **Supply** is wind and solar (zero cost, known before the gate as forecasts), plus the thermal stack, plus imports.

**Identification.** Wind and solar forecasts shift supply without shifting the demand curve, apart from small effects
such as cloud cover on lighting. Conditional on L0's drivers, they are valid instruments for price in a regression of
realised quantity on price.

- **Estimating equation:** realised load (Energy-Charts "Load", or the ENTSO-E actual total load) minus the TSO
  day-ahead load forecast, regressed on the clearing price, with price instrumented by the wind and solar forecasts.
- **Controls:** temperature, hour × weekday, month.
- **Ranges:** separately for ordinary prices and for prices above about 2× the gas cost index, where the response is
  thought to switch on.
- **Pumped storage pumping and battery charging** are measured separately (Energy-Charts "Hydro pumped storage
  consumption") and can be modelled as their own price-responsive block.

**Caveats.**
- **The TSO forecast may already contain some expected price response.** The measured elasticity is then the
  response beyond what the TSO anticipates. That is the part a price forecast needs.
- **Few scarcity hours.** About 45 hours above 60 ct/kWh since November 2024, so the top of the demand curve will be
  estimated with wide intervals. A prior from the literature and from the structure of flexible demand is legitimate
  and should be stated.

## 2. Supply: what is available before the gate, and where it runs out

The supply side should be built from quantities that are known at the gate, not inferred from past prices.

| block | before-gate information | status |
|---|---|---|
| Wind, solar | TSO forecasts; our own residual-load models | in use |
| Lignite, hard coal, gas available capacity | ENTSO-E unavailability notices (A77/A80), net of planned and unplanned outages, by fuel | not used; fetched for the spike analysis |
| Heat-bound CHP (runs whatever the price) | temperature forecast; output in the record against temperature | missing; probably why gas output stays at 15–19 GW when the curves price gas out (`RECAL_CURVES.md`) |
| Fuel costs | THE gas day-ahead; carbon (EUA) fixed at 75 | carbon should be a live input |
| Imports | flow-based capacities published by JAO before the gate (initial and final domains, about 10:30 on D-1); the neighbours' residual loads and wind | not used in the live route |
| Storage and batteries | installed capacity; state of charge unknown | proxy only |

The import ceiling is the most important addition. Germany's imports are limited by the flow-based domain of the Core
region and by the neighbours being short at the same time. Both are measurable before the gate:
- **JAO's published domain** gives the maximum net position per hour.
- **The neighbours' residual loads** say whether they have anything to export.

On 2026-12-03 the region was tight together (NL, AT, DK1 around 55 ct/kWh). A bounded import block, with the bound
from these data instead of a fitted constant, is what failed in `SCARCITY_CURVES.md` for lack of these inputs.

## 2a. Storage and the link between hours

2026-12-04 cleared at about 28 ct/kWh through the night in DE, NL, AT, DK1 and BE, with a flatter day than 12-03
(standard deviation over quarter hours 17.7 against 26.2). Pumped storage, batteries and the Alpine and Nordic
reservoirs value their energy at the expected peak price of the next one or two days. When those peaks are expected
to be high, they charge or hold back at night and release into the peak. Thermal plant kept on through the night for
the next day's peak works the same way. Night prices rise and peaks are shaved.

A static curve per quarter hour cannot produce this. A storage block should bid with an opportunity cost equal to an
expected peak price over a horizon of one to two days. Its capacity is known (installed pumping and turbine power), its
state of charge is not. Pumping consumption is measured (section 1) and gives a first test: does pumping at night fall
when the forecast peak of the next day is high, conditional on the night price?

## 3. The tight regime: headroom and the price at the margin

With demand and supply built this way, every quarter hour has a **headroom**:

    H = available thermal capacity + import capacity + storage discharge capacity − (L0 − wind − solar)

All the terms are known or forecast before the gate.

- **Large H.** The marginal unit is a thermal plant and the price is near its fuel cost. This is the regime the
  current curves fit well.
- **H small or negative.** The price is set where demand response meets the last supply. It can be far above any fuel
  cost.
- **Mark-ups.** There is also a strategic mark-up, which grows as the largest suppliers become pivotal. The residual
  supply index measures this: capacity of all but the largest supplier against demand. It is a standard scarcity
  indicator.

Within this frame the price on tight days is driven by H and by the demand elasticity of section 1, not by the
supply shift. The supply shift remains, but only for the error on ordinary days.

## 4. Why this can work where the last three backtests failed

All three failed on the same mechanism:
- the price forecast's sensitivity to the level error is set by the slope of the curve;
- the level error was about ±5 GW;
- so a steep curve was expensive everywhere.

The design above separates the two regimes by a quantity known before the gate (H), so the curve is steep only where
H is small. It also reduces the level error on tight days, because capacity and import limits are measured instead of
learned from last week's prices. Price in the tight regime then depends on the measured demand elasticity, not on
how far a fitted line is extrapolated.

**Forecasting the price distribution.** The curve is convex near the top, so a symmetric uncertainty in H gives a
right-skewed price.
- The MAE-optimal point is the median of that distribution: clear with the median H, not the mean.
- Clearing at the mean of a symmetric H is the same thing.
- The distribution itself is worth issuing: P(price > x) for scarcity hours is a useful output on its own.

## 5. Order of work, each step a backtest within the 20-minute rule

1. **Demand elasticity by IV** (section 1), on November 2024 to now.
   - Outputs: an estimate with interval for ordinary prices and for prices above 2× gas cost; and the pumped-storage
     and battery response.
   - Data: Energy-Charts load and output by type (fetched today), the TSO forecasts in the generation store, prices.
2. **Heat-bound CHP.** Gas output against temperature and price, to separate the part that runs whatever the price.
   This is the probable cause of the drift in `RECAL_CURVES.md`.
3. **Import ceiling from before-gate data.** JAO flow-based maximum net positions, or as a first step the neighbours'
   residual loads (the full model's neighbour term). Compare with observed imports in hours above 2× gas cost.
4. **Headroom H**, and the two-regime clearing: the current curve and shift when H is large; the demand-response
   clearing with measured capacities when H is small.
   - Scored on HELD (with the H threshold fixed on FIT), on EXT and on the replays of 2024-12-12 and 2026-12-03.
5. **Live shadow** only if step 4 holds out of sample on ordinary days (not worse) and helps on high-H days.
