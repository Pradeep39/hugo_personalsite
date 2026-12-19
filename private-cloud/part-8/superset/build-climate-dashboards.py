"""Two Superset dashboards on the lakehouse's gold tables, built through Superset's REST API.

  "US climate since 1895"   national: anomaly trend, a state map, state x decade heatmap, hot days
  "Weather by location"     pick a state and a station (native filters); every chart follows the station

Runs inside the Superset pod: kubectl exec -i deploy/superset -- python -  (with PW = admin password prepended).
Idempotent: datasets, charts and dashboards are found by name and updated in place.
"""
import json
import uuid

import requests

S = requests.Session()
B = "http://localhost:8088/api/v1"
tok = S.post(f"{B}/security/login", json={"username": "admin", "password": PW, "provider": "db", "refresh": True}).json()["access_token"]  # noqa: F821
S.headers["Authorization"] = f"Bearer {tok}"
S.headers["X-CSRFToken"] = S.get(f"{B}/security/csrf_token/").json()["result"]
S.headers["Referer"] = "http://localhost:8088"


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
# The Date filter is the dashboard's time range filter, which has a calendar: the charts use the day it starts on.
# Its default, "Current day", is computed by Superset in UTC (already tomorrow after 6 pm Central), so for that one the
# SQL uses Trino's today in Central time instead.
PICKED = """{% set tf = get_time_filter(default='Current day', target_type='DATE') -%}
{%- if tf.time_range and not tf.time_range.startswith('Current day') and tf.from_expr -%}
CAST({{ tf.from_expr }} AS date)
{%- else -%}
""" + TODAY + """
{%- endif -%}"""

DAY = dataset("daily_weather_on_this_day", f"""
SELECT d.station_id, d.state, d.state || ' - ' || d.name AS station_label, d.obs_date, d.year, d.month, d.day,
       d.tmax_f, d.tmin_f, d.tavg_f, d.prcp_in, d.snow_in
FROM lake.noaa_gold.daily_by_calendar_day d      -- partitioned by month and day: one date reads one partition
WHERE d.month = month({PICKED}) AND d.day = day_of_month({PICKED})""", "obs_date")


# The State and Station dropdowns read their options from the small station table, never from the big daily one, and
# Superset keeps the answer in Valkey for 30 days (the HCN station list doesn't change).
STN = dataset("stations", """
SELECT station_id, state, state || ' - ' || name AS station_label
FROM lake.noaa_gold.dim_station""", cache_timeout=30 * 86400)



TOD = dataset("today_weather", f"""
SELECT station_id, state, station_label, obs_date, as_of, temp_now_f, today_high_f, today_low_f, precip_today_in, source,
       fetched_at
FROM lake.noaa_gold.today_weather
WHERE {PICKED} = {TODAY}      -- "right now" only for today: any other date shows nothing""", "obs_date")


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
    "big_30s": chart("US: 1930s vs 1991-2020 (°F)", "big_number_total", NAT, {
        "metric": m("AVG(tavg_anomaly_f)", "°F"), "adhoc_filters": [CONTIG, f("year BETWEEN 1930 AND 1939")],
        "subheader": "the Dust Bowl decade, for comparison", "y_axis_format": "+.2f"}),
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


today = {
    "now": chart("Right now: temperature (°F)", "big_number_total", TOD, {
        "metric": m("MAX(temp_now_f)", "°F"), "subheader": "current temperature at the station", "y_axis_format": ".1f"}),
    "hi": chart("Right now: today's high (°F)", "big_number_total", TOD, {
        "metric": m("MAX(today_high_f)", "°F"), "subheader": "today's high, so far or forecast", "y_axis_format": ".1f"}),
    "lo": chart("Right now: today's low (°F)", "big_number_total", TOD, {
        "metric": m("MIN(today_low_f)", "°F"), "subheader": "today's low, so far or forecast", "y_axis_format": ".1f"}),
    "p": chart("Right now: precipitation today (in)", "big_number_total", TOD, {
        "metric": m("MAX(precip_today_in)", "in"), "subheader": "precipitation today", "y_axis_format": ".2f"}),
    "src": chart("Right now: source", "table", TOD, {
        "query_mode": "raw", "all_columns": ["as_of", "source"], "row_limit": 1, "include_search": False}),
}


