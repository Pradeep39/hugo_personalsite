-- Part 3's five questions on the quality-checked silver table (values that failed a NOAA check are gone)
WITH cp AS (SELECT * FROM lake.noaa_silver.daily_weather WHERE station_id = 'USW00094728')
SELECT 'hottest day', format('%.2f', max(tmax_f)), CAST(max_by(obs_date, tmax_f) AS varchar) FROM cp
UNION ALL SELECT 'coldest day', format('%.2f', min(tmin_f)), CAST(min_by(obs_date, tmin_f) AS varchar) FROM cp
UNION ALL SELECT * FROM (SELECT 'warmest month', format('%.2f', tavg_f), format('%d-%02d', year, month) FROM lake.noaa_gold.station_monthly
  WHERE station_id = 'USW00094728' AND temp_days >= 25 ORDER BY tavg_f DESC LIMIT 1)
UNION ALL SELECT * FROM (SELECT 'coldest month', format('%.2f', tavg_f), format('%d-%02d', year, month) FROM lake.noaa_gold.station_monthly
  WHERE station_id = 'USW00094728' AND temp_days >= 25 ORDER BY tavg_f LIMIT 1)
UNION ALL SELECT * FROM (SELECT 'wettest month', format('%.2f', prcp_in), format('%d-%02d', year, month) FROM lake.noaa_gold.station_monthly
  WHERE station_id = 'USW00094728' ORDER BY prcp_in DESC LIMIT 1);
