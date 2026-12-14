#!/usr/bin/env python3
"""pq-inventory: inventory every encrypted path in a Kubernetes cluster and report which ones already negotiate a
post-quantum hybrid key exchange.

Discovers targets with kubectl (assumes read access to everything; creating one namespace + one pod):
  gateway    every HTTPS/TLS listener hostname on Gateway API gateways (probed at the gateway address with SNI)
  ingress    every TLS host on Ingresses (probed at the ingress address with SNI)
  apiserver  the kube-apiserver endpoints
  etcd       :2379 on control-plane nodes
  kubelet    :10250 on every node
  service    every TCP port of every Service (cluster IP, or the first endpoint for headless Services)
  mesh       ztunnel's HBONE port 15008 on one pod per Istio ambient namespace
  ssh        :22 on every node (BatchMode with a dummy user: stops after key exchange, logs one failed login)
and reports the pod network's encryption from the CNI's own settings (Flannel, Calico, Cilium).

The probes run in a throwaway pod (alpine:3.22: OpenSSL 3.5 + OpenSSH 10) in a temporary namespace that is not in any
mesh. TLS: offers X25519MLKEM768, X25519 and P-256 in TLS 1.3 and records the server's choice; falls back to TLS 1.2;
otherwise classifies the port as plaintext, refused or unreachable. Nothing in the cluster is changed.

usage: pq-inventory.py [--kubeconfig FILE] [--context NAME] [--no-ssh] [--parallel N] [--out report.md] [--keep]
"""
import argparse, collections, json, os, random, string, subprocess, sys, tempfile, time

IMAGE = "alpine:3.22"
ORDER = ["gateway", "ingress", "apiserver", "etcd", "kubelet", "service", "mesh", "ssh"]

ONE_SH = r'''#!/bin/sh
# probe one target: <kind> <name> <host:port> <sni|->   prints kind|name|endpoint|result|detail
kind=$1 name=$2 addr=$3 sni=$4
if [ "$kind" = ssh ]; then
  h=${addr%:*}; p=${addr##*:}
  kx=$(timeout 10 ssh -vv -p "$p" -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
        -o ConnectTimeout=5 pq-inventory@"$h" true 2>&1 | sed -n 's/.*debug1: kex: algorithm: //p' | head -1)
  case "$kx" in *mlkem*|*sntrup*) r=PQ-HYBRID ;; "") r=unreachable ;; *) r=classic ;; esac
  echo "$kind|$name|$addr|$r|${kx:-no SSH key exchange}"; exit 0
fi
set -- -connect "$addr"; [ "$sni" != "-" ] && set -- "$@" -servername "$sni"
out=$(timeout 8 openssl s_client "$@" -tls1_3 -groups X25519MLKEM768:X25519:P-256 </dev/null 2>&1)
grp=$(printf '%s\n' "$out" | sed -n 's/^Negotiated TLS1.3 group: *//p' | head -1)
[ "$grp" = "<NULL>" ] && grp=""
extra=""; printf '%s\n' "$out" | grep -q -i "certificate required" && extra=", client certificate required"
if [ -n "$grp" ]; then
  case "$grp" in *MLKEM*|*mlkem*) r=PQ-HYBRID ;; *) r=classic ;; esac
  echo "$kind|$name|$addr|$r|TLS 1.3, $grp$extra"; exit 0
fi
out2=$(timeout 8 openssl s_client "$@" -tls1_2 </dev/null 2>&1)
if printf '%s\n' "$out2" | grep -q -E "Cipher is [A-Z0-9]"; then
  k=$(printf '%s\n' "$out2" | sed -n 's/^Server Temp Key: *\([^,]*\).*/\1/p' | head -1)
  echo "$kind|$name|$addr|classic|TLS 1.2 only, ${k:-RSA key transport}"; exit 0
fi
if printf '%s\n' "$out" | grep -q -i -E "connect:errno|Connection refused|timed out|connect error|No route"; then
  echo "$kind|$name|$addr|unreachable|no TCP connection"
elif printf '%s\n' "$out" | grep -q -i -E "wrong version number|packet length too long|record layer failure|http request"; then
  echo "$kind|$name|$addr|plaintext|answered with non-TLS bytes"
elif printf '%s\n' "$out" | grep -q -i -E "alert|handshake failure"; then
  a=$(printf '%s\n' "$out" | grep -i -o -E "alert [a-z ]+|alert number [0-9]+" | head -1)
  echo "$kind|$name|$addr|tls-refused|${a:-TLS alert}"
else
  # the port closed on a TLS ClientHello without a TLS or plaintext reply: does it speak plain HTTP?
  h=${addr%:*}; p=${addr##*:}
  resp=$(printf 'GET / HTTP/1.0\r\nHost: %s\r\n\r\n' "$h" | timeout 5 nc "$h" "$p" 2>/dev/null | head -c 12)
  case "$resp" in
    HTTP/*) echo "$kind|$name|$addr|plaintext|plain HTTP" ;;
    *)      echo "$kind|$name|$addr|closed|closed without a TLS or HTTP reply (TLS for other SNI names only, or a non-HTTP protocol)" ;;
  esac
fi
'''

