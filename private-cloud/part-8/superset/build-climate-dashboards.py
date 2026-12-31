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


# The "Weather by location" charts read the dashboard's own cube (noaa_pipeline.py): station_monthly with the station
# columns and labels already joined in, partitioned by state and sorted by station, so the State and Station filters
# read one state's file. (Before: this joined station_monthly to dim_station in every chart's query, about a minute
# each with the dozen charts running at once.)
CENTRAL_PARK = "USW00094728"
# Which station: the ZIP code typed in the dashboard's ZIP filter or, on the public site, in the ZIP box of the page
# around the dashboard (dashboards.pradeepr.cloud/weather-by-location, which passes it as ?zip=, five digits only; the
# filter bar is hidden there with show_filters=false) (its nearest station still reporting, from
# noaa_gold.zip_station, labelled with its city from noaa_gold.location_search), else a city picked in that box
# (?place=, the Census place id, seven digits: the station nearest the place's centre), else the visitor's location (?lat=&lon= in the dashboard URL, set by dashboards.pradeepr.cloud/
# locate from the browser's geolocation; nearest by great-circle distance), else Central Park. The ZIP goes through
# where_in (quoted) and the coordinates through float, so nothing else reaches the SQL. The filter is taken out of the
# query (remove_filter) and each dataset has an empty zip column, so Superset counts the filter as applied.
# Inside the contiguous US. A location: inside the lower-48 boundary (noaa_gold.dim_lower48, the Census Bureau's
# nation outline; Toronto, Windsor, Tijuana, Juarez are outside, Detroit, San Diego, El Paso inside). A ZIP code: its
# centroid in the lower-48 bounding box (every ZIP is in the US; the box leaves out Alaska, Hawaii, Puerto Rico and the
# islands). Anything else gets Central Park, with a note on the station card. Station lookups read
# noaa_gold.station_lookup (dim_station in one file), as every chart query makes them. The boundary test is a priority (0 in,
# 2 out, Central Park 1) inside the one-row pick, not a WHERE: as a constant filter Trino may evaluate it after the
# join, once per cube row (159 KB polygon each time: minutes per chart).
LOWER48 = "{lat} BETWEEN 24.3 AND 49.5 AND {lon} BETWEEN -125.0 AND -66.9"
IN_LOWER48 = ("ST_Contains((SELECT ST_GeometryFromText(wkt) FROM lake.noaa_gold.dim_lower48), "
              "ST_Point({{ lon | float }}, {{ lat | float }}))")
