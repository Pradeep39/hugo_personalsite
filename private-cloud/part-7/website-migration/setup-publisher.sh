#!/bin/sh
# Create the website bucket on RustFS, a publisher user allowed only on it, and anonymous read-only access.
# usage: RUSTFS_ACCESS_KEY=... RUSTFS_SECRET_KEY=... PUBLISHER_ACCESS_KEY=... PUBLISHER_SECRET_KEY=... \
#        ./setup-publisher.sh [bucket] [rustfs-endpoint]
set -eu
BUCKET=${1:-mysite}
EP=${2:-http://rustfs-svc.rustfs.svc:9000}
POLICY=$(mktemp); trap 'rm -f "$POLICY"' EXIT
sed "s/mysite/$BUCKET/g" "$(dirname "$0")/policy-websites-publisher.json" > "$POLICY"
rc alias set rustfs "$EP" "$RUSTFS_ACCESS_KEY" "$RUSTFS_SECRET_KEY"
rc bucket create "rustfs/$BUCKET"
rc admin policy create rustfs websites-publisher "$POLICY"
rc admin user add rustfs "$PUBLISHER_ACCESS_KEY" "$PUBLISHER_SECRET_KEY"
rc admin policy attach rustfs websites-publisher --user "$PUBLISHER_ACCESS_KEY"
rc bucket anonymous set download "rustfs/$BUCKET"
rc bucket anonymous get "rustfs/$BUCKET"