RUN_SH = r'''#!/bin/sh
apk add -q --no-progress openssl openssh-client >/dev/null 2>&1 || { echo "apk failed"; exit 1; }
echo "##tools $(openssl version | cut -d' ' -f1-2), $(ssh -V 2>&1 | cut -d, -f1)"
xargs -n 4 -P "${PARALLEL:-8}" sh /probe/one.sh < /probe/targets.txt
echo "##done"
'''


class Kube:
    def __init__(self, a):
        self.base = ["kubectl"] + (["--kubeconfig", a.kubeconfig] if a.kubeconfig else []) + (["--context", a.context] if a.context else [])

    def run(self, *args, input=None, check=True):
        r = subprocess.run(self.base + list(args), input=input, capture_output=True, text=True)
        if check and r.returncode:
            raise SystemExit(f"kubectl {' '.join(args)} failed: {r.stderr.strip()}")
        return r

    def items(self, *args):
        r = self.run("get", *args, "-o", "json", check=False)
        return json.loads(r.stdout)["items"] if r.returncode == 0 else []   # CRD not installed -> nothing


def discover(k, want_ssh):
    t = []                                                    # (kind, name, host:port, sni)
    add = lambda kind, name, ep, sni="-": t.append((kind, name, ep, sni or "-"))

    # Gateway API: every HTTPS/TLS listener, by hostname (listener hostname, else the attached routes' hostnames)
    routes = k.items("httproutes.gateway.networking.k8s.io", "-A")
    for g in k.items("gateways.gateway.networking.k8s.io", "-A"):
        gns, gname = g["metadata"]["namespace"], g["metadata"]["name"]
        addrs = [a["value"] for a in (g.get("status") or {}).get("addresses") or []]
        if not addrs:
            continue
        for l in g["spec"].get("listeners") or []:
            if l.get("protocol") not in ("HTTPS", "TLS"):
                continue
            hosts = [l["hostname"]] if l.get("hostname") and "*" not in l["hostname"] else []
            if not hosts:
                for r in routes:
                    for p in r["spec"].get("parentRefs") or []:
                        if p.get("name") == gname and p.get("namespace", r["metadata"]["namespace"]) == gns \
                                and p.get("sectionName") in (None, l["name"]):
                            hosts += [h for h in r["spec"].get("hostnames") or [] if "*" not in h]
            for h in sorted(set(hosts)):
                add("gateway", f"{h}@{gns}/{gname}", f"{addrs[0]}:{l['port']}", h)

    # Ingress: every TLS host
    for ing in k.items("ingress", "-A"):
        lb = ing.get("status", {}).get("loadBalancer", {}).get("ingress", [])
        addr = lb[0].get("ip") or lb[0].get("hostname") if lb else None
        if not addr:
            continue
        for tls in ing["spec"].get("tls") or []:
            for h in tls.get("hosts") or []:
                add("ingress", f"{h}@{ing['metadata']['namespace']}/{ing['metadata']['name']}", f"{addr}:443", h)

    # control plane and nodes
    for s in k.items("endpointslices", "-n", "default", "-l", "kubernetes.io/service-name=kubernetes"):
        port = (s.get("ports") or [{"port": 443}])[0]["port"]
        for e in s.get("endpoints") or []:
            for a in e["addresses"]:
                add("apiserver", "kube-apiserver", f"{a}:{port}", "kubernetes.default.svc")
    for n in k.items("nodes"):
        name = n["metadata"]["name"]
        ip = next((a["address"] for a in n["status"]["addresses"] if a["type"] == "InternalIP"), None)
        if not ip:
            continue
        labels = n["metadata"].get("labels", {})
        if "node-role.kubernetes.io/control-plane" in labels or "node-role.kubernetes.io/master" in labels:
            add("etcd", name, f"{ip}:2379")
        add("kubelet", name, f"{ip}:10250")
        if want_ssh:
            add("ssh", name, f"{ip}:22")

    # every TCP Service port
    slices = collections.defaultdict(list)
    for s in k.items("endpointslices", "-A"):
        svc = s["metadata"].get("labels", {}).get("kubernetes.io/service-name")
        for e in s.get("endpoints") or []:
            if (e.get("conditions") or {}).get("ready", True) is not False:
                slices[(s["metadata"]["namespace"], svc)] += e["addresses"]
    for s in k.items("services", "-A"):
        ns, name, spec = s["metadata"]["namespace"], s["metadata"]["name"], s["spec"]
        if spec.get("type") == "ExternalName" or (ns, name) == ("default", "kubernetes"):
            continue
        ip = spec.get("clusterIP")
        if ip in (None, "", "None"):                          # headless: probe the first ready endpoint
            ip = (slices.get((ns, name)) or [None])[0]
            if not ip:
                continue
        for p in spec.get("ports") or []:
            if p.get("protocol", "TCP") == "TCP":
                add("service", f"{ns}/{name}:{p['port']}", f"{ip}:{p['port']}", f"{name}.{ns}.svc")

    # Istio ambient: ztunnel's HBONE port on one running pod per enrolled namespace
    for nsobj in k.items("namespaces", "-l", "istio.io/dataplane-mode=ambient"):
        ns = nsobj["metadata"]["name"]
        pods = [p for p in k.items("pods", "-n", ns) if p["status"].get("phase") == "Running" and p["status"].get("podIP")
                and not p["spec"].get("hostNetwork")]
        if pods:
            add("mesh", f"{ns}/{pods[0]['metadata']['name']}", f"{pods[0]['status']['podIP']}:15008")

    t = [(k_, n.replace(" ", "_"), e, sn) for k_, n, e, sn in t]
    seen, out = set(), []
    for x in t:                                                # one probe per endpoint + SNI
        if (x[2], x[3]) not in seen:
            seen.add((x[2], x[3])); out.append(x)
    return out


