#!/bin/sh
# create-db.sh <name>: a database and owner role <name>, password generated into Secret lakehouse-postgres key <name>.
set -eu
N=$1; NS=lakehouse
PW=$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 32)
kubectl -n $NS patch secret lakehouse-postgres --type merge -p "{\"data\":{\"$N\":\"$(printf %s "$PW" | base64)\"}}" >/dev/null
printf "CREATE ROLE %s LOGIN PASSWORD '%s'; CREATE DATABASE %s OWNER %s;\n" "$N" "$PW" "$N" "$N" |
  kubectl -n $NS exec -i postgres-0 -- psql -q -U postgres -v ON_ERROR_STOP=1
echo "database $N ready"