NEAREST_ACTIVE = """SELECT station_id, state, state || ' - ' || name AS station_label,
       round(great_circle_distance({{ lat | float }}, {{ lon | float }}, latitude, longitude), 1) AS distance_km
FROM lake.noaa_gold.station_lookup WHERE last_year >= year(current_date) - 1 ORDER BY 4 LIMIT 1"""
PICK = """(SELECT station_id, state, station_label, distance_km, near FROM (
{%- set uz = url_param('zip') or '' -%}
{%- set z = filter_values('zip', remove_filter=True) or ([uz] if uz | length == 5 and uz.isdigit() else []) -%}
{%- set up = url_param('place') or '' -%}{%- set pl = [up] if up | length == 7 and up.isdigit() else [] -%}
{%- set lat = url_param('lat') -%}{%- set lon = url_param('lon') -%}
{%- if z %}
SELECT zs.station_id, zs.state, zs.station_label, zs.distance_km,
       'ZIP code ' || zs.zip || coalesce(' (' || l.place_label || ')', '') AS near, 0 AS prio
FROM lake.noaa_gold.zip_station zs
LEFT JOIN lake.noaa_gold.location_search l ON l.kind = 'zip' AND l.key = zs.zip
WHERE zs.zip IN {{ z | where_in }} AND """ + LOWER48.format(lat="zs.zip_lat", lon="zs.zip_lon") + """
UNION ALL
SELECT station_id, state, state || ' - ' || name, CAST(NULL AS double), 'outside:ZIP code ' || {{ z | where_in }}, 1
FROM lake.noaa_gold.station_lookup WHERE station_id = '""" + CENTRAL_PARK + """'
{%- elif pl %}
SELECT * FROM (SELECT s.station_id, s.state, s.state || ' - ' || s.name AS station_label,
       round(great_circle_distance(p.lat, p.lon, s.latitude, s.longitude), 1) AS distance_km, p.place_label AS near,
       IF(""" + LOWER48.format(lat="p.lat", lon="p.lon") + """, 0, 2) AS prio
  FROM (SELECT lat, lon, place_label FROM lake.noaa_gold.location_search
        WHERE kind = 'place' AND key IN {{ pl | where_in }}) p
  CROSS JOIN lake.noaa_gold.station_lookup s WHERE s.last_year >= year(current_date) - 1 ORDER BY 4 LIMIT 1) n
UNION ALL
SELECT station_id, state, state || ' - ' || name, CAST(NULL AS double),
       'outside:' || (SELECT max(place_label) FROM lake.noaa_gold.location_search
                      WHERE kind = 'place' AND key IN {{ pl | where_in }}), 1
FROM lake.noaa_gold.station_lookup WHERE station_id = '""" + CENTRAL_PARK + """'
{%- elif lat and lon %}
SELECT station_id, state, station_label, distance_km, 'your location' AS near,
       IF(""" + IN_LOWER48 + """, 0, 2) AS prio FROM (""" + NEAREST_ACTIVE + """) n
UNION ALL
SELECT station_id, state, state || ' - ' || name, CAST(NULL AS double), 'outside:your location', 1
FROM lake.noaa_gold.station_lookup WHERE station_id = '""" + CENTRAL_PARK + """'
{%- else %}
SELECT station_id, state, state || ' - ' || name AS station_label, CAST(NULL AS double) AS distance_km, '' AS near, 0 AS prio
FROM lake.noaa_gold.station_lookup WHERE station_id = '""" + CENTRAL_PARK + """'
{%- endif %}) ORDER BY prio LIMIT 1) p"""
# The "Weather by location" charts read the dashboard's own cube (noaa_pipeline.py): station_monthly with the station
# columns and labels already joined in, partitioned by state and sorted by station; joining on state as well lets
# Trino skip every other state's files. (Before: every chart joined all of station_monthly to dim_station and
# filtered on the joined label, about a minute each with the dozen charts running at once.)
# month_name: "Jan" .. "Dec" for the month axes, in calendar order. Superset sorts these category axes as text, so
# each name carries (month - 1) zero-width spaces in front: invisible, but "Jan" < ZWSP+"Feb" < ZWSP ZWSP+"Mar" ...
# (Before: the cube's month_label "01 Jan", whose number was only there for the order.)
LOC = dataset("station_monthly_with_station", """
SELECT c.*, CAST(NULL AS varchar) AS zip,
       rpad('', c.month - 1, U&'\\200B') || date_format(c.month_start, '%b') AS month_name,
       -- the heatmaps sort their axis ignoring those invisible characters: they get the month as a date in a dummy
       -- year instead, shown as "%b" (dates sort in calendar order)
       date_add('month', c.month - 1, DATE '2000-01-01') AS month_of_year,
       -- the month against this station's own 1901-1930 average for that calendar month (the user's choice, like the
       -- US climate charts); only with at least 10 years of that month in 1901-1930, else NULL (about a third of the
       -- active stations start later). Trino drops the window when a chart doesn't use the column.
       CASE WHEN count(CASE WHEN c.year BETWEEN 1901 AND 1930 THEN c.tavg_anomaly_f END)
                 OVER (PARTITION BY c.station_id, c.month) >= 10
            THEN round(c.tavg_anomaly_f - avg(CASE WHEN c.year BETWEEN 1901 AND 1930 THEN c.tavg_anomaly_f END)
                 OVER (PARTITION BY c.station_id, c.month), 2) END AS tavg_vs_early_f
FROM lake.noaa_gold.station_monthly_cube c
JOIN """ + PICK + """ ON c.state = p.state AND c.station_id = p.station_id""", "month_start")
# The rainfall box plot's outliers with their year (the box plot itself only reports their values: Superset's boxplot
# post-processing returns each group's outliers as bare numbers). Same months (prcp_days >= 25) and the same Tukey rule
# as the chart: beyond 1.5 x IQR from the quartiles, taken the way Superset's boxplot takes them
# (np.nanpercentile, method="midpoint": between two values, their average).
OUTLIERS = dataset("station_rain_outliers", """
WITH m AS (
  SELECT c.month, c.year, c.prcp_in, date_format(c.month_start, '%b') AS mon
  FROM lake.noaa_gold.station_monthly_cube c
  JOIN """ + PICK + """ ON c.state = p.state AND c.station_id = p.station_id
  WHERE c.prcp_days >= 25 AND c.prcp_in IS NOT NULL
),
r AS (SELECT m.*, row_number() OVER (PARTITION BY month ORDER BY prcp_in) - 1 AS i,
             count(*) OVER (PARTITION BY month) AS n FROM m),
q AS (
  SELECT month,
         max(CASE WHEN i = floor(0.25 * (n - 1)) THEN prcp_in END) +
           IF(0.25 * (n - 1) = floor(0.25 * (n - 1)), 0, 0.5) *
           (coalesce(max(CASE WHEN i = floor(0.25 * (n - 1)) + 1 THEN prcp_in END), max(CASE WHEN i = floor(0.25 * (n - 1)) THEN prcp_in END))
            - max(CASE WHEN i = floor(0.25 * (n - 1)) THEN prcp_in END)) AS q1,
         max(CASE WHEN i = floor(0.5 * (n - 1)) THEN prcp_in END) +
           IF(0.5 * (n - 1) = floor(0.5 * (n - 1)), 0, 0.5) *
           (coalesce(max(CASE WHEN i = floor(0.5 * (n - 1)) + 1 THEN prcp_in END), max(CASE WHEN i = floor(0.5 * (n - 1)) THEN prcp_in END))
            - max(CASE WHEN i = floor(0.5 * (n - 1)) THEN prcp_in END)) AS q2,
         max(CASE WHEN i = floor(0.75 * (n - 1)) THEN prcp_in END) +
           IF(0.75 * (n - 1) = floor(0.75 * (n - 1)), 0, 0.5) *
           (coalesce(max(CASE WHEN i = floor(0.75 * (n - 1)) + 1 THEN prcp_in END), max(CASE WHEN i = floor(0.75 * (n - 1)) THEN prcp_in END))
            - max(CASE WHEN i = floor(0.75 * (n - 1)) THEN prcp_in END)) AS q3
  FROM r GROUP BY month, n
)
SELECT m.month AS month_num, m.mon, m.year, m.prcp_in, round(q.q2, 2) AS median_in,   -- month_num: "month" would clash with the "Month" column label (Trino names are case-insensitive)
       CASE WHEN m.prcp_in > q.q3 THEN 'wetter' ELSE 'drier' END AS kind, CAST(NULL AS varchar) AS zip
FROM m JOIN q ON q.month = m.month
WHERE m.prcp_in > q.q3 + 1.5 * (q.q3 - q.q1) OR m.prcp_in < q.q1 - 1.5 * (q.q3 - q.q1)""", cache_timeout=86400)


# The ZIP filter's options: every ZIP code, searched as you type (no default: until then, the location or Central Park).
# The ZIP-or-city search of dashboards.pradeepr.cloud/weather-by-location: the page asks Superset's chart-data API
# for the rows whose search key starts with what was typed. On no dashboard: public-role.py grants it by name, and
# the page has this dataset's id.
SEARCH = dataset("location_search", """
SELECT kind, key, label, search, weight FROM lake.noaa_gold.location_search""", cache_timeout=30 * 86400)
ZIPS = dataset("zip_codes", """
SELECT zip, station_label FROM lake.noaa_gold.zip_station""", cache_timeout=30 * 86400)
# The record cards: one row per station (noaa_gold.station_records), each card's text ready to show.
CARD_HTML = ("'<div style=\"line-height:1.15;padding-top:4px\">"
             "<div style=\"font-size:34px;font-weight:600\">' || {value} || '</div>"
             "<div style=\"font-size:16px;margin-top:6px\">' || {when} || '</div>"
             "<div style=\"font-size:12px;opacity:0.65;margin-top:4px\">{sub}</div></div>'")
def ties(n, unit):
    return f"CASE WHEN {n} > 0 THEN format(' (and %d other {unit}%s)', {n}, IF({n} = 1, '', 's')) ELSE '' END"
