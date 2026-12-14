# Data quality: what the cleaning rules removed, and why

Code: cleaning rules in [`pipeline/history/process.py`](../../pipeline/history/process.py) (`NM_RULES=v2`), audit table
`mart_data_quality` (one row per source file), report from [`analysis/data_quality.py`](../data_quality.py).
Outputs: `analysis/output/data_quality/`.

Every one of the 557 monthly source files was downloaded again and every rule was counted separately, so each
removed row can be traced to the file and the rule that removed it. A row can fail several rules, so the rule
columns add up to more than the rows removed.

## Rules
| Rule | Applies to | Drops a row when |
|---|---|---|
| Month | all | pickup is outside the file's month |
| Duration | all | trip is under 1 minute or over 3 hours (FHV 2015-19: only when a real drop-off time exists) |
| Distance | taxis, high-volume apps | distance is not between 0 and 100 miles |
| Zone | taxis, apps | pickup zone is unknown or outside the 263 TLC zones |
| Speed | taxis; bikes | implied speed over 80 mph; bikes over 25 mph in a straight line |
| Fare | taxis | fare is negative (a reversal record, not a trip) |
| Duplicate | all | an exact copy of another row (same mode, times, zones, distance and fare) |

Negative app fares (0.08% of Uber rows) are logged but kept: the trips happened, and a negative base fare is a
pricing adjustment. Rows without a pickup zone in 2015-19 FHV files are kept for the hourly series and counted.

## Results
4,526,013,756 raw rows; **4,453,701,678 kept; 72,312,078 removed (1.60%)**. The stricter rules removed
10.8 million rows that the original rules kept.

| Source | Raw rows | Removed | Duration | Distance | Zone | Speed | Fare | Duplicates |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Yellow taxi | 1.86B | 3.38% | 0.93% | 0.88% | 1.85% | 0.08% | 0.27% | 0.14% |
| Uber | 1.62B | 0.20% | 0.02% | 0.02% | 0.02% | 0.00% | — | 0.15% |
| Lyft | 539M | 0.19% | 0.05% | 0.12% | 0.01% | 0.01% | — | 0.03% |
| Citi Bike | 338M | 0.28% | 0.22% | — | — | 0.03% | — | 0.02% |
| Green taxi | 85M | 3.12% | 2.22% | 1.66% | 0.21% | 0.22% | 0.19% | 0.00% |
| Via, Juno (2015-21) | 83M | 1.83% | 0.06% | 0.08% | 0.56% | 0.01% | — | 1.14% |

## What the audit found
- **September 2010 yellow taxi: 1.73 million exact duplicate rows (11% of the month).** Left in, they would add a
  spike to every 2010 chart and model.
- **Yellow taxi 2025: 9.8% of rows removed, against 2.4-4.2% in earlier years**, mostly negative-fare rows
  (395,000 in November 2025 alone). These are reversal records, so they are not trips.
- **The first version of the duplicate rule was wrong for 2015-16 Via and Juno files**, and a dbt test caught it:
  it removed 60% of some months. Those files round pickup times to the minute, so two real trips from one zone in the
  same minute look identical. Rows with minute-rounded times are now exempt; the rule still catches 1.1% of them
  where seconds are recorded.
- **January 2019 for-hire file: 26% of app rows have zone 264/265 ("unknown")**, against under 0.1% in other months.
- Green taxi removals rose from 2.7% (2014) to 7-8% (2022-24), mostly trips under a minute. The files do not say
  why; zero-length records of this kind are often cancellations or meter tests.

## Tests
The dbt project runs 17 tests after every build, including: one weather row per hour, under 2% imputed hours,
the weather-joined mart keeps every trip, taxi zone totals equal hourly totals exactly, kept rows never exceed raw
rows, and a warning for any file that loses more than 15% of its rows (now only January 2019 FHV, explained above).

## Limits
- The rules cannot catch plausible but wrong rows (a real-looking 12-minute trip with a mistyped zone).
- 2015 to January 2019 app trips come from base-level FHV files: no drop-off time, distance or fare, so only the
  month, zone and duplicate rules apply to them. Series built from them have a definition break in February 2019.
