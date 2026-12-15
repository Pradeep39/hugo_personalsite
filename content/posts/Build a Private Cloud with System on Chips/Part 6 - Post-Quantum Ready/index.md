---
title: "Part 6 - Make the Private Cloud Post-Quantum Ready"
date: 2026-12-10
description: Build a personal private cloud with palm sized system on chips (SoCs)
draft: false
menu:
  sidebar:
    name: Part 6 - Post-Quantum Ready
    identifier: private-cloud-part6
    parent: private-cloud
    weight: 19
tags: ["Basic", "Multi-lingual"]
categories: ["Basic"]
---

The first five parts built a private cloud and stacked a notebook platform on top of it. This part turns to how well it protects its traffic, and why that question can no longer wait for quantum computers. On December 2, 2026, the NSA advised the owners, operators and vendors of National Security Systems to [immediately accelerate the transition to post-quantum cryptography](https://www.nsa.gov/Press-Room/Press-Releases-Statements/Press-Release-View/Article/4662430/nsa-advises-immediate-transition-to-post-quantum-cryptography-to-protect-nation/). Two reasons stand out. Companies at the frontier of AI, which the advisory calls "frontier SI" companies, have responsibly disclosed to the U.S. government recent discoveries that affect the security of some cryptographic systems in use today, a threat that now sits alongside the long-standing one from quantum computing. And adversaries are already collecting encrypted traffic to decrypt once they can, a strategy known as "harvest now, decrypt later", so whatever is sent today is exposed tomorrow.

The advisory is written for national security systems, but its first steps apply to any network, a private cloud like mine included: inventory your cryptographic dependencies, assess the risk, then triage and implement. The tools are ready. NIST published the first post-quantum standards in August 2024, and browsers, operating systems and major SSH clients have been quietly adopting them since. So that is what this part does: an inventory of every encrypted path in the cluster, then a plan for the gaps it finds.

### How today's cryptography works, and why a quantum computer breaks it

Most of the encryption that protects the web rests on a deceptively simple asymmetry. Multiply two large prime numbers and you get an even larger number in an instant. Hand someone that product and ask for the two primes, and the problem becomes enormous: for keys of today's size, the best algorithms on conventional computers would need billions of years. RSA is built on this gap between multiplying and factoring, and elliptic-curve cryptography on a close cousin of it, the discrete logarithm.

A sufficiently large quantum computer, one that experts call *cryptographically relevant*, changes that arithmetic. It does not try the candidates one at a time. Shor's algorithm turns factoring into a search for the period of a repeating pattern, the kind of problem a quantum computer solves exponentially faster, and the prime factors fall out of that period. Billions of years become hours or days. Nobody knows when such a machine will exist, and expert estimates range from a few years to a few decades ([NIST: What is post-quantum cryptography?](https://www.nist.gov/cybersecurity-and-privacy/what-post-quantum-cryptography)). The case for switching no longer rests on that timeline alone: as the NSA's advisory makes clear, the mathematics behind today's schemes is under pressure from new discoveries too.

<video src='/mysite/public/files/private-cloud/PQC_FactoringVsShor.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

### What post-quantum cryptography changes

Post-quantum algorithms replace factoring and discrete logarithms with problems that are believed to be hard for conventional and quantum computers alike. NIST published its first three post-quantum standards in August 2024: two are built on *structured lattices*, and the third on hash functions. Two more algorithms have been [selected](https://csrc.nist.gov/projects/post-quantum-cryptography), but their standards are still being written:

| Standard | Algorithm | Used for |
|---|---|---|
| [FIPS 203](https://csrc.nist.gov/pubs/fips/203/final) | ML-KEM (lattices) | key exchange: agreeing on a secret key |
| [FIPS 204](https://csrc.nist.gov/pubs/fips/204/final) | ML-DSA (lattices) | digital signatures, e.g. certificates |
| [FIPS 205](https://csrc.nist.gov/pubs/fips/205/final) | SLH-DSA (hash functions) | digital signatures, as a backup built on different math |
| ⚠️ ***not a standard yet*** | Falcon (lattices) | digital signatures, smaller than ML-DSA's |
| ⚠️ ***not a standard yet*** | HQC (error-correcting codes) | key exchange, as a backup to ML-KEM built on different math |

ML-KEM's hard problem will look familiar to readers of my [linear algebra series]({{< relref "posts/Math Foundations for AI/Linear Algebra/Systems of Equations/index.md" >}}). A system of linear equations $A\vec s = \vec b$ is easy: elimination recovers $\vec s$. Add a little noise, $A\vec s + \vec e = \vec b$, and recovering $\vec s$ becomes the problem of finding the nearest point of a lattice. In two dimensions you can see the answer; in the hundreds of dimensions ML-KEM uses, there is no known fast algorithm, classical or quantum.

<video src='/mysite/public/files/private-cloud/PQC_LatticeLWE.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

### Two halves, two timelines

In the [TLS addendum to Part 3]({{< relref "posts/Build a Private Cloud with System on Chips/Part 3 - Object Storage/index.md#addendum-secure-the-site-with-tls-certificate-using-cert-manager-and-letsencrypt" >}}), cert-manager and Let's Encrypt gave every site a certificate, which the browser checks before it trusts the site. That check is only half of what happens when a browser connects. Before a single page is sent, the browser and the server run a *key exchange*: they trade public values and both end up with the same secret, without the secret itself ever crossing the network in the clear. From that secret they derive the *session keys*, and only then does the encrypted conversation start, with a fast symmetric cipher such as AES. The certificate's job is to prove that the server on the other end of that exchange is really the site: the server signs the handshake with the private key behind its certificate. And because every connection runs a fresh key exchange, stealing the server's key later does not unlock recorded traffic; only breaking the key exchange itself does.

Here is that handshake with X25519, today's default key exchange, as a sequence diagram, and what an eavesdropper gets to keep:

<video src='/mysite/public/files/private-cloud/PQC_TLSHandshake.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

So cryptography in a TLS connection does two jobs, and they are not equally urgent:

* **Key exchange** keeps the traffic confidential. This is the half that "harvest now, decrypt later" threatens, so it matters today. (The session keys themselves are symmetric, and a quantum computer weakens those only modestly: AES-256 keeps a comfortable margin.)
* **Signatures** prove who you are talking to, through the certificate. Forging one needs the attack to succeed at the moment of the connection, and web certificates are short-lived and replaced automatically, so this half can follow the ecosystem. Signatures that cannot be replaced are a different story: the NSA puts firmware signatures and hardware roots of trust first, because a device may carry the same keys for its whole life.

For key exchange, the internet has settled on a *hybrid*: **X25519MLKEM768** runs the classic elliptic-curve exchange and ML-KEM side by side in the same handshake and feeds both secrets into one session key. An attacker has to break both, so the connection is at least as strong as today's, even if ML-KEM were ever found to be weak. And it works with the certificates we already have.

<video src='/mysite/public/files/private-cloud/PQC_HybridKeyExchange.mp4' width=100% height=auto controls autoplay muted playsinline loop></video>

### Step 1: Inventory every encrypted path

The probe is a short shell script, [`pq-inventory.sh`](https://github.com/Pradeep39/hugo_personalsite/blob/main/private-cloud/part-6/pq-inventory.sh), that finds every endpoint with `kubectl` and `jq` and probes them all from a throwaway pod on one of the Pis. Run `./pq-inventory.sh --check` first: it checks the tools, the cluster connection and the permissions it needs, and tells you how to install anything missing. For every endpoint, OpenSSL 3.5 offers the hybrid alongside the classic groups, and the script records which one the server picks. At its core is one command:

```
$ openssl s_client -connect 192.168.86.8:443 -servername notebooks.pradeepr.cloud \
    -tls1_3 -groups X25519MLKEM768:X25519:P-256 </dev/null 2>&1 | grep "Negotiated TLS1.3 group"
Negotiated TLS1.3 group: X25519MLKEM768
```

The group name `X25519MLKEM768` needs OpenSSL 3.5 or later. Older versions stop with `Call to SSL_CONF_cmd(-groups, ...) failed`, and that includes the LibreSSL that ships with macOS and the OpenSSL bundled with many Conda environments; on a Mac, Homebrew's `/opt/homebrew/bin/openssl` (`brew install openssl@3`) is new enough.

I ran it against every public hostname, the Kubernetes control plane, every Service port in the cluster and SSH on the nodes:

| Path | Key exchange |
|---|---|
| All 12 public hostnames, through Envoy Gateway | X25519MLKEM768 |
| Kubernetes control plane: API server, etcd and the kubelets | X25519MLKEM768 |
| Cluster webhooks and controllers: cert-manager, Kueue, Longhorn, MetalLB, Envoy Gateway | X25519MLKEM768 |
| SSH to every node | sntrup761x25519, OpenSSH's post-quantum hybrid |
| The MinIO operator's Security Token Service, one internal port | TLS 1.2 with RSA key transport: classic only |
| 25 Service ports inside the cluster | plain HTTP, no encryption at all |

The good news is that none of this took any configuration. The software behind these endpoints already defaults to post-quantum hybrids: Envoy's TLS library at the gateway, Go's standard library throughout Kubernetes, and OpenSSH on the nodes, just as today's browsers do. All but one of the encrypted endpoints are already post-quantum. The exception is internal: the MinIO operator's Security Token Service on port 4223 still speaks TLS 1.2 with RSA key transport, which is not post-quantum and has no forward secrecy either, so it is the one encrypted endpoint left to fix.

### Step 2: Close the plaintext gap inside the cluster

The real gap is not an old algorithm but no algorithm. Dex, oauth2-proxy, JupyterHub, MinIO and Longhorn talk to each other over plain HTTP inside the cluster, and the pod traffic between nodes rode Flannel's VXLAN overlay unencrypted. On a home network that sits behind the router, that is a reasonable trust boundary, but it is also the obvious next step.

Flannel, the cluster's pod network, has a WireGuard backend that encrypts all pod traffic between nodes without touching a single application. A service mesh would also work, at the cost of a sidecar or node proxy on every pod. WireGuard alone is not post-quantum, though: its key exchange is X25519, the same elliptic-curve Diffie-Hellman that the handshake animation above showed falling to Shor's algorithm, so recorded WireGuard traffic is exactly what "harvest now, decrypt later" is after.

#### Rosenpass: post-quantum keys for WireGuard

[Rosenpass](https://rosenpass.eu/) is a key-exchange protocol designed to sit next to WireGuard rather than replace it. Two machines run a Rosenpass handshake alongside their WireGuard tunnel, built entirely from post-quantum key encapsulation: Classic McEliece, a code-based scheme with more than four decades of cryptanalysis behind it, protects each machine's long-term identity key, and Kyber, the lattice scheme standardized as ML-KEM in FIPS 203, adds a fresh key to every exchange. The shared secret that comes out is handed to WireGuard as a *pre-shared key*, a slot WireGuard has always had: it mixes that key into its own handshake, next to its X25519 exchange. Rosenpass replaces the key every two minutes, and its protocol has been formally analysed with the ProVerif protocol verifier.

The division of labour is the same hybrid idea as X25519MLKEM768 in the browser. WireGuard brings the fast, battle-tested classic security, Rosenpass brings the post-quantum security, and an attacker has to break both to read the traffic. Rosenpass also fails closed: if two machines stop completing exchanges, after three minutes it overwrites their key with random bytes, so the tunnel stops instead of quietly carrying on with classic protection only.

#### Step 2a: Check that every node can run WireGuard

WireGuard lives in the Linux kernel, so there is nothing to install, but it is worth proving on every node before touching the pod network. A throwaway DaemonSet creates and deletes a test WireGuard device inside each pod's own network namespace, which loads the kernel module if needed without touching the node's real interfaces ([`wg-precheck.yaml`](https://github.com/Pradeep39/hugo_personalsite/blob/main/private-cloud/part-6/wg-precheck.yaml)):

```
apiVersion: apps/v1
kind: DaemonSet
metadata: {name: wg-precheck, namespace: kube-flannel}
spec:
  selector: {matchLabels: {app: wg-precheck}}
  template:
    metadata: {labels: {app: wg-precheck}}
    spec:
      tolerations: [{operator: Exists}]     # every node, including the control plane and the GPU node
      containers:
      - name: wgmod
        image: ghcr.io/flannel-io/flannel:v0.28.1
        securityContext: {capabilities: {add: [NET_ADMIN]}}
        command: ["sh", "-c", "ip link add wgtest type wireguard && echo wg-module=ok && ip link del wgtest || echo wg-module=FAIL; sleep 3600"]
```

```
$ kubectl apply -f wg-precheck.yaml
$ kubectl -n kube-flannel logs -l app=wg-precheck
wg-module=ok
wg-module=ok
...
$ kubectl delete -f wg-precheck.yaml
```

All eight nodes answered `wg-module=ok`. A second throwaway DaemonSet on the host network sent UDP packets between every pair of nodes, to make sure no firewall would block WireGuard's port.

#### Step 2b: Switch Flannel's backend to WireGuard

Back up Flannel's configuration first, then change one line, the backend type, and restart Flannel:

```
$ kubectl -n kube-flannel get cm kube-flannel-cfg -o yaml > kube-flannel-cfg-vxlan.yaml
$ kubectl -n kube-flannel patch cm kube-flannel-cfg --type merge -p '{"data":{"net-conf.json":
    "{\"Network\": \"10.244.0.0/16\", \"EnableNFTables\": false, \"Backend\": {\"Type\": \"wireguard\"}}"}}'
$ kubectl -n kube-flannel rollout restart ds/kube-flannel-ds
$ kubectl -n kube-flannel rollout status ds/kube-flannel-ds
```

After the restart, every node has a `flannel-wg` device with a WireGuard peer for each of the other seven nodes. A rolling restart would normally cut traffic between nodes that are still on different backends, but Flannel leaves the old VXLAN device `flannel.1` and its routes behind, and those per-node routes are more specific than WireGuard's single route for the whole pod network. So traffic kept flowing over VXLAN while the nodes switched.

#### Step 2c: Cut over by removing the VXLAN device

With every node on WireGuard, delete `flannel.1` on all eight nodes at once. Each node's Flannel pod already runs on the host network with the right permissions, so no extra privileged pod is needed:

```
$ for p in $(kubectl -n kube-flannel get pod -l app=flannel -o name); do
    kubectl -n kube-flannel exec $p -c kube-flannel -- ip link del flannel.1 &
  done; wait
```

Pod traffic moved to WireGuard in about a second. Longhorn, which replicates volumes between nodes over the pod network, stayed healthy throughout.

#### Step 2d: Run Rosenpass on every node

Rosenpass is not a Kubernetes add-on, so it runs as a DaemonSet on the host network, with three small containers built from stock images and short scripts kept in a ConfigMap:

* **rosenpass**: the project's own multi-arch image, pinned by digest (the latest release ships no ARM Linux build). It generates the node's keypair once, keeps it on the node, and writes every exchanged key to a file.
* **controller**: a short Python script. It publishes the node's Rosenpass public key as a ConfigMap (Classic McEliece public keys are about half a megabyte each), and builds the Rosenpass configuration for the other nodes from those ConfigMaps and from the IP address and WireGuard key that Flannel already records on each node.
* **psk**: the Flannel image, for its `wg` tool. Whenever Rosenpass writes a new key, it sets that key as the pre-shared key for the matching peer on `flannel-wg`. It never creates peers, which stay Flannel's job, and it puts the keys back if Flannel recreates the device on a restart.

The heart of the DaemonSet is below. The full manifest, with the namespace, permissions and all three scripts (`run-rosenpass.sh`, `controller.py` and `apply-psk.sh`), is [`rosenpass.yaml`](https://github.com/Pradeep39/hugo_personalsite/blob/main/private-cloud/part-6/rosenpass.yaml) on GitHub:

```
    spec:
      hostNetwork: true                     # Rosenpass and wg work on the node's own network
      priorityClassName: system-node-critical
      tolerations: [{operator: Exists}]
      containers:
      - name: rosenpass                     # the post-quantum key exchange, UDP 51822
        image: ghcr.io/rosenpass/rosenpass@sha256:d1cce59415d4...
        command: ["sh", "/scripts/run-rosenpass.sh"]
      - name: controller                    # publishes this node's key, writes the Rosenpass config
        image: python:3.14-slim-trixie
        command: ["python3", "-u", "/scripts/controller.py"]
      - name: psk                           # copies each new key into flannel-wg
        image: ghcr.io/flannel-io/flannel:v0.28.1
        command: ["sh", "/scripts/apply-psk.sh"]
        securityContext: {capabilities: {drop: [ALL], add: [NET_ADMIN]}}
```

On first start, the rosenpass container creates the node's keypair:

```
rosenpass gen-keys --secret-key /var/lib/rosenpass/sk --public-key /var/lib/rosenpass/pk
```

The controller then writes a Rosenpass configuration with one entry per peer. On the control plane, the entry for worker01 looks like this:

```
public_key = "/var/lib/rosenpass/pk"
secret_key = "/var/lib/rosenpass/sk"
listen = ["0.0.0.0:51822"]

[[peers]]
public_key = "/run/rosenpass/peers/worker01.pk"
endpoint = "192.168.86.101:51822"       # only the node whose name sorts first starts the exchange
key_out = "/run/rosenpass/keys/worker01"
```

And every time a new key lands in a `key_out` file, the psk container hands it to WireGuard for that peer:

```
wg set flannel-wg peer "$wgpk" preshared-key /run/rosenpass/keys/worker01
```

Deploying it is a single apply:

```
$ kubectl apply -f rosenpass.yaml
$ kubectl -n rosenpass rollout status ds/rosenpass
$ kubectl -n rosenpass logs ds/rosenpass -c psk
05:36:05 worker03: new post-quantum PSK applied
```

Two lessons from the rollout are already folded into the configuration above:

* **One initiator per pair.** At first, both nodes of every pair started exchanges. Two nodes that happened to start in the same second then kept colliding at every two-minute rekey and ended up with different keys, so WireGuard rejected that one link, and DNS lookups from the GPU node failed whenever they went to the CoreDNS replica on the control plane. Giving only the node whose name sorts first the other's `endpoint` removed the collision.
* **Poll lightly.** The first controller listed every node's public key ConfigMap in full every 15 seconds. At half a megabyte per key, that came to 5.6 MB per list and about 27 Mb/s of constant traffic out of the control plane, enough to slow down my home network, especially for the GPU node on Wi-Fi. The controller now asks the Kubernetes API for metadata only, a few kilobytes, and downloads a key only when it changes.

#### The result

On every node, all seven WireGuard peers now carry a pre-shared key from Rosenpass (`wg` only ever prints it as hidden), and a check across all 28 pairs of nodes confirmed that both ends of every pair hold the same key, across two rekeys. Here is the first peer on the GPU node:

```
$ wg show flannel-wg
interface: flannel-wg
  listening port: 51820

peer: dj7RajzJ1d8500SgHPaRsjgsvb6Iz6SGAHQ1d0dLGCU=
  preshared key: (hidden)
  endpoint: 192.168.86.101:51820
  allowed ips: 10.244.1.0/24
  latest handshake: 30 seconds ago
```

| Path | Before | After |
|---|---|---|
| Pod traffic between nodes | VXLAN, unencrypted | WireGuard (X25519) + Rosenpass pre-shared key (Classic McEliece, Kyber) |
| Plain-HTTP Services, between nodes | readable on the LAN | encrypted by the overlay |
| Plain-HTTP Services, within one node | plaintext | still plaintext, but it never leaves the machine |

The applications did not change at all: Dex, JupyterHub and MinIO still speak plain HTTP, but between nodes their traffic now crosses the network inside a post-quantum hybrid tunnel. That protects the path, not the applications: traffic between two pods on the same node never leaves the machine but is still readable there, and the tunnel proves which node a packet came from, not which service sent it. Moving the services themselves to TLS, or to a service mesh with mutual TLS, would close both gaps, and the [addendum](#addendum-mutual-tls-between-services-with-an-istio-ambient-mesh) at the end of this post does exactly that with a service mesh.

### Step 3: Be ready to swap the certificates

Signatures are the half that can wait, and for now they have to: Let's Encrypt does not issue ML-DSA certificates yet, and browsers do not trust them. Post-quantum signatures are also much larger than today's, so the industry is still working out how to keep handshakes small. Until then, the best choice is to keep ECDSA P-256 certificates, which are small and fast, and to make the eventual switch boring. The NSA calls this cryptographic agility: being able to change algorithms without rebuilding the system. Because cert-manager already issues and renews every certificate in the cluster, that switch will be one line per certificate:

```
spec:
  privateKey:
    algorithm: ECDSA      # today; a post-quantum algorithm once Let's Encrypt and browsers support one
    size: 256
```

### Where a Cloudflare Tunnel fits

A Cloudflare Tunnel is often suggested as a shortcut to post-quantum security, and it does help: Cloudflare offers post-quantum key exchange to browsers, `cloudflared` can use it to reach Cloudflare, and the router no longer needs any open ports. But for this private cloud, the public path is already post-quantum at Envoy, so a tunnel would not add post-quantum protection there. It would move where TLS ends, to Cloudflare's edge, which decrypts the traffic before passing it on. And it does nothing for the traffic inside the cluster. It is a good way to close the ports, which is the subject of a later part, not a way to become post-quantum ready.

Congratulations! If you have followed along, you know how post-quantum ready your own private cloud is, and in my case the answer is more than I expected. The big gap the inventory found, plaintext traffic between the nodes, is now closed, and one internal port is left on the list. Keep watching this space!


---

## Addendum: mutual TLS between services with an Istio ambient mesh  ( Dec 12, 2026)

Step 2 left one caveat: the services themselves still speak plain HTTP. The tunnel protects the path between nodes, but traffic between two pods on the same node is readable there, and nothing proves to oauth2-proxy that it is really talking to Dex. A service mesh closes both gaps without changing a single application.

#### TLS and mutual TLS

In the handshake animation above, only the server proves who it is: it presents its certificate and signs the handshake, while the browser stays anonymous. **Mutual TLS (mTLS)** is the same handshake, with the same key exchange and session keys, except that the client presents a certificate and signs too. Both ends of every connection are authenticated.

In a mesh, those certificates name services rather than hostnames. Each one carries a [SPIFFE](https://spiffe.io/) identity built from the pod's Kubernetes service account, such as `spiffe://cluster.local/ns/auth/sa/dex`. The mesh's own certificate authority issues them, keeps them for 24 hours, and rotates them automatically, so there is no certificate to manage per application.

#### How the mesh does it

[Istio](https://istio.io/) in *ambient* mode runs one small proxy per node, called **ztunnel**, instead of a proxy in every pod, which suits the Pis. When a namespace joins the mesh, the `istio-cni` node agent reaches into each pod's network namespace and redirects its traffic to the node's ztunnel. The application keeps sending plain HTTP and never notices:

```
 oauth2-proxy pod                                            Dex pod
   GET dex.auth.svc:5556                                       :5556
        |  redirected inside the pod                             ^  plain HTTP, inside the pod
        v                                                        |
   ztunnel (node A)  ======= mutual TLS, port 15008 =======>  ztunnel (node B)
   identity: auth/default (oauth2-proxy)                      identity: auth/dex
```

Between the two ztunnels runs **HBONE**, an mTLS tunnel on port 15008. Both sides check each other's identity before any data flows. When both pods sit on the same node, ztunnel still checks both identities, and the traffic never leaves the machine. The two layers stack: between nodes, the mTLS connection still travels inside the WireGuard and Rosenpass tunnel from Step 2.

#### Installing Istio

Istio's Helm charts ship inside its release tarball (`istio-1.32.1/manifests/charts/`). Four charts make up ambient mode: the CRDs, the control plane, the CNI node agent and ztunnel:

```
$ helm install istio-base base -n istio-system --create-namespace --wait
$ helm install istiod istio-control/istio-discovery -n istio-system --set profile=ambient --wait
$ helm install istio-cni istio-cni -n istio-system --set profile=ambient --wait
$ helm install ztunnel ztunnel -n istio-system --set env.COMPLIANCE_POLICY=pqc --wait
```

The last setting matters for this post. ztunnel's TLS library supports X25519MLKEM768, but in Istio 1.32.1 it still picks classic X25519 between ztunnels unless `COMPLIANCE_POLICY=pqc` is set. A [change](https://github.com/istio/ztunnel/pull/2310) merged in December 2026 makes the hybrid the default in later releases.

#### Enrolling a namespace

A namespace joins the mesh with a label:

```
$ kubectl label namespace auth istio.io/dataplane-mode=ambient
```

The first attempt taught a lesson. Enrolling a namespace resets connections that were opened before it, so clients that keep connections open, such as the Envoy gateway's connection pools and Dex's connection to the Kubernetes API, failed once per stale connection: sign-in returned errors until I rolled the label back. Restarting the namespace's Deployments and the gateway's Envoy pods right after the label gives everyone fresh connections through the mesh:

```
$ kubectl -n auth rollout restart deployment
$ kubectl -n envoy-gateway-system rollout restart deployment -l gateway.envoyproxy.io/owning-gateway-name=public
```

With that, I enrolled one namespace at a time and checked sign-in, notebooks, KueueViz, MinIO and the public sites after each: `nbviewer`, `auth` (Dex and oauth2-proxy), `jupyterhub`, `kueue-system`, `myminio` and `envoy-gateway-system`. Enrolling the gateway's own namespace means its requests to every backend now travel over mTLS too. The cluster plumbing stays out of the mesh on purpose: Flannel, Rosenpass, MetalLB, cert-manager, and Longhorn, whose storage traffic I would rather not route through a new component.

#### The result

ztunnel's mesh port negotiates the post-quantum hybrid, and with the `pqc` policy it refuses a classic-only offer outright:

```
$ openssl s_client -connect 10.244.1.52:15008 -tls1_3 -groups X25519MLKEM768:X25519:P-256
Negotiated TLS1.3 group: X25519MLKEM768

$ openssl s_client -connect 10.244.1.52:15008 -tls1_3 -groups X25519
... SSL alert number 40 (handshake failure)
```

And every connection between enrolled services now names both ends. A few minutes of ztunnel's logs, counted by caller and callee:

```
  590  myminio/myminio-sa                    -> myminio/myminio-sa      (MinIO's servers, to each other)
   29  envoy-gateway-system/envoy-gateway-…  -> myminio/myminio-sa      (the gateway, serving the website)
   23  envoy-gateway-system/envoy-gateway-…  -> jupyterhub/default      (the gateway, to JupyterHub's proxy)
   20  jupyterhub/hub                        -> jupyterhub/hub
    9  envoy-gateway-system/envoy-gateway-…  -> auth/default            (the gateway, asking oauth2-proxy)
    2  envoy-gateway-system/envoy-gateway-…  -> auth/dex
```

The mesh runs in its default *permissive* mode, which still accepts plain connections from clients outside the mesh, such as the Kubernetes API server calling Kueue's webhooks. Switching to *strict* mode, and adding policies such as "only oauth2-proxy may call Dex", is the natural next step. The files are on [GitHub](https://github.com/Pradeep39/hugo_personalsite/tree/main/private-cloud/part-6/istio).