REC = dataset("station_records_cards", f"""
SELECT r.*,
  {CARD_HTML.format(value="format('%.1f °F', hottest_f)", when="date_format(hottest_date, '%M %e, %Y') || " + ties("hottest_ties", "day"), sub="highest daily maximum on record")} AS hottest_card,
  {CARD_HTML.format(value="format('%.1f °F', coldest_f)", when="date_format(coldest_date, '%M %e, %Y') || " + ties("coldest_ties", "day"), sub="lowest daily minimum on record")} AS coldest_card,
  {CARD_HTML.format(value="format('%.2f in', wettest_in)", when="date_format(wettest_month, '%M %Y') || " + ties("wettest_ties", "month"), sub="most precipitation in one month")} AS wettest_card
  , p.near, p.distance_km, CAST(NULL AS varchar) AS zip,
  '<div style="line-height:1.2;padding-top:2px"><div style="font-size:24px;font-weight:600">' || r.station_name || ', ' || r.state || '</div>'
  || '<div style="font-size:14px;margin-top:6px">' || CASE WHEN p.near = '' THEN 'NOAA station ' || r.station_id
     || ' (enter a ZIP code or use your location)'
     WHEN p.near LIKE 'outside:%' THEN substr(p.near, 9) || ' is outside the contiguous US, which the network covers: showing Central Park'
     ELSE format('nearest station to %s, %.1f mi away', p.near, p.distance_km * 0.621371) END
  || '</div><div style="font-size:12px;opacity:0.65;margin-top:4px">' || format('records from %d to %d', d.first_year, d.last_year) || '</div></div>' AS station_card
FROM lake.noaa_gold.station_records r
JOIN lake.noaa_gold.station_lookup d ON d.station_id = r.station_id
JOIN """ + PICK + """ ON r.state = p.state AND r.station_id = p.station_id""", cache_timeout=86400)
# tavg_vs_early_f: the same yearly anomaly against the state's own 1901-1930 average instead of 1991-2020 (the
# second trend chart: how far each year is from the climate of a century ago).
NAT = dataset("state_annual_with_iso", """
SELECT a.*, 'US-' || a.state AS iso, a.year / 10 * 10 AS decade,
       a.state NOT IN ('AK', 'HI') AS contiguous,
       round(a.tavg_anomaly_f - e.early_f, 2) AS tavg_vs_early_f
FROM lake.noaa_gold.state_annual a
LEFT JOIN (SELECT state, avg(tavg_anomaly_f) AS early_f FROM lake.noaa_gold.state_annual
           WHERE year BETWEEN 1901 AND 1930 GROUP BY state) e ON e.state = a.state
WHERE a.year >= 1895""", "year_start")


TODAY = "CAST(current_timestamp AT TIME ZONE 'America/Chicago' AS date)"      # Central time, like the dashboards' readers
# The "today" datasets change only when the today job runs (every 4 hours at :07, plus 06:07 UTC). Their results stay
# in Superset's cache for 5 hours, past the next run, and the dashboards-warm CronJob (pipeline/35-dashboards-warm.yaml)
# reloads the default view with force=true at :20 after each run, so a visitor gets the page from the cache. Views for
# a shared location or a clicked station aren't warmed; they run live (one worker is always up). Before: 30 minutes.
HOUR = 5 * 3600
# One row per station: today's live reading next to the history of this date (earlier years only). Ties for a record
# go to the most recent year.
# A click on the station map cross-filters the station charts with a small longitude/latitude box around the click
# (deck.gl's scatter cross filter: >= and <= on both columns). The station datasets take that box out of the query
# (get_filters(..., remove_filter=True)) and show the one station nearest its centre; with no click, Central Park.
# The box's numbers go through Jinja's float filter, so nothing but a number reaches the SQL.


def picked_station(col):
    """SQL: `AND <col> = <the station>`: the clicked one; else the one nearest the visitor's location (?lat=&lon=, from
    the /today short link) if that is in the contiguous US; else Central Park."""
    # Only filters with a value count as a click: a chart's own "longitude IS NOT NULL" (deck.gl's ignore-null option)
    # has none, and as float it became (0, 0), whose nearest station is Eastport, Maine.
    return ("""{% set lo = get_filters('longitude', remove_filter=True) | selectattr('val') | map(attribute='val') | map('float') | list %}"""
            """{% set la = get_filters('latitude', remove_filter=True) | selectattr('val') | map(attribute='val') | map('float') | list %}"""
            """{% set lat = url_param('lat') %}{% set lon = url_param('lon') %}"""
            """{% if lo and la %}"""
            f""" AND {col} = (SELECT station_id FROM lake.noaa_gold.station_lookup ORDER BY """
            """power(longitude - ({{ (lo | sum) / (lo | length) }}), 2) + power(latitude - ({{ (la | sum) / (la | length) }}), 2) LIMIT 1)"""
            """{% elif lat and lon %}"""
            f""" AND {col} = (SELECT station_id FROM (SELECT station_id, IF("""
            + IN_LOWER48 +
            f""", 0, 2) AS prio FROM ({NEAREST_ACTIVE}) n UNION ALL SELECT '{CENTRAL_PARK}', 1) ORDER BY prio LIMIT 1)"""
            """{% else %}"""
            f""" AND {col} = '{CENTRAL_PARK}'"""
            """{% endif %}""")
# The station card's "why this station" line. picked_station() runs earlier in the same template (inside the card's
# subquery), so its Jinja variables lo/la (a map click) and lat/lon (the visitor's location) are already set here.
WHY_STATION = (
    """{% if lo and la %}'the station you clicked on the map'"""
    """{% elif lat and lon %}CASE WHEN """ + IN_LOWER48 + """ THEN format('nearest station to your location, about %.0f mi away', """
    """great_circle_distance({{ lat | float }}, {{ lon | float }}, v.latitude, v.longitude) * 0.621371) """
    """ELSE 'your location is outside the contiguous US: showing Central Park' END"""
    """{% else %}'Central Park, until you share your location or click a station'{% endif %}""")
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
       format('%d years since %d', years_of_highs, first_year) AS c_history,
       -- the record watch's top 10 by rank, so its tables can ask for more rows than they show (a table that gets
       -- exactly its row limit shows Superset's "row limit reached" warning)
       row_number() OVER (ORDER BY record_high_f - today_high_f) AS watch_hi_rank,
       row_number() OVER (ORDER BY today_low_f - record_low_f) AS watch_lo_rank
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

# The station, first on the page: one HTML block (a one-cell table, like Weather by location's cards; Handlebars needs
# 'unsafe-eval', which the public site's CSP doesn't allow): name and why this station, the temperature now, the
# day's high and low against normal, how today ranks, and the date's records. Every piece is coalesced, so a missing
# reading shows a dash instead of blanking the card.
def _c(expr):
    return f"coalesce({expr}, '–')"
