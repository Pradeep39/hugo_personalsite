"""The "Public" role for anonymous visitors of dashboards.pradeepr.cloud: read the public dashboards (Today in weather
history, Weather by location, US climate since 1895), nothing else.

Sets the role's permissions to exactly this list (anything else on it is removed), so it can be re-run at any time:
  kubectl -n lakehouse exec -i deploy/superset -c superset -- python - < public-role.py

Read-only views a dashboard viewer needs, plus data access to these dashboards' datasets only. No SQL Lab, no
Explore, no writes except the dashboard's own filter state (where the browser keeps the visitor's State and Station
choice). Superset's dashboard list is filtered by data access, so the other dashboards (Central Park) stay invisible.
"""
from superset.app import create_app

DASHBOARDS = ["today", "weather-by-location", "us-climate"]
# Datasets the public pages read without a dashboard: the ZIP-or-city search of dashboards.pradeepr.cloud/
# weather-by-location (build-climate-dashboards.py). (2026-12-30)
EXTRA_DATASETS = ["location_search"]
VIEWS = [
    ("can_dashboard", "Superset"),            # the dashboard page
    ("can_read", "Dashboard"),                # /api/v1/dashboard/<slug>, its charts and datasets
    ("can_read", "Chart"),
    ("can_explore_json", "Superset"),         # legacy chart types such as the country map
    ("can_read", "DashboardFilterStateRestApi"),
    ("can_write", "DashboardFilterStateRestApi"),
    ("can_time_range", "Api"),
    ("can_read", "AvailableDomains"),
    ("can_read", "SecurityRestApi"),          # the CSRF token the page asks for before a POST
]

app = create_app()
with app.app_context():
    import json

    from superset import db, security_manager as sm
    from superset.connectors.sqla.models import SqlaTable
    from superset.models.dashboard import Dashboard

    role = sm.find_role("Public") or sm.add_role("Public")
    pvs = []
    for perm, view in VIEWS:
        pv = sm.find_permission_view_menu(perm, view)
        if pv is None:
            raise SystemExit(f"no permission {perm} on {view} in this Superset version")
        pvs.append(pv)
    datasets = set()
    for slug in DASHBOARDS:
        dash = db.session.query(Dashboard).filter_by(slug=slug).one()
        datasets |= {s.datasource for s in dash.slices}                   # the charts' datasets
        for f in json.loads(dash.json_metadata or "{}").get("native_filter_configuration", []):
            for t in f.get("targets", []):                                # and the filters' (stations)
                if t.get("datasetId"):
                    datasets.add(db.session.get(SqlaTable, t["datasetId"]))
    for name in EXTRA_DATASETS:                                           # on no dashboard
        datasets.add(db.session.query(SqlaTable).filter_by(table_name=name).one())
    for ds in sorted(datasets, key=lambda d: d.id):
        pv = sm.add_permission_view_menu("datasource_access", ds.perm)
        pvs.append(pv)
        print("data access:", ds.perm)
    role.permissions = pvs
    db.session.commit()
    print(f"Public: {len(pvs)} permissions")
