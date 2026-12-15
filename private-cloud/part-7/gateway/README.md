# Publishing RustFS through Envoy Gateway

From [Private Cloud, Part 7](https://rustfs.pradeepr.cloud/mysite/public/posts/build-a-private-cloud-with-system-on-chips/part-7---mounting-a-lakehouse-and-an-ai-store-on-a-new-object-store.html): two public hostnames for RustFS, the S3 API at `rustfs.pradeepr.cloud` and the
console at `rustfs.console.pradeepr.cloud`, through Envoy Gateway with Let's Encrypt certificates.

| File | What it is |
|---|---|
| `rustfs-certificates.yaml` | the namespaced Let's Encrypt Issuer (set your email), both certificates, and the grant that lets the Gateway read them |
| `gateway-listeners.yaml` | the two HTTPS listeners for the Gateway |
| `rustfs-routes.yaml` | the S3 API and console routes, and the GitHub sign-in policy for the console |
| `publish-rustfs.sh` | applies all of it in order; adds the listeners and the two one-line edits only when missing; `DRY_RUN=1` validates without changing anything |

The routes here are the Step 4 versions. Steps 5 and 6 add rules to both (the console's sign-in redirect and sticky
sessions, the website's home page), so after those steps use
[`../console-sso/console-gateway.yaml`](../console-sso/console-gateway.yaml) and
[`../website-migration/website-routes.yaml`](../website-migration/website-routes.yaml) instead: re-applying this file
would drop those rules.

Two hostnames make RustFS reachable from outside the cluster, both through the Envoy Gateway from Part 4: `rustfs.pradeepr.cloud` for the S3 API, and `rustfs.console.pradeepr.cloud` for the web console. Both are CNAMEs to `pradeepr.cloud` at the DNS provider.

The certificates come from Let's Encrypt, through a namespaced Issuer in `rustfs` that answers the HTTP-01 challenge on the Gateway's plain HTTP listener, exactly like the ones for MinIO:

```
apiVersion: cert-manager.io/v1
kind: Issuer
metadata:
  name: letsencrypt-prod
  namespace: rustfs
spec:
  acme:
    email: <your email>
    server: https://acme-v02.api.letsencrypt.org/directory
    privateKeySecretRef:
      name: letsencrypt-prod-account
    solvers:
    - http01:
        gatewayHTTPRoute:
          parentRefs:
          - {group: gateway.networking.k8s.io, kind: Gateway, name: public, namespace: gateway, sectionName: http}
---
apiVersion: cert-manager.io/v1
kind: Certificate
metadata:
  name: rustfs-endpoint
  namespace: rustfs
spec:
  secretName: rustfs-endpoint-tls
  dnsNames: [rustfs.pradeepr.cloud]
  privateKey: {algorithm: ECDSA, size: 256}
  issuerRef: {name: letsencrypt-prod, kind: Issuer}
---
apiVersion: cert-manager.io/v1
kind: Certificate
metadata:
  name: rustfs-console
  namespace: rustfs
spec:
  secretName: rustfs-console-tls
  dnsNames: [rustfs.console.pradeepr.cloud]
  privateKey: {algorithm: ECDSA, size: 256}
  issuerRef: {name: letsencrypt-prod, kind: Issuer}
---
apiVersion: gateway.networking.k8s.io/v1beta1
kind: ReferenceGrant                 # lets the Gateway read the two TLS Secrets in rustfs
metadata:
  name: allow-gateway-public-certificates
  namespace: rustfs
spec:
  from:
  - {group: gateway.networking.k8s.io, kind: Gateway, namespace: gateway}
  to:
  - {group: "", kind: Secret}
```

```
$ kubectl apply -f rustfs-certificates.yaml
$ kubectl -n rustfs wait --for=condition=Ready certificate/rustfs-endpoint certificate/rustfs-console
```

With the certificates issued, the Gateway gets one HTTPS listener per hostname:

```
  - name: https-rustfs
    port: 443
    protocol: HTTPS
    hostname: rustfs.pradeepr.cloud
    tls:
      mode: Terminate
      certificateRefs:
      - {kind: Secret, name: rustfs-endpoint-tls, namespace: rustfs}
    allowedRoutes:
      namespaces:
        from: All
  - name: https-rustfs-console
    port: 443
    protocol: HTTPS
    hostname: rustfs.console.pradeepr.cloud
    tls:
      mode: Terminate
      certificateRefs:
      - {kind: Secret, name: rustfs-console-tls, namespace: rustfs}
    allowedRoutes:
      namespaces:
        from: All
```

Two routes connect the listeners to RustFS's Service. The S3 API is open, because every S3 request carries its own signature and RustFS checks it. The console sits behind the same GitHub sign-in as the MinIO console, through oauth2-proxy and Dex from Part 5, before RustFS's own login:

```
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: rustfs-endpoint
  namespace: rustfs
spec:
  parentRefs:
  - {name: public, namespace: gateway, sectionName: https-rustfs}
  hostnames: ["rustfs.pradeepr.cloud"]
  rules:
  - backendRefs:
    - {name: rustfs-svc, port: 9000}
    timeouts:
      request: 0s
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: rustfs-console
  namespace: rustfs
spec:
  parentRefs:
  - {name: public, namespace: gateway, sectionName: https-rustfs-console}
  hostnames: ["rustfs.console.pradeepr.cloud"]
  rules:
  - backendRefs:
    - {name: rustfs-svc, port: 9001}
    timeouts:
      request: 0s
---
apiVersion: gateway.envoyproxy.io/v1alpha1
kind: SecurityPolicy
metadata:
  name: github-sign-in
  namespace: rustfs
spec:
  targetRefs:
  - {group: gateway.networking.k8s.io, kind: HTTPRoute, name: rustfs-console}
  extAuth:
    headersToExtAuth: ["cookie", "x-forwarded-proto", "x-forwarded-for", "x-auth-request-redirect"]
    http:
      backendRefs:
      - {name: oauth2-proxy, namespace: auth, port: 4180}
      pathOverride: /
```

Two existing objects need one line each: the ReferenceGrant in `auth` that lets SecurityPolicies use oauth2-proxy gains `namespace: rustfs`, and the ClientTrafficPolicy that sets the sign-in return URL gains the `https-rustfs-console` listener, so you land back on the console after signing in.

```
$ kubectl apply -f gateway.yaml -f referencegrant-auth.yaml -f clienttrafficpolicy-signin-return.yaml -f rustfs-routes.yaml
```

Both listeners report `Programmed`, and each hostname answers the way it should. (Step 6 later sends a browser that opens `rustfs.pradeepr.cloud` to the blog's home page; the 403 is what an S3 client without a signature gets.)

```
https://rustfs.pradeepr.cloud/          -> 403 AccessDenied   (an unsigned S3 request, refused by RustFS)
https://rustfs.pradeepr.cloud/health    -> 200 OK
https://rustfs.console.pradeepr.cloud/  -> 302 to auth.pradeepr.cloud/dex/auth   (GitHub sign-in first)
```
