#!/bin/sh
# pq-inventory.sh: inventory every encrypted path in a Kubernetes cluster and report which ones already negotiate a
# post-quantum hybrid key exchange. Needs kubectl (read access to everything, plus creating one namespace and one pod)
# and jq.
#
# Discovers:
#   gateway    every HTTPS/TLS listener hostname on Gateway API gateways (probed at the gateway address with SNI)
#   ingress    every TLS host on Ingresses (probed at the ingress address with SNI)
#   apiserver  the kube-apiserver endpoints
#   etcd       :2379 on control-plane nodes
#   kubelet    :10250 on every node
#   service    every TCP port of every Service (cluster IP, or the first ready endpoint of a headless Service)
#   mesh       ztunnel's HBONE port 15008 on one pod per Istio ambient namespace
#   ssh        :22 on every node (BatchMode with a dummy user: stops after key exchange, logs one failed login)
# and reports the pod network's encryption from the CNI's own settings (Flannel, Calico, Cilium, Rosenpass).
#
# The probes run in a throwaway pod (alpine:3.22: OpenSSL 3.5, OpenSSH 10) in a temporary namespace outside any mesh.
# TLS: offers X25519MLKEM768, X25519 and P-256 in TLS 1.3 and records the server's choice, falls back to TLS 1.2, and
# otherwise classifies the port as plaintext (it answers HTTP), closed, refused or unreachable. Nothing is changed.
#
# usage: pq-inventory.sh [--check] [--context NAME] [--no-ssh] [--parallel N] [--timeout SECONDS] [--out report.md] [--keep]
#        (uses $KUBECONFIG like kubectl does; --check runs only the pre-flight checks)
set -eu

IMAGE=alpine:3.22
PARALLEL=8 SSH=true OUT= KEEP=false CTX= TIMEOUT=900 CHECK_ONLY=false
while [ $# -gt 0 ]; do
  case $1 in
    --no-ssh) SSH=false ;;
    --parallel) PARALLEL=$2; shift ;;
    --timeout) TIMEOUT=$2; shift ;;
    --out) OUT=$2; shift ;;
    --keep) KEEP=true ;;
    --check) CHECK_ONLY=true ;;
    --context) CTX=$2; shift ;;
    -h|--help) sed -n '2,23p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown option: $1 (see --help)" >&2; exit 2 ;;
  esac
  shift
done
k() { if [ -n "$CTX" ]; then kubectl --context "$CTX" "$@"; else kubectl "$@"; fi; }

