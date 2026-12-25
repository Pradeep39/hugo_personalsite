---
title: "Part 4 - Replace Ingress-Nginx with Envoy Gateway and the Gateway API"
date: 2026-11-29
description: "Replace the retired Ingress-Nginx with Envoy Gateway and the Kubernetes Gateway API on a Raspberry Pi cloud, with TLS and GitHub sign-in."
draft: false
menu:
  sidebar:
    name: Part 4 - Gateway API
    identifier: private-cloud-part4
    parent: private-cloud
    weight: 17
tags: ["Kubernetes", "Raspberry Pi", "Private Cloud", "Homelab", "Envoy Gateway", "Gateway API"]
categories: ["Private Cloud"]
images: ["hero.png"]
---

In Part 1 of this series, we built a private cloud from the ground up using palm-sized Raspberry Pi 5's. Part 2 saw us implement distributed file and block storage resembling EFS and EBS in AWS, and in Part 3 we layered an S3 API-compliant object storage on top and hosted a personal portfolio website on the World Wide Web. Every request to that website, and to every other application I have added to the cluster since, enters through one component: the Ingress-Nginx controller we installed in Step 1 of Part 3.

In November 2025, the Kubernetes project announced that [Ingress-Nginx is being retired](https://kubernetes.io/blog/2025/11/11/ingress-nginx-retirement/). Best-effort maintenance ended in March 2026, and the repository is now archived. The controller still works, and I upgraded my cluster to its final release, v1.15.1, which carries the fixes for the critical "IngressNightmare" vulnerabilities disclosed in March 2025.

IngressNightmare shows what is at stake. Ingress-Nginx runs an admission webhook that checks every new Ingress before Kubernetes accepts it: it renders the Ingress into nginx configuration and runs nginx's own configuration test on the result. Researchers at Wiz found that any pod in the cluster could reach this webhook without authentication, and that a crafted Ingress could smuggle directives into the configuration under test and run code inside the controller ([CVE-2025-1974](https://kubernetes.io/blog/2025/03/24/ingress-nginx-cve-2025-1974/), rated 9.8 out of 10). By default, the controller can read every Secret in the cluster, so a single malicious request from any pod could end in a full cluster takeover. The root of the problem is the flexibility to inject raw nginx configuration, the same flexibility I relied on myself, as we will see in Step 1.

The fixes shipped in v1.12.1 and v1.11.5. But the next vulnerability will never be fixed, and this is the component that faces the Internet. In this part, we will replace Ingress-Nginx with [Envoy Gateway](https://gateway.envoyproxy.io/), an implementation of the Kubernetes [Gateway API](https://gateway-api.sigs.k8s.io/), and move every website over without a big-bang cutover.

### Why the Gateway API

The Ingress API we used in Part 3 describes routing in a single object, and everything beyond the basics lives in controller-specific annotations. My cluster's ten Ingress objects carry ten different `nginx.ingress.kubernetes.io/*` annotations, from timeouts to raw nginx configuration snippets, none of which another controller understands. The Gateway API is the successor to Ingress, designed by the same Kubernetes networking community, and it splits the job into roles:

* A **GatewayClass** names the implementation, much like a StorageClass names a storage provider in Part 2.
* A **Gateway** is the entry point: the address, the ports and the TLS certificates. In a company this belongs to the cluster operator.
* An **HTTPRoute** attaches to a Gateway and describes how requests for a hostname reach a Service. It lives next to the application it serves, and the application team owns it.

Features that were annotations before, such as redirects, header matching and timeouts, are now part of the standard, so the same HTTPRoute works with any conformant implementation.

### Why Envoy Gateway

[Envoy](https://www.envoyproxy.io/) is a high-performance proxy, a graduated CNCF project, and the data plane behind Istio and many cloud load balancers. Envoy Gateway packages it as a Gateway API controller with a small set of extensions for the features the standard doesn't cover yet, such as external authentication. Unlike nginx, Envoy applies configuration changes without reloading, so adding a route doesn't interrupt open connections. I also looked at Traefik, which can read many Ingress-Nginx annotations and would have been the quicker move, but I preferred to go straight to the standard rather than migrate twice.

Is it heavy for a Raspberry Pi cluster? The three Ingress-Nginx pods in my cluster use about 75 MiB of memory and 10 millicores of CPU each. Envoy Gateway runs one controller pod and, in my setup, two Envoy proxy pods.
With all my sites behind it, the controller uses about 64 MiB and each proxy about 45 MiB, around 155 MiB in total, less than the roughly 235 MiB of the three Ingress-Nginx pods it replaced. CPU stays at a few millicores.
Each Raspberry Pi 5 in the cluster has 8 GB of memory with less than 2.5 GB in use, so there is plenty of room.

The architecture we will realize at the end of this article: the router forwards ports 80 and 443 to the control plane node, which relays them to a new MetalLB address, 192.168.86.8, where two Envoy proxies terminate TLS and route each hostname to its Service.
![Data Flow / Solution Architecture](/images/content/solution_arch_gateway.gif)

### Step 1: Take inventory of your Ingress rules

Before installing anything, list every Ingress and the nginx-specific annotations it relies on. These are the features you will have to express in Gateway API terms.

```
kubectl get ingress -A -o custom-columns=NAMESPACE:.metadata.namespace,NAME:.metadata.name,HOSTS:.spec.rules[*].host
kubectl get ingress -A -o json | jq -r '.items[].metadata.annotations | keys[]' | grep nginx.ingress | sort | uniq -c
```

My cluster has ten Ingresses. Most of their annotations map directly: `force-ssl-redirect` and `permanent-redirect` become redirect filters, `proxy-read-timeout` becomes a route timeout, and `proxy-body-size` needs nothing at all, because Envoy streams request bodies instead of buffering them. Two features need more thought: `auth-url`, which puts my MinIO console behind a GitHub sign-in, and two `configuration-snippet` annotations containing raw nginx code.

### Step 2: Install Envoy Gateway using the Helm chart

Envoy Gateway ships as a Helm chart in an OCI registry. The chart installs the Gateway API CRDs, Envoy Gateway's own CRDs and the controller. Its images are multi-architecture, so they run natively on the Raspberry Pi's arm64 processors.

```
helm install eg oci://docker.io/envoyproxy/gateway-helm \
  --version v1.10.0 \
  --namespace envoy-gateway-system \
  --create-namespace

kubectl -n envoy-gateway-system wait --timeout=5m deployment/envoy-gateway --for=condition=Available
```

### Step 3: Create the GatewayClass and the Gateway

An **EnvoyProxy** resource customizes the Envoy pods that Envoy Gateway creates for each Gateway. I run two replicas for redundancy, lower the default resource requests to fit the Raspberry Pis, and pin the address MetalLB assigns, so the traffic from the router has a fixed destination to it.

```
$ cat <<EOF | kubectl apply -f -
apiVersion: gateway.envoyproxy.io/v1alpha1
kind: EnvoyProxy
metadata:
  name: homelab
  namespace: envoy-gateway-system
spec:
  provider:
    type: Kubernetes
    kubernetes:
      envoyDeployment:
        replicas: 2
        container:
          resources:
            requests:
              cpu: 50m
              memory: 128Mi
      envoyService:
        annotations:
          metallb.io/loadBalancerIPs: 192.168.86.8
---
apiVersion: gateway.networking.k8s.io/v1
kind: GatewayClass
metadata:
  name: eg
spec:
  controllerName: gateway.envoyproxy.io/gatewayclass-controller
  parametersRef:
    group: gateway.envoyproxy.io
    kind: EnvoyProxy
    name: homelab
    namespace: envoy-gateway-system
EOF
```

The Gateway gets one listener on port 80 for every hostname, and one HTTPS listener on port 443 per hostname, each with its certificate. `allowedRoutes` lets HTTPRoutes in any namespace attach, so each application keeps its route next to it.

```
$ cat <<EOF | kubectl apply -f -
apiVersion: v1
kind: Namespace
metadata:
  name: gateway
---
apiVersion: gateway.networking.k8s.io/v1
kind: Gateway
metadata:
  name: public
  namespace: gateway
spec:
  gatewayClassName: eg
  listeners:
  - name: http
    port: 80
    protocol: HTTP
    allowedRoutes:
      namespaces:
        from: All
  - name: https-minio
    port: 443
    protocol: HTTPS
    hostname: minio.pradeepr.cloud
    tls:
      certificateRefs:
      - name: letsencrypt-prod-q425
        namespace: myminio
    allowedRoutes:
      namespaces:
        from: All
  # ... one HTTPS listener per hostname: pradeepr.cloud, www.pradeepr.cloud, sites,
  # minio.console and auth.pradeepr.cloud
EOF
```

### Step 4: Reuse the existing TLS certificates

While the router still sends traffic to Ingress-Nginx, Let's Encrypt's HTTP-01 challenges reach nginx, not Envoy, so the new Gateway can't obtain certificates of its own yet. It doesn't need to: the certificates cert-manager issued in Part 3 are ordinary Secrets, and the Gateway can use them in place. Because the Gateway lives in a different namespace, each application namespace grants it read access with a **ReferenceGrant**.

```
$ cat <<EOF | kubectl apply -f -
apiVersion: gateway.networking.k8s.io/v1beta1
kind: ReferenceGrant
metadata:
  name: allow-gateway-certificates
  namespace: myminio
spec:
  from:
  - group: gateway.networking.k8s.io
    kind: Gateway
    namespace: gateway
  to:
  - group: ""
    kind: Secret
EOF
```

Repeat it in every namespace whose certificate a listener references. cert-manager keeps renewing those certificates through Ingress-Nginx until we move renewals over in Step 8.

### Step 5: Translate the Ingress rules into HTTPRoutes

A plain website becomes a short HTTPRoute. The `timeouts` block matters more than it looks: Envoy's default route timeout is 15 seconds for the whole response, which would cut off a long upload to my site manager and even a slow download of one of my blog videos. Setting it to `0s` removes the limit, as nginx had none.

```
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: hugo-site-manager
  namespace: myminio
spec:
  parentRefs:
  - name: public
    namespace: gateway
    sectionName: https-sites
  hostnames: ["sites.pradeepr.cloud"]
  rules:
  - backendRefs:
    - name: hugo-site-manager
      port: 80
    timeouts:
      request: 0s
```

nginx's `proxy-read-timeout` was an idle timeout: how long a connection may stay silent. Envoy's equivalent lives in a **BackendTrafficPolicy**, one of Envoy Gateway's extensions, attached to the route. Its default is 5 minutes; I kept the 10 minutes my site manager had under nginx, so a slow upload or publish isn't cut off:

```
apiVersion: gateway.envoyproxy.io/v1alpha1
kind: BackendTrafficPolicy
metadata:
  name: hugo-site-manager
  namespace: myminio
spec:
  targetRefs:
  - group: gateway.networking.k8s.io
    kind: HTTPRoute
    name: hugo-site-manager
  timeout:
    http:
      streamIdleTimeout: 600s
```

The HTTPS redirect, which Ingress-Nginx applied per Ingress with `force-ssl-redirect`, becomes a single route on the port 80 listener for every hostname:

```
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: redirect-to-https
  namespace: gateway
spec:
  parentRefs:
  - name: public
    sectionName: http
  rules:
  - filters:
    - type: RequestRedirect
      requestRedirect:
        scheme: https
        statusCode: 308
```

I use 308 rather than 301 because that's what Ingress-Nginx sent: a 308 tells the browser to repeat the request exactly, so a form submitted over plain HTTP stays a POST.

In Step 6 of Part 3, an Ingress sent visitors of http://pradeepr.cloud to the bucket URL of the home page. The same rule as an HTTPRoute:

```
  rules:
  - filters:
    - type: RequestRedirect
      requestRedirect:
        hostname: minio.pradeepr.cloud
        path:
          type: ReplaceFullPath
          replaceFullPath: /mysite/public/index.html
        statusCode: 301
```

Finally, the configuration snippet. My Ingress for minio.pradeepr.cloud contained raw nginx code: if a browser asks for the root of the site, redirect it to the home page, but let S3 clients through untouched.

```
if ($http_accept ~* "text/html") {
  rewrite ^/$ /mysite/public/index.html redirect;
}
```

The Gateway API can express this without any code, as a rule that matches the exact path and the Accept header, placed before the rule that sends everything else to MinIO:

```
  rules:
  - matches:
    - path:
        type: Exact
        value: /
      headers:
      - name: Accept
        type: RegularExpression
        value: "(?i).*text/html.*"
    filters:
    - type: RequestRedirect
      requestRedirect:
        path:
          type: ReplaceFullPath
          replaceFullPath: /mysite/public/index.html
        statusCode: 302
  - matches:
    - path:
        type: PathPrefix
        value: /
    backendRefs:
    - name: minio
      port: 80
    timeouts:
      request: 0s
```

Browsers asking for the root of the site still land on the home page, while S3 clients asking for `/` reach MinIO untouched.

### Step 6: Protect admin consoles with a SecurityPolicy

My MinIO console sits behind the GitHub sign-in from Part 3's addendum (oauth2-proxy and Dex): Ingress-Nginx asked oauth2-proxy about every request through the `auth-url` annotation. Envoy Gateway's **SecurityPolicy** does the same with external authorization, attached to the HTTPRoute it protects. Three details took some digging:

* Envoy treats only a `200` from the authorization service as "allowed", while nginx accepts any 2xx. My oauth2-proxy answered `202`, so I changed its `--upstream` flag from `static://202` to `static://200`.
* Envoy sends only a handful of headers to an HTTP authorization service by default, and the session cookie isn't one of them. Without `headersToExtAuth`, nobody would ever be signed in.
* `pathOverride` sends every check to `/`. Otherwise oauth2-proxy would see the request's own path, and its public endpoints, such as `/ping`, would answer 200 and slip through the gate.

```
apiVersion: gateway.envoyproxy.io/v1alpha1
kind: SecurityPolicy
metadata:
  name: github-sign-in
  namespace: myminio
spec:
  targetRefs:
  - group: gateway.networking.k8s.io
    kind: HTTPRoute
    name: minio-console
  extAuth:
    headersToExtAuth: ["cookie", "x-forwarded-proto", "x-forwarded-for", "x-auth-request-redirect"]
    http:
      backendRefs:
      - name: oauth2-proxy
        namespace: auth
        port: 4180
      pathOverride: /
```

As with the certificates, a ReferenceGrant in the `auth` namespace allows SecurityPolicies from other namespaces to use the oauth2-proxy Service.

My first test turned up one more surprise. After signing in, oauth2-proxy sent the browser back to `/` on auth.pradeepr.cloud instead of to the console, because Envoy's check looks to oauth2-proxy like a direct visit. oauth2-proxy accepts the return address in an `X-Auth-Request-Redirect` header, and a **ClientTrafficPolicy** can set that header from the original request before the check runs. As a bonus, you now return to the exact page you asked for:

```
apiVersion: gateway.envoyproxy.io/v1alpha1
kind: ClientTrafficPolicy
metadata:
  name: signin-return-url
  namespace: gateway
spec:
  targetRefs:
  - group: gateway.networking.k8s.io
    kind: Gateway
    name: public
    sectionName: https-console
  headers:
    earlyRequestHeaders:
      set:
      - name: X-Auth-Request-Redirect
        value: "https://%REQ(:authority)%%REQ(:path)%"
```

Envoy Gateway can also sign users in through an OpenID Connect provider by itself, which would let me retire oauth2-proxy later; I will explore that in a future part.

### Step 7: Test side by side, then cut over

Nothing public has changed yet: Ingress-Nginx at 192.168.86.2 still gets the public traffic, while Envoy listens at 192.168.86.8. curl's `--resolve` option sends a request for a real hostname to a chosen address, so you can compare the two for every site:

```
for ip in 192.168.86.2 192.168.86.8; do
  curl -s -o /dev/null -w "$ip %{http_code} %{redirect_url}\n" \
    --resolve minio.pradeepr.cloud:443:$ip -H "Accept: text/html" https://minio.pradeepr.cloud/
done
```

I compared every hostname this way: redirects, response headers, slow downloads, large uploads, websockets and the sign-in on the protected consoles. Then I pointed my laptop at the new address through `/etc/hosts` and signed in to each site with GitHub. The only differences were harmless: Envoy sends redirects without a body, keeps a query string where nginx dropped it, and has no default upload limit, where nginx had been quietly capping uploads to my object store at 1 MB.

The switch happens where the public traffic enters. My Google Wifi router can only forward ports to a device it knows, and a MetalLB address isn't one, so it forwards ports 80 and 443 to the control plane node, where [HAProxy](https://www.haproxy.org/) relays them to the cluster in plain TCP mode: TLS still ends at the proxy in the cluster. HAProxy checks its targets every two seconds, so for the cutover I made Envoy the primary and kept Ingress-Nginx as a backup:

```
backend cluster_https
    default-server check inter 2s fall 3 rise 2
    server envoy 192.168.86.8:443
    server nginx 192.168.86.2:443 backup
```

The port 80 backend looks the same. After editing the configuration, a reload applies it:

```
$ sudo systemctl reload haproxy
```

A reload lets open connections, websockets included, finish on the old process, and if Envoy ever stops answering, HAProxy falls back to Ingress-Nginx by itself within about six seconds. If your router can forward to any LAN address, the cutover is simply changing the forward from 192.168.86.2 to 192.168.86.8. A small probe that fetched every site once a second through its public URL saw Envoy answer from 18:30:47 UTC on, with every check passing.

### Step 8: Move certificate renewals to the Gateway

Now that Let's Encrypt's challenges reach Envoy instead of nginx, cert-manager has to answer them through the Gateway. Its Gateway API support is off by default, so add the `--enable-gateway-api` flag to the cert-manager deployment:

```
$ kubectl -n cert-manager patch deploy cert-manager --type json \
  -p '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--enable-gateway-api"}]'
```

Then switch each Issuer's HTTP-01 solver from the Ingress class to the Gateway's plain HTTP listener. For a challenge, cert-manager now creates a short-lived HTTPRoute for exactly `/.well-known/acme-challenge/<token>` on that hostname, which takes priority over the catch-all HTTPS redirect from Step 5:

```
$ for ns in auth myminio; do
  kubectl -n $ns patch issuer letsencrypt-prod --type merge -p \
  '{"spec":{"acme":{"solvers":[{"http01":{"gatewayHTTPRoute":{"parentRefs":[{"group":"gateway.networking.k8s.io","kind":"Gateway","name":"public","namespace":"gateway","sectionName":"http"}]}}}]}}}'
done
```

Don't wait for the first renewal to find out whether this works. My first test certificate for sites.pradeepr.cloud was issued in six seconds, which sounds great until you notice there was no challenge at all: Let's Encrypt reuses an account's successful validations for 30 days, so it never had to reach my Gateway. To force a real challenge, use a throwaway Issuer with a new ACME account, which has no validations to reuse:

```
$ cat <<EOF | kubectl apply -f -
apiVersion: cert-manager.io/v1
kind: Issuer
metadata:
  name: letsencrypt-gwtest
  namespace: myminio
spec:
  acme:
    server: https://acme-v02.api.letsencrypt.org/directory
    email: <your email>
    privateKeySecretRef:
      name: letsencrypt-gwtest-account
    solvers:
    - http01:
        gatewayHTTPRoute:
          parentRefs:
          - {group: gateway.networking.k8s.io, kind: Gateway, name: public, namespace: gateway, sectionName: http}
---
apiVersion: cert-manager.io/v1
kind: Certificate
metadata:
  name: renewal-test-sites
  namespace: myminio
spec:
  secretName: renewal-test-sites
  dnsNames: ["sites.pradeepr.cloud"]
  issuerRef:
    name: letsencrypt-gwtest
    kind: Issuer
EOF
```

This time cert-manager created its solver route on the Gateway, waited about 20 seconds for the solver pod to start, and Let's Encrypt validated the challenge from the Internet and issued a certificate valid until the end of February. Because the test certificate goes into its own Secret, the live certificate is never touched. Delete the test Issuer, Certificate and both Secrets afterwards.

### Step 9: Retire Ingress-Nginx

There's one trap left. In Part 3, cert-manager created most of the certificates from annotations on the Ingress objects, and those Certificates belong to their Ingress. Delete an Ingress the normal way and Kubernetes deletes its Certificate too, and the Secret the Gateway serves would never be renewed again. Delete the Ingresses with `--cascade=orphan`, which keeps the Certificates and only removes the link to the Ingress:

```
$ kubectl -n myminio delete ingress minio-ingress --cascade=orphan
```

Do the same for every Ingress, and turn off the Ingress in any Helm chart that created one, so the next `helm upgrade` doesn't bring it back. Then uninstall the controller:

```
$ helm uninstall ingress-nginx -n ingress-nginx
$ kubectl get validatingwebhookconfiguration | grep ingress-nginx   # should return nothing
```

Finally, remove the two `backup` lines from the HAProxy configuration and reload it once more.
After the Ingresses were gone, all nine certificates were still Ready, with no owner left, and cert-manager renews them through the Gateway from now on.

Congratulations! If you have followed along, your private cloud now routes all its traffic through Envoy and the Gateway API, a maintained, standards-based front door for every website and application you host. In future parts of this series, we will continue building Data and AI applications on top of our private cloud. Keep watching this space!


***

### Addendum: Open the Longhorn console behind the GitHub sign-in

The Longhorn UI from Part 2 has no login of its own, and anyone who reaches it can delete volumes, so it should only go public behind the same GitHub sign-in as the MinIO console. With the Gateway in place, adding a site is a short recipe:

1. Add a DNS record: `longhorn.pradeepr.cloud` as a CNAME of `pradeepr.cloud`.
2. cert-manager Issuers are namespaced, so create a `letsencrypt-prod` Issuer in `longhorn-system` with the same `gatewayHTTPRoute` solver as in Step 8, and a Certificate for the hostname, with a ReferenceGrant so the Gateway can read its Secret.
3. Add an HTTPS listener for the hostname to the Gateway:

```
  - name: https-longhorn
    port: 443
    protocol: HTTPS
    hostname: longhorn.pradeepr.cloud
    tls:
      certificateRefs:
      - name: longhorn-pradeepr-cloud-tls
        namespace: longhorn-system
```

4. Route the hostname to the UI's Service, `longhorn-frontend`, and attach the sign-in. The UI keeps websockets open for live updates, so it gets the same no-limit request timeout and a long idle timeout (a BackendTrafficPolicy, as in Step 5):

```
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: longhorn-ui
  namespace: longhorn-system
spec:
  parentRefs:
  - {name: public, namespace: gateway, sectionName: https-longhorn}
  hostnames: ["longhorn.pradeepr.cloud"]
  rules:
  - backendRefs:
    - {name: longhorn-frontend, port: 80}
    timeouts:
      request: 0s
```

5. Copy the SecurityPolicy from Step 6 into `longhorn-system`, targeting the `longhorn-ui` route, add `longhorn-system` to the ReferenceGrant in the `auth` namespace, and add the `https-longhorn` listener to the return-URL ClientTrafficPolicy.

Let's Encrypt issued the certificate through the Gateway in 38 seconds, and every path on the new host, including the UI's API and websockets, now sends a signed-out visitor to GitHub sign-in first.