def pod_network(k):
    """What encrypts pod traffic between nodes, from the CNI's own settings."""
    notes = []
    nodes = k.items("nodes")
    fl = collections.Counter(n["metadata"].get("annotations", {}).get("flannel.alpha.coreos.com/backend-type") for n in nodes)
    fl.pop(None, None)
    for backend, count in fl.items():
        enc = {"wireguard": "WireGuard (X25519)", "ipsec": "IPsec"}.get(backend, "none: unencrypted")
        notes.append(f"Flannel backend `{backend}` on {count} node(s): {enc}")
    calico = sum(1 for n in nodes if "projectcalico.org/WireguardPublicKey" in n["metadata"].get("annotations", {}))
    if calico:
        notes.append(f"Calico WireGuard keys on {calico} node(s): WireGuard (X25519)")
    for cm in k.items("configmaps", "-n", "kube-system", "--field-selector", "metadata.name=cilium-config"):
        d = cm.get("data", {})
        enc = "WireGuard" if d.get("enable-wireguard") == "true" else "IPsec" if d.get("enable-ipsec") == "true" else "none"
        notes.append(f"Cilium transparent encryption: {enc}")
    for ds in k.items("daemonsets", "-A"):
        if "rosenpass" in ds["metadata"]["name"]:
            notes.append(f"Rosenpass DaemonSet `{ds['metadata']['namespace']}/{ds['metadata']['name']}`: "
                         "post-quantum pre-shared keys mixed into WireGuard")
    return notes or ["no known CNI encryption settings found"]


