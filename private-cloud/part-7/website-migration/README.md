# Moving a static website from MinIO to RustFS

From [Private Cloud, Part 7](https://rustfs.pradeepr.cloud/mysite/public/posts/build-a-private-cloud-with-system-on-chips/part-7---mounting-a-lakehouse-and-an-ai-store-on-a-new-object-store.html): a Hugo site published into a bucket and served straight out of it, moved from
MinIO to RustFS with MinIO left untouched as the fallback.

| File | What it is |
|---|---|
| `policy-websites-publisher.json` | the publisher's policy: everything on the website bucket, nothing else |
| `setup-publisher.sh` | bucket, publisher user, policy and anonymous read-only access, with `rc` |
| `copy-and-verify.sh` | `rc mirror` from MinIO, then `rc du`, `rc diff -r` and `compare-objects.py` |
| `compare-objects.py` | fetches every object anonymously from both stores and compares SHA-256 and Content-Type |
| `website-routes.yaml` | the website route on RustFS, the ReferenceGrant, the redirect and the home-page rule |

This website is a Hugo site published into a bucket and served straight out of it. Moving it takes four steps, with MinIO left untouched as the fallback until the end.

First, the site manager that publishes the site gets its own RustFS access key, allowed only on the website's bucket:

```
{
  "Version": "2012-10-17",
  "Statement": [
    {"Effect": "Allow", "Action": ["s3:*"], "Resource": ["arn:aws:s3:::mysite"]},
    {"Effect": "Allow", "Action": ["s3:*"], "Resource": ["arn:aws:s3:::mysite/*"]}
  ]
}
```

```
$ rc bucket create rustfs/mysite
$ rc admin policy create rustfs websites-publisher policy-websites-publisher.json
$ rc admin user add rustfs "$PUBLISHER_ACCESS_KEY" "$PUBLISHER_SECRET_KEY"
$ rc admin policy attach rustfs websites-publisher --user "$PUBLISHER_ACCESS_KEY"
$ rc bucket anonymous set download rustfs/mysite
Set anonymous permission for 'rustfs/mysite' to 'download'
```

`rc bucket anonymous set download` gives visitors the same read-only access they have today: anyone can fetch a page, nobody can list or change the bucket.

Next, the copy. `rc` reads MinIO through its plain S3 API, so a second alias is all it needs; only `rc admin` is RustFS-specific, and copying needs no admin calls:

```
$ rc alias set minio http://minio.myminio.svc "$MINIO_ACCESS_KEY" "$MINIO_SECRET_KEY"
$ rc mirror --overwrite minio/mysite rustfs/mysite
$ rc du minio/mysite
Total: 363.93 MiB, 1044 object(s), - version(s), - delete marker(s)
$ rc du rustfs/mysite
Total: 363.93 MiB, 1044 object(s), - version(s), - delete marker(s)
$ rc diff -r minio/mysite rustfs/mysite
Summary: 1044 same, 0 different, 0 only in first, 0 only in second
```

`rc diff` needs `-r` to compare every object; without it, it stops at the top of the bucket and reports nothing. To be sure the bytes agree too, a small script fetched all 1,044 objects anonymously from both stores, the way a visitor would, and compared their SHA-256 checksums and content types: every one matched, so pages are still served as pages and videos as videos.

Then the switch itself happens at the gateway. The website's route keeps its hostname and moves its backend to RustFS, which lives in another namespace and so needs a ReferenceGrant:

```
  - matches:
    - path:
        type: PathPrefix
        value: /
    backendRefs:
    - name: rustfs-svc
      namespace: rustfs
      port: 9000
---
apiVersion: gateway.networking.k8s.io/v1beta1
kind: ReferenceGrant
metadata:
  name: allow-myminio-routes-rustfs
  namespace: rustfs
spec:
  from:
  - {group: gateway.networking.k8s.io, kind: HTTPRoute, namespace: myminio}
  to:
  - {group: "", kind: Service, name: rustfs-svc}
```

The bare `pradeepr.cloud` now sends visitors to the new hostname, and `rustfs.pradeepr.cloud` answers a browser asking for `/` with the home page, while S3 clients asking for `/` reach RustFS untouched:

```
      requestRedirect:
        scheme: https
        hostname: rustfs.pradeepr.cloud
        path:
          type: ReplaceFullPath
          replaceFullPath: /mysite/public/index.html
        statusCode: 301
```

```
$ kubectl apply -f rustfs-routes.yaml -f website-routes.yaml -f redirects.yaml
```

`minio.pradeepr.cloud` stays as a hostname too, now served from RustFS, so every link that already points at it, such as the video links in the published notebooks, keeps working. Envoy's access log confirms where the requests go: in the minute after the switch, every page and video request for the website was answered by one of the RustFS servers, and none by MinIO.

Finally, publishing. The site manager publishes with `rc mirror` too: its code gained an `rc` deploy type next to the
existing `mc` one, and it needs the new alias (rc reads `RC_HOST_<alias>`, as mc reads `MC_HOST_<alias>`) and the new
target and base URL:

```
RC_HOST_rustfs=http://<publisher access key>:<publisher secret key>@rustfs-svc.rustfs.svc:9000
"build":  {"baseURL": "https://rustfs.pradeepr.cloud/mysite/public/"},
"deploy": {"type": "rc", "target": "rustfs/mysite/public"}
```

```
rc mirror --overwrite --no-color --no-progress <build directory>/ rustfs/mysite/public/
```

A dry-run publish listed the files it would upload, and a test upload of one file of each kind from the built site
(HTML, CSS, JavaScript, XML, JSON, PNG, JPEG, SVG, MP4, GIF, WOFF2) got the same content types as the live copies.

The next publish goes to RustFS, with canonical links, the sitemap and the RSS feed pointing at the new hostname. If anything ever goes wrong, the way back is one line: the route's backend returns to `minio`, whose copy of the site is still there.
