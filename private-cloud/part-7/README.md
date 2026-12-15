# Private Cloud, Part 7: RustFS, a lakehouse and an AI store

Files from [Part 7 - Mounting a Lakehouse and an AI Store on a new Object store](https://rustfs.pradeepr.cloud/mysite/public/posts/build-a-private-cloud-with-system-on-chips/part-7---mounting-a-lakehouse-and-an-ai-store-on-a-new-object-store.html).

| Folder | What it covers |
|---|---|
| [`gateway/`](gateway/README.md) | publishing RustFS through Envoy Gateway: certificates, listeners, routes |
| [`console-sso/`](console-sso/README.md) | single sign-on for the RustFS console through Dex and GitHub |
| [`website-migration/`](website-migration/README.md) | moving the static website from MinIO to RustFS, with verification |

The scripts use [`rc`](https://github.com/rustfs/cli), RustFS's own command-line client (Apache 2.0; MinIO's `mc` is
archived), and read every credential from environment variables, so no key ever lands in a file or a shell history.
