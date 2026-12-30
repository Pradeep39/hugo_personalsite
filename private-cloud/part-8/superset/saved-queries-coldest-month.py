"""SQL Lab saved queries: which month was the coldest, and the hottest? (2026-12-22, checking the Part 8 post's February 1934 claim)

Runs inside the Superset pod with PW = the admin password prepended on stdin, like set-required-workers.py:
  { printf 'PW = "%s"\n' "$(kubectl -n lakehouse get secret superset-app -o jsonpath='{.data.admin-password}' | base64 -d)"; \
    cat saved-queries-coldest-month.py; } | kubectl -n lakehouse exec -i deploy/superset -c superset -- python -
Idempotent: a saved query with the same label is updated in place.
"""
import json
import requests

S = requests.Session()
B = "http://localhost:8088/api/v1"
tok = S.post(f"{B}/security/login", json={"username": "admin", "password": PW, "provider": "db"}).json()["access_token"]  # noqa: F821
S.headers["Authorization"] = f"Bearer {tok}"
S.headers["X-CSRFToken"] = S.get(f"{B}/security/csrf_token/").json()["result"]
S.headers["Referer"] = "http://localhost:8088"
q = lambda f: {"q": json.dumps({"filters": f})}
db = S.get(f"{B}/database/", params=q([{"col": "database_name", "opr": "eq", "value": "Weather Lakehouse"}])).json()["result"][0]["id"]

NOTE = ("Months with 25 or more days of data. 'anom' is the mean temperature against the 1991-2020 normal for that "
        "month (station_monthly.tavg_anomaly_f), which does not depend on which stations were reporting; the absolute "
        "means do, since the network grew from about 300 to over 1,100 contiguous-US stations.")
CONTIG = "s.state NOT IN ('AK', 'HI') AND m.temp_days >= 25"
QUERIES = [
    ("Coldest month 1: New York Central Park",
     "Central Park's coldest months by mean temperature, with how far each ran below normal. February 1934 leads both.",
     """SELECT year, month, round(tavg_f, 1) AS tavg_f, round(tavg_anomaly_f, 1) AS anom_f
FROM station_monthly
WHERE station_id = 'USW00094728'   -- NY City Central Park
  AND temp_days >= 25
ORDER BY tavg_f
LIMIT 10"""),
    ("Coldest month 2: contiguous US, coldest mean temperature",
     "Average over the HCN stations reporting that month. January 1977 and 1979 lead.",
     f"""SELECT m.year, m.month, round(avg(m.tavg_f), 2) AS tavg_f, round(avg(m.tavg_anomaly_f), 2) AS anom_f,
       count(*) AS stations
FROM station_monthly m JOIN dim_station s USING (station_id)
WHERE {CONTIG}
GROUP BY m.year, m.month
HAVING count(*) >= 300
ORDER BY avg(m.tavg_f)
LIMIT 10"""),
    ("Coldest month 3: contiguous US, furthest below normal",
     "The same, ranked by departure from the 1991-2020 normal. February 1936 leads.",
     f"""SELECT m.year, m.month, round(avg(m.tavg_f), 2) AS tavg_f, round(avg(m.tavg_anomaly_f), 2) AS anom_f,
       count(*) AS stations
FROM station_monthly m JOIN dim_station s USING (station_id)
WHERE {CONTIG}
GROUP BY m.year, m.month
HAVING count(*) >= 300
ORDER BY avg(m.tavg_anomaly_f)
LIMIT 10"""),
    ("Coldest month 4: each state's month furthest below normal",
     "For every contiguous state, its month furthest below normal, then how many states share each month.",
     f"""WITH sm AS (
  SELECT s.state, m.year, m.month, avg(m.tavg_anomaly_f) AS anom_f
  FROM station_monthly m JOIN dim_station s USING (station_id)
  WHERE {CONTIG}
  GROUP BY s.state, m.year, m.month
  HAVING count(*) >= 2),
r AS (SELECT *, row_number() OVER (PARTITION BY state ORDER BY anom_f) AS rk FROM sm)
SELECT year, month, count(*) AS states, array_join(array_agg(state ORDER BY state), ' ') AS which
FROM r WHERE rk = 1
GROUP BY year, month
ORDER BY states DESC, year"""),
    ("Coldest month 5: each state's coldest mean temperature",
     "For every contiguous state, its coldest month by mean temperature, then how many states share each month.",
     f"""WITH sm AS (
  SELECT s.state, m.year, m.month, avg(m.tavg_f) AS tavg_f
  FROM station_monthly m JOIN dim_station s USING (station_id)
  WHERE {CONTIG}
  GROUP BY s.state, m.year, m.month
  HAVING count(*) >= 2),
r AS (SELECT *, row_number() OVER (PARTITION BY state ORDER BY tavg_f) AS rk FROM sm)
SELECT year, month, count(*) AS states, array_join(array_agg(state ORDER BY state), ' ') AS which
FROM r WHERE rk = 1
GROUP BY year, month
ORDER BY states DESC, year"""),
    ("Hottest month: contiguous US, hottest mean temperature",
     "July 1901 leads, with July 1936 close behind; both ran about 3.3 F above the July normal.",
     f"""SELECT m.year, m.month, round(avg(m.tavg_f), 2) AS tavg_f, round(avg(m.tavg_anomaly_f), 2) AS anom_f,
       count(*) AS stations
FROM station_monthly m JOIN dim_station s USING (station_id)
WHERE {CONTIG}
GROUP BY m.year, m.month
HAVING count(*) >= 300
ORDER BY avg(m.tavg_f) DESC
LIMIT 10"""),
]
for label, desc, sql in QUERIES:
    body = {"db_id": db, "schema": "noaa_gold", "label": label, "description": f"{desc} {NOTE}", "sql": sql}
    found = S.get(f"{B}/saved_query/", params=q([{"col": "label", "opr": "eq", "value": label}])).json().get("result", [])
    r = S.put(f"{B}/saved_query/{found[0]['id']}", json=body) if found else S.post(f"{B}/saved_query/", json=body)
    print(r.status_code, "updated" if found else "created", label, r.json().get("id", ""))
