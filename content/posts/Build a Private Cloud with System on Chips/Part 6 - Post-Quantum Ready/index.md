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

The probe is a short script that runs from a pod on one of the Pis. For every endpoint, OpenSSL 3.5 offers the hybrid alongside the classic groups, and the script records which one the server picks:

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
| 25 Service ports inside the cluster | plain HTTP, no encryption at all |

The good news is that none of this took any configuration. The software behind these endpoints already defaults to post-quantum hybrids: Envoy's TLS library at the gateway, Go's standard library throughout Kubernetes, and OpenSSH on the nodes, just as today's browsers do. Every encrypted connection in the private cloud is already post-quantum; not one endpoint fell back to a classic-only key exchange.

### Step 2: Close the plaintext gap inside the cluster

The real gap is not an old algorithm but no algorithm. Dex, oauth2-proxy, JupyterHub, MinIO and Longhorn talk to each other over plain HTTP inside the cluster, and the pod traffic between nodes rode Flannel's VXLAN overlay unencrypted. On a home network that sits behind the router, that is a reasonable trust boundary, but it is also the obvious next step.

Flannel, the cluster's pod network, has a WireGuard backend that encrypts all pod traffic between nodes without touching a single application. A service mesh would also work, at the cost of a sidecar or node proxy on every pod. WireGuard alone is not post-quantum, though: its key exchange is X25519, the same elliptic-curve Diffie-Hellman that the handshake animation above showed falling to Shor's algorithm, so recorded WireGuard traffic is exactly what "harvest now, decrypt later" is after.

#### Rosenpass: post-quantum keys for WireGuard

[Rosenpass](https://rosenpass.eu/) is a key-exchange protocol designed to sit next to WireGuard rather than replace it. Two machines run a Rosenpass handshake alongside their WireGuard tunnel, built entirely from post-quantum key encapsulation: Classic McEliece, a code-based scheme with more than four decades of cryptanalysis behind it, protects each machine's long-term identity key, and Kyber, the lattice scheme standardized as ML-KEM in FIPS 203, adds a fresh key to every exchange. The shared secret that comes out is handed to WireGuard as a *pre-shared key*, a slot WireGuard has always had: it mixes that key into its own handshake, next to its X25519 exchange. Rosenpass replaces the key every two minutes, and its protocol has been formally analysed with the ProVerif protocol verifier.

The division of labour is the same hybrid idea as X25519MLKEM768 in the browser. WireGuard brings the fast, battle-tested classic security, Rosenpass brings the post-quantum security, and an attacker has to break both to read the traffic. Rosenpass also fails closed: if two machines stop completing exchanges, after three minutes it overwrites their key with random bytes, so the tunnel stops instead of quietly carrying on with classic protection only.

#### Switching Flannel to WireGuard without dropping traffic

One line in Flannel's ConfigMap (`kube-flannel-cfg` in the `kube-flannel` namespace) selects the backend:

```
net-conf.json: |
  {
    "Network": "10.244.0.0/16",
    "Backend": { "Type": "wireguard" }
  }
```

After a rolling restart of the Flannel DaemonSet, every node has a `flannel-wg` device with a WireGuard peer for each of the other seven nodes. A rolling restart would normally cut traffic between nodes that are still on different backends, but Flannel leaves the old VXLAN device `flannel.1` and its routes behind, and those per-node routes are more specific than WireGuard's single route for the whole pod network, so traffic kept flowing over VXLAN while the nodes switched. With every node on WireGuard, I deleted `flannel.1` on all eight nodes at once (`ip link del flannel.1`, run inside each node's Flannel pod), and pod traffic moved to WireGuard in about a second. Longhorn, which replicates volumes between nodes over the pod network, stayed healthy throughout.

#### Rosenpass on every node

Rosenpass is not a Kubernetes add-on, so it runs as a DaemonSet on the host network, with three small containers built from stock images:

* **rosenpass**: the project's own multi-arch image, pinned by digest (the latest release ships no ARM Linux build). It generates the node's keypair once, keeps it on the node, and writes every exchanged key to a file.
* **controller**: a short Python script. It publishes the node's Rosenpass public key as a ConfigMap (Classic McEliece public keys are about half a megabyte each), and builds the Rosenpass configuration for the other nodes from those ConfigMaps and from the IP address and WireGuard key that Flannel already records on each node.
* **psk**: the Flannel image, for its `wg` tool. Whenever Rosenpass writes a new key, it sets that key as the pre-shared key for the matching peer on `flannel-wg`. It never creates peers, which stay Flannel's job, and it puts the keys back if Flannel recreates the device on a restart.

One lesson from the rollout: at first, both nodes of every pair started exchanges. Two nodes that happened to start in the same second then kept colliding at every two-minute rekey and ended up with different keys, so WireGuard rejected that one link, and DNS lookups from the GPU node failed whenever they went to the CoreDNS replica on the control plane. Making exactly one node of each pair the initiator, the one whose name sorts first, removed the collision.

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

The applications did not change at all: Dex, JupyterHub and MinIO still speak plain HTTP, but between nodes their traffic now crosses the network inside a post-quantum hybrid tunnel. That protects the path, not the applications: traffic between two pods on the same node never leaves the machine but is still readable there, and the tunnel proves which node a packet came from, not which service sent it. Moving the services themselves to TLS, or to a service mesh with mutual TLS, would close both gaps, and that is a step for a later part.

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

Congratulations! If you have followed along, you know how post-quantum ready your own private cloud is, and in my case the answer is: more than I expected, and the one gap the inventory found is now closed. Keep watching this space!
