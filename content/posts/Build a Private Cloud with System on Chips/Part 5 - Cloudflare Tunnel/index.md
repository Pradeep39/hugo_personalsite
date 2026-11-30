---
title: "Part 5 - Close the Ports: Expose Your Private Cloud with a Cloudflare Tunnel"
date: 2026-11-29
description: Build a personal private cloud with palm sized system on chips (SoCs)
draft: true
menu:
  sidebar:
    name: Part 5 - Cloudflare Tunnel
    identifier: private-cloud-part5
    parent: private-cloud
    weight: 18
tags: ["Basic", "Multi-lingual"]
categories: ["Basic"]
---

<!-- EARLY DRAFT (2026-11-29): written before the migration. Every TODO marks a result to measure, a screenshot, or a choice still open. -->

Since Part 3, my websites have reached the Internet the traditional way: two ports forwarded on my home router, with my home's public IP address in every DNS record. Because my Google Wifi router can only forward ports to a device it knows, the traffic first lands on the control plane node, and a relay there passes it to the Envoy Gateway from Part 4. It works, but the network stays exposed: anything on the Internet can connect to those ports, and automated scanners do, probing every hostname for leaked configuration files within minutes of a new certificate appearing in the public Certificate Transparency logs.

In this part, we will close both ports and publish the sites through a [Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/), which connects outward from the cluster instead.

### How a tunnel works

A port forward lets the Internet open connections into your home. A tunnel turns that around: a small connector, `cloudflared`, runs inside your network and opens outbound connections to Cloudflare's nearest data centers. When a visitor asks for your site, Cloudflare answers at its edge and sends the request down one of those already-open connections. Your router needs no open ports at all, and your home IP address never appears in DNS.

A few things to know before you commit:

* **Your DNS moves to Cloudflare.** The tunnel works with domains whose nameservers are Cloudflare's, so you change the nameservers at your registrar.
* **Cloudflare terminates TLS at its edge.** Visitors get a certificate from Cloudflare, and Cloudflare can see the traffic before it re-encrypts it towards your cluster.
* **The free plan limits uploads to 100 MB per request.** My site manager's uploads are far below that, and large S3 uploads can still go to MinIO directly on the LAN.
* **Websockets work**, so dashboards with live updates keep working.

The architecture we will realize at the end of this article: `cloudflared` runs as two pods in the cluster, holds outbound connections to Cloudflare, and hands every request to the Envoy Gateway from Part 4.
<!-- TODO: architecture animation (visitor -> Cloudflare edge -> tunnel -> cloudflared pods -> Envoy Gateway -> services), in the style of Part 4's -->

### Step 1: Move your domain's DNS to Cloudflare

Add your domain in the Cloudflare dashboard on the free plan. Cloudflare scans your existing records; check that every hostname is there, then replace the nameservers at your registrar with the two Cloudflare gives you.
<!-- TODO: how long propagation took; screenshot of the imported records -->

Don't switch the records to proxied yet: until the tunnel is up, they still have to point at your home IP address.

### Step 2: Create the tunnel

In the Cloudflare dashboard, open **Zero Trust → Networks → Tunnels**, create a tunnel of type `cloudflared`, and copy its token. The token is a password for your tunnel, so store it straight in the cluster without it ever touching your shell history. I use the same hidden macOS dialog as in my earlier setups:

```
$ T=$(osascript -e 'text returned of (display dialog "Cloudflare tunnel token:" default answer "" with hidden answer)') \
  && [ -n "$T" ] && kubectl create namespace cloudflared \
  && kubectl -n cloudflared create secret generic tunnel-token --from-literal=token="$T"; unset T
```

### Step 3: Run cloudflared in the cluster

Two replicas on different nodes keep the site reachable while one of them restarts. The `cloudflare/cloudflared` image is multi-architecture, so it runs natively on the Raspberry Pis.

