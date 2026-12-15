#!/bin/sh
# Create the RustFS policy named after a GitHub login, with the rules of the built-in consoleAdmin.
# usage: RUSTFS_ACCESS_KEY=... RUSTFS_SECRET_KEY=... ./create-console-policy.sh <github-login> [rustfs-endpoint]
set -eu
LOGIN=${1:?usage: $0 <github-login> [rustfs-endpoint]}
EP=${2:-http://rustfs-svc.rustfs.svc:9000}
rc alias set rustfs "$EP" "$RUSTFS_ACCESS_KEY" "$RUSTFS_SECRET_KEY"
rc admin policy create rustfs "$LOGIN" "$(dirname "$0")/policy-github-login.json"