def run_probes(k, targets, a):
    ns = "pq-inventory-" + "".join(random.choices(string.ascii_lowercase + string.digits, k=5))
    k.run("create", "namespace", ns)
    try:
        with tempfile.TemporaryDirectory() as d:
            for fn, body in (("one.sh", ONE_SH), ("run.sh", RUN_SH),
                             ("targets.txt", "".join(" ".join(x) + "\n" for x in targets))):
                open(os.path.join(d, fn), "w").write(body)
            k.run("-n", ns, "create", "configmap", "probe", *[f"--from-file={os.path.join(d, f)}" for f in os.listdir(d)])
        pod = {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": "probe", "namespace": ns},
               "spec": {"restartPolicy": "Never", "containers": [{
                   "name": "probe", "image": IMAGE, "command": ["sh", "/probe/run.sh"],
                   "env": [{"name": "PARALLEL", "value": str(a.parallel)}],
                   "volumeMounts": [{"name": "probe", "mountPath": "/probe"}]}],
                   "volumes": [{"name": "probe", "configMap": {"name": "probe"}}]}}
        k.run("apply", "-f", "-", input=json.dumps(pod))
        deadline = time.time() + a.timeout
        while time.time() < deadline:
            phase = k.run("-n", ns, "get", "pod", "probe", "-o", "jsonpath={.status.phase}", check=False).stdout
            if phase in ("Succeeded", "Failed"):
                break
            time.sleep(5)
        else:
            raise SystemExit(f"probe pod did not finish in {a.timeout}s (namespace {ns} kept for debugging)")
        return k.run("-n", ns, "logs", "probe").stdout
    finally:
        if not a.keep:
            k.run("delete", "namespace", ns, "--wait=false", check=False)


def report(rows, tools, net, n_targets, mesh_ns=()):
    for r in rows:
        if r[0] == "service" and r[3] == "plaintext" and r[1].split("/")[0] in mesh_ns:
            r[4] += "; in the Istio ambient mesh: meshed callers use mTLS (this probe runs outside the mesh)"
    by = collections.Counter(r[3] for r in rows)
    L = [f"# Post-quantum inventory ({time.strftime('%Y-%m-%d %H:%M %Z')})", "",
         f"{n_targets} endpoints probed with {tools}. Offered in TLS 1.3: X25519MLKEM768, X25519, P-256.", "",
         "| Result | Count |", "|---|---|"]
    for res in ("PQ-HYBRID", "classic", "plaintext", "closed", "tls-refused", "unreachable"):
        if by.get(res):
            L.append(f"| {res} | {by[res]} |")
    L += ["", "## Pod network between nodes", ""] + [f"* {n}" for n in net]
    for kind in ORDER:
        kr = sorted((r for r in rows if r[0] == kind), key=lambda r: (r[3] != "PQ-HYBRID", r[1]))
        if not kr:
            continue
        L += ["", f"## {kind}", "", "| Name | Endpoint | Result | Detail |", "|---|---|---|---|"]
        L += [f"| {r[1]} | {r[2]} | {r[3]} | {r[4]} |" for r in kr]
    weak = [r for r in rows if r[3] == "classic"]
    L += ["", "## Summary", ""]
    L.append(f"* Post-quantum hybrid: {by.get('PQ-HYBRID', 0)}; classic-only encryption: {len(weak)}; "
             f"plaintext: {by.get('plaintext', 0)}.")
    if weak:
        L.append("* Classic-only endpoints (upgrade candidates): " + ", ".join(f"{r[1]}" for r in weak))
    L.append("* `plaintext` ports are protected only by the pod network or a mesh, if at all: see the pod network section.")
    L.append("* `closed` ports hung up on a TLS ClientHello without answering HTTP either: usually TLS that only serves "
             "other SNI names (a gateway), or a non-HTTP protocol such as DNS or gRPC. Check them by hand.")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kubeconfig"); ap.add_argument("--context")
    ap.add_argument("--no-ssh", action="store_true", help="skip the node SSH probes")
    ap.add_argument("--parallel", type=int, default=8, help="probes run at once (default 8)")
    ap.add_argument("--timeout", type=int, default=900, help="seconds to wait for the probe pod (default 900)")
    ap.add_argument("--out", help="also write the markdown report to this file")
    ap.add_argument("--keep", action="store_true", help="keep the temporary namespace (debugging)")
    a = ap.parse_args()
    k = Kube(a)
    targets = discover(k, not a.no_ssh)
    print(f"discovered {len(targets)} endpoints: " +
          ", ".join(f"{c} {kind}" for kind, c in collections.Counter(x[0] for x in targets).items()), file=sys.stderr)
    log = run_probes(k, targets, a)
    tools = next((l[8:] for l in log.splitlines() if l.startswith("##tools ")), "?")
    rows = [l.split("|", 4) for l in log.splitlines() if l.count("|") >= 4 and not l.startswith("##")]
    mesh_ns = [n["metadata"]["name"] for n in k.items("namespaces", "-l", "istio.io/dataplane-mode=ambient")]
    text = report(rows, tools, pod_network(k), len(targets), mesh_ns)
    print(text)
    if a.out:
        open(a.out, "w").write(text)


if __name__ == "__main__":
    main()
