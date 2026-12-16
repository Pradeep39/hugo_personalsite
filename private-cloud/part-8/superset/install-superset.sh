#!/bin/sh
# Installs Superset with its three secrets read from the cluster, so none of them is written to a file.
set -eu
NS=lakehouse
kubectl -n $NS get secret superset-app >/dev/null 2>&1 || kubectl -n $NS create secret generic superset-app \
  --from-literal=secret-key="$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 48)" \
  --from-literal=admin-password="$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 20)" >/dev/null
get() { kubectl -n $NS get secret "$1" -o jsonpath="{.data.$2}" | base64 -d; }
helm upgrade --install superset superset/superset --version 0.23.1 -n $NS -f superset-values.yaml \
  --set-string database.password="$(get lakehouse-postgres superset)" \
  --set-string extraSecretEnv.SUPERSET_SECRET_KEY="$(get superset-app secret-key)" \
  --set-string init.adminUser.password="$(get superset-app admin-password)" \
  --wait --timeout 15m
