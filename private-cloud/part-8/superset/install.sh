#!/bin/sh
# install.sh [install|dashboards|public]: Superset for the Part 8 lakehouse, in namespace lakehouse.
#
#   install     (default) everything below, in order; safe to re-run, each step skips what already exists
#   dashboards  (re)build the three climate dashboards on the gold tables, updated in place
#   public      (re)set the Public role: anonymous visitors may read the Today in weather history dashboard only
#
# Needs kubectl and helm pointed at the cluster, Trino from ../trino/, and Dex in namespace auth with a "superset"
# client (see README.md). No credential is printed or stored in a file.
set -eu
cd "$(dirname "$0")"
NS=lakehouse
step() { printf '\n== %s\n' "$*"; }
has() { kubectl -n "$1" get secret "$2" >/dev/null 2>&1; }
key() { kubectl -n $NS get secret "$1" -o jsonpath="{.data.$2}" | base64 -d; }
secret() { LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c "$1"; }
sp() { kubectl -n $NS exec -i deploy/superset -c superset -- python - 2>&1 | sed '/:INFO:/d;/:WARNING:/d'; }
# a REST API script that signs in as admin with the password: PW is prepended on stdin, never on a command line
with_pw() { { printf 'PW = "%s"\n' "$(key superset-app admin-password)"; cat "$1"; } | sp; }

install() {
  step "PostgreSQL 17 (Superset's metadata; DataHub's too, later) and Valkey (cache, Celery broker)"
  has $NS lakehouse-postgres || kubectl -n $NS create secret generic lakehouse-postgres --from-literal=postgres="$(secret 32)"
  kubectl apply -f postgres.yaml -f valkey.yaml
  kubectl -n $NS rollout status statefulset/postgres --timeout=5m
  kubectl -n $NS rollout status deploy/valkey --timeout=5m

  step "a database superset"
  if [ -n "$(kubectl -n $NS get secret lakehouse-postgres -o jsonpath='{.data.superset}')" ]; then echo "exists"; else
    ./create-db.sh superset
  fi

  step "sign-in through Dex: the superset client's secret"
  if has $NS superset-oidc; then echo "exists"; else
    S=$(secret 40)
    kubectl -n auth patch secret dex-clients --type merge -p "{\"data\":{\"superset\":\"$(printf %s "$S" | base64 | tr -d '\n')\"}}" >/dev/null
    kubectl -n $NS create secret generic superset-oidc --from-literal=client-secret="$S"
    unset S
    kubectl -n auth rollout restart deploy/dex && kubectl -n auth rollout status deploy/dex --timeout=3m
  fi

  step "Superset (chart 0.23.1), its secret key and admin password generated into Secret superset-app"
  helm repo add superset https://apache.github.io/superset --force-update >/dev/null
  ./install-superset.sh

  step "the Trino database, with 8 required workers per query, and the Central Park dashboard"
  n=$(printf '%s\n' 'from superset.app import create_app' 'app = create_app()' 'with app.app_context():' \
        '    from superset import db' '    from superset.models.core import Database' \
        '    print("found", db.session.query(Database).filter_by(database_name="Weather Lakehouse").count())' | sp |
      sed -n 's/^found //p')
  # once the Public role exists, a re-run would look up charts as the anonymous user and create duplicates
  if [ "$n" = 1 ]; then echo "exists"; else with_pw bootstrap-dashboard.py; fi
  with_pw set-required-workers.py

  dashboards
  public
}

dashboards() {
  step "dashboards: US climate since 1895, Weather by location, Today in weather history"
  # from the worker pod: the script loads a whole Superset app to sign in, and one beside the web server's own
  # once ran the web pod out of memory
  kubectl -n $NS exec -i deploy/superset-worker -c superset -- env SUPERSET_API=http://superset:8088/api/v1 python - \
    < build-climate-dashboards.py 2>&1 | sed '/:INFO:/d;/:WARNING:/d'
}

public() {
  step "the Public role: the Today in weather history dashboard, read-only"
  sp < public-role.py
}

case ${1:-install} in
  install) install;;
  dashboards) dashboards;;
  public) public;;
  *) echo "usage: $0 [install|dashboards|public]" >&2; exit 2;;
esac