_UP = "'<span style=\"color:#B2182B\">▲</span>'"
_DOWN = "'<span style=\"color:#2166AC\">▼</span>'"
def _vs(diff, normal):
    return (f"CASE WHEN {diff} IS NULL THEN '' WHEN {diff} >= 0 THEN {_UP} ELSE {_DOWN} END || "
            + _c(f"format(' %.1f° vs normal %.0f°', abs({diff}), {normal})"))
def _range(title, lo, lo_year, hi, hi_year, today, normal):
    """SQL for a range bar: every past year of this date from lo (coldest) to hi (warmest), with normal as a thin tick
    and today as a dot. Positions are percentages of the range, clamped to the bar."""
    pct = lambda x: f"CAST(round(greatest(0, least(100, 100 * ({x} - {lo}) / nullif({hi} - {lo}, 0))), 1) AS varchar)"
    title = title.replace("'", "''")   # a SQL string literal
    return (f"""CASE WHEN {lo} IS NULL OR {hi} IS NULL OR {today} IS NULL THEN '' ELSE """
            f"""'<div style="margin-top:12px"><div style="font-size:12px;opacity:0.65;margin-bottom:6px">{title}</div>'"""
            f""" || '<div style="position:relative;height:10px;border-radius:5px;background:linear-gradient(90deg,#2166AC,#F2F2F2 50%,#B2182B)">'"""
            f""" || coalesce('<div style="position:absolute;top:-4px;left:' || {pct(normal)} || '%;width:2px;height:18px;background:#555"></div>', '')"""
            f""" || '<div style="position:absolute;top:-6px;left:calc(' || {pct(today)} || '% - 11px);width:22px;height:22px;border-radius:11px;background:#222;border:3px solid #fff;box-sizing:border-box"></div>'"""
            f""" || '</div><div style="display:flex;justify-content:space-between;font-size:12px;opacity:0.8;margin-top:8px">'"""
            f""" || '<span>' || format('%.0f° in %d', {lo}, {lo_year}) || '</span>'"""
            f""" || '<span>today ' || format('%.0f°', {today}) || coalesce(format(' · normal %.0f°', {normal}), '') || '</span>'"""
            f""" || '<span>' || format('%.0f° in %d', {hi}, {hi_year}) || '</span></div></div>' END""")
HERO = dataset("today_station_hero", f"""
WITH v AS ({tvs_sql(station_default=True)})   -- first, so its Jinja (the station picked) is set before WHY_STATION reads it
SELECT v.station_id, v.longitude, v.latitude,
  '<div style="line-height:1.3">'
  || '<div style="font-size:26px;font-weight:600">' || v.station_name || ', ' || v.state_name || '</div>'
  || '<div style="font-size:14px;opacity:0.75;margin-top:2px">' || """ + WHY_STATION + f""" || ' · '
     || {_c("date_format(v.obs_date, '%W, %M %e')")} || '</div>'
  || '<div style="display:flex;gap:40px;margin-top:16px;flex-wrap:wrap">'
  -- left: the readings
  ||   '<div style="display:flex;gap:32px;align-items:flex-end">'
  ||     '<div><div style="font-size:12px;opacity:0.65">Now</div>'
  ||     '<div style="font-size:56px;font-weight:600;line-height:1">' || {_c("format('%.0f°F', v.temp_now_f)")} || '</div></div>'
  ||     '<div><div style="font-size:12px;opacity:0.65">Today''s high</div>'
  ||     '<div style="font-size:30px;font-weight:600">' || {_c("format('%.0f°', v.today_high_f)")} || '</div>'
  ||     '<div style="font-size:13px">' || {_vs("v.high_vs_normal_f", "v.normal_high_f")} || '</div></div>'
  ||     '<div><div style="font-size:12px;opacity:0.65">Today''s low</div>'
  ||     '<div style="font-size:30px;font-weight:600">' || {_c("format('%.0f°', v.today_low_f)")} || '</div>'
  ||     '<div style="font-size:13px">' || {_vs("v.low_vs_normal_f", "v.normal_low_f")} || '</div></div>'
  ||   '</div>'
  -- right: today against every past year of this date
  ||   '<div style="flex:1;min-width:300px">'
  ||     {_range("Today's high against every past high on this date", "v.coldest_high_f", "v.coldest_high_year", "v.record_high_f", "v.record_high_year", "v.today_high_f", "v.normal_high_f")}
  ||     {_range("Today's low against every past low on this date", "v.record_low_f", "v.record_low_year", "v.warmest_low_f", "v.warmest_low_year", "v.today_low_f", "v.normal_low_f")}
  ||   '</div>'
  || '</div>'
  || '<div style="display:flex;gap:28px;flex-wrap:wrap;margin-top:18px;padding-top:12px;border-top:1px solid rgba(128,128,128,0.25);font-size:14px">'
  ||   '<div><span style="opacity:0.65">Today''s high beats </span><b>' || {_c("format('%.0f%%', v.high_beats_pct)")} || '</b>'
  ||   '<span style="opacity:0.65"> of ' || {_c("CAST(v.years_of_highs AS varchar)")} || ' past years</span></div>'
  ||   '<div><span style="opacity:0.65">Last this warm: </span><b>' || coalesce(CAST(v.last_year_this_warm AS varchar), 'never (a record)') || '</b></div>'
  ||   '<div><span style="opacity:0.65">Precipitation today: </span><b>' || {_c("format('%.2f in', v.precip_today_in)")} || '</b></div>'
  ||   '<div><span style="opacity:0.65">Records since </span><b>' || {_c("CAST(v.first_year AS varchar)")} || '</b></div>'
  || '</div></div>' AS hero
FROM v""", cache_timeout=HOUR)

