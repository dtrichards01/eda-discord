#!/usr/bin/env python3
"""Mutating admission webhook for lab Zscaler / Kind localhost:9443.

- eda-notifier: inject SSL_CERT_FILE from eda-external-proxy-trust-bundle
- eda-discord: inject TCP proxy sidecar [::]:9443 -> eda-api:443 (Keycloak
  token_endpoint is https://localhost:9443; derived Apps revert Deployment patches)
"""
import base64
import json
import os
import ssl
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

MOUNT = "/etc/ssl/certs/external-proxy-trust.pem"
CM = "eda-external-proxy-trust-bundle"
KEY = "trust-bundle.pem"
VOL = "external-proxy-trust"
NOTIFIER_LABELS = {"notifier", "eda-notifier"}
DISCORD_LABEL = "eda-discord"
SIDECAR = "localhost-eda-api"
# python:slim so Keycloak :9443 is up immediately (toolbox image apt-get
# delayed the proxy; notify-manager queried once, failed, and did not retry).
TOOLBOX = "python:3.13-slim"
WH_CM = "eda-zscaler-trust-webhook"
WH_VOL = "zscaler-webhook-scripts"
CREDS_VOL = "discord-eda-credentials"
CREDS_SECRET = "discord-eda-credentials"
DEFAULT_NO_PROXY = (
    "localhost,127.0.0.1,eda-system,.svc,.cluster.local,"
    "10.0.0.0/8,10.244.0.0/16,kubernetes"
)


def proxy_env_vars():
    http = (os.environ.get("EDA_HTTP_PROXY") or "").strip()
    https = (os.environ.get("EDA_HTTPS_PROXY") or http).strip()
    nop = (os.environ.get("EDA_NO_PROXY") or DEFAULT_NO_PROXY).strip()
    if not http:
        return []
    return [
        {"name": "HTTP_PROXY", "value": http},
        {"name": "HTTPS_PROXY", "value": https},
        {"name": "http_proxy", "value": http},
        {"name": "https_proxy", "value": https},
        {"name": "NO_PROXY", "value": nop},
        {"name": "no_proxy", "value": nop},
    ]


def helper_env_vars():
    out = list(proxy_env_vars())
    ns = (os.environ.get("EDA_DISCORD_NS") or "").strip()
    if ns:
        out.append({"name": "EDA_DISCORD_NS", "value": ns})
    return out


def add_env_patches(container_index, existing_env, extra):
    if not extra:
        return []
    have = {e.get("name") for e in (existing_env or []) if isinstance(e, dict)}
    to_add = [e for e in extra if e.get("name") not in have]
    if not to_add:
        return []
    patches = []
    base = "/spec/containers/%s/env" % container_index
    if existing_env is None:
        patches.append({"op": "add", "path": base, "value": []})
    for item in to_add:
        patches.append({"op": "add", "path": base + "/-", "value": item})
    return patches


def ssl_patches_for(pod):
    spec = pod.get("spec") or {}
    containers = spec.get("containers") or []
    if not containers:
        return []
    env = containers[0].get("env")
    patches = []
    if env is None:
        patches.append({"op": "add", "path": "/spec/containers/0/env", "value": []})
        env = []
    patches.extend(add_env_patches(0, env, proxy_env_vars()))
    if any(e.get("name") == "SSL_CERT_FILE" for e in env):
        return patches
    patches.append(
        {
            "op": "add",
            "path": "/spec/containers/0/env/-",
            "value": {"name": "SSL_CERT_FILE", "value": MOUNT},
        }
    )
    patches.append(
        {
            "op": "add",
            "path": "/spec/containers/0/env/-",
            "value": {"name": "GIT_SSL_CAINFO", "value": MOUNT},
        }
    )
    if "volumeMounts" not in containers[0]:
        patches.append(
            {"op": "add", "path": "/spec/containers/0/volumeMounts", "value": []}
        )
    patches.append(
        {
            "op": "add",
            "path": "/spec/containers/0/volumeMounts/-",
            "value": {
                "name": VOL,
                "mountPath": MOUNT,
                "subPath": KEY,
                "readOnly": True,
            },
        }
    )
    vols = spec.get("volumes") or []
    if "volumes" not in spec:
        patches.append({"op": "add", "path": "/spec/volumes", "value": []})
    if not any(v.get("name") == VOL for v in vols):
        patches.append(
            {
                "op": "add",
                "path": "/spec/volumes/-",
                "value": {
                    "name": VOL,
                    "configMap": {
                        "name": CM,
                        "items": [{"key": KEY, "path": KEY}],
                    },
                },
            }
        )
    return patches


