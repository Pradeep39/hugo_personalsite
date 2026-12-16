-- A first look at the gold marts: the warmest years across the contiguous US against 1991-2020, by decade
SELECT year / 10 * 10 AS decade, round(avg(tavg_anomaly_f), 2) AS anomaly_f, sum(stations) AS station_years
FROM lake.noaa_gold.state_annual WHERE state NOT IN ('AK', 'HI') AND year >= 1900 AND year < 2026
GROUP BY 1 ORDER BY 1;
