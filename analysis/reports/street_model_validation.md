# Does the street traffic model match real counts?

Code: [`analysis/validate_street_model.py`](../validate_street_model.py). Outputs: `analysis/output/street_validation/`.
Ground truth: NYC DOT Automated Traffic Recorder counts (NYC Open Data `7ym2-wayt`), 2009–2025, aggregated to average daily
traffic per segment and year, both directions summed, at least two full days counted. 2,142 segment-years (1,870 segments)
snapped to a drivable street edge within 40 m, preferring a matching street name.

## Results
| Check | Result |
|---|---|
| Spearman rank correlation, model vs counts, all segment-years | **0.36** |
| Same, by year | 0.11 to 0.44 |
| Within road class (e.g. residential 0.41, secondary 0.34, primary 0.28, motorway 0.15) | 0.10 to 0.41 |
| Ranking by road class alone (in-sample) | 0.71 |
| Cross-validated R² of log traffic: road class only → road class + model | 0.41 → **0.44** |

## Honest reading
The model's street ranking agrees only weakly with measured traffic, and road class alone predicts counts better. That is expected
for what the model is: **TLC trips only** (taxis and app rides are a few percent of all vehicles; median modelled share 0.2–8%),
routed on shortest paths with no congestion, from 16 sample points per zone. It does add real information beyond road class
(R² +0.04 out of sample), most on residential and secondary streets.

So the map shows **where taxi and app-ride trips are likely routed**, not total traffic, and the page and README say so.
Improvement options: calibrate a total-traffic layer (road class + model + counts), or route with travel-time weights.

Reproduce the input (about 4,500 rows) with:
```
curl -G "https://data.cityofnewyork.us/resource/7ym2-wayt.csv" \
  --data-urlencode '$select=segmentid,yr,boro,street,wktgeom,direction,sum(vol::number) as v,count(*) as n' \
  --data-urlencode "\$where=yr>='2009'" --data-urlencode '$group=segmentid,yr,boro,street,wktgeom,direction' \
  --data-urlencode '$limit=200000' -o data/ref/dot/atr_segment_year.csv
```
