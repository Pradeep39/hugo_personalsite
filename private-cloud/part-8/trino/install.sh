#!/bin/sh
# install.sh [install|views|check]: Trino on the lakehouse's Iceberg catalog, scaled by KEDA, admitted by Kueue.
#
#   install  (default) everything below, in order; safe to re-run (helm upgrade --install, kubectl apply)
#   views    (re)create the gold view noaa_gold.central_park_daily
#   check    Part 3's five questions about Central Park (10 to 30 seconds; at night the first query starts workers)
#
# Needs kubectl and helm pointed at the cluster, Kueue (Part 5), and from Part 7: namespace lakehouse with the Secret
# lakehouse-s3 (the catalog key) and the pipeline's silver table (for the view). Nothing here prints a credential.
set -eu
cd "$(dirname "$0")"
NS=lakehouse
step() { printf '\n== %s\n' "$*"; }
trino() { kubectl -n $NS exec -i deploy/trino-coordinator -- trino "$@"; }

install() {
  step "Kueue: cohort lakehouse, ClusterQueues trino (interactive) and lakehouse (batch), LocalQueue trino"
  kubectl apply -f ../kueue/kueue-cohort.yaml

  step "KEDA 2.21.2 (namespace keda)"
  helm repo add kedacore https://kedacore.github.io/charts --force-update >/dev/null
  helm upgrade --install keda kedacore/keda --version 2.21.2 -n keda --create-namespace -f ../keda/keda-values.yaml --wait

  step "KEDA's user name for Trino's /metrics (TriggerAuthentication trino-metrics)"
  kubectl apply -f keda-trigger-auth.yaml

  step "Trino 484 (chart 1.45.0): catalog lake, coordinator always up, workers 0..8 by KEDA"
  helm repo add trino https://trinodb.github.io/charts --force-update >/dev/null
  helm upgrade --install trino trino/trino --version 1.45.0 -n $NS -f trino-values.yaml --wait --timeout 15m
  kubectl -n $NS rollout status deploy/trino-coordinator --timeout=10m

  views
  check
}

views() {
  step "the gold view noaa_gold.central_park_daily"
  trino < 10-view-central-park.sql
}

check() {
  step "Part 3's five questions"
  trino --output-format TSV < 20-extremes.sql
}

case ${1:-install} in
  install) install;;
  views) views;;
  check) check;;
  *) echo "usage: $0 [install|views|check]" >&2; exit 2;;
esac
