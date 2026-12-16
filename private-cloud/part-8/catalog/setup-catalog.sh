#!/bin/sh
# Turn the RustFS bucket "lakehouse" into an Iceberg warehouse and create the Spark/Trino access key.
# Needs rc (github.com/rustfs/cli) and, in the environment:
#   RUSTFS_URL                                   e.g. http://rustfs-svc.rustfs.svc:9000
#   RUSTFS_ACCESS_KEY, RUSTFS_SECRET_KEY         the root credentials (Secret rustfs/rustfs-credentials)
#   AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY     the new lakehouse key (Secret lakehouse/lakehouse-s3)
set -eu
rc alias set rustfs "$RUSTFS_URL" "$RUSTFS_ACCESS_KEY" "$RUSTFS_SECRET_KEY" >/dev/null
rc bucket create rustfs/noaa-raw || true
rc bucket create rustfs/lakehouse || true
rc admin table warehouse enable rustfs/lakehouse
rc admin policy create rustfs lakehouse-rw "$(dirname "$0")/policy-lakehouse.json"
rc admin user add rustfs "$AWS_ACCESS_KEY_ID" "$AWS_SECRET_ACCESS_KEY" >/dev/null
rc admin policy attach rustfs lakehouse-rw --user "$AWS_ACCESS_KEY_ID"
# as the new key: the catalog answers, and the namespace for the weather tables
rc alias set lake "$RUSTFS_URL" "$AWS_ACCESS_KEY_ID" "$AWS_SECRET_ACCESS_KEY" >/dev/null
rc table config lake/lakehouse
rc table namespace create lake/lakehouse/noaa_weather || true
