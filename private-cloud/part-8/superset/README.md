# Superset: SQL and dashboards on the lakehouse

Apache Superset 6.1.0 (chart 0.23.1) in namespace `lakehouse`, on Trino. Its metadata lives in a small PostgreSQL that
DataHub shares later, with Valkey as its cache. Sign-in is GitHub through Dex, like the other consoles, and three
dashboards are public, read-only, at [dashboards.pradeepr.cloud](https://dashboards.pradeepr.cloud).

```sh
./install.sh              # everything, once
./install.sh dashboards   # rebuild the three climate dashboards, updated in place
./install.sh public       # reset the Public role (after changing a public dashboard's datasets)
```

Every step skips what already exists, so the script is safe to re-run. It prints no credential and writes none to a file.

## What the script does

| Step | What | Files |
|---|---|---|
| 1 | PostgreSQL 17 and Valkey, one pod each; the superuser password into Secret `lakehouse-postgres` | `postgres.yaml`, `valkey.yaml` |
| 2 | A database and role `superset`, its password into a new key of `lakehouse-postgres` | `create-db.sh` |
| 3 | The Dex client's secret: a new key `superset` in Secret `auth/dex-clients` and a copy in `lakehouse/superset-oidc`, then a Dex restart | |
| 4 | The chart, with a secret key and admin password generated into Secret `superset-app` and handed to helm from the cluster | `install-superset.sh`, `superset-values.yaml` |
| 5 | The Trino database *Weather Lakehouse* and the Central Park dashboard; then 1 required worker per query on that connection | `bootstrap-dashboard.py`, `set-required-workers.py` |
| 6 | The climate dashboards on the gold tables: *US climate since 1895*, *Weather by location*, *Today in weather history* | `build-climate-dashboards.py` |
| 7 | The Public role: anonymous visitors may read the three climate dashboards and their datasets, nothing else | `public-role.py` |

Steps 5 and 7 run as Python inside the Superset pod, step 6 inside the Celery worker pod; the scripts that use the REST
API get the admin password on stdin.

## Settings worth knowing

- **Sign-in.** `superset-values.yaml` sets Flask-AppBuilder's OAuth to Dex (the image adds `authlib` at start-up).
  New users get the Gamma role; logins in `SUPERSET_ADMINS` get Admin. The REST API keeps password login for
  `admin`, which DataHub's Superset ingestion uses.
- **Required workers.** Trino runs each of Superset's queries once 1 worker is up, and KEDA always keeps one
  ([`../trino/`](../trino/)); the daytime schedule adds the rest. Until 2026-12-30 it waited for all 8, which cost a
  night-time visitor about 37 s.
- **Web pods on the GPU node, 2 to 4.** The web server is one Python process per pod and was the bottleneck under
  concurrent dashboard loads (8 simultaneous uncached loads: ~52 s with one pod on a Pi). Since 2026-12-30 the web pods
  run on the GPU node's CPUs, admitted by Kueue like Trino's workers (`kueue-superset.yaml`: queue `superset`, flavor
  `4090`, 2 pods nominal, pods 3 and 4 borrowed from the lakehouse cohort), and KEDA scales them on CPU
  (`superset-keda.yaml`, needs metrics-server: `../keda/metrics-server.yaml`). Measured with Trino at 4 workers: 8 simultaneous loads
  ~33 s with 2 pods; 4 pods gave no more, because Trino's coordinator (on a Pi) becomes the limit. The Celery worker
  stays on worker05 next to Postgres; metadata round trips from the GPU node take ~1 ms.

  ```sh
  kubectl apply -f ../keda/metrics-server.yaml -f kueue-superset.yaml
  ./install.sh                     # the chart, with the web pods' Kueue labels
  kubectl apply -f superset-keda.yaml
  ```
- **The public dashboards have two locks**, either enough on its own: the gateway routes only the paths the dashboards
  need ([`../gateway/public-dashboards.yaml`](../gateway/public-dashboards.yaml), chart data rate limited), and the
  Public role can read nothing else. `ALLOW_ADHOC_SUBQUERY` stays off.
- **The Today dashboard's tables** come from the pipeline ([`../pipeline/`](../pipeline/)):
  `noaa_gold.daily_by_calendar_day`, the daily rows partitioned by month and day, and `noaa_gold.today_weather`,
  today's reading per station, from NOAA or else from [Open-Meteo](https://open-meteo.com) every four hours
  (`30-today-weather.yaml`).
- **Weather by location** reads its own gold tables ([`../pipeline/`](../pipeline/)): the charts
  `noaa_gold.station_monthly_cube` (station_monthly with the station columns joined in, partitioned by state), the
  record cards `noaa_gold.station_records`. On the public site, `/weather-by-location` is a page around the dashboard
  with one box for a ZIP code or a city: as you type it asks Superset's chart-data API (as the Public role) for
  matches in `noaa_gold.location_search` (dataset `location_search`, granted in `public-role.py`; Census ZIP codes,
  each with the city covering most of its land, and Census places), and a pick reloads the dashboard with `?zip=` or
  `?place=` (no Apply button; Superset's filter bar is hidden there with `show_filters=false`). The station is that
  ZIP code's nearest station still reporting (`noaa_gold.zip_station`), or the city's, else the visitor's location
  (`?lat=&lon=`, from the page's "Use my location" button or `/locate`), else Central Park; a place outside the
  contiguous US (`noaa_gold.dim_lower48`, the Census outline) gets Central Park too. Signed in to Superset, the ZIP
  filter on the left still works. Today in weather history uses
  the same location default until a station is clicked.
- **Temperature colours.** `superset-values.yaml` adds `blue_yellow_red` (below normal blue, above red, centred on pale
  yellow) because the built-in `red_yellow_blue` paints the lowest value red. *US climate since 1895* sets no
  dashboard-wide colour scheme: Superset hands it to every chart, and the legacy state map then colours states by
  category instead of by value.

## Before you run it

- **Trino** from [`../trino/`](../trino/).
- **Dex's client entry.** Add Superset to Dex's `staticClients`, and the secret to the Dex container's env (the
  script creates the key):

  ```yaml
  staticClients:
    - id: superset
      name: Superset
      secretEnv: DEX_CLIENT_SUPERSET
      redirectURIs: [https://superset.pradeepr.cloud/oauth-authorized/dex]
  # Dex Deployment env:
  #   - name: DEX_CLIENT_SUPERSET
  #     valueFrom: {secretKeyRef: {name: dex-clients, key: superset}}
  ```

- **The routes.** `superset.pradeepr.cloud` (behind the GitHub sign-in) and `dashboards.pradeepr.cloud` (public) are
  listeners on the Envoy Gateway with certificates ([`../gateway/`](../gateway/)).

## By hand

The script's steps one at a time, for example to rebuild only the dashboards from a laptop:

```sh
kubectl -n lakehouse exec -i deploy/superset-worker -c superset -- env SUPERSET_API=http://superset:8088/api/v1 \
  python - < build-climate-dashboards.py
kubectl -n lakehouse exec -i deploy/superset -c superset -- python - < public-role.py
```

The SQL Lab saved queries behind the Part 8 post's coldest and hottest month (February 1934 and 1936, July 1936),
optional, safe to re-run:

```sh
{ printf 'PW = "%s"\n' "$(kubectl -n lakehouse get secret superset-app -o jsonpath='{.data.admin-password}' | base64 -d)"; \
  cat saved-queries-coldest-month.py; } | kubectl -n lakehouse exec -i deploy/superset -c superset -- python -
```

`bootstrap-dashboard.py` is for a fresh install only: once the Public role exists, its lookups by name run as the
anonymous user and a re-run would create duplicate charts. `build-climate-dashboards.py` signs in with an admin
session instead and is safe to re-run.