day = {
    "hot": chart("On this day: hottest high (°F)", "big_number_total", DAY, {
        "metric": m("MAX(tmax_f)", "°F"), "subheader": "highest maximum on this date, any year", "y_axis_format": ".1f"}),
    "cold": chart("On this day: coldest low (°F)", "big_number_total", DAY, {
        "metric": m("MIN(tmin_f)", "°F"), "subheader": "lowest minimum on this date, any year", "y_axis_format": ".1f"}),
    "wet": chart("On this day: wettest (in)", "big_number_total", DAY, {
        "metric": m("MAX(prcp_in)", "in"), "subheader": "most precipitation on this date, any year", "y_axis_format": ".2f"}),
    "snow": chart("On this day: snowiest (in)", "big_number_total", DAY, {
        "metric": m("MAX(snow_in)", "in"), "subheader": "most snowfall on this date, any year", "y_axis_format": ".1f"}),
    "top_hot": chart("On this day: the 10 hottest years", "table", DAY, {
        "query_mode": "raw", "all_columns": ["year", "tmax_f", "tmin_f"], "order_by_cols": [json.dumps(["tmax_f", False])],
        "adhoc_filters": [f("tmax_f IS NOT NULL")], "row_limit": 10, "include_search": False}),
    "top_cold": chart("On this day: the 10 coldest years", "table", DAY, {
        "query_mode": "raw", "all_columns": ["year", "tmin_f", "tmax_f"], "order_by_cols": [json.dumps(["tmin_f", True])],
        "adhoc_filters": [f("tmin_f IS NOT NULL")], "row_limit": 10, "include_search": False}),
    "top_wet": chart("On this day: the 10 wettest years", "table", DAY, {
        "query_mode": "raw", "all_columns": ["year", "prcp_in", "snow_in"], "order_by_cols": [json.dumps(["prcp_in", False])],
        "adhoc_filters": [f("prcp_in > 0")], "row_limit": 10, "include_search": False}),
    "years": chart("On this day: high and low, year by year (°F)", "echarts_timeseries_line", DAY, {
        "x_axis": "year", "metrics": [m("MAX(tmax_f)", "high"), m("MIN(tmin_f)", "low")],
        "markerEnabled": True, "markerSize": 3, "show_legend": True, "y_axis_format": ".0f", "x_axis_sort_asc": True,
        "rich_tooltip": True}),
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


def native_filter(fid, name, ds, column, default=None, parents=(), first_item=False, sort_metric=None, description=""):
    """A single-select dropdown. Its options are fetched once and searched in the browser (searchAllOptions off: no
    query per keystroke). first_item: default to the first option, in sort_metric order (a saved metric, ascending)."""
    nf = {"id": fid, "name": name, "filterType": "filter_select", "type": "NATIVE_FILTER", "description": description,
          "targets": [{"datasetId": ds, "column": {"name": column}}],
          "controlValues": {"enableEmptyFilter": default is not None or first_item, "multiSelect": False,
                            "searchAllOptions": False, "defaultToFirstItem": first_item, "inverseSelection": False,
                            **({"sortAscending": True} if sort_metric else {})},
          "cascadeParentIds": list(parents), "scope": {"rootPath": ["ROOT_ID"], "excluded": []},
          "defaultDataMask": {"filterState": {}, "extraFormData": {}, "ownState": {}}}
    if sort_metric:
        nf["sortMetric"] = sort_metric
    if default is not None:
        nf["defaultDataMask"] = {"filterState": {"value": [default]},
                                 "extraFormData": {"filters": [{"col": column, "op": "IN", "val": [default]}]}, "ownState": {}}
    return nf


def date_filter(fid, name, default="Current day", description=""):
    """The dashboard's time range filter: a calendar (Custom) or relative ranges, applied through get_time_filter()."""
    return {"id": fid, "name": name, "filterType": "filter_time", "type": "NATIVE_FILTER", "description": description,
            "targets": [{}], "controlValues": {"enableEmptyFilter": True}, "cascadeParentIds": [],
            "scope": {"rootPath": ["ROOT_ID"], "excluded": []},
            "defaultDataMask": {"filterState": {"value": default}, "extraFormData": {"time_range": default}, "ownState": {}}}


def dashboard(title, slug, rows, filters=()):
    meta = {"native_filter_configuration": list(filters), "color_scheme": "supersetColors", "refresh_frequency": 0,
            "cross_filters_enabled": True, "label_colors": {
                "avg high": "#F28E2B", "mean high": "#F28E2B", "high": "#F28E2B", "low": "#76B7B2", "avg low": "#76B7B2", "mean low": "#76B7B2", "mean": "#E15759",
                "avg temperature": "#4E79A7", "avg snowfall": "#E06C9F", "precipitation": "#4E79A7", "snowfall": "#A0CBE8",
                "anomaly": "#E15759", "anomaly (°F)": "#E15759", "hot days per station-year": "#F28E2B"}}
    body = {"dashboard_title": title, "slug": slug, "published": True, "position_json": json.dumps(layout(rows)),
            "json_metadata": json.dumps(meta)}
    did = find("dashboard", "dashboard_title", title)
    if did:
        ok(S.put(f"{B}/dashboard/{did}", json=body))
    else:
        did = ok(S.post(f"{B}/dashboard/", json=body)).json()["id"]
    for row in rows:
        for cid, _, _ in ([] if isinstance(row, str) else row):
            if not isinstance(cid, str):
                ok(S.put(f"{B}/chart/{cid}", json={"dashboards": [did]}))
    return did


d1 = dashboard("US climate since 1895", "us-climate", [
    [(nat["big_now"], 4, 30), (nat["big_30s"], 4, 30), (nat["big_n"], 4, 30)],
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
NOTE = ("**The records for one date at one station**, across every year since its records began. Pick the date in "
        "the Date filter on the left (today by default; *Custom* opens a calendar), then a state and a station. "
        "*Right now* is today's weather, so it shows only when the date is today.")
d3 = dashboard("On this day", "on-this-day", [
    [(NOTE, 12, 10)],
    "Right now (today only)",
    [(today["now"], 2, 30), (today["hi"], 2, 30), (today["lo"], 2, 30), (today["p"], 2, 30), (today["src"], 4, 30)],
    "Records on this date",
    [(day["hot"], 3, 30), (day["cold"], 3, 30), (day["wet"], 3, 30), (day["snow"], 3, 30)],
    [(day["years"], 12, 60)],
    "The ten hottest, coldest and wettest years",
    [(day["top_hot"], 4, 72), (day["top_cold"], 4, 72), (day["top_wet"], 4, 72)],
], filters=[
    date_filter("NATIVE_FILTER-day", "Date", description="Current day by default; Custom: pick a date on the calendar"),
    native_filter("NATIVE_FILTER-dstate", "State", STN, "state", default="NY"),
    native_filter("NATIVE_FILTER-dstation", "Station", STN, "station_label", default="NY - NY CITY CNTRL PARK",
                  parents=["NATIVE_FILTER-dstate"]),
])
print(json.dumps({"datasets": {"location": LOC, "national": NAT, "day": DAY, "stations": STN, "today": TOD}, "dashboards": {"us-climate": d1, "weather-by-location": d2, "on-this-day": d3},
                  "charts": len(nat) + len(loc) + len(day) + len(today)}))
