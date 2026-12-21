"""Three Superset dashboards on the lakehouse's gold tables, built through Superset's REST API.

  "US climate since 1895"      national: anomaly trend, a state map, state x decade heatmap, hot days
  "Weather by location"        pick a state and a station (native filters); every chart follows the station
  "Today in weather history"   today's live weather (Open-Meteo) against every past year of today's date: at a
                               station (State and Station filters), then across the US

Runs inside the Superset pod: kubectl exec -i deploy/superset -c superset -- python - < build-climate-dashboards.py
Idempotent: datasets, charts and dashboards are found by name and updated in place.
"""
import json
import uuid

import requests

S = requests.Session()
import os  # noqa: E402
B = os.environ.get("SUPERSET_API", "http://localhost:8088/api/v1")   # from the worker pod: http://superset:8088/api/v1
# Sign in with an admin session cookie, not just a JWT: with AUTH_ROLE_PUBLIC set (the public dashboard),
# Flask-AppBuilder answers every endpoint the Public role may read as the anonymous user without looking at the JWT,
# so lookups by name would only see the public dashboard's charts and the script would create duplicates.
from superset.app import create_app  # noqa: E402
_app = create_app()
with _app.test_request_context():
    from flask import session as _session
    from flask_wtf.csrf import generate_csrf
    from superset import security_manager as _sm
    _session["_user_id"] = str(_sm.find_user(username="admin").id)
    _session["_fresh"] = True
    S.headers["X-CSRFToken"] = generate_csrf()          # its secret goes into the same session
    _cookie = _app.session_interface.get_signing_serializer(_app).dumps(dict(_session))
S.cookies.set(_app.config.get("SESSION_COOKIE_NAME", "session"), _cookie)
S.headers["Referer"] = B.rsplit("/api/", 1)[0]
assert S.get(f"{B}/me/").json()["result"]["username"] == "admin", "not signed in as admin"


def find(kind, col, val):
    q = json.dumps({"filters": [{"col": col, "opr": "eq", "value": val}]})
    r = S.get(f"{B}/{kind}/", params={"q": q}).json().get("result", [])
    return r[0]["id"] if r else None


def ok(r):
    if r.status_code >= 300:
        raise SystemExit(f"{r.request.method} {r.url} -> {r.status_code}: {r.text[:400]}")
    return r


DB = find("database", "database_name", "Weather Lakehouse")


def dataset(name, sql, dttm=None, cache_timeout=None, metrics=None):
    """A virtual dataset on Trino. cache_timeout: seconds Superset keeps its query results in Valkey (default: 1 day).
    metrics: {name: SQL} saved metrics (a select filter can only sort its options by a saved metric)."""
    did = find("dataset", "table_name", name)
    if not did:
        did = ok(S.post(f"{B}/dataset/", json={"database": DB, "schema": "noaa_gold", "table_name": name, "sql": sql})).json()["id"]
    else:
        ok(S.put(f"{B}/dataset/{did}", json={"sql": sql}))
    ok(S.put(f"{B}/dataset/{did}/refresh"))
    extra = {}
    if cache_timeout is not None:
        extra["cache_timeout"] = cache_timeout
    if metrics:
        have = {x["metric_name"]: x["id"] for x in S.get(f"{B}/dataset/{did}").json()["result"]["metrics"]}
        extra["metrics"] = [{**({"id": have[k]} if k in have else {}), "metric_name": k, "expression": v} for k, v in metrics.items()]
    if extra:
        ok(S.put(f"{B}/dataset/{did}", json=extra))
    if dttm is None:
        return did
    cols = S.get(f"{B}/dataset/{did}").json()["result"]["columns"]
    for c in cols:   # make sure the date column is temporal
        if c["column_name"] == dttm and not c.get("is_dttm"):
            ok(S.put(f"{B}/dataset/{did}", json={"main_dttm_col": dttm, "columns": [
                {k: v for k, v in {**x, "is_dttm": x["column_name"] == dttm or x.get("is_dttm", False)}.items()
                 if k in ("id", "column_name", "type", "is_dttm", "expression", "verbose_name", "groupby", "filterable")} for x in cols]}))
            break
    else:
        ok(S.put(f"{B}/dataset/{did}", json={"main_dttm_col": dttm}))
    return did


LOC = dataset("station_monthly_with_station", """
SELECT m.*, s.name AS station_name, s.state, s.state_name, s.latitude, s.longitude, s.elevation_m,
       s.state || ' - ' || s.name AS station_label, m.year / 10 * 10 AS decade,
       format('%02d %s', m.month, date_format(m.month_start, '%b')) AS month_label
FROM lake.noaa_gold.station_monthly m
JOIN lake.noaa_gold.dim_station s ON m.station_id = s.station_id""", "month_start")
NAT = dataset("state_annual_with_iso", """
SELECT a.*, 'US-' || a.state AS iso, a.year / 10 * 10 AS decade,
       a.state NOT IN ('AK', 'HI') AS contiguous
FROM lake.noaa_gold.state_annual a
WHERE a.year >= 1895""", "year_start")


