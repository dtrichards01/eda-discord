#!/usr/bin/env python3
"""Install mutating webhook + helper ConfigMap. Profiles: wsl | talos."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).parent))
from kube import Kube  # noqa: E402

WH_FILES = (
    "server.py",
    "start.sh",
    "start-proxy.sh",
    "proxy9443.py",
    "deviation_action.py",
)
NS = "eda-system"
HELPER_CM = "eda-discord-helper"
NO_PROXY = (
    "localhost,127.0.0.1,eda-system,.svc,.cluster.local,"
    "10.0.0.0/8,10.244.0.0/16,kubernetes,"
    "100.124.186.51,100.124.186.52,100.124.186.55"
)
PROFILES = {
    "wsl": {
        "fabric_ns": "clab-3-tier-leaf-spine-dcgw",
        "context": "kind-eda-demo-wsl2",
        "ssh": "",
        "http_proxy": "",
    },
    "talos": {
        "fabric_ns": "clab-srl-leaf-spine-dcgw",
        "context": "",
        "ssh": "nokia@100.124.186.51",
        "http_proxy": "http://10.158.100.2:8080",
    },
}


def unix(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")


def _external_cert_count(k):
    import json

    r = k("get", "cm", "eda-external-trust-bundle", "-n", NS, "-o", "json", check=False)
    if r.returncode:
        return 0
    pem = (json.loads(r.stdout).get("data") or {}).get("trust-bundle.pem") or ""
    return pem.count("BEGIN CERTIFICATE")


def publish_external_zscaler_ca(k):
    """Discord Gateway uses eda-external-trust-bundle, not SSL_CERT_FILE.

    trust-manager merges ConfigMaps labeled eda.nokia.com/ca=external (key ca.crt).
    PEM text does not contain the word Zscaler — wait for cert count to rise.
    """
    import json
    import time

    src = k("get", "cm", "eda-zscaler-shadow-ca", "-n", NS, "-o", "json", check=False)
    if src.returncode:
        print("skip external zscaler ca (no eda-zscaler-shadow-ca)")
        return
    pem = ((json.loads(src.stdout).get("data") or {}).get("shadow-trust-bundle.pem") or "").strip()
    if not pem:
        print("skip external zscaler ca (empty pem)")
        return
    if not pem.endswith("\n"):
        pem += "\n"
    before = _external_cert_count(k)
    print("apply eda-zscaler-external-ca (Discord Gateway / eda-external-trust-bundle)")
    k.apply(
        json.dumps(
            {
                "apiVersion": "v1",
                "kind": "ConfigMap",
                "metadata": {
                    "name": "eda-zscaler-external-ca",
                    "namespace": NS,
                    "labels": {"eda.nokia.com/ca": "external"},
                },
                "data": {"ca.crt": pem},
            }
        )
    )
    for i in range(20):
        n = _external_cert_count(k)
        if n > before or (n >= 143 and i >= 2):
            print("external bundle certs %s -> %s" % (before, n))
            return
        print("  wait external bundle", i, "certs", n)
        time.sleep(2)
    print("WARN: eda-external-trust-bundle cert count did not rise (was %s)" % before)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=sorted(PROFILES), required=True)
    ap.add_argument("--context", default="")
    ap.add_argument("--ssh", default="")
    args = ap.parse_args()
    p = dict(PROFILES[args.profile])
    if args.context:
        p["context"] = args.context
    if args.ssh:
        p["ssh"] = args.ssh
    k = Kube(p["context"], p["ssh"])
    wh = ROOT / "webhook"

    fields = {
        "EDA_DISCORD_NS": p["fabric_ns"],
        "EDA_HTTP_PROXY": p["http_proxy"],
        "EDA_HTTPS_PROXY": p["http_proxy"],
        "EDA_NO_PROXY": NO_PROXY,
    }
    data_lines = ["data:"]
    for key, val in fields.items():
        data_lines.append('  %s: "%s"' % (key, val.replace('"', '\\"')))
    print("apply helper ConfigMap")
    k.apply(
        "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: %s\n  namespace: %s\n%s\n"
        % (HELPER_CM, NS, "\n".join(data_lines))
    )
    if args.profile == "wsl":
        publish_external_zscaler_ca(k)

    from_args = ["create", "configmap", "eda-zscaler-trust-webhook", "-n", NS]
    # Remote clusters: stream files via kubectl create --from-file is local-path only.
    # Build a ConfigMap YAML with file contents.
    import base64

    files_b64 = {}
    for name in WH_FILES:
        raw = unix(wh / name).encode()
        files_b64[name] = base64.b64encode(raw).decode()
    parts = [
        "apiVersion: v1",
        "kind: ConfigMap",
        "metadata:",
        "  name: eda-zscaler-trust-webhook",
        "  namespace: %s" % NS,
        "binaryData:",
    ]
    for name, b64 in files_b64.items():
        parts.append("  %s: %s" % (name, b64))
    print("apply webhook scripts ConfigMap")
    k.apply("\n".join(parts) + "\n")

    manifest = unix(wh / "manifest.yaml")
    print("apply webhook manifest")
    k.apply(manifest)

    print("wait TLS secret + listening")
    import time

    ready = False
    for i in range(45):
        sec = k("get", "secret", "eda-zscaler-trust-webhook-tls", "-n", NS, check=False)
        logs = k("logs", "-n", NS, "deploy/eda-zscaler-trust-webhook", "--tail=20", check=False)
        ca = k(
            "get",
            "mutatingwebhookconfiguration",
            "eda-zscaler-trust-webhook",
            "-o",
            "jsonpath={.webhooks[0].clientConfig.caBundle}",
            check=False,
        )
        if sec.returncode == 0 and "listening :8443" in (logs.stdout or "") and (ca.stdout or "").strip():
            ready = True
            break
        print("  poll", i, "secret" if sec.returncode == 0 else "no-secret",
              "listen" if "listening :8443" in (logs.stdout or "") else "not-listen")
        time.sleep(3)
    if not ready:
        sys.stderr.write((logs.stdout or "")[-1500:] + "\n")
        raise SystemExit("webhook not ready")
    print("ok")


if __name__ == "__main__":
    main()
