SELECT sum(trips) AS t FROM {{ ref('fct_hourly') }} HAVING sum(trips) < {{ var('min_total_trips', 10000000) }}
