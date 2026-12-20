#!/bin/sh
# install.sh [install|ingest|govern]: DataHub for the Part 8 lakehouse, in namespace datahub.
#
#   install  (default) everything below, in order; safe to re-run, each step skips what already exists
#   ingest   re-read the metadata from the Iceberg catalog, Trino and Superset
#   govern   domains, tags and the data product; re-run after the Spark pipeline has run, so its datasets get them too
#
# Needs kubectl and helm pointed at the cluster, and from the earlier steps: PostgreSQL in namespace lakehouse
# (../superset/postgres.yaml), Dex in namespace auth with a "datahub" client (see README.md), Trino and Superset
# (for ingestion), and the Secret lakehouse/lakehouse-s3 (the catalog key). No credential is printed or stored in a file.
set -eu
cd "$(dirname "$0")"
NS=datahub
CHART_VERSION=1.1.16
ADMIN_LOGIN=${ADMIN_LOGIN:-}          # a GitHub login to make DataHub Admin, e.g. ADMIN_LOGIN=octocat ./install.sh
step() { printf '\n== %s\n' "$*"; }
has() { kubectl -n "$1" get secret "$2" >/dev/null 2>&1; }
secret() { LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c "$1"; }

# Run datahub-admin.sh in a short-lived pod next to DataHub's metadata service (GMS) and print its output.
admin() {
  kubectl -n $NS create configmap datahub-admin --from-file=datahub-admin.sh --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  kubectl -n $NS delete pod datahub-admin --ignore-not-found --wait >/dev/null
  cat <<EOF | kubectl apply -f - >/dev/null
apiVersion: v1
kind: Pod
metadata: {name: datahub-admin, namespace: $NS}
spec:
  restartPolicy: Never
  nodeSelector: {kubernetes.io/arch: arm64}
  containers:
  - name: admin
    image: alpine:3.22
    command: [sh, /s/datahub-admin.sh]
    args: ["$1", "${2:-}"]
    env:
    - name: T
      valueFrom: {secretKeyRef: {name: datahub-token, key: token, optional: true}}
    volumeMounts: [{name: s, mountPath: /s}, {name: u, mountPath: /u}]
  volumes:
  - {name: s, configMap: {name: datahub-admin}}
  - {name: u, secret: {secretName: datahub-user-secret}}
EOF
  phase=Pending
  for _ in $(seq 1 60); do
    phase=$(kubectl -n $NS get pod datahub-admin -o jsonpath='{.status.phase}')
    case $phase in Succeeded|Failed) break;; esac
    sleep 5
  done
  kubectl -n $NS logs datahub-admin
  kubectl -n $NS delete pod datahub-admin --wait=false >/dev/null
  [ "$phase" = Succeeded ]
}

install() {
  step "namespace, in the Istio ambient mesh"
  kubectl create namespace $NS --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  kubectl label namespace $NS istio.io/dataplane-mode=ambient --overwrite >/dev/null

  step "OpenSearch 2.19 and Kafka 4 (KRaft), single node each"
  kubectl apply -f 10-opensearch.yaml -f 20-kafka.yaml
  kubectl -n $NS rollout status statefulset/opensearch --timeout=10m
  kubectl -n $NS rollout status statefulset/kafka --timeout=10m

  step "a database in the PostgreSQL that Superset uses"
  if has $NS datahub-postgres; then echo "exists"; else
    ../superset/create-db.sh datahub      # role and database "datahub", password into lakehouse/lakehouse-postgres
    kubectl -n $NS create secret generic datahub-postgres \
      --from-literal=postgres-password="$(kubectl -n lakehouse get secret lakehouse-postgres -o jsonpath='{.data.datahub}' | base64 -d)"
  fi

  step "sign-in through Dex: the datahub client's secret"
  if has $NS datahub-oidc; then echo "exists"; else
    S=$(secret 40)
    kubectl -n auth patch secret dex-clients --type merge -p "{\"data\":{\"datahub\":\"$(printf %s "$S" | base64 | tr -d '\n')\"}}" >/dev/null
    kubectl -n $NS create secret generic datahub-oidc --from-literal=client-secret="$S"
    unset S
    kubectl -n auth rollout restart deploy/dex && kubectl -n auth rollout status deploy/dex --timeout=3m
  fi

  step "DataHub (chart $CHART_VERSION)"
  helm repo add datahub https://helm.datahubproject.io --force-update >/dev/null
  helm upgrade --install datahub datahub/datahub --version $CHART_VERSION -n $NS -f datahub-values.yaml --timeout 20m --wait

  step "an API token for ingestion and the Spark listener (one year), Secret datahub-token in lakehouse and datahub"
  if has $NS datahub-token; then echo "exists"; else
    TOK=$(admin token | tail -1)
    case $TOK in ""|ERR*) echo "token failed"; exit 1;; esac
    for n in lakehouse $NS; do kubectl -n $n create secret generic datahub-token --from-literal=token="$TOK" >/dev/null; done
    unset TOK
    echo "stored"
  fi

  if [ -n "$ADMIN_LOGIN" ]; then
    step "DataHub Admin for $ADMIN_LOGIN"
    admin admin "$ADMIN_LOGIN"
  fi

  ingest
  govern
}

ingest() {
  step "ingestion: the Iceberg catalog, Trino and Superset"
  kubectl -n lakehouse create configmap datahub-recipes --from-file=ingestion/iceberg.yml --from-file=ingestion/trino.yml \
    --from-file=ingestion/superset.yml --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  kubectl -n lakehouse delete job datahub-ingest --ignore-not-found --wait >/dev/null
  kubectl apply -f ingestion/ingest-job.yaml >/dev/null
  kubectl -n lakehouse wait --for=condition=complete job/datahub-ingest --timeout=20m >/dev/null ||
    { kubectl -n lakehouse logs job/datahub-ingest | tail -30; exit 1; }
  kubectl -n lakehouse logs job/datahub-ingest | grep -E '^===|Pipeline finished'
}

govern() {
  step "governance: domain, tags, data product"
  admin govern
}

case ${1:-install} in
  install) install;;
  ingest) ingest;;
  govern) govern;;
  *) echo "usage: $0 [install|ingest|govern]" >&2; exit 2;;
esac