```
$ cat <<EOF | kubectl apply -f -
apiVersion: apps/v1
kind: Deployment
metadata:
  name: cloudflared
  namespace: cloudflared
spec:
  replicas: 2
  selector:
    matchLabels: {app: cloudflared}
  template:
    metadata:
      labels: {app: cloudflared}
    spec:
      topologySpreadConstraints:
      - maxSkew: 1
        topologyKey: kubernetes.io/hostname
        whenUnsatisfiable: DoNotSchedule
        labelSelector:
          matchLabels: {app: cloudflared}
      containers:
      - name: cloudflared
        image: cloudflare/cloudflared:latest   # TODO: pin a version
        args: ["tunnel", "--no-autoupdate", "--metrics", "0.0.0.0:2000", "run"]
        env:
        - name: TUNNEL_TOKEN
          valueFrom:
            secretKeyRef: {name: tunnel-token, key: token}
        resources:
          requests: {cpu: 20m, memory: 64Mi}
        livenessProbe:
          httpGet: {path: /ready, port: 2000}
EOF
```

The tunnel page in the dashboard should now show the tunnel as healthy, with connections to two or four Cloudflare data centers.
<!-- TODO: measured cloudflared memory/CPU; which data centers it connected to -->

### Step 4: Send the tunnel's traffic to Envoy Gateway

In the tunnel's **Public Hostname** settings, add each hostname and point it at Envoy Gateway's Service inside the cluster, over HTTPS. Envoy still holds the Let's Encrypt certificates from Part 4 and picks the right one by the requested name, so tell `cloudflared` to send each request's own hostname as the TLS server name (**Match SNI to Host** in the dashboard).

```
hostname:  sites.pradeepr.cloud
service:   https://<envoy service>.envoy-gateway-system.svc.cluster.local:443
           Match SNI to Host: on
```
<!-- TODO: give the Envoy Service a stable name in the EnvoyProxy resource (envoyService.name) instead of the generated one -->

### Step 5: Keep the real client addresses

Behind a tunnel, every request reaches Envoy from a `cloudflared` pod. Cloudflare passes the visitor's address in the `CF-Connecting-IP` header, and an Envoy Gateway **ClientTrafficPolicy** can use it as the client address:

```
apiVersion: gateway.envoyproxy.io/v1alpha1
kind: ClientTrafficPolicy
metadata:
  name: client-ip-from-cloudflare
  namespace: gateway
spec:
  targetRefs:
  - group: gateway.networking.k8s.io
    kind: Gateway
    name: public
  clientIPDetection:
    customHeader:
      name: CF-Connecting-IP
```
<!-- TODO: verify against Envoy's access log; merge with the existing per-listener ClientTrafficPolicy -->

### Step 6: Renew certificates without port 80

In Part 4, cert-manager proved each domain to Let's Encrypt with an HTTP-01 challenge on port 80. With the ports closed, the cleaner option is a DNS-01 challenge: cert-manager creates a temporary TXT record through Cloudflare's API, and no inbound connection is needed at all. Create an API token limited to **Zone → DNS → Edit** for your domain, store it as a Secret in each namespace with an Issuer, and switch the solver:

```
    solvers:
    - dns01:
        cloudflare:
          apiTokenSecretRef:
            name: cloudflare-api-token
            key: api-token
```

As in Part 4, prove it with a throwaway Issuer on a new ACME account before the first real renewal is due.
<!-- TODO: renewal test result -->

### Step 7: Cut over and close the ports

Switch each DNS record to the tunnel: in the Public Hostname settings, Cloudflare replaces the record with a proxied CNAME to your tunnel. Test every site, then remove the two port forwards from the router and stop the relay on the control plane node.
<!-- TODO: what a probe saw during the switch; confirm nothing answers on the home IP from outside -->

<!-- TODO: decide what happens to the router's remote Kubernetes API forwards (Cloudflare Access with `cloudflared access tcp`, or a VPN) -->

<!-- TODO: optional, Cloudflare Access in front of the admin consoles instead of the oauth2-proxy gate -->

Congratulations! If you have followed along, your private cloud now serves the Internet without a single open port on your router, and your home IP address is no longer in any public record. In the next part of this series, we will stack a higher-value service on this foundation: a notebook platform that gets its compute quotas from Kueue, its storage from Longhorn and its sign-in from GitHub. Keep watching this space!
