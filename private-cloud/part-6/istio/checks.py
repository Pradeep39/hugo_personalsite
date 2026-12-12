# Health checks run after each namespace enrollment: public hostnames through Envoy (192.168.86.8, real SNI) and
# in-cluster Services. Prints one line; any value other than the baseline means stop and roll back.
import socket, ssl, urllib.request as u
def pub(host, path):
    try:
        t = ssl.create_default_context().wrap_socket(socket.create_connection(("192.168.86.8", 443), 8), server_hostname=host)
        t.sendall(f"GET {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode())
        return t.recv(40).split(b"\r\n")[0].split()[1].decode()
    except Exception as e:
        return "ERR"
def svc(url):
    try:
        return str(u.urlopen(url, timeout=6).status)
    except Exception as e:
        return "ERR"
r = {
  "dex-discovery": pub("auth.pradeepr.cloud", "/dex/.well-known/openid-configuration"),
  "notebooks": pub("notebooks.pradeepr.cloud", "/"),
  "kueueviz": pub("kueueviz.pradeepr.cloud", "/"),
  "sites": pub("sites.pradeepr.cloud", "/"),
  "minio-site": pub("minio.pradeepr.cloud", "/mysite/public/index.html"),
  "nbviewer": pub("nbviewer.pradeepr.cloud", "/faq"),
  "pradeepr.cloud": pub("pradeepr.cloud", "/"),
  "ananyareddy.com": pub("ananyareddy.com", "/"),
  "svc:dex": svc("http://dex.auth.svc:5556/dex/healthz"),
  "svc:hub": svc("http://hub.jupyterhub.svc:8081/hub/health"),
  "svc:minio": svc("http://minio.myminio.svc/minio/health/live"),
  "svc:nbviewer": svc("http://nbviewer.nbviewer.svc:8080/faq"),
}
print(" ".join(f"{k}={v}" for k, v in r.items()))
