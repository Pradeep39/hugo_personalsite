"""Today's weather for every HCN station, into noaa_gold.today_weather (hourly).

The warehouse first: if NOAA has already published today's values for a station (they usually arrive a day or two
later), they are used as they are. Otherwise the live values come from Open-Meteo (https://open-meteo.com, free,
no key): the current temperature, today's high and low, and precipitation so far, in the station's own time zone.
Each row says where it came from. The table is replaced on every run, so it always holds one row per station.
"""
import datetime as dt
import os
from zoneinfo import ZoneInfo

import hashlib
import time

import pyarrow as pa
import requests
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.credentials import Credentials
from pyiceberg.catalog.rest import RestCatalog
from pyiceberg.expressions import And, EqualTo
from requests.adapters import HTTPAdapter

S3 = "http://rustfs-svc.rustfs.svc:9000"


class RustfsSigV4(HTTPAdapter):
    """RustFS's catalog wants x-amz-content-sha256 on every signed request, which PyIceberg's SigV4 leaves out;
    the same adapter RustFS's own PyIceberg smoke test mounts (scripts/table-catalog/pyiceberg_smoke.py)."""
    creds = Credentials(os.environ["AWS_ACCESS_KEY_ID"], os.environ["AWS_SECRET_ACCESS_KEY"])

    def add_headers(self, request, **kwargs):
        body = request.body or b""
        body = body.encode() if isinstance(body, str) else body
        request.headers["x-amz-content-sha256"] = hashlib.sha256(body).hexdigest()
        request.headers.pop("connection", None)
        aws = AWSRequest(method=request.method, url=request.url, data=body, headers=dict(request.headers))
        SigV4Auth(self.creds, "s3", "us-east-1").add_auth(aws)
        request.headers.update(aws.headers)


class RustfsRestCatalog(RestCatalog):
    def _init_sigv4(self, session):
        session.mount(self.uri, RustfsSigV4())


lake = RustfsRestCatalog("lake", **{
    "uri": f"{S3}/iceberg", "warehouse": "lakehouse",
    "rest.sigv4-enabled": "true", "rest.signing-name": "s3", "rest.signing-region": "us-east-1",
    "s3.endpoint": S3, "s3.region": "us-east-1",
    "s3.access-key-id": os.environ["AWS_ACCESS_KEY_ID"], "s3.secret-access-key": os.environ["AWS_SECRET_ACCESS_KEY"],
})
TABLE = "noaa_gold.today_weather"
today = dt.datetime.now(ZoneInfo("America/Chicago")).date()

stations = lake.load_table("noaa_gold.dim_station").scan(
    selected_fields=("station_id", "name", "state", "latitude", "longitude")).to_arrow().to_pylist()

# 1. the warehouse: NOAA's own values for today, where they exist already
noaa = {r["station_id"]: r for r in lake.load_table("noaa_gold.daily_by_calendar_day").scan(
    row_filter=And(EqualTo("month", today.month), EqualTo("day", today.day), EqualTo("year", today.year)),
    selected_fields=("station_id", "tmax_f", "tmin_f", "prcp_in")).to_arrow().to_pylist()}

# 2. Open-Meteo for the rest. Its free tier counts every location as a call (600 a minute, 10,000 a day), so: batches
#    of 100, 15 s apart, a back-off on 429, and the CronJob runs every 4 hours (about 7,300 calls a day).
need = [s for s in stations if s["station_id"] not in noaa]
live = {}


def get(params, tries=5):
    for t in range(tries):
        r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=60, params=params)
        if r.status_code != 429:
            r.raise_for_status()
            return r.json()
        time.sleep(30 * (t + 1))
    r.raise_for_status()


for i in range(0, len(need), 100):
    if i:
        time.sleep(15)
    batch = need[i:i + 100]
    out = get({
        "latitude": ",".join(str(s["latitude"]) for s in batch), "longitude": ",".join(str(s["longitude"]) for s in batch),
        "current": "temperature_2m,precipitation", "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum",
        "temperature_unit": "fahrenheit", "precipitation_unit": "inch", "timezone": "auto", "forecast_days": 1})
    for s, w in zip(batch, out if isinstance(out, list) else [out]):
        live[s["station_id"]] = w

now = dt.datetime.now(dt.timezone.utc)
rows = []
for s in stations:
    base = {"station_id": s["station_id"], "name": s["name"], "state": s["state"],
            "station_label": f'{s["state"]} - {s["name"]}', "fetched_at": now}
    if s["station_id"] in noaa:
        n = noaa[s["station_id"]]
        rows.append({**base, "obs_date": today, "as_of": None, "temp_now_f": None, "today_high_f": n["tmax_f"],
                     "today_low_f": n["tmin_f"], "precip_today_in": n["prcp_in"], "source": "NOAA GHCN-Daily (warehouse)"})
    elif s["station_id"] in live:
        w = live[s["station_id"]]
        rows.append({**base, "obs_date": dt.date.fromisoformat(w["daily"]["time"][0]),
                     "as_of": dt.datetime.fromisoformat(w["current"]["time"]), "temp_now_f": w["current"]["temperature_2m"],
                     "today_high_f": w["daily"]["temperature_2m_max"][0], "today_low_f": w["daily"]["temperature_2m_min"][0],
                     "precip_today_in": w["daily"]["precipitation_sum"][0], "source": "Open-Meteo (live)"})

schema = pa.schema([("station_id", pa.string()), ("name", pa.string()), ("state", pa.string()), ("station_label", pa.string()),
                    ("obs_date", pa.date32()), ("as_of", pa.timestamp("us")), ("temp_now_f", pa.float64()),
                    ("today_high_f", pa.float64()), ("today_low_f", pa.float64()), ("precip_today_in", pa.float64()),
                    ("source", pa.string()), ("fetched_at", pa.timestamp("us", tz="UTC"))])
data = pa.Table.from_pylist(rows, schema=schema)
if not lake.table_exists(TABLE):
    lake.create_table(TABLE, schema=schema)
tbl = lake.load_table(TABLE)
# RustFS's catalog refuses an overwrite of a table that has no snapshot yet: append the first time, overwrite after
(tbl.append if tbl.current_snapshot() is None else tbl.overwrite)(data)
print(f"{TABLE}: {len(rows)} stations for {today} "
      f"({sum(1 for r in rows if r['source'].startswith('NOAA'))} from the warehouse, {len(live)} from Open-Meteo)")
