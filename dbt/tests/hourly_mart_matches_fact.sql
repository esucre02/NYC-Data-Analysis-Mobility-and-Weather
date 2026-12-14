-- the weather-joined mart keeps every trip in the fact table inside the study window
SELECT * FROM (
  SELECT (SELECT sum(trips) FROM {{ ref('mart_hourly_mode') }})
       - (SELECT sum(trips) FROM {{ ref('fct_hourly') }} WHERE hour_local < TIMESTAMP '{{ end_ts() }}') AS diff
) WHERE diff <> 0