def discord_patches_for(pod):
    spec = pod.get("spec") or {}
    containers = spec.get("containers") or []
    if any(c.get("name") == SIDECAR for c in containers):
        patches = []
        if containers:
            patches.extend(
                add_env_patches(0, containers[0].get("env"), proxy_env_vars())
            )
        return patches
    sidecar_env = helper_env_vars()
    sidecar = {
        "name": SIDECAR,
        "image": TOOLBOX,
        "imagePullPolicy": "IfNotPresent",
        "command": ["/bin/sh", "/webhook/start-proxy.sh"],
        "volumeMounts": [
            {
                "name": WH_VOL,
                "mountPath": "/webhook",
                "readOnly": True,
            },
            {
                "name": CREDS_VOL,
                "mountPath": "/eda-creds",
                "readOnly": True,
            },
        ],
        "resources": {
            "requests": {"cpu": "10m", "memory": "64Mi"},
            "limits": {"memory": "256Mi"},
        },
    }
    if sidecar_env:
        sidecar["env"] = sidecar_env
    patches = [
        {"op": "add", "path": "/spec/containers/-", "value": sidecar},
    ]
    if containers:
        patches.extend(add_env_patches(0, containers[0].get("env"), proxy_env_vars()))
    vols = spec.get("volumes") or []
    if "volumes" not in spec:
        patches.append({"op": "add", "path": "/spec/volumes", "value": []})
    if not any(v.get("name") == WH_VOL for v in vols):
        patches.append(
            {
                "op": "add",
                "path": "/spec/volumes/-",
                "value": {
                    "name": WH_VOL,
                    "configMap": {"name": WH_CM, "defaultMode": 493},
                },
            }
        )
    if not any(v.get("name") == CREDS_VOL for v in vols):
        patches.append(
            {
                "op": "add",
                "path": "/spec/volumes/-",
                "value": {
                    "name": CREDS_VOL,
                    "secret": {
                        "secretName": CREDS_SECRET,
                        "optional": True,
                    },
                },
            }
        )
    return patches


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"ok\n"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or "0")
        raw = self.rfile.read(n) if n else b"{}"
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            body = {}
        req = body.get("request") or {}
        obj = req.get("object") or {}
        labels = (obj.get("metadata") or {}).get("labels") or {}
        uid = req.get("uid")
        patch = []
        app = labels.get("eda.nokia.com/app")
        if app in NOTIFIER_LABELS:
            patch = ssl_patches_for(obj)
            if patch:
                print("mutating notifier pod", (obj.get("metadata") or {}).get("name"), flush=True)
        elif app == DISCORD_LABEL:
            # Gateway TLS to discord.com needs the Zscaler CA on WSL; Talos
            # also gets HTTPS_PROXY from discord_patches_for / proxy_env_vars.
            patch = ssl_patches_for(obj)
            patch.extend(discord_patches_for(obj))
            if patch:
                print("mutating discord pod", (obj.get("metadata") or {}).get("name"), flush=True)
        resp = {
            "apiVersion": "admission.k8s.io/v1",
            "kind": "AdmissionReview",
            "response": {"uid": uid, "allowed": True},
        }
        if patch:
            resp["response"]["patchType"] = "JSONPatch"
            resp["response"]["patch"] = base64.b64encode(
                json.dumps(patch).encode()
            ).decode()
        data = json.dumps(resp).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):
        sys.stderr.write("%s\n" % (fmt % args))


def main():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain("/tls/tls.crt", "/tls/tls.key")
    httpd = HTTPServer(("0.0.0.0", 8443), Handler)
    httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
    print("listening :8443", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
