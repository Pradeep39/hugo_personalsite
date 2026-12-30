"""Superset's Trino connection asks for 1 worker per query (2026-12-30; before: 8). KEDA keeps one worker always
(minReplicaCount 1, ../trino/trino-values.yaml), so a query runs at once; the dashboards' queries are small enough for
one worker. With 8, a query at night waited ~37 s for all 8 to start (Trino's resourceWaitingTime). The 3-minute wait
stays as a ceiling for the case where no worker is up.
Runs inside the Superset pod (PW = admin password prepended)."""
import json

import requests

S = requests.Session()
B = "http://localhost:8088/api/v1"
tok = S.post(f"{B}/security/login", json={"username": "admin", "password": PW, "provider": "db"}).json()["access_token"]  # noqa: F821
S.headers["Authorization"] = f"Bearer {tok}"
S.headers["X-CSRFToken"] = S.get(f"{B}/security/csrf_token/").json()["result"]
S.headers["Referer"] = "http://localhost:8088"

db = S.get(f"{B}/database/", params={"q": json.dumps({"filters": [{"col": "database_name", "opr": "eq", "value": "Weather Lakehouse"}]})}).json()["result"][0]["id"]
extra = json.loads(S.get(f"{B}/database/{db}/connection").json()["result"].get("extra") or "{}")
extra.setdefault("engine_params", {}).setdefault("connect_args", {})["session_properties"] = {
    "required_workers_count": "1",
    "required_workers_max_wait_time": "3m",
}
r = S.put(f"{B}/database/{db}", json={"extra": json.dumps(extra)})
print("update", r.status_code, r.text[:200] if r.status_code >= 300 else "")
print("extra now:", json.loads(S.get(f"{B}/database/{db}/connection").json()["result"]["extra"])["engine_params"])
