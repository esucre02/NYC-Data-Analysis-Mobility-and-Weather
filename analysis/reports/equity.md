# Who gained service? Trips per resident by neighbourhood income, 2012 to 2025

Code: [`analysis/equity.py`](../equity.py). Outputs: `analysis/output/equity/` (chart, per-zone income, quintile tables).

![Trips per resident by income quintile](../output/equity/equity.png)

## Method
- **Income:** HUD low/moderate-income share per 2020 census tract (NYC Open Data `qmcw-ur37`: residents in households
  at or below 80% of area median income), joined to 2020 tract shapes (`63ge-mke6`). The US Census API was not
  reachable from the build environment, so this is the income measure that was.
- Each tract goes to the taxi zone holding its representative point; a zone's income is the population-weighted share.
- Zones are split into **population-weighted quintiles of about 1.6 million residents each**: Q1 has 29% low/moderate-income
  residents (mostly Manhattan, plus parts of Queens, Brooklyn and Staten Island); Q5 has 80% (over half in the Bronx).
- Outcome: pickups per 1,000 residents per year, by mode. Airports and zones with under 1,000 residents are left out.

## Results (pickups per 1,000 residents per year)
| | 2012 | 2019 | 2025 |
|---|---:|---:|---:|
| Taxi + app rides, Q1 (richest) | 71,600 | 90,200 | 64,200 |
| Taxi + app rides, Q5 (poorest) | 1,060 | 22,300 | 22,900 |
| Ratio Q1 : Q5 | **68 : 1** | 4.0 : 1 | **2.8 : 1** |
| App share of car-hire trips, Q5 | 0% | 95% | 97% |
| Citi Bike, Q1 | — | 7,500 | 13,400 |
| Citi Bike, Q5 | — | 540 | 2,190 |

- **App rides closed most of the car-hire gap.** In 2012 the poorest fifth of the city took one street-hail taxi trip
  per resident a year, a 68th of the richest fifth; yellow cabs barely served it. By 2019 its residents took 22 car-hire
  trips each, 95% of them by app, and the gap had shrunk to 4 : 1. It has stayed near that level since.
- **Green taxis (2013) were meant to fix this and only partly did:** in Q5 they peaked at about 1,600 trips per 1,000
  residents (2015), a fraction of what apps later delivered, and fell under 100 by 2025.
- **Citi Bike grew everywhere but stayed concentrated:** the poorest fifth went from almost no service to 2.2 trips
  per resident in 2025, still a sixth of the richest fifth, which reflects where docks were placed first.
- The richest fifth took fewer car-hire trips in 2025 than in 2019 (-29%), while the poorest fifth took slightly more.

## Limits
- Pickups are counted where a trip starts, not where the rider lives. Manhattan's rate per resident includes
  commuters and visitors, so Q1 figures overstate what its own residents use. The trend within each quintile is
  more reliable than the level.
- 2015 to January 2019 app trips come from base-level for-hire files (see [data quality](data_quality.md)); some 2015-18
  records have no pickup zone and cannot be placed, so app rides in those years are undercounted, more in some areas.
- Descriptive, not causal: neighbourhoods also changed in population, income and transit over these years.
