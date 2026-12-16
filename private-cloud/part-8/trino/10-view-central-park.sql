-- Part 3's Presto view, now an Iceberg view in RustFS's catalog: New York Central Park, one row per day.
-- No array_agg/MAP pivot and no "tmax > -1767" filter any more: the gold table is already one row per day,
-- and NOAA's -9999 "missing" values were dropped when the daily table was built.
CREATE OR REPLACE VIEW lake.noaa_weather.ghcn_weather_ny_cntrl_pk AS
SELECT station_id, latitude, longitude, elevation_m, name, state, obs_date, year, month, day,
       tmax_f AS tmax, tmin_f AS tmin, prcp_in, snow_mm, snwd_mm, awnd_ms
FROM lake.noaa_weather.ghcn_daily_weather
WHERE station_id = 'USW00094728'
  AND tmax_f IS NOT NULL AND tmin_f IS NOT NULL