# ---------------------------------------------------------------- pre-flight: tools, cluster access, permissions
os_flavor() {      # runs in a subshell, so sourcing os-release does not leak variables
  case $(uname -s 2>/dev/null) in
    Darwin) echo macos ;;
    Linux)
      ids=""
      [ -r /etc/os-release ] && ids=" $(. /etc/os-release; echo "${ID:-} ${ID_LIKE:-}") "
      case $ids in
        *" alpine "*) echo alpine ;;
        *" debian "*|*" ubuntu "*) echo debian ;;
        *" fedora "*|*" rhel "*|*" centos "*) echo fedora ;;
        *" arch "*) echo arch ;;
        *suse*) echo suse ;;
        *) echo linux ;;
      esac ;;
    MINGW*|MSYS*|CYGWIN*) echo windows ;;
    *) echo unknown ;;
  esac
}
install_hint() {   # <tool> <flavor>
  case "$1:$2" in
    jq:macos)       echo "brew install jq   (macOS 15 and later ship /usr/bin/jq)" ;;
    jq:debian)      echo "sudo apt-get install -y jq" ;;
    jq:fedora)      echo "sudo dnf install -y jq" ;;
    jq:alpine)      echo "sudo apk add jq" ;;
    jq:arch)        echo "sudo pacman -S jq" ;;
    jq:suse)        echo "sudo zypper install -y jq" ;;
    jq:windows)     echo "winget install jqlang.jq   (or: choco install jq)" ;;
    jq:*)           echo "see https://jqlang.org/download/" ;;
    kubectl:macos)  echo "brew install kubectl" ;;
    kubectl:arch)   echo "sudo pacman -S kubectl" ;;
    kubectl:windows) echo "winget install Kubernetes.kubectl" ;;
    kubectl:debian|kubectl:fedora|kubectl:suse|kubectl:alpine|kubectl:linux)
                    echo "see https://kubernetes.io/docs/tasks/tools/install-kubectl-linux/ (package repository or a direct download)" ;;
    kubectl:*)      echo "see https://kubernetes.io/docs/tasks/tools/" ;;
    *:macos)        echo "it is part of macOS; restore the command line tools with: xcode-select --install" ;;
    *:debian)       echo "sudo apt-get install -y coreutils gawk sed grep" ;;
    *:fedora)       echo "sudo dnf install -y coreutils gawk sed grep" ;;
    *:alpine)       echo "sudo apk add coreutils gawk sed grep" ;;
    *:arch)         echo "sudo pacman -S coreutils gawk sed grep" ;;
    *:suse)         echo "sudo zypper install -y coreutils gawk sed grep" ;;
    *)              echo "install it with your system's package manager (coreutils, awk, sed, grep)" ;;
  esac
}
preflight() {
  flavor=$(os_flavor); fail=0
  echo "pre-flight checks (OS: $flavor)" >&2
  for c in kubectl jq awk sed grep sort mktemp tr head wc uname; do
    if command -v "$c" >/dev/null 2>&1; then :; else
      echo "  MISSING  $c: install with: $(install_hint "$c" "$flavor")" >&2; fail=1
    fi
  done
  if command -v jq >/dev/null 2>&1; then                       # --slurpfile and --argjson need jq 1.5+
    v=$(jq --version 2>/dev/null | sed -n 's/^jq-\([0-9]*\)\.\([0-9]*\).*/\1 \2/p')
    if [ -n "$v" ] && [ "${v% *}" -eq 1 ] && [ "${v#* }" -lt 5 ]; then
      echo "  TOO OLD  jq $(jq --version): needs 1.5 or later: $(install_hint jq "$flavor")" >&2; fail=1
    else echo "  ok       jq $(jq --version 2>/dev/null)" >&2; fi
  fi
  [ "$fail" -eq 0 ] && echo "  ok       kubectl, awk, sed, grep, sort, mktemp, tr, head, wc" >&2
  [ "$fail" -eq 0 ] || { echo "pre-flight failed: install the tools above and run again" >&2; exit 1; }

  if ! k get --raw /version --request-timeout=10s >/dev/null 2>&1; then
    echo "  FAILED   cannot reach the cluster: check KUBECONFIG ($( [ -n "${KUBECONFIG:-}" ] && echo "$KUBECONFIG" || echo "~/.kube/config" ))${CTX:+ and context $CTX}" >&2
    echo "           try: kubectl ${CTX:+--context $CTX }cluster-info" >&2
    exit 1
  fi
  ctx=${CTX:-$(k config current-context 2>/dev/null || echo "?")}
  server=$(k config view --minify ${CTX:+--context "$CTX"} -o jsonpath='{.clusters[0].cluster.server}' 2>/dev/null || echo "?")
  echo "  ok       cluster reachable: context $ctx, API server $server" >&2
  [ "$ctx" = kubernetes-admin@kubernetes ] && \
    echo "           (every kubeadm cluster uses this context name: check the API server to be sure which cluster this is)" >&2

  # required permissions (the probe needs a namespace, a ConfigMap and a pod, and reads its log)
  for perm in "get nodes" "list services --all-namespaces" "list endpointslices.discovery.k8s.io --all-namespaces" \
              "list namespaces" "list pods --all-namespaces" "create namespaces" "delete namespaces" \
              "create configmaps --all-namespaces" "create pods --all-namespaces" "get pods --subresource=log --all-namespaces"; do
    # shellcheck disable=SC2086
    if [ "$(k auth can-i $perm 2>/dev/null)" != yes ]; then
      echo "  DENIED   kubectl auth can-i $perm" >&2; fail=1
    fi
  done
  [ "$fail" -eq 0 ] && echo "  ok       permissions: read nodes, Services, EndpointSlices, pods; create and delete a namespace, ConfigMap, pod" >&2
  [ "$fail" -eq 0 ] || { echo "pre-flight failed: these permissions are needed (a cluster-admin kubeconfig has them)" >&2; exit 1; }

  # optional: missing ones only skip a category
  for perm in "list gateways.gateway.networking.k8s.io --all-namespaces" "list httproutes.gateway.networking.k8s.io --all-namespaces" \
              "list ingresses.networking.k8s.io --all-namespaces" "list daemonsets.apps --all-namespaces"; do
    # shellcheck disable=SC2086
    [ "$(k auth can-i $perm 2>/dev/null)" = yes ] || echo "  note     cannot $perm: that category will be skipped" >&2
  done
  echo "  note     the probe pod pulls $IMAGE and installs openssl/openssh with apk: the cluster needs internet access" >&2
}
preflight
[ "$CHECK_ONLY" = true ] && { echo "pre-flight passed" >&2; exit 0; }
getj() { k get "$@" -o json 2>/dev/null || echo '{"items":[]}'; }   # missing CRD -> no items

