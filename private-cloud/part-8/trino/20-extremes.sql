-- 1. Hottest day
SELECT 'hottest day' AS q, format('%.2f', tmax) AS value, CAST(obs_date AS varchar) AS observed
FROM lake.noaa_weather.ghcn_weather_ny_cntrl_pk ORDER BY tmax DESC, obs_date LIMIT 1;
-- 2. Coldest day
SELECT 'coldest day', format('%.2f', tmin), CAST(obs_date AS varchar)
FROM lake.noaa_weather.ghcn_weather_ny_cntrl_pk ORDER BY tmin, obs_date LIMIT 1;
-- 3. Warmest month (average daily mean temperature)
SELECT 'warmest month', format('%.2f', avg((tmax + tmin) / 2)), format('%d-%02d', year, month)
FROM lake.noaa_weather.ghcn_weather_ny_cntrl_pk GROUP BY year, month ORDER BY avg((tmax + tmin) / 2) DESC LIMIT 1;
-- 4. Coldest month
SELECT 'coldest month', format('%.2f', avg((tmax + tmin) / 2)), format('%d-%02d', year, month)
FROM lake.noaa_weather.ghcn_weather_ny_cntrl_pk GROUP BY year, month ORDER BY avg((tmax + tmin) / 2) LIMIT 1;
-- 5. Wettest month (total precipitation, inches)
SELECT 'wettest month', format('%.2f', sum(prcp_in)), format('%d-%02d', year, month)
FROM lake.noaa_weather.ghcn_weather_ny_cntrl_pk GROUP BY year, month ORDER BY sum(prcp_in) DESC LIMIT 1;
