-- Part 3's Presto view, now an Iceberg view on the quality-checked silver table: New York Central Park, one row per day
CREATE OR REPLACE VIEW lake.noaa_gold.central_park_daily AS
SELECT obs_date, year, month, day, tmax_f AS tmax, tmin_f AS tmin, prcp_in, snow_in
FROM lake.noaa_silver.daily_weather
WHERE station_id = 'USW00094728'
