"""Create the Trino database, the Central Park dataset, three charts and a dashboard through Superset's REST API.

Runs inside the Superset pod (kubectl exec -i ... python -), with PW = the admin password prepended on stdin.
Idempotent enough for a re-run: existing objects with the same names are reused.
"""
import json, uuid
import requests

S = requests.Session()
B = "http://localhost:8088/api/v1"
tok = S.post(f"{B}/security/login", json={"username": "admin", "password": PW, "provider": "db", "refresh": True}).json()["access_token"]  # noqa: F821
S.headers["Authorization"] = f"Bearer {tok}"
S.headers["X-CSRFToken"] = S.get(f"{B}/security/csrf_token/").json()["result"]
S.headers["Referer"] = "http://localhost:8088"


def find(kind, col, val):
    q = json.dumps({"filters": [{"col": col, "opr": "eq", "value": val}]})
    r = S.get(f"{B}/{kind}/", params={"q": q}).json()["result"]
    return r[0]["id"] if r else None


def create(kind, col, val, body):
    oid = find(kind, col, val)
    if oid:
        return oid
    r = S.post(f"{B}/{kind}/", json=body)
    r.raise_for_status()
    return r.json()["id"]


db = create("database", "database_name", "Weather Lakehouse", {
    "database_name": "Weather Lakehouse",
    "sqlalchemy_uri": "trino://superset@trino.lakehouse.svc:8080/lake",
    "expose_in_sqllab": True, "allow_run_async": False})
# the Central Park view in the gold layer (the first build's noaa_weather namespace was retired on 2026-12-21)
ds = create("dataset", "table_name", "central_park_daily", {
    "database": db, "schema": "noaa_gold", "table_name": "central_park_daily"})
S.put(f"{B}/dataset/{ds}", json={"main_dttm_col": "obs_date"}).raise_for_status()


def metric(expr, label):
    return {"expressionType": "SQL", "sqlExpression": expr, "label": label}


common = {"datasource": f"{ds}__table", "x_axis": "obs_date", "time_grain_sqla": "P1Y", "adhoc_filters": [], "row_limit": 10000}
charts = [
    ("Central Park: yearly mean daily high and low (°F)", "echarts_timeseries_line",
     {**common, "metrics": [metric("AVG(tmax)", "mean high"), metric("AVG(tmin)", "mean low")]}),
    ("Central Park: precipitation per year (inches)", "echarts_timeseries_bar",
     {**common, "metrics": [metric("SUM(prcp_in)", "precipitation")]}),
    ("Central Park: ten hottest days", "table",
     {"datasource": f"{ds}__table", "query_mode": "raw", "all_columns": ["obs_date", "tmax", "tmin"],
      "order_by_cols": [json.dumps(["tmax", False])], "row_limit": 10, "adhoc_filters": []}),
]
ids = []
for name, viz, params in charts:
    params["viz_type"] = viz
    ids.append(create("chart", "slice_name", name, {
        "slice_name": name, "viz_type": viz, "datasource_id": ds, "datasource_type": "table",
        "params": json.dumps(params)}))

rows = []
pos = {"DASHBOARD_VERSION_KEY": "v2", "ROOT_ID": {"type": "ROOT", "id": "ROOT_ID", "children": ["GRID_ID"]},
                 "GRID_ID": {"type": "GRID", "id": "GRID_ID", "children": rows, "parents": ["ROOT_ID"]}}
for row_charts in ([ids[0]], [ids[1], ids[2]]):
    rid = f"ROW-{uuid.uuid4().hex[:8]}"
    rows.append(rid)
    pos[rid] = {"type": "ROW", "id": rid, "children": [], "parents": ["ROOT_ID", "GRID_ID"], "meta": {"background": "BACKGROUND_TRANSPARENT"}}
    for cid in row_charts:
        k = f"CHART-{uuid.uuid4().hex[:8]}"
        pos[rid]["children"].append(k)
        pos[k] = {"type": "CHART", "id": k, "children": [], "parents": ["ROOT_ID", "GRID_ID", rid],
                  "meta": {"chartId": cid, "width": 12 // len(row_charts), "height": 60}}
dash = create("dashboard", "dashboard_title", "New York Central Park weather since 1869", {
    "dashboard_title": "New York Central Park weather since 1869", "published": True,
    "slug": "central-park-weather", "position_json": json.dumps(pos)})
for cid in ids:
    S.put(f"{B}/chart/{cid}", json={"dashboards": [dash]}).raise_for_status()
for cid in ids:   # render each chart once through the API, to prove the queries run on Trino
    r = S.get(f"{B}/chart/{cid}/data/")
    print("chart", cid, r.status_code, r.json()["result"][0].get("rowcount") if r.ok else r.text[:200])
print(json.dumps({"database": db, "dataset": ds, "charts": ids, "dashboard": dash}))
