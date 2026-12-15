#!/bin/sh
# Copy a website bucket from MinIO to RustFS with rc, then check it three ways: object counts and sizes, rc diff,
# and every object's bytes and content type fetched anonymously from both stores (compare-objects.py).
# usage: MINIO_ENDPOINT=... MINIO_ACCESS_KEY=... MINIO_SECRET_KEY=... \
#        RUSTFS_ENDPOINT=... RUSTFS_ACCESS_KEY=... RUSTFS_SECRET_KEY=... ./copy-and-verify.sh [bucket]
set -eu
BUCKET=${1:-mysite}
rc alias set minio "$MINIO_ENDPOINT" "$MINIO_ACCESS_KEY" "$MINIO_SECRET_KEY"
rc alias set rustfs "$RUSTFS_ENDPOINT" "$RUSTFS_ACCESS_KEY" "$RUSTFS_SECRET_KEY"
rc mirror --overwrite "minio/$BUCKET" "rustfs/$BUCKET"
rc du "minio/$BUCKET"
rc du "rustfs/$BUCKET"
rc diff -r "minio/$BUCKET" "rustfs/$BUCKET"      # -r matters: without it rc diff compares nothing
python3 "$(dirname "$0")/compare-objects.py" "$BUCKET"