T=$(mktemp -d)
NS=
cleanup() {
  [ -n "$NS" ] && [ "$KEEP" = false ] && k delete namespace "$NS" --wait=false >/dev/null 2>&1 || true
  rm -rf "$T"
}
trap cleanup EXIT INT TERM

# ---------------------------------------------------------------- discover targets: "<kind> <name> <host:port> <sni|->"
getj gateways.gateway.networking.k8s.io -A >"$T/gateways.json"
getj httproutes.gateway.networking.k8s.io -A >"$T/routes.json"
getj ingress -A >"$T/ingress.json"
getj endpointslices -n default -l kubernetes.io/service-name=kubernetes >"$T/api.json"
getj endpointslices -A >"$T/eps.json"
getj nodes >"$T/nodes.json"
getj services -A >"$T/services.json"
getj namespaces -l istio.io/dataplane-mode=ambient >"$T/mesh-ns.json"

{
  # Gateway API: each HTTPS/TLS listener, by its hostname, else by the hostnames of the routes attached to it
  jq -r --slurpfile r "$T/routes.json" '
    .items[] | . as $g
    | ((.status.addresses // []) | map(.value) | .[0]) as $addr | select($addr != null)
    | (.spec.listeners // [])[] | select(.protocol == "HTTPS" or .protocol == "TLS") | . as $l
    | (if (($l.hostname // "") != "") and (($l.hostname | contains("*")) | not) then [$l.hostname]
       else [ $r[0].items[] as $rt | ($rt.spec.parentRefs // [])[]
              | select(.name == $g.metadata.name
                       and (.namespace // $rt.metadata.namespace) == $g.metadata.namespace
                       and (.sectionName // $l.name) == $l.name)
              | ($rt.spec.hostnames // [])[] | select(contains("*") | not) ] end)
    | unique[] | "gateway \(.)@\($g.metadata.namespace)/\($g.metadata.name) \($addr):\($l.port) \(.)"' "$T/gateways.json"

  # Ingress: each TLS host
  jq -r '.items[] | . as $i
    | (((.status.loadBalancer.ingress // [])[0]) // {} | (.ip // .hostname)) as $a | select($a != null)
    | (.spec.tls // [])[] | (.hosts // [])[]
    | "ingress \(.)@\($i.metadata.namespace)/\($i.metadata.name) \($a):443 \(.)"' "$T/ingress.json"

  # control plane and nodes
  jq -r '.items[] | ((.ports // [{"port": 443}])[0].port) as $p | (.endpoints // [])[] | .addresses[]
    | "apiserver kube-apiserver \(.):\($p) kubernetes.default.svc"' "$T/api.json"
  jq -r --argjson ssh "$SSH" '.items[] | .metadata.name as $n
    | ([.status.addresses[] | select(.type == "InternalIP") | .address][0]) as $ip | select($ip != null)
    | (.metadata.labels // {}) as $lb
    | (if ($lb | has("node-role.kubernetes.io/control-plane") or has("node-role.kubernetes.io/master"))
         then "etcd \($n) \($ip):2379 -" else empty end),
      "kubelet \($n) \($ip):10250 -",
      (if $ssh then "ssh \($n) \($ip):22 -" else empty end)' "$T/nodes.json"

  # every TCP Service port (headless Services: the first ready endpoint)
  jq -r --slurpfile es "$T/eps.json" '
    ([ $es[0].items[] | select(.metadata.labels["kubernetes.io/service-name"] != null)
       | { key: "\(.metadata.namespace)/\(.metadata.labels["kubernetes.io/service-name"])",
           a: [ (.endpoints // [])[] | select((.conditions.ready // true) != false) | .addresses[] ] } ]
     | group_by(.key) | map({ key: .[0].key, value: (map(.a) | add) }) | from_entries) as $ep
    | .items[] | select(.spec.type != "ExternalName")
    | .metadata.namespace as $ns | .metadata.name as $n | select("\($ns)/\($n)" != "default/kubernetes")
    | (if ((.spec.clusterIP // "None") == "None" or .spec.clusterIP == "") then (($ep["\($ns)/\($n)"] // [])[0])
       else .spec.clusterIP end) as $ip | select($ip != null)
    | (.spec.ports // [])[] | select((.protocol // "TCP") == "TCP")
    | "service \($ns)/\($n):\(.port) \($ip):\(.port) \($n).\($ns).svc"' "$T/services.json"

  # Istio ambient: ztunnel's HBONE port on one running pod per enrolled namespace
  for ns in $(jq -r '.items[].metadata.name' "$T/mesh-ns.json"); do
    getj pods -n "$ns" | jq -r --arg ns "$ns" '[.items[] | select(.status.phase == "Running" and .status.podIP != null
        and (.spec.hostNetwork | not))][0] // empty | "mesh \($ns)/\(.metadata.name) \(.status.podIP):15008 -"'
  done
} | awk '!seen[$3 " " $4]++' >"$T/targets.txt"            # one probe per endpoint + SNI

N=$(wc -l <"$T/targets.txt" | tr -d ' ')
echo "discovered $N endpoints: $(awk '{c[$1]++} END {for (k in c) printf "%s%d %s", (n++ ? ", " : ""), c[k], k}' "$T/targets.txt")" >&2

# ---------------------------------------------------------------- the probe, run inside the pod
cat >"$T/one.sh" <<'EOF'
#!/bin/sh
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
# OpenSSL reports a hybrid as "Negotiated TLS1.3 group" but a classic curve only as "Peer/Server Temp Key"
if [ -z "$grp" ] && printf '%s\n' "$out" | grep -q -E "^(New|Reused), TLSv1\.3"; then
  grp=$(printf '%s\n' "$out" | sed -n -E 's/^(Peer|Server) Temp Key: *//p' | head -1 | sed -E 's/, [0-9]+ bits$//; s/, / /')
fi
extra=""; printf '%s\n' "$out" | grep -q -i "certificate required" && extra=", client certificate required"
if [ -n "$grp" ]; then
  case "$grp" in *MLKEM*|*mlkem*) r=PQ-HYBRID ;; *) r=classic ;; esac
  echo "$kind|$name|$addr|$r|TLS 1.3, $grp$extra"; exit 0
fi
out2=$(timeout 8 openssl s_client "$@" -tls1_2 </dev/null 2>&1)
if printf '%s\n' "$out2" | grep -q -E "Cipher is [A-Z0-9]"; then
  cs=$(printf '%s\n' "$out2" | sed -n -E 's/.*Cipher is ([A-Z0-9_-]+).*/\1/p' | head -1)
  k=$(printf '%s\n' "$out2" | sed -n -E 's/^(Peer|Server) Temp Key: *//p' | head -1 | sed -E 's/, [0-9]+ bits$//; s/, / /')
  case "$cs" in ECDHE*) kx="ECDHE${k:+ $k}" ;; DHE*) kx="DHE" ;; *) kx="RSA key transport, no forward secrecy" ;; esac
  echo "$kind|$name|$addr|classic|TLS 1.2 only, $kx ($cs)"; exit 0
fi
if printf '%s\n' "$out" | grep -q -i -E "connect:errno|Connection refused|timed out|connect error|No route"; then
  echo "$kind|$name|$addr|unreachable|no TCP connection"
elif printf '%s\n' "$out" | grep -q -i -E "wrong version number|packet length too long|record layer failure|http request"; then
  echo "$kind|$name|$addr|plaintext|answered with non-TLS bytes"
elif printf '%s\n' "$out" | grep -q -i -E "alert|handshake failure"; then
  a=$(printf '%s\n' "$out" | grep -i -o -E "alert [a-z ]+|alert number [0-9]+" | head -1)
  echo "$kind|$name|$addr|tls-refused|${a:-TLS alert}"
else
  # it hung up on a TLS ClientHello without a TLS or plaintext reply: does it speak plain HTTP?
  h=${addr%:*}; p=${addr##*:}
  resp=$(printf 'GET / HTTP/1.0\r\nHost: %s\r\n\r\n' "$h" | timeout 5 nc "$h" "$p" 2>/dev/null | head -c 12)
  case "$resp" in
    HTTP/*) echo "$kind|$name|$addr|plaintext|plain HTTP" ;;
    *)      echo "$kind|$name|$addr|closed|closed without a TLS or HTTP reply (TLS for other SNI names only, or a non-HTTP protocol)" ;;
  esac
fi
EOF
cat >"$T/run.sh" <<'EOF'
#!/bin/sh
apk add -q --no-progress openssl openssh-client >/dev/null 2>&1 || { echo "##error apk add failed"; exit 1; }
echo "##tools $(openssl version | cut -d' ' -f1-2), $(ssh -V 2>&1 | cut -d, -f1)"
xargs -n 4 -P "${PARALLEL:-8}" sh /probe/one.sh < /probe/targets.txt
echo "##done"
EOF

# ---------------------------------------------------------------- run it in a throwaway namespace
NS=pq-inventory-$(LC_ALL=C tr -dc 'a-z0-9' </dev/urandom | head -c 5)
k create namespace "$NS" >/dev/null
k -n "$NS" create configmap probe --from-file="$T/one.sh" --from-file="$T/run.sh" --from-file="$T/targets.txt" >/dev/null
k apply -f - >/dev/null <<EOF
apiVersion: v1
kind: Pod
metadata: {name: probe, namespace: $NS}
spec:
  restartPolicy: Never
  containers:
  - name: probe
    image: $IMAGE
    command: ["sh", "/probe/run.sh"]
    env: [{name: PARALLEL, value: "$PARALLEL"}]
    volumeMounts: [{name: probe, mountPath: /probe}]
  volumes: [{name: probe, configMap: {name: probe}}]
EOF
waited=0
until phase=$(k -n "$NS" get pod probe -o jsonpath='{.status.phase}' 2>/dev/null) && { [ "$phase" = Succeeded ] || [ "$phase" = Failed ]; }; do
  [ "$waited" -ge "$TIMEOUT" ] && { echo "probe pod did not finish in ${TIMEOUT}s" >&2; KEEP=true; exit 1; }
  sleep 5; waited=$((waited + 5))
done
k -n "$NS" logs probe >"$T/log.txt"
TOOLS=$(sed -n 's/^##tools //p' "$T/log.txt")
grep -v '^##' "$T/log.txt" | grep '|' >"$T/rows.txt" || true

# ---------------------------------------------------------------- pod network, from the CNI's own settings
{
  jq -r '[.items[].metadata.annotations["flannel.alpha.coreos.com/backend-type"] // empty] | group_by(.)[]
    | "* Flannel backend `\(.[0])` on \(length) node(s): \(if .[0] == "wireguard" then "WireGuard (X25519)"
        elif .[0] == "ipsec" then "IPsec" else "none, unencrypted" end)"' "$T/nodes.json"
  jq -r '[.items[] | select(.metadata.annotations["projectcalico.org/WireguardPublicKey"] != null)] | length
    | select(. > 0) | "* Calico WireGuard keys on \(.) node(s): WireGuard (X25519)"' "$T/nodes.json"
  k -n kube-system get configmap cilium-config -o json 2>/dev/null | jq -r '.data | "* Cilium transparent encryption: \(
      if ."enable-wireguard" == "true" then "WireGuard" elif ."enable-ipsec" == "true" then "IPsec" else "none" end)"' || true
  getj daemonsets -A | jq -r '.items[] | select(.metadata.name | contains("rosenpass"))
    | "* Rosenpass DaemonSet `\(.metadata.namespace)/\(.metadata.name)`: post-quantum pre-shared keys mixed into WireGuard"'
} >"$T/net.md"
[ -s "$T/net.md" ] || echo "* no known CNI encryption settings found" >"$T/net.md"

# ---------------------------------------------------------------- report
MESH_NS=" $(jq -r '[.items[].metadata.name] | join(" ")' "$T/mesh-ns.json") "
awk -F'|' -v OFS='|' -v mesh="$MESH_NS" '
  $1 == "service" && $4 == "plaintext" { split($2, a, "/")
    if (index(mesh, " " a[1] " ")) $5 = $5 "; in the Istio ambient mesh: meshed callers use mTLS (this probe runs outside the mesh)" }
  { print }' "$T/rows.txt" >"$T/rows2.txt"

{
  echo "# Post-quantum inventory ($(date '+%Y-%m-%d %H:%M %Z'))"
  echo
  echo "$N endpoints probed with ${TOOLS:-?}. Offered in TLS 1.3: X25519MLKEM768, X25519, P-256."
  echo
  echo "| Result | Count |"
  echo "|---|---|"
  for r in PQ-HYBRID classic plaintext closed tls-refused unreachable; do
    c=$(awk -F'|' -v r="$r" '$4 == r' "$T/rows2.txt" | wc -l | tr -d ' ')
    [ "$c" -gt 0 ] && echo "| $r | $c |"
  done
  echo
  echo "## Pod network between nodes"
  echo
  cat "$T/net.md"
  for kind in gateway ingress apiserver etcd kubelet service mesh ssh; do
    awk -F'|' -v k="$kind" '$1 == k' "$T/rows2.txt" | grep -q . || continue
    echo
    echo "## $kind"
    echo
    echo "| Name | Endpoint | Result | Detail |"
    echo "|---|---|---|---|"
    awk -F'|' -v k="$kind" '$1 == k { print ($4 == "PQ-HYBRID" ? 0 : 1) "|" $0 }' "$T/rows2.txt" | sort -t'|' -k1,1 -k3,3 \
      | awk -F'|' '{ print "| " $3 " | " $4 " | " $5 " | " $6 " |" }'
  done
  echo
  echo "## Summary"
  echo
  awk -F'|' '{ c[$4]++ } $4 == "classic" { w = w (w ? ", " : "") $2 }
    END { printf "* Post-quantum hybrid: %d; classic-only encryption: %d; plaintext: %d.\n", c["PQ-HYBRID"], c["classic"], c["plaintext"]
          if (w) print "* Classic-only endpoints (upgrade candidates): " w }' "$T/rows2.txt"
  echo "* \`plaintext\` ports are protected only by the pod network or a mesh, if at all: see the pod network section."
  echo "* \`closed\` ports hung up on a TLS ClientHello without answering HTTP either: usually TLS that only serves other"
  echo "  SNI names (a gateway), or a non-HTTP protocol such as DNS or gRPC. Check them by hand."
} >"$T/report.md"

cat "$T/report.md"
[ -n "$OUT" ] && cp "$T/report.md" "$OUT"
exit 0