TODAY = "CAST(current_timestamp AT TIME ZONE 'America/Chicago' AS date)"      # Central time, like the dashboards' readers
HOUR = 1800   # the "today" datasets change every day and today_weather every 4 hours: cache them for 30 minutes only
# One row per station: today's live reading next to the history of this date (earlier years only). Ties for a record
# go to the most recent year.
# A click on the station map cross-filters the station charts with a small longitude/latitude box around the click
# (deck.gl's scatter cross filter: >= and <= on both columns). The station datasets take that box out of the query
# (get_filters(..., remove_filter=True)) and show the one station nearest its centre; with no click, Central Park.
# The box's numbers go through Jinja's float filter, so nothing but a number reaches the SQL.
CENTRAL_PARK = "USW00094728"


def picked_station(col):
    """SQL: `AND <col> = <the clicked station>`."""
    return ("""{% set lo = get_filters('longitude', remove_filter=True) | map(attribute='val') | map('float') | list %}"""
            """{% set la = get_filters('latitude', remove_filter=True) | map(attribute='val') | map('float') | list %}"""
            """{% if lo and la %}"""
            f""" AND {col} = (SELECT station_id FROM lake.noaa_gold.dim_station ORDER BY """
            """power(longitude - ({{ (lo | sum) / (lo | length) }}), 2) + power(latitude - ({{ (la | sum) / (la | length) }}), 2) LIMIT 1)"""
            """{% else %}"""
            f""" AND {col} = '{CENTRAL_PARK}'"""
            """{% endif %}""")
BANDS = [   # today's high vs normal, for the map's colours (label_colors in the dashboard)
    ("10 °F or more above normal", "#B2182B"), ("5 to 10 °F above", "#EF8A62"), ("within 5 °F of normal", "#BDBDBD"),
    ("5 to 10 °F below", "#67A9CF"), ("10 °F or more below", "#2166AC")]


def tvs_sql(station_default=False):
    """Today against history per station, from noaa_gold.today_vs_history (1,218 rows, precomputed by the today job
    every 4 hours from the calendar-day partition), plus the dashboard's derived columns."""
    return f"""
SELECT v.*, 'US-' || v.state AS iso,
       today_high_f - normal_high_f AS high_vs_normal_f, today_low_f - normal_low_f AS low_vs_normal_f,
       record_high_f - today_high_f AS below_record_high_f, today_low_f - record_low_f AS above_record_low_f,
       CASE WHEN today_high_f - normal_high_f >= 10 THEN '{BANDS[0][0]}' WHEN today_high_f - normal_high_f >= 5 THEN '{BANDS[1][0]}'
            WHEN today_high_f - normal_high_f > -5 THEN '{BANDS[2][0]}' WHEN today_high_f - normal_high_f > -10 THEN '{BANDS[3][0]}'
            ELSE '{BANDS[4][0]}' END AS vs_normal_band,
       format('%.1f °F', today_high_f) AS tip_high, format('%+.1f °F', today_high_f - normal_high_f) AS tip_vs_normal,
       format('%.1f °F (%d)', record_high_f, record_high_year) AS tip_record,
       format('%.1f °F', today_low_f) AS tip_low, format('%+.1f °F', today_low_f - normal_low_f) AS tip_low_vs_normal,
       format('%.1f °F (%d)', record_low_f, record_low_year) AS tip_record_low,
       -- ready-to-show text for the station card (one query for the whole card)
       format('%.0f°', temp_now_f) AS c_now, format('%.0f°', today_high_f) AS c_high, format('%.0f°', today_low_f) AS c_low,
       format('%+.1f °F', today_high_f - normal_high_f) AS c_vs_normal,
       CASE WHEN today_high_f - normal_high_f >= 0 THEN 'warm' ELSE 'cold' END AS c_vs_class,
       format('%.0f °F', normal_high_f) AS c_normal_high, format('%.0f%%', high_beats_pct) AS c_beats,
       coalesce(CAST(last_year_this_warm AS varchar), 'never: a record') AS c_last_warm,
       format('%.2f in', precip_today_in) AS c_precip, date_format(obs_date, '%W, %M %e') AS c_date,
       format('%d years since %d', years_of_highs, first_year) AS c_history
FROM lake.noaa_gold.today_vs_history v
{"WHERE true " + picked_station("v.station_id") if station_default else ""}"""


TVS = dataset("today_vs_history", tvs_sql(), cache_timeout=HOUR)                      # every station: map, US panels
ATS = dataset("today_at_station", tvs_sql(station_default=True), cache_timeout=HOUR)  # the clicked station

