# Superset: SQL and dashboards on the lakehouse

Apache Superset 6.1.0 (chart 0.23.1) in namespace `lakehouse`, on Trino. Its metadata lives in a small PostgreSQL that
DataHub shares later, with Valkey as its cache. Sign-in is GitHub through Dex, like the other consoles, and one
dashboard is public, read-only, at [dashboards.pradeepr.cloud/today](https://dashboards.pradeepr.cloud/today).

```sh
./install.sh              # everything, once
./install.sh dashboards   # rebuild the three climate dashboards, updated in place
./install.sh public       # reset the Public role (after changing the Today dashboard's datasets)
```

Every step skips what already exists, so the script is safe to re-run. It prints no credential and writes none to a file.

## What the script does

| Step | What | Files |
|---|---|---|
| 1 | PostgreSQL 17 and Valkey, one pod each; the superuser password into Secret `lakehouse-postgres` | `postgres.yaml`, `valkey.yaml` |
| 2 | A database and role `superset`, its password into a new key of `lakehouse-postgres` | `create-db.sh` |
| 3 | The Dex client's secret: a new key `superset` in Secret `auth/dex-clients` and a copy in `lakehouse/superset-oidc`, then a Dex restart | |
| 4 | The chart, with a secret key and admin password generated into Secret `superset-app` and handed to helm from the cluster | `install-superset.sh`, `superset-values.yaml` |
| 5 | The Trino database *Weather Lakehouse* and the Central Park dashboard; then 8 required workers per query on that connection | `bootstrap-dashboard.py`, `set-required-workers.py` |
| 6 | The climate dashboards on the gold tables: *US climate since 1895*, *Weather by location*, *Today in weather history* | `build-climate-dashboards.py` |
| 7 | The Public role: anonymous visitors may read the Today dashboard and its four datasets, nothing else | `public-role.py` |

Steps 5 and 7 run as Python inside the Superset pod, step 6 inside the Celery worker pod; the scripts that use the REST
API get the admin password on stdin.

## Settings worth knowing

- **Sign-in.** `superset-values.yaml` sets Flask-AppBuilder's OAuth to Dex (the image adds `authlib` at start-up).
  New users get the Gamma role; logins in `SUPERSET_ADMINS` get Admin. The REST API keeps password login for
  `admin`, which DataHub's Superset ingestion uses.
- **Required workers.** Trino holds each of Superset's queries until all 8 workers are up (or 3 minutes pass), and
  that wait is what tells KEDA to start all 8 at once rather than one at a time
  ([`../trino/`](../trino/)).
- **The public dashboard has two locks**, either enough on its own: the gateway routes only the paths the dashboard
  needs ([`../gateway/public-dashboards.yaml`](../gateway/public-dashboards.yaml), chart data rate limited), and the
  Public role can read nothing else. `ALLOW_ADHOC_SUBQUERY` stays off.
- **The Today dashboard's tables** come from the pipeline ([`../pipeline/`](../pipeline/)):
  `noaa_gold.daily_by_calendar_day`, the daily rows partitioned by month and day, and `noaa_gold.today_weather`,
  today's reading per station, from NOAA or else from [Open-Meteo](https://open-meteo.com) every four hours
  (`30-today-weather.yaml`).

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

`bootstrap-dashboard.py` is for a fresh install only: once the Public role exists, its lookups by name run as the
anonymous user and a re-run would create duplicate charts. `build-climate-dashboards.py` signs in with an admin
session instead and is safe to re-run.