# The two pins beside it, as GeoJSON so each has a permanent label (deck.gl's GeoJSON layer draws text for points;
# the scatter layer only shows names on hover): the station (dark) and, when shared, the visitor's location (blue,
# rounded to about 1 km). The GeoJSON layer sizes points in metres, so each pin is a small circle polygon sized from
# the view (3.5% of its span) and its label an invisible point just below it; two invisible corner points frame the
# view, because the map zooms to fit its features (autozoom) and a lone pin would otherwise zoom to street level.
PINS = dataset("today_station_pins", f"""
WITH v AS ({tvs_sql(station_default=True)}),
p AS (
  SELECT 'Weather station: ' || v.station_name AS label, v.latitude AS lat, v.longitude AS lon, '[51,51,51,255]' AS rgba FROM v
  {{% if lat and lon %}}
  UNION ALL SELECT 'Your location', {{{{ lat | float }}}}, {{{{ lon | float }}}}, '[47,111,219,255]'
  {{% endif %}}
),
b AS (SELECT min(lat) la0, max(lat) la1, min(lon) lo0, max(lon) lo1, cos(radians((min(lat) + max(lat)) / 2)) k FROM p),
g AS (SELECT b.*, greatest(0.2, la1 - la0, (lo1 - lo0) * k) AS span FROM b),
f AS (
  SELECT '{{"type":"Feature","geometry":{{"type":"Polygon","coordinates":['
         || json_format(CAST(transform(sequence(0, 24), i -> ARRAY[
              p.lon + 0.035 * g.span / g.k * cos(2 * pi() * i / 24), p.lat + 0.035 * g.span * sin(2 * pi() * i / 24)]) AS JSON))
         || ']}},"properties":{{"fillColor":' || p.rgba || '}}}}' AS geojson
  FROM p CROSS JOIN g
  UNION ALL
  SELECT '{{"type":"Feature","geometry":{{"type":"Point","coordinates":['
         || CAST(p.lon AS varchar) || ',' || CAST(p.lat - 0.1 * g.span AS varchar)
         || ']}},"properties":{{"label":' || json_format(CAST(p.label AS JSON)) || ',"fillColor":[0,0,0,0]}}}}'
  FROM p CROSS JOIN g
  UNION ALL
  SELECT '{{"type":"Feature","geometry":{{"type":"Point","coordinates":['
         || CAST(g.lo0 - 0.4 * g.span / g.k AS varchar) || ',' || CAST(g.la0 - 0.45 * g.span AS varchar)
         || ']}},"properties":{{"fillColor":[0,0,0,0]}}}}' FROM g
  UNION ALL
  SELECT '{{"type":"Feature","geometry":{{"type":"Point","coordinates":['
         || CAST(g.lo1 + 0.4 * g.span / g.k AS varchar) || ',' || CAST(g.la1 + 0.3 * g.span AS varchar)
         || ']}},"properties":{{"fillColor":[0,0,0,0]}}}}' FROM g
)
SELECT geojson FROM f""", cache_timeout=HOUR)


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
    # the database first: it can tell which of two same-named charts is on a dashboard (a "Save as" in Superset
    # leaves the original behind under the same name)
    cid = chart_in_db(name) or find("chart", "slice_name", name)
    if cid:
        ok(S.put(f"{B}/chart/{cid}", json=body))
    else:
        cid = ok(S.post(f"{B}/chart/", json=body)).json()["id"]
    return cid


def chart_in_db(name):
    """The chart's id straight from Superset's metadata database: a second look before creating one. On 2026-12-29 a
    run right after a Superset restart got no results from the chart API's name lookup and created a copy of 18
    charts, which then showed up below the dashboards (Superset lists attached charts missing from the layout)."""
    with _app.app_context():
        from superset import db
        from superset.models.slice import Slice
        found = db.session.query(Slice).filter_by(slice_name=name).order_by(Slice.id.desc()).all()
        on_a_dashboard = [s for s in found if s.dashboards]
        best = on_a_dashboard or found
        return best[0].id if best else None


def rename(old, new):
    """Rename a chart in place (keeps its id, so the dashboard layout and any links stay); returns the new name."""
    cid = find("chart", "slice_name", old) or chart_in_db(old)
    if cid and not (find("chart", "slice_name", new) or chart_in_db(new)):
        ok(S.put(f"{B}/chart/{cid}", json={"slice_name": new}))
    return new


TS = {"x_axis": "year_start", "time_grain_sqla": "P1Y", "show_legend": True, "rich_tooltip": True, "y_axis_format": ".1f"}
CONTIG = f("contiguous")
nat = {
    "big_now": chart("US: 2020s vs 1991-2020 (°F)", "big_number_total", NAT, {
        "metric": m("AVG(tavg_anomaly_f)", "°F"), "adhoc_filters": [CONTIG, f("year >= 2020")],
        "subheader": "mean temperature anomaly, contiguous US, 2020s so far", "y_axis_format": "+.2f"}),
    "big_diff": chart("US: 2020s vs 1901-1930 (°F)", "big_number_total", NAT, {
        "metric": m("AVG(CASE WHEN year >= 2020 THEN tavg_anomaly_f END)"
                    " - AVG(CASE WHEN year BETWEEN 1901 AND 1930 THEN tavg_anomaly_f END)", "°F"),
        "adhoc_filters": [CONTIG], "subheader": "how much warmer the 2020s so far run than 1901-1930", "y_axis_format": "+.2f"}),
    "big_n": chart("US: stations", "big_number_total", NAT, {
        "metric": m("MAX(stations)", "stations"), "adhoc_filters": [CONTIG], "subheader": "HCN stations reporting in a single state-year, at most",
        "y_axis_format": ",d"}),
    "trend_early": chart("US: yearly temperature vs 1901-1930 with 10-year trend", "echarts_timeseries_line", NAT, {
        **TS, "metrics": [m("AVG(tavg_vs_early_f)", "vs 1901-1930 (°F)")], "adhoc_filters": [CONTIG],
        "rolling_type": "mean", "rolling_periods": 10, "min_periods": 5, "markerEnabled": False, "area": True,
        "y_axis_title": "°F vs 1901-1930", "y_axis_title_position": "Left", "color_scheme": "supersetColors"}),
    # 2026 so far against 1901-1930 (the user's change, 2026-12-30: both state charts compare with a century ago, like
    # the trend above): every state warmer, +1.5 to +6.5 °F, so a one-sided scale, light to dark.
    "map_2026": chart(rename("US: anomaly by state, 2026 so far (°F vs 1991-2020)",
                             "US: anomaly by state, 2026 so far (°F vs 1901-1930)"), "country_map", NAT, {
        "select_country": "usa", "entity": "iso", "metric": m("AVG(tavg_vs_early_f)", "°F vs 1901-1930"),
        "adhoc_filters": [f("year = 2026")], "linear_color_scheme": "oranges", "number_format": "+.2f"}),
    # each state's decades against its own 1901-1930 average: blue colder, red warmer, pale yellow the same; centred on
    # 0, -3 to +3 (96% of cells are within -1.3 to +3.0; the warmest 2020s cells clip at +3)
    "heat": chart(rename("US: each state's decades, warmer (red) or colder (blue) than its 1991-2020 average (°F)",
                         "US: each state's decades, warmer (red) or colder (blue) than its 1901-1930 average (°F)"),
                  "heatmap_v2", NAT, {
        "x_axis": "decade", "groupby": "state", "metric": m("AVG(tavg_vs_early_f)", "°F vs 1901-1930"), "show_percentage": False,
        "adhoc_filters": [CONTIG], "linear_color_scheme": "blue_yellow_red", "show_legend": True, "show_values": False,
        "normalize_across": "heatmap", "value_bounds": [-3, 3], "y_axis_format": "+.1f", "sort_x_axis": "alpha_asc", "sort_y_axis": "alpha_asc"}),
    "hot": chart("US: days at or above 90 °F per station, by decade", "echarts_timeseries_bar", NAT, {
        "x_axis": "decade", "metrics": [m("AVG(hot_days_per_station)", "hot days per station-year")],
        "adhoc_filters": [CONTIG, f("year < 2026")], "show_legend": False, "y_axis_format": ".1f", "show_value": True}),
}