# The records for today's date, one row each, with today's reading beside them.
RECS = dataset("today_records", f"""
SELECT v.station_id, v.state, v.station_label, v.longitude, v.latitude, r.ord, r.record, r.value, r.unit, r.year, r.today
FROM ({tvs_sql(station_default=True)}) v
CROSS JOIN UNNEST(ARRAY[
  ROW(1, 'Hottest high', record_high_f, '°F', record_high_year, today_high_f),
  ROW(2, 'Warmest low', warmest_low_f, '°F', warmest_low_year, today_low_f),
  ROW(3, 'Coldest high', coldest_high_f, '°F', coldest_high_year, today_high_f),
  ROW(4, 'Coldest low', record_low_f, '°F', record_low_year, today_low_f),
  ROW(5, 'Wettest', record_precip_in, 'in', record_precip_year, precip_today_in),
  ROW(6, 'Snowiest', record_snow_in, 'in', record_snow_year, CAST(NULL AS double))
]) AS r(ord, record, value, unit, year, today)""", cache_timeout=HOUR)

# The station card as rows (label, value), for a plain table: one query for the whole card. (A Handlebars card
# can't run here: Superset's CSP has no 'unsafe-eval', which Handlebars templates need, and the site is public.)
CARD = dataset("today_station_card", f"""
SELECT v.station_id, v.longitude, v.latitude, r.ord, r.label, r.value
FROM ({tvs_sql(station_default=True)}) v
CROSS JOIN UNNEST(ARRAY[
  ROW(1, 'Station', v.station_name || ', ' || v.state_name),
  ROW(2, 'Temperature now', format('%.1f °F', v.temp_now_f)),
  ROW(3, 'Today''s high', format('%.1f °F', v.today_high_f)),
  ROW(4, 'High vs normal', format('%+.1f °F (normal %.0f °F)', v.high_vs_normal_f, v.normal_high_f)),
  ROW(5, 'Today''s low', format('%.1f °F', v.today_low_f)),
  ROW(6, 'Low vs normal', format('%+.1f °F (normal %.0f °F)', v.low_vs_normal_f, v.normal_low_f)),
  ROW(7, 'Past years beaten (high)', format('%.0f%% of %d years', v.high_beats_pct, v.years_of_highs)),
  ROW(8, 'Last year this warm', coalesce(CAST(v.last_year_this_warm AS varchar), 'never: a record today')),
  ROW(9, 'Record high for the date', format('%.1f °F in %d', v.record_high_f, v.record_high_year)),
  ROW(10, 'Record low for the date', format('%.1f °F in %d', v.record_low_f, v.record_low_year)),
  ROW(11, 'Precipitation today', format('%.2f in', v.precip_today_in)),
  ROW(12, 'Records since', CAST(v.first_year AS varchar))
]) AS r(ord, label, value)""", cache_timeout=HOUR)


# Every year of this date at each station, with today's high alongside for the year-by-year chart.
YRS = dataset("today_date_by_year", f"""
SELECT h.station_id, v.state, v.station_label, v.longitude, v.latitude, h.year, h.year / 10 * 10 AS decade,
       h.tmax_f, h.tmin_f, h.prcp_in, h.snow_in, v.today_high_f, v.today_low_f
FROM lake.noaa_gold.daily_by_calendar_day h       -- partitioned by month and day: today's date reads one partition
JOIN lake.noaa_gold.today_vs_history v ON v.station_id = h.station_id
WHERE h.month = month({TODAY}) AND h.day = day_of_month({TODAY})
{picked_station("h.station_id")}""", cache_timeout=HOUR)


# The State and Station dropdowns read their options from the small station table, never from the big daily one, and
# Superset keeps the answer in Valkey for 30 days (the HCN station list doesn't change).
STN = dataset("stations", """
SELECT station_id, state, state || ' - ' || name AS station_label
FROM lake.noaa_gold.dim_station""", cache_timeout=30 * 86400)



def m(expr, label):
    return {"expressionType": "SQL", "sqlExpression": expr, "label": label}


def f(expr):
    return {"expressionType": "SQL", "clause": "WHERE", "sqlExpression": expr}


def chart(name, viz, ds, params):
    params = {"datasource": f"{ds}__table", "viz_type": viz, "adhoc_filters": [], "row_limit": 10000, **params}
    body = {"slice_name": name, "viz_type": viz, "datasource_id": ds, "datasource_type": "table", "params": json.dumps(params)}
    cid = find("chart", "slice_name", name)
    if cid:
        ok(S.put(f"{B}/chart/{cid}", json=body))
    else:
        cid = ok(S.post(f"{B}/chart/", json=body)).json()["id"]
    return cid


