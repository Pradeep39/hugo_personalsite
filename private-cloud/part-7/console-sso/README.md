# Single sign-on for the RustFS console

From [Private Cloud, Part 7](https://rustfs.pradeepr.cloud/mysite/public/posts/build-a-private-cloud-with-system-on-chips/part-7---mounting-a-lakehouse-and-an-ai-store-on-a-new-object-store.html): the RustFS console signs in with the same GitHub identity as the rest of the
private cloud, through Dex, so there is no second login form.

| File | What it is |
|---|---|
| `create-oidc-client-secret.sh` | generates the Dex client secret into `auth/dex-clients` and `rustfs/rustfs-oidc`, never printed |
| `dex-client.yaml` | the two additions to Dex: the `rustfs-console` client and its secret environment variable |
| `rustfs-oidc-values.yaml` | the RustFS Helm values for OpenID Connect |
| `policy-github-login.json` | the console policy (the rules of the built-in `consoleAdmin`), created under your GitHub login |
| `create-console-policy.sh` | creates that policy with `rc`: `./create-console-policy.sh <github-login>` |
| `console-gateway.yaml` | the console route (bare hostname starts the sign-in), the GitHub sign-in policy, sticky sessions |

The gateway already asks for a GitHub sign-in before the console loads. The MinIO console then shows a login form of its own, so signing in happens twice. RustFS can sign in through any OpenID Connect provider, so the console can use the same GitHub identity through Dex, with no second form.

First, Dex gets a client for the console. Its secret is generated on the spot, stored as a new key in the Secret Dex already reads its client secrets from, and copied into a Secret RustFS can read:

```
$ CLIENT_SECRET=$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 40)
$ kubectl -n auth patch secret dex-clients --type merge \
    -p "{\"data\":{\"rustfs-console\":\"$(printf %s "$CLIENT_SECRET" | base64)\"}}"
$ kubectl -n rustfs create secret generic rustfs-oidc --from-literal=client-secret="$CLIENT_SECRET"
$ unset CLIENT_SECRET
```

In Dex's configuration, the client may only send people back to the console's callback:

```
staticClients:
  - id: rustfs-console
    name: RustFS Console
    secretEnv: DEX_CLIENT_RUSTFS_CONSOLE
    redirectURIs: [https://rustfs.console.pradeepr.cloud/rustfs/admin/v3/oidc/callback/default]
```

and the Dex Deployment reads the secret from the new key:

```
            - name: DEX_CLIENT_RUSTFS_CONSOLE
              valueFrom: {secretKeyRef: {name: dex-clients, key: rustfs-console}}
```

```
$ kubectl apply -f dex.yaml
$ kubectl -n auth rollout status deploy/dex
```

On the RustFS side, the OpenID settings go into the Helm values as environment variables. `claim_name` decides who may do what: RustFS reads the `preferred_username` claim, which Dex fills with the GitHub login, and grants the RustFS policy of the same name. A GitHub account without a matching policy can sign in but gets no access.

```
extraEnv:
  - {name: RUSTFS_BROWSER_REDIRECT_URL, value: "https://rustfs.console.pradeepr.cloud"}
  - {name: RUSTFS_IDENTITY_OPENID_ENABLE, value: "on"}
  - {name: RUSTFS_IDENTITY_OPENID_CONFIG_URL, value: "https://auth.pradeepr.cloud/dex"}
  - {name: RUSTFS_IDENTITY_OPENID_CLIENT_ID, value: "rustfs-console"}
  - name: RUSTFS_IDENTITY_OPENID_CLIENT_SECRET
    valueFrom: {secretKeyRef: {name: rustfs-oidc, key: client-secret}}
  - {name: RUSTFS_IDENTITY_OPENID_SCOPES, value: "openid,profile,email"}
  - {name: RUSTFS_IDENTITY_OPENID_REDIRECT_URI, value: "https://rustfs.console.pradeepr.cloud/rustfs/admin/v3/oidc/callback/default"}
  - {name: RUSTFS_IDENTITY_OPENID_REDIRECT_URI_DYNAMIC, value: "off"}
  - {name: RUSTFS_IDENTITY_OPENID_DISPLAY_NAME, value: "GitHub (via Dex)"}
  - {name: RUSTFS_IDENTITY_OPENID_CLAIM_NAME, value: "preferred_username"}
  - {name: RUSTFS_IDENTITY_OPENID_USERNAME_CLAIM, value: "preferred_username"}
  - {name: RUSTFS_IDENTITY_OPENID_EMAIL_CLAIM, value: "email"}
  - {name: RUSTFS_CONSOLE_OIDC_SESSION_DURATION, value: "43200"}   # 12 hours instead of 1
```

```
$ helm upgrade rustfs rustfs/rustfs --version 1.0.7 -n rustfs -f rustfs-values.yaml --wait
$ curl -s https://rustfs.pradeepr.cloud/rustfs/admin/v3/oidc/providers
[{"provider_id":"default","display_name":"GitHub (via Dex)"}]
```

The upgrade restarts the six servers one at a time, so the store stays available throughout.

The admin commands use RustFS's own command-line client, [`rc`](https://github.com/rustfs/cli) (Apache 2.0), rather than MinIO's `mc`, whose repository is archived. `rc` installs with `brew install rustfs-cli` or from its release binaries, and its commands read much like `mc`'s. An alias points it at RustFS with the root credentials, here from a pod inside the cluster:

```
$ rc alias set rustfs http://rustfs-svc.rustfs.svc:9000 "$RUSTFS_ACCESS_KEY" "$RUSTFS_SECRET_KEY"
✓ Alias 'rustfs' configured successfully.
$ rc ping rustfs
rustfs http://rustfs-svc.rustfs.svc:9000/health: alive in 9 ms (rustfs-endpoint 1.0.7)
```

Next, the policy named after my GitHub login, with the same rules as RustFS's built-in `consoleAdmin`:

```
{
  "Version": "2012-10-17",
  "Statement": [
    {"Effect": "Allow", "Action": ["admin:*"]},
    {"Effect": "Allow", "Action": ["kms:*"]},
    {"Effect": "Allow", "Action": ["s3:*"], "Resource": ["arn:aws:s3:::*"]},
    {"Effect": "Allow", "Action": ["sts:AssumeRole"]}
  ]
}
```

```
$ rc admin policy create rustfs Pradeep39 policy-Pradeep39.json
✓ Policy 'Pradeep39' created successfully.
```

Two last changes at the gateway. RustFS keeps each sign-in's state on the server that started it, so the request that starts the sign-in and the callback that finishes it must reach the same pod: a cookie pins each browser to one server. And a browser opening the console's bare hostname now starts the sign-in directly, so its login form never appears. The match is limited to page loads (`Accept: text/html`), because the console's own S3 calls, such as `GET /?x-id=ListBuckets`, also go to `/`; without that limit they are redirected too and the bucket list fails to load:

```
  rules:
  - matches:
    - path: {type: Exact, value: /}
      headers:
      - {name: Accept, type: RegularExpression, value: "(?i).*text/html.*"}
    filters:
    - type: RequestRedirect
      requestRedirect:
        path: {type: ReplaceFullPath, replaceFullPath: /rustfs/admin/v3/oidc/authorize/default}
        statusCode: 302
  - backendRefs:
    - {name: rustfs-svc, port: 9001}
---
apiVersion: gateway.envoyproxy.io/v1alpha1
kind: BackendTrafficPolicy
metadata:
  name: rustfs-console-sticky
  namespace: rustfs
spec:
  targetRefs:
  - {group: gateway.networking.k8s.io, kind: HTTPRoute, name: rustfs-console}
  loadBalancer:
    type: ConsistentHash
    consistentHash:
      type: Cookie
      cookie:
        name: rustfs-affinity
        ttl: 12h
```

Opening `https://rustfs.console.pradeepr.cloud` now takes one GitHub sign-in at the gateway. RustFS's own sign-in then runs through Dex and GitHub again without a prompt, because GitHub remembers both the sign-in and the approval, and the console opens with the `Pradeep39` policy.