def col(sql, label):
    return {"expressionType": "SQL", "sqlExpression": sql, "label": label}


CARD_T = {"query_mode": "raw", "include_search": False, "show_cell_bars": False, "allow_render_html": True,
          "row_limit": 2, "table_timestamp_format": "smart_date"}
LTS = {"x_axis": "month_start", "time_grain_sqla": "P1Y", "show_legend": True, "rich_tooltip": True, "y_axis_format": ".1f"}
loc = {
    "station": chart("Station: the station shown", "table", REC, {**CARD_T, "all_columns": [col("station_card", "    ")]}),
    "years": chart("Station: years of record", "big_number_total", REC, {
        "metric": m("MAX(years)", "years"), "subheader": "years with observations", "y_axis_format": ",d"}),
    # value and when in one card: a one-cell table of ready-made HTML (a Big Number shows only a number)
    "hottest": chart("Station: hottest day (°F)", "table", REC, {**CARD_T, "all_columns": [col("hottest_card", " ")]}),
    "coldest": chart("Station: coldest night (°F)", "table", REC, {**CARD_T, "all_columns": [col("coldest_card", "  ")]}),
    "wettest": chart("Station: wettest month (in)", "table", REC, {**CARD_T, "all_columns": [col("wettest_card", "   ")]}),
    "temps": chart("Station: yearly mean high, mean and low (°F)", "echarts_timeseries_line", LOC, {
        **LTS, "metrics": [m("AVG(tmax_avg_f)", "mean high"), m("AVG(tavg_f)", "mean"), m("AVG(tmin_avg_f)", "mean low")],
        "adhoc_filters": [f("temp_days >= 25")], "markerEnabled": False, "y_axis_title": "°F", "y_axis_title_position": "Left"}),
    # each year against the station's own 1901-1930 average (No results for a station whose record starts too late)
    "anom": chart(rename("Station: yearly anomaly vs 1991-2020 (°F)", "Station: yearly temperature vs 1901-1930 (°F)"),
                  "echarts_timeseries_bar", LOC, {
        **LTS, "metrics": [m("AVG(tavg_vs_early_f)", "vs 1901-1930 (°F)")], "show_legend": False, "y_axis_format": "+.1f"}),
    "monthly": chart("Station: average monthly temperature (°F) and snowfall (in)", "mixed_timeseries", LOC, {
        "x_axis": "month_name", "metrics": [m("AVG(tavg_f)", "avg temperature")], "metrics_b": [m("AVG(snow_in)", "avg snowfall")],
        "adhoc_filters": [f("temp_days >= 25")], "adhoc_filters_b": [],
        "seriesType": "bar", "seriesTypeB": "line", "yAxisIndex": 0, "yAxisIndexB": 1, "show_value": True, "show_valueB": True,
        "markerEnabledB": True, "markerSizeB": 8, "y_axis_format": ".1f", "y_axis_format_secondary": ".2f",
        "y_axis_title": "°F", "y_axis_title_secondary": "in", "show_legend": True, "x_axis_sort_asc": True,
        "row_limit": 100, "row_limit_b": 100}),
    "strip": chart("Station: the year in colour, average °F by month", "heatmap_v2", LOC, {
        "x_axis": "month_of_year", "x_axis_time_format": "%b", "time_grain_sqla": None, "groupby": "station_name", "metric": m("AVG(tavg_f)", "°F"), "adhoc_filters": [f("temp_days >= 25")],
        "linear_color_scheme": "blue_white_yellow", "show_legend": False, "show_values": True, "show_percentage": False, "normalize_across": "heatmap",
        "y_axis_format": ".1f", "sort_x_axis": "alpha_asc", "xscale_interval": 1, "left_margin": 0, "bottom_margin": "auto"}),
    "highlow": chart("Station: average high and low by month (°F)", "echarts_timeseries_bar", LOC, {
        "x_axis": "month_name", "metrics": [m("AVG(tmax_avg_f)", "avg high"), m("AVG(tmin_avg_f)", "avg low")],
        "adhoc_filters": [f("temp_days >= 25")], "x_axis_sort_asc": True, "show_legend": True, "y_axis_format": ".1f",
        "show_value": True, "row_limit": 100}),
    "rainbox": chart("Station: monthly rainfall across the years (in)", "box_plot", LOC, {
        "groupby": ["month_name"], "columns": ["year"], "metrics": [m("SUM(prcp_in)", "precipitation")],
        "adhoc_filters": [f("prcp_days >= 25")], "whiskerOptions": "Tukey", "number_format": ".2f", "x_ticks_layout": "auto"}),
    "rain_out": chart("Station: the unusual months in the box plot, by year", "table", OUTLIERS, {
        "query_mode": "raw", "include_search": False, "show_cell_bars": False,
        "all_columns": [col("mon", "Month"), col("year", "Year"), col("round(prcp_in, 2)", "Rainfall (in)"),
                        col("median_in", "Typical (median, in)")],
        "order_by_cols": [json.dumps(["month_num", True]), json.dumps(["prcp_in", False])], "row_limit": 200}),
    "prcp": chart("Station: precipitation and snowfall per year (in)", "echarts_timeseries_bar", LOC, {
        **LTS, "metrics": [m("SUM(prcp_in)", "precipitation"), m("SUM(snow_in)", "snowfall")], "y_axis_format": ".0f"}),
    "mheat": chart("Station: mean temperature by month and decade (°F)", "heatmap_v2", LOC, {
        # decades across, months down (Jan at the top); the heatmap formats a date column with x_axis_time_format on
        # either axis, so the dated month reads "Jan" .. "Dec" here too
        "x_axis": "decade", "groupby": "month_of_year", "x_axis_time_format": "%b", "time_grain_sqla": None,
        "metric": m("AVG(tavg_f)", "°F"), "adhoc_filters": [f("temp_days >= 25")],
        "linear_color_scheme": "blue_yellow_red", "show_legend": True, "show_values": True, "show_percentage": False, "normalize_across": "heatmap",
        "y_axis_format": ".0f", "sort_x_axis": "alpha_asc", "sort_y_axis": "alpha_desc"}),
}