TS = {"x_axis": "year_start", "time_grain_sqla": "P1Y", "show_legend": True, "rich_tooltip": True, "y_axis_format": ".1f"}
CONTIG = f("contiguous")
nat = {
    "big_now": chart("US: 2020s vs 1991-2020 (°F)", "big_number_total", NAT, {
        "metric": m("AVG(tavg_anomaly_f)", "°F"), "adhoc_filters": [CONTIG, f("year >= 2020")],
        "subheader": "mean temperature anomaly, contiguous US, 2020s so far", "y_axis_format": "+.2f"}),
    "big_early": chart("US: 1901-1930 vs 1991-2020 (°F)", "big_number_total", NAT, {
        "metric": m("AVG(tavg_anomaly_f)", "°F"), "adhoc_filters": [CONTIG, f("year BETWEEN 1901 AND 1930")],
        "subheader": "mean temperature anomaly, contiguous US, 1901-1930", "y_axis_format": "+.2f"}),
    "big_diff": chart("US: 2020s vs 1901-1930 (°F)", "big_number_total", NAT, {
        "metric": m("AVG(CASE WHEN year >= 2020 THEN tavg_anomaly_f END)"
                    " - AVG(CASE WHEN year BETWEEN 1901 AND 1930 THEN tavg_anomaly_f END)", "°F"),
        "adhoc_filters": [CONTIG], "subheader": "how much warmer the 2020s so far run than 1901-1930", "y_axis_format": "+.2f"}),
    "big_n": chart("US: stations", "big_number_total", NAT, {
        "metric": m("MAX(stations)", "stations"), "adhoc_filters": [CONTIG], "subheader": "HCN stations reporting in a single state-year, at most",
        "y_axis_format": ",d"}),
    "trend": chart("US: yearly temperature anomaly with 10-year trend", "echarts_timeseries_line", NAT, {
        **TS, "metrics": [m("AVG(tavg_anomaly_f)", "anomaly (°F)")], "adhoc_filters": [CONTIG],
        "rolling_type": "mean", "rolling_periods": 10, "min_periods": 5, "markerEnabled": False, "area": True,
        "y_axis_title": "°F vs 1991-2020", "y_axis_title_position": "Left", "color_scheme": "supersetColors"}),
    "map": chart("US: anomaly by state, 2015-2025", "country_map", NAT, {
        "select_country": "usa", "entity": "iso", "metric": m("AVG(tavg_anomaly_f)", "°F vs 1991-2020"),
        "adhoc_filters": [f("year BETWEEN 2015 AND 2025")], "linear_color_scheme": "red_yellow_blue", "number_format": "+.2f"}),
    "heat": chart("US: anomaly by state and decade", "heatmap_v2", NAT, {
        "x_axis": "decade", "groupby": "state", "metric": m("AVG(tavg_anomaly_f)", "°F"),
        "adhoc_filters": [CONTIG], "linear_color_scheme": "red_yellow_blue", "show_legend": True, "show_values": False,
        "normalize_across": "heatmap", "value_bounds": [None, None], "y_axis_format": "+.1f", "sort_x_axis": "alpha_asc", "sort_y_axis": "alpha_asc"}),
    "hot": chart("US: days at or above 90 °F per station, by decade", "echarts_timeseries_bar", NAT, {
        "x_axis": "decade", "metrics": [m("AVG(hot_days_per_station)", "hot days per station-year")],
        "adhoc_filters": [CONTIG, f("year < 2026")], "show_legend": False, "y_axis_format": ".1f", "show_value": True}),
}

