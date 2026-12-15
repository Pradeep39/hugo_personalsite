#!/bin/sh
# Create the Dex client secret for the RustFS console: a new key in the Secret Dex reads its client secrets from
# (auth/dex-clients) and a copy RustFS can read (rustfs/rustfs-oidc). Generated here, never printed.
set -eu
CLIENT_SECRET=$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 40)
kubectl -n auth patch secret dex-clients --type merge \
  -p "{\"data\":{\"rustfs-console\":\"$(printf %s "$CLIENT_SECRET" | base64 | tr -d '\n')\"}}"
kubectl -n rustfs create secret generic rustfs-oidc --from-literal=client-secret="$CLIENT_SECRET"
unset CLIENT_SECRET
