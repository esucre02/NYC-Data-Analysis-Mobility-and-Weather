-- fails if 2% or more of hours have an imputed temperature
SELECT avg(temp_imputed::INT) AS share FROM {{ ref('dim_weather_hour') }} HAVING avg(temp_imputed::INT) >= 0.02