LTS = {"x_axis": "month_start", "time_grain_sqla": "P1Y", "show_legend": True, "rich_tooltip": True, "y_axis_format": ".1f"}
loc = {
    "years": chart("Station: years of record", "big_number_total", LOC, {
        "metric": m("COUNT(DISTINCT year)", "years"), "subheader": "years with observations", "y_axis_format": ",d"}),
    "hottest": chart("Station: hottest day (°F)", "big_number_total", LOC, {
        "metric": m("MAX(tmax_max_f)", "°F"), "subheader": "highest daily maximum on record", "y_axis_format": ".1f"}),
    "coldest": chart("Station: coldest night (°F)", "big_number_total", LOC, {
        "metric": m("MIN(tmin_min_f)", "°F"), "subheader": "lowest daily minimum on record", "y_axis_format": ".1f"}),
    "wettest": chart("Station: wettest month (in)", "big_number_total", LOC, {
        "metric": m("MAX(prcp_in)", "in"), "subheader": "most precipitation in one month", "y_axis_format": ".2f"}),
    "temps": chart("Station: yearly mean high, mean and low (°F)", "echarts_timeseries_line", LOC, {
        **LTS, "metrics": [m("AVG(tmax_avg_f)", "mean high"), m("AVG(tavg_f)", "mean"), m("AVG(tmin_avg_f)", "mean low")],
        "adhoc_filters": [f("temp_days >= 25")], "markerEnabled": False, "y_axis_title": "°F", "y_axis_title_position": "Left"}),
    "anom": chart("Station: yearly anomaly vs 1991-2020 (°F)", "echarts_timeseries_bar", LOC, {
        **LTS, "metrics": [m("AVG(tavg_anomaly_f)", "anomaly")], "show_legend": False, "y_axis_format": "+.1f"}),
    "monthly": chart("Station: average monthly temperature (°F) and snowfall (in)", "mixed_timeseries", LOC, {
        "x_axis": "month_label", "metrics": [m("AVG(tavg_f)", "avg temperature")], "metrics_b": [m("AVG(snow_in)", "avg snowfall")],
        "adhoc_filters": [f("temp_days >= 25")], "adhoc_filters_b": [],
        "seriesType": "bar", "seriesTypeB": "line", "yAxisIndex": 0, "yAxisIndexB": 1, "show_value": True, "show_valueB": True,
        "markerEnabledB": True, "markerSizeB": 8, "y_axis_format": ".1f", "y_axis_format_secondary": ".2f",
        "y_axis_title": "°F", "y_axis_title_secondary": "in", "show_legend": True, "x_axis_sort_asc": True,
        "row_limit": 100, "row_limit_b": 100}),
    "strip": chart("Station: the year in colour, average °F by month", "heatmap_v2", LOC, {
        "x_axis": "month_label", "groupby": "station_name", "metric": m("AVG(tavg_f)", "°F"), "adhoc_filters": [f("temp_days >= 25")],
        "linear_color_scheme": "blue_white_yellow", "show_legend": False, "show_values": True, "normalize_across": "heatmap",
        "y_axis_format": ".1f", "sort_x_axis": "alpha_asc", "xscale_interval": 1, "left_margin": 0, "bottom_margin": "auto"}),
    "highlow": chart("Station: average high and low by month (°F)", "echarts_timeseries_bar", LOC, {
        "x_axis": "month_label", "metrics": [m("AVG(tmax_avg_f)", "avg high"), m("AVG(tmin_avg_f)", "avg low")],
        "adhoc_filters": [f("temp_days >= 25")], "x_axis_sort_asc": True, "show_legend": True, "y_axis_format": ".1f",
        "show_value": True, "row_limit": 100}),
    "rainbox": chart("Station: monthly rainfall across the years (in)", "box_plot", LOC, {
        "groupby": ["month_label"], "columns": ["year"], "metrics": [m("SUM(prcp_in)", "precipitation")],
        "adhoc_filters": [f("prcp_days >= 25")], "whiskerOptions": "Tukey", "number_format": ".2f", "x_ticks_layout": "auto"}),
    "prcp": chart("Station: precipitation and snowfall per year (in)", "echarts_timeseries_bar", LOC, {
        **LTS, "metrics": [m("SUM(prcp_in)", "precipitation"), m("SUM(snow_in)", "snowfall")], "y_axis_format": ".0f"}),
    "mheat": chart("Station: mean temperature by month and decade (°F)", "heatmap_v2", LOC, {
        "x_axis": "month", "groupby": "decade", "metric": m("AVG(tavg_f)", "°F"), "adhoc_filters": [f("temp_days >= 25")],
        "linear_color_scheme": "red_yellow_blue", "show_legend": True, "show_values": True, "normalize_across": "heatmap",
        "y_axis_format": ".0f", "sort_x_axis": "alpha_asc", "sort_y_axis": "alpha_desc"}),
}


def col(sql, label):
    return {"expressionType": "SQL", "sqlExpression": sql, "label": label}