# OpenStreetMap's standard tiles (the user's choice, 2026-12-30: street and place names for finding your way; Superset's
# default CSP allows tile.openstreetmap.org). Before: Esri's World Light Gray Canvas (its server is still in the CSP in
# superset-values.yaml); CARTO answers keyless sites with "API KEY REQUIRED".
BASE_MAP = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
T_RAW = {"query_mode": "raw", "include_search": False, "show_cell_bars": False}   # no in-cell bars: years aren't amounts
BIG = "big_number_total"
station = {   # follow a click on the station map (Central Park until then)
    "hero": chart("Today at the station", "table", HERO, {**CARD_T, "all_columns": [col("hero", "     ")]}),
    "pins": chart(rename("Where: the station (dark) and your location (blue)", "Where: the station and your location"),
                  "deck_geojson", PINS, {
        "geojson": "geojson", "mapbox_style": BASE_MAP, "autozoom": True,
        "viewport": {"longitude": -74.0, "latitude": 40.8, "zoom": 8, "bearing": 0, "pitch": 0},
        "filled": True, "stroked": False, "extruded": False, "point_radius_scale": 0.001, "line_width": 1,
        # transparent defaults: a default colour would override each feature's own fillColor (dark station, blue you)
        "fill_color_picker": {"r": 0, "g": 0, "b": 0, "a": 0}, "stroke_color_picker": {"r": 0, "g": 0, "b": 0, "a": 0},
        "enable_labels": True, "label_property_name": "label", "label_size": 16, "label_size_unit": "pixels",
        "label_color": {"r": 34, "g": 34, "b": 34, "a": 1}, "row_limit": 20}),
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
    "map": chart(rename("Today: every station, high vs normal (click one)",
                        "Click a dot to explore weather history at a different station"), "deck_scatter", TVS, {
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
        "adhoc_filters": [f("watch_hi_rank <= 10")], "order_by_cols": [json.dumps(["below_record_high_f", True])], "row_limit": 20}),
    "watch_lo": chart("Today: closest to a record low", "table", TVS, {**T_RAW,
        "all_columns": [col("station_label", "Station"), col("round(today_low_f, 1)", "Today's low °F"),
                        col("round(record_low_f, 1)", "Record °F"), col("record_low_year", "Set in"),
                        col("round(above_record_low_f, 1)", "Margin °F")],
        "adhoc_filters": [f("watch_lo_rank <= 10")], "order_by_cols": [json.dumps(["above_record_low_f", True])], "row_limit": 20}),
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
                  excluded=(), search_all=False):
    """A single-select dropdown. Its options are fetched once and searched in the browser (searchAllOptions off: no
    query per keystroke). first_item: default to the first option, in sort_metric order (a saved metric, ascending).
    search_all: more options than the 1,000 a filter loads: search them all, and accept a typed value as it is
    (creatable), so a ZIP code typed in full and Enter always works."""
    nf = {"id": fid, "name": name, "filterType": "filter_select", "type": "NATIVE_FILTER", "description": description,
          "targets": [{"datasetId": ds, "column": {"name": column}}],
          "controlValues": {"enableEmptyFilter": default is not None or first_item, "multiSelect": False,
                            "searchAllOptions": search_all, "creatable": search_all, "defaultToFirstItem": first_item, "inverseSelection": False,
                            **({"sortAscending": True} if sort_metric else {})},
          "cascadeParentIds": list(parents), "scope": {"rootPath": ["ROOT_ID"], "excluded": list(excluded)},
          "defaultDataMask": {"filterState": {}, "extraFormData": {}, "ownState": {}}}
    if sort_metric:
        nf["sortMetric"] = sort_metric
    if default is not None:
        nf["defaultDataMask"] = {"filterState": {"value": [default]},
                                 "extraFormData": {"filters": [{"col": column, "op": "IN", "val": [default]}]}, "ownState": {}}
    return nf