# Esri's World Light Gray Canvas: no key, few labels, so the coloured stations stand out (its server is added to the
# CSP in superset-values.yaml). Before: OpenStreetMap; CARTO now answers keyless sites with "API KEY REQUIRED".
BASE_MAP = "tile://https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}"
T_RAW = {"query_mode": "raw", "include_search": False, "show_cell_bars": False}   # no in-cell bars: years aren't amounts
BIG = "big_number_total"
station = {   # follow a click on the station map (Central Park until then)
    "card": chart("Today: the station (click one on the map)", "table", CARD, {**T_RAW,
        "all_columns": [col("label", " "), col("value", "  ")], "order_by_cols": [json.dumps(["ord", True])],
        "row_limit": 20}),   # above the 12 rows, or Superset shows a "row limit reached" warning
    "records": chart("Today: the records for this date", "table", RECS, {**T_RAW,
        "all_columns": [col("record", "Record"), col("format('%.1f %s', value, unit)", "Value"), col("year", "Year"),
                        col("if(today IS NULL, '', format('%.1f %s', today, unit))", "Today")],
        "order_by_cols": [json.dumps(["ord", True])], "row_limit": 20}),
    "years": chart("Today: this date, year by year (°F)", "echarts_timeseries_line", YRS, {
        "x_axis": "year", "metrics": [m("MAX(tmax_f)", "high"), m("MIN(tmin_f)", "low"), m("MAX(today_high_f)", "today's high")],
        "markerEnabled": True, "markerSize": 3, "show_legend": True, "y_axis_format": ".0f", "x_axis_sort_asc": True,
        "rich_tooltip": True}),
    "decades": chart("Today: this date by decade (°F)", "echarts_timeseries_bar", YRS, {
        "x_axis": "decade", "metrics": [m("AVG(tmax_f)", "avg high"), m("AVG(tmin_f)", "avg low")],
        "show_legend": True, "y_axis_format": ".0f", "x_axis_sort_asc": True, "rich_tooltip": True, "show_value": False}),
}
us = {   # the whole country: outside the State and Station filters
    "warmer": chart("Today: US stations warmer than normal (%)", BIG, TVS, {
        "metric": m("100.0 * count_if(high_vs_normal_f > 0) / count(*)", "%"),
        "subheader": "of the 1,218 stations have a high above the 1991-2020 average for this date", "y_axis_format": ".0f"}),
    "rec_hi": chart("Today: US stations at a record high", BIG, TVS, {
        "metric": m("count_if(below_record_high_f <= 0)", "stations"), "subheader": "today's high ties or beats the station's record for this date",
        "y_axis_format": "d"}),
    "rec_lo": chart("Today: US stations at a record low", BIG, TVS, {
        "metric": m("count_if(above_record_low_f <= 0)", "stations"), "subheader": "today's low ties or beats the station's record for this date",
        "y_axis_format": "d"}),
    "map": chart("Today: every station, high vs normal (click one)", "deck_scatter", TVS, {
        "spatial": {"type": "latlong", "lonCol": "longitude", "latCol": "latitude"},
        "mapbox_style": BASE_MAP, "autozoom": False,
        "viewport": {"longitude": -96.5, "latitude": 38.6, "zoom": 3.35, "bearing": 0, "pitch": 0},
        "point_radius_fixed": {"type": "fix", "value": 30000}, "point_unit": "square_m", "min_radius": 6, "max_radius": 14,
        "multiplier": 1, "dimension": "vs_normal_band", "color_scheme": "supersetColors",
        "tooltip_contents": [{"item_type": "column", "column_name": c, "verbose_name": v} for c, v in (
            ("station_label", "Station"), ("tip_high", "Today's high"), ("tip_vs_normal", "High vs normal"),
            ("tip_low", "Today's low"), ("tip_low_vs_normal", "Low vs normal"),
            ("tip_record", "Record high for today"), ("tip_record_low", "Record low for today"))],
        "legend_position": "tr", "row_limit": 5000, "filter_nulls": True}),
    "watch_hi": chart("Today: closest to a record high", "table", TVS, {**T_RAW,
        "all_columns": [col("station_label", "Station"), col("round(today_high_f, 1)", "Today's high °F"),
                        col("round(record_high_f, 1)", "Record °F"), col("record_high_year", "Set in"),
                        col("round(below_record_high_f, 1)", "Margin °F")],
        "order_by_cols": [json.dumps(["below_record_high_f", True])], "row_limit": 10}),
    "watch_lo": chart("Today: closest to a record low", "table", TVS, {**T_RAW,
        "all_columns": [col("station_label", "Station"), col("round(today_low_f, 1)", "Today's low °F"),
                        col("round(record_low_f, 1)", "Record °F"), col("record_low_year", "Set in"),
                        col("round(above_record_low_f, 1)", "Margin °F")],
        "order_by_cols": [json.dumps(["above_record_low_f", True])], "row_limit": 10}),
}