def dashboard(title, slug, rows, filters=(), old_slug=None, colors=None, cross_filter_scope=None, css="",
              color_scheme="supersetColors"):
    """cross_filter_scope: {chart_id: [chart ids its clicks filter]}; every other chart ignores that chart's clicks.
    css: the dashboard's own stylesheet. color_scheme None: no dashboard-wide categorical scheme (Superset hands it to
    every chart, and the state map then colours states by category instead of by value)."""
    meta = {"native_filter_configuration": list(filters), "color_scheme": color_scheme, "refresh_frequency": 0,
            "cross_filters_enabled": True, "label_colors": {
                "avg high": "#F28E2B", "mean high": "#F28E2B", "high": "#F28E2B", "low": "#76B7B2", "avg low": "#76B7B2", "mean low": "#76B7B2", "mean": "#E15759",
                "avg temperature": "#4E79A7", "avg snowfall": "#E06C9F", "precipitation": "#4E79A7", "snowfall": "#A0CBE8",
                "anomaly": "#E15759", "anomaly (°F)": "#E15759", "vs 1901-1930 (°F)": "#F28E2B", "hot days per station-year": "#F28E2B",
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
            "json_metadata": json.dumps(meta), "css": css}
    did = find("dashboard", "slug", slug) or (old_slug and find("dashboard", "slug", old_slug)) or find("dashboard", "dashboard_title", title)
    if did:
        ok(S.put(f"{B}/dashboard/{did}", json=body))
    else:
        did = ok(S.post(f"{B}/dashboard/", json=body)).json()["id"]
    for cid in all_ids:
        ok(S.put(f"{B}/chart/{cid}", json={"dashboards": [did]}))
    return did


d1 = dashboard("US climate since 1895", "us-climate", [
    [(nat["big_diff"], 4, 30), (nat["big_now"], 4, 30), (nat["big_n"], 4, 30)],
    [(nat["trend_early"], 12, 55)],
    [(nat["map_2026"], 12, 70)],
    [(nat["heat"], 12, 70)],
    [(nat["hot"], 12, 45)],
], color_scheme=None)
# The record cards are one-cell tables: no header row, no striping, and a click on the card filters nothing.
CARDS = ", ".join(f"#chart-id-{loc[k]}" for k in ("station", "hottest", "coldest", "wettest"))
# (display: none on the header breaks the table: Superset measures the header row before it shows the body)
CARD_CSS = (f"{', '.join(c + ' th' for c in CARDS.split(', '))} {{ font-size: 0 !important; line-height: 0 !important; "
            f"padding: 0 !important; border: 0 !important; height: 0 !important; }}\n"
            f"{', '.join(c + ' tr' for c in CARDS.split(', '))} {{ background: transparent !important; }}\n"
            f"{', '.join(c + ' td' for c in CARDS.split(', '))} {{ pointer-events: none; border: 0 !important; padding-left: 0 !important; }}\n")
# No links in the note: on the public site the dashboard runs inside the ZIP page's frame.
LOC_NOTE = ("**Type a ZIP code or a city** in the box above (signed in to Superset: the ZIP filter on the left) and "
            "every chart shows the nearest weather station still reporting, or **use your location** with the button "
            "next to it "
            "(your browser asks first; only the rounded coordinates reach the dashboard). Until then: Central Park, "
            "New York.")
d2 = dashboard("Weather by location", "weather-by-location", [
    [(LOC_NOTE, 5, 26), (loc["station"], 7, 26)],
    [(loc["years"], 3, 30), (loc["hottest"], 3, 30), (loc["coldest"], 3, 30), (loc["wettest"], 3, 30)],
    [(loc["monthly"], 12, 60)],
    [(loc["strip"], 12, 22)],
    [(loc["highlow"], 12, 55)],
    [(loc["rainbox"], 8, 55), (loc["rain_out"], 4, 55)],
    [(loc["temps"], 8, 55), (loc["anom"], 4, 55)],
    [(loc["mheat"], 8, 60), (loc["prcp"], 4, 60)],
], filters=[
    native_filter("NATIVE_FILTER-zip", "ZIP code", ZIPS, "zip", search_all=True,
                  description="Any US ZIP code: the charts show its nearest station"),
], css=CARD_CSS)
NOTE = ("##### About this page\n"
        "Today's numbers are live weather at each of the 1,218 stations of NOAA's US Historical Climatology Network, "
        "from [Open-Meteo](https://open-meteo.com)'s free weather API (NOAA publishes its own readings a day or two late), "
        "each compared with the station's own history for today's date, some going back to the 1860s. "
        "The top of the page is the station nearest you if you shared your location (else Central Park); "
        "**click a station on the map above** to make the top of the page and the station history about "
        "that one instead (click it again to clear). Normal means the 1991-2020 average for this date; in the record "
        "watch, the margin is how far today is from the record (negative: a new record). Updated every four hours. "
        "Map tiles and data &copy; [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors.")
STATION = [station[k] for k in station]
HERO_CSS = (f"#chart-id-{station['hero']} th {{ font-size: 0 !important; line-height: 0 !important; padding: 0 !important; "
            f"border: 0 !important; height: 0 !important; }}\n"
            f"#chart-id-{station['hero']} tr {{ background: transparent !important; }}\n"
            f"#chart-id-{station['hero']} td {{ pointer-events: none; border: 0 !important; padding-left: 0 !important; }}\n")
d3 = dashboard("Today in weather history", "today", [
    # first: the station (nearest to the visitor, the one clicked on the US map, or Central Park) and where it is
    [(station["hero"], 7, 48), (station["pins"], 5, 50)],
    # second: every station, coloured by today's high vs normal; a click makes the page about that station
    [(us["map"], 12, 50)],
    "Today at the station: its history for this date",
    [(station["records"], 4, 56), (station["years"], 8, 56)],
    [(station["decades"], 12, 42)],
    # then the national totals, ahead of the record watch
    "Today across the US",
    [(us["warmer"], 4, 26), (us["rec_hi"], 4, 26), (us["rec_lo"], 4, 26)],
    "Record watch",
    [(us["watch_hi"], 6, 62), (us["watch_lo"], 6, 62)],
    # last: what the page is, as a footnote
    [(NOTE, 12, 20)],
], old_slug="on-this-day", css=HERO_CSS,
    colors={**dict(BANDS), "Weather station": "#333333", "Your location": "#2F6FDB", "frame": "#FFFFFF"},
    cross_filter_scope={us["map"]: STATION, station["pins"]: []})

# the charts the redesigns replaced
for name in ["US: anomaly by state, 2015-2025",   # removed from the dashboard by the user (2026-12-30)
             "Today: the station (click one on the map)",   # replaced by "Today at the station" + the pin map
             "US: yearly temperature anomaly with 10-year trend",   # the 1901-1930 trend is the same curve, shifted
             "US: 1901-1930 vs 1991-2020 (°F)",
             "Today: high vs normal by state (°F)", "Today: station", "Today: the station", "Today: temperature now (°F)", "Today: high (°F)",
             "Today: high vs normal (°F)", "Today: beats past years (%)", "Today: last this warm", "Today: precipitation (in)","Right now: temperature (°F)", "Right now: today's high (°F)", "Right now: today's low (°F)",
             "Right now: precipitation today (in)", "Right now: source", "On this day: hottest high (°F)",
             "On this day: coldest low (°F)", "On this day: wettest (in)", "On this day: snowiest (in)",
             "On this day: the 10 hottest years", "On this day: the 10 coldest years", "On this day: the 10 wettest years",
             "On this day: high and low, year by year (°F)", "US: 1930s vs 1991-2020 (°F)"]:
    cid = find("chart", "slice_name", name)
    if cid:
        ok(S.delete(f"{B}/chart/{cid}"))
for name in ["daily_weather_on_this_day", "today_weather", "calendar_days", "today_station_card"]:   # their datasets, unused since
    did = find("dataset", "table_name", name)
    if did:
        ok(S.delete(f"{B}/dataset/{did}"))
print(json.dumps({"datasets": {"search": SEARCH, "location": LOC, "national": NAT, "stations": STN, "today_vs_history": TVS, "today_records": RECS,
                               "today_date_by_year": YRS}, "dashboards": {"us-climate": d1, "weather-by-location": d2, "today": d3},
                  "charts": len(nat) + len(loc) + len(station) + len(us)}))