def layout(rows):
    """rows: [[(chart_id, width, height), ...], ...] -> position_json"""
    pos = {"DASHBOARD_VERSION_KEY": "v2", "ROOT_ID": {"type": "ROOT", "id": "ROOT_ID", "children": ["GRID_ID"]}}
    grid = {"type": "GRID", "id": "GRID_ID", "children": [], "parents": ["ROOT_ID"]}
    pos["GRID_ID"] = grid
    for row in rows:
        if isinstance(row, str):   # a section header
            hid = f"HEADER-{uuid.uuid4().hex[:8]}"
            grid["children"].append(hid)
            pos[hid] = {"type": "HEADER", "id": hid, "children": [], "parents": ["ROOT_ID", "GRID_ID"],
                        "meta": {"text": row, "headerSize": "MEDIUM_HEADER", "background": "BACKGROUND_TRANSPARENT"}}
            continue
        rid = f"ROW-{uuid.uuid4().hex[:8]}"
        grid["children"].append(rid)
        pos[rid] = {"type": "ROW", "id": rid, "children": [], "parents": ["ROOT_ID", "GRID_ID"], "meta": {"background": "BACKGROUND_TRANSPARENT"}}
        for cid, w, h in row:
            if cid == "COLUMN":        # a column of charts stacked in one grid cell: ("COLUMN", [(chart, height)], width)
                col_id = f"COLUMN-{uuid.uuid4().hex[:8]}"
                pos[rid]["children"].append(col_id)
                pos[col_id] = {"type": "COLUMN", "id": col_id, "children": [], "parents": ["ROOT_ID", "GRID_ID", rid],
                               "meta": {"width": h, "background": "BACKGROUND_TRANSPARENT"}}
                for sub, sh in w:
                    k = f"CHART-{uuid.uuid4().hex[:8]}"
                    pos[col_id]["children"].append(k)
                    pos[k] = {"type": "CHART", "id": k, "children": [], "parents": ["ROOT_ID", "GRID_ID", rid, col_id],
                              "meta": {"chartId": sub, "width": h, "height": sh}}
                continue
            if isinstance(cid, str):   # markdown text
                k = f"MARKDOWN-{uuid.uuid4().hex[:8]}"
                pos[rid]["children"].append(k)
                pos[k] = {"type": "MARKDOWN", "id": k, "children": [], "parents": ["ROOT_ID", "GRID_ID", rid],
                          "meta": {"width": w, "height": h, "code": cid}}
                continue
            k = f"CHART-{uuid.uuid4().hex[:8]}"
            pos[rid]["children"].append(k)
            pos[k] = {"type": "CHART", "id": k, "children": [], "parents": ["ROOT_ID", "GRID_ID", rid], "meta": {"chartId": cid, "width": w, "height": h}}
    return pos


def native_filter(fid, name, ds, column, default=None, parents=(), first_item=False, sort_metric=None, description="",
                  excluded=()):
    """A single-select dropdown. Its options are fetched once and searched in the browser (searchAllOptions off: no
    query per keystroke). first_item: default to the first option, in sort_metric order (a saved metric, ascending)."""
    nf = {"id": fid, "name": name, "filterType": "filter_select", "type": "NATIVE_FILTER", "description": description,
          "targets": [{"datasetId": ds, "column": {"name": column}}],
          "controlValues": {"enableEmptyFilter": default is not None or first_item, "multiSelect": False,
                            "searchAllOptions": False, "defaultToFirstItem": first_item, "inverseSelection": False,
                            **({"sortAscending": True} if sort_metric else {})},
          "cascadeParentIds": list(parents), "scope": {"rootPath": ["ROOT_ID"], "excluded": list(excluded)},
          "defaultDataMask": {"filterState": {}, "extraFormData": {}, "ownState": {}}}
    if sort_metric:
        nf["sortMetric"] = sort_metric
    if default is not None:
        nf["defaultDataMask"] = {"filterState": {"value": [default]},
                                 "extraFormData": {"filters": [{"col": column, "op": "IN", "val": [default]}]}, "ownState": {}}
    return nf


def dashboard(title, slug, rows, filters=(), old_slug=None, colors=None, cross_filter_scope=None):
    """cross_filter_scope: {chart_id: [chart ids its clicks filter]}; every other chart ignores that chart's clicks."""
    meta = {"native_filter_configuration": list(filters), "color_scheme": "supersetColors", "refresh_frequency": 0,
            "cross_filters_enabled": True, "label_colors": {
                "avg high": "#F28E2B", "mean high": "#F28E2B", "high": "#F28E2B", "low": "#76B7B2", "avg low": "#76B7B2", "mean low": "#76B7B2", "mean": "#E15759",
                "avg temperature": "#4E79A7", "avg snowfall": "#E06C9F", "precipitation": "#4E79A7", "snowfall": "#A0CBE8",
                "anomaly": "#E15759", "anomaly (°F)": "#E15759", "hot days per station-year": "#F28E2B",
                "today's high": "#EDC948", "avg high": "#F28E2B", **(colors or {})}}
    def ids_of(row):
        for cid, w, _ in row:
            if cid == "COLUMN":
                yield from (sub for sub, _ in w)
            elif not isinstance(cid, str):
                yield cid
    all_ids = [c for row in rows if not isinstance(row, str) for c in ids_of(row)]
    if cross_filter_scope:
        meta["chart_configuration"] = {str(src): {"id": src, "crossFilters": {
            "scope": {"rootPath": ["ROOT_ID"], "excluded": [c for c in all_ids if c not in targets]},
            "chartsInScope": list(targets)}} for src, targets in cross_filter_scope.items()}
        meta["global_chart_configuration"] = {"scope": {"rootPath": ["ROOT_ID"], "excluded": []}, "chartsInScope": all_ids}
    body = {"dashboard_title": title, "slug": slug, "published": True, "position_json": json.dumps(layout(rows)),
            "json_metadata": json.dumps(meta)}
    did = find("dashboard", "slug", slug) or (old_slug and find("dashboard", "slug", old_slug)) or find("dashboard", "dashboard_title", title)
    if did:
        ok(S.put(f"{B}/dashboard/{did}", json=body))
    else:
        did = ok(S.post(f"{B}/dashboard/", json=body)).json()["id"]
    for cid in all_ids:
        ok(S.put(f"{B}/chart/{cid}", json={"dashboards": [did]}))
    return did


d1 = dashboard("US climate since 1895", "us-climate", [
    [(nat["big_diff"], 3, 30), (nat["big_now"], 3, 30), (nat["big_early"], 3, 30), (nat["big_n"], 3, 30)],
    [(nat["trend"], 12, 55)],
    [(nat["map"], 6, 70), (nat["heat"], 6, 70)],
    [(nat["hot"], 12, 45)],
])
d2 = dashboard("Weather by location", "weather-by-location", [
    [(loc["years"], 3, 30), (loc["hottest"], 3, 30), (loc["coldest"], 3, 30), (loc["wettest"], 3, 30)],
    [(loc["monthly"], 12, 60)],
    [(loc["strip"], 12, 22)],
    [(loc["highlow"], 12, 55)],
    [(loc["rainbox"], 12, 55)],
    [(loc["temps"], 8, 55), (loc["anom"], 4, 55)],
    [(loc["mheat"], 8, 60), (loc["prcp"], 4, 60)],
], filters=[
    native_filter("NATIVE_FILTER-state", "State", LOC, "state", default="NY"),
    native_filter("NATIVE_FILTER-station", "Station", LOC, "station_label", default="NY - NY CITY CNTRL PARK",
                  parents=["NATIVE_FILTER-state"]),
])
NOTE = ("### Today's weather, against every year on record\n"
        "Today's numbers are live weather at each of the 1,218 stations of NOAA's US Historical Climatology Network, "
        "from [Open-Meteo](https://open-meteo.com)'s free weather API (NOAA publishes its own readings a day or two late), "
        "each compared with the station's own history for today's date, some going back to the 1860s. "
        "**Hover over a station on the map, click it** and the second half of the page is about that station "
        "(Central Park until you do; click it again to clear). Normal means the 1991-2020 average for this date; in the record "
        "watch, the margin is how far today is from the record (negative: a new record). Updated every four hours. "
        "Map tiles &copy; Esri, HERE, Garmin, &copy; [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors.")
STATION = [station[k] for k in station]
d3 = dashboard("Today in weather history", "today", [
    [(NOTE, 12, 16)],
    "Today across the US",
    [(us["warmer"], 4, 26), (us["rec_hi"], 4, 26), (us["rec_lo"], 4, 26)],
    # the map, and the clicked station right beside it (results appear where you click)
    [(us["map"], 8, 96), (station["card"], 4, 96)],
    "Today at the station: its history for this date",
    [(station["records"], 4, 56), (station["years"], 8, 56)],
    [(station["decades"], 12, 42)],
    "Record watch",
    [(us["watch_hi"], 6, 62), (us["watch_lo"], 6, 62)],
], old_slug="on-this-day", colors=dict(BANDS), cross_filter_scope={us["map"]: STATION})

# the charts the redesigns replaced
for name in ["Today: high vs normal by state (°F)", "Today: station", "Today: the station", "Today: temperature now (°F)", "Today: high (°F)",
             "Today: high vs normal (°F)", "Today: beats past years (%)", "Today: last this warm", "Today: precipitation (in)","Right now: temperature (°F)", "Right now: today's high (°F)", "Right now: today's low (°F)",
             "Right now: precipitation today (in)", "Right now: source", "On this day: hottest high (°F)",
             "On this day: coldest low (°F)", "On this day: wettest (in)", "On this day: snowiest (in)",
             "On this day: the 10 hottest years", "On this day: the 10 coldest years", "On this day: the 10 wettest years",
             "On this day: high and low, year by year (°F)", "US: 1930s vs 1991-2020 (°F)"]:
    cid = find("chart", "slice_name", name)
    if cid:
        ok(S.delete(f"{B}/chart/{cid}"))
for name in ["daily_weather_on_this_day", "today_weather", "calendar_days"]:   # their datasets, unused since
    did = find("dataset", "table_name", name)
    if did:
        ok(S.delete(f"{B}/dataset/{did}"))
print(json.dumps({"datasets": {"location": LOC, "national": NAT, "stations": STN, "today_vs_history": TVS, "today_records": RECS,
                               "today_date_by_year": YRS}, "dashboards": {"us-climate": d1, "weather-by-location": d2, "today": d3},
                  "charts": len(nat) + len(loc) + len(station) + len(us)}))
