#!/usr/bin/env python3
"""Pod-local helper: Discord HTTP buttons/slash commands -> DeviationAction.

Listens on loopback :18080 only. Uses Keycloak password grant against
eda-api.eda-system.svc (same creds as the Discord bot) then POSTs
DeviationAction. Never logs secrets.
"""
import json
import os
import ssl
import sys
import uuid
from http.client import HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

LISTEN_PORT = 18080
CREDS_DIR = os.environ.get("EDA_DISCORD_CREDS_DIR", "/eda-creds")
API_HOST = "eda-api.eda-system.svc"
API_PORT = 443
TOKEN_PATH = (
    "/core/proxy/v1/identity/realms/eda/protocol/openid-connect/token"
)
DA_PATH = "/apps/core.eda.nokia.com/v1/namespaces/{ns}/deviationactions"
ALLOWED = {"setAccept", "clearAccept", "reject"}


def fabric_ns():
    return os.environ.get("EDA_DISCORD_NS") or "clab-3-tier-leaf-spine-dcgw"


def short_routes():
    fns = fabric_ns()
    return {
        "/sc": ("setAccept", fns),
        "/se": ("setAccept", "eda"),
        "/rc": ("reject", fns),
        "/re": ("reject", "eda"),
        "/cc": ("clearAccept", fns),
        "/ce": ("clearAccept", "eda"),
    }


# Full-table EQL (no fields[] projection). Helper pretty-prints every key.
PRETTY_EQL = {
    "if": ".namespace.node.srl.interface",
    "dev": ".namespace.resources.cr.core_eda_nokia_com.v1.deviation",
    "alm": ".namespace.alarms.v1.current-alarm",
}
DISCORD_MSG = 1900
CTX = ssl._create_unverified_context()


def read_cred(*names):
    for name in names:
        path = os.path.join(CREDS_DIR, name)
        try:
            with open(path, encoding="utf-8") as f:
                val = f.read().strip()
            if val:
                return val
        except FileNotFoundError:
            continue
    return ""


def token():
    client_id = read_cred("clientName", "client_id", "clientID")
    client_secret = read_cred("clientKey", "client_secret")
    username = read_cred("username")
    password = read_cred("password")
    missing = [
        n
        for n, v in (
            ("clientName", client_id),
            ("clientKey", client_secret),
            ("username", username),
            ("password", password),
        )
        if not v
    ]
    if missing:
        raise RuntimeError("missing cred files: %s" % ",".join(missing))
    body = (
        "grant_type=password&scope=openid"
        "&client_id=%s&client_secret=%s&username=%s&password=%s"
        % (
            _q(client_id),
            _q(client_secret),
            _q(username),
            _q(password),
        )
    ).encode()
    conn = HTTPSConnection(API_HOST, API_PORT, context=CTX, timeout=20)
    try:
        conn.request(
            "POST",
            TOKEN_PATH,
            body=body,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Host": "localhost:9443",
                "Connection": "close",
            },
        )
        resp = conn.getresponse()
        raw = resp.read()
        if resp.status != 200:
            raise RuntimeError("token http %s (%s bytes)" % (resp.status, len(raw)))
        access = json.loads(raw.decode()).get("access_token") or ""
        if not access:
            raise RuntimeError("token response had no access_token")
        return access
    finally:
        conn.close()


def _q(s):
    from urllib.parse import quote_plus

    return quote_plus(s)


def eda_request(method, path, access, body=None, extra_headers=None):
    data = body.encode() if isinstance(body, str) else body
    conn = HTTPSConnection(API_HOST, API_PORT, context=CTX, timeout=30)
    try:
        headers = {
            "Authorization": "Bearer " + access,
            "Accept": "application/json",
            "Host": "localhost:9443",
            "Connection": "close",
        }
        if extra_headers:
            headers.update(extra_headers)
        if data is not None:
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=headers)
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


def _fmt_val(v):
    if v is None or v == "":
        return "—"
    if isinstance(v, (dict, list)):
        dumped = json.dumps(v, ensure_ascii=False, indent=2)
        return "\n```json\n%s\n```" % dumped
    return str(v)


def format_eql_rows(title, rows):
    """Vertical key/value dump. Every field on each included row is kept."""
    lines = ["**%s**  (%s row%s)" % (title, len(rows), "" if len(rows) == 1 else "s"), ""]
    lead = (
        ".namespace.node.name",
        "name",
        "metadata.name",
        "spec.nodeEndpoint",
        "type",
    )
    chunks = []
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            chunks.append("### %s\n%s\n" % (i, _fmt_val(row)))
            continue
        keys = [k for k in lead if k in row] + sorted(k for k in row if k not in lead)
        head = row.get("name") or row.get("metadata.name") or row.get("type") or str(i)
        node = row.get(".namespace.node.name") or row.get("spec.nodeEndpoint") or ""
        label = ("`%s` " % node if node else "") + "**%s**" % head
        block = ["### %s. %s" % (i, label)]
        for k in keys:
            block.append("`%s`: %s" % (k, _fmt_val(row.get(k))))
        chunks.append("\n".join(block) + "\n")
    used = 0
    shown = 0
    out = [lines[0], ""]
    budget = DISCORD_MSG - 80
    for ch in chunks:
        if sum(len(x) + 1 for x in out) + len(ch) > budget:
            break
        out.append(ch)
        shown += 1
        used += 1
    text = "\n".join(out).rstrip()
    if shown < len(rows):
        text += "\n\n_Showing %s of %s rows (Discord message cap). Each row has all fields._" % (
            shown,
            len(rows),
        )
    return text


def pretty_eql(kind, ns=""):
    eql = PRETTY_EQL.get(kind) or ""
    if not eql:
        raise RuntimeError("unknown pretty table %s" % kind)
    ns = ns or fabric_ns()
    access = token()
    path = "/core/query/v1/eql?query=" + quote(eql, safe="")
    status, raw = eda_request("GET", path, access, extra_headers={"namespace": ns})
    if status != 200:
        raise RuntimeError("eql http %s (%s)" % (status, raw[:200]))
    payload = json.loads(raw.decode()) if raw else {}
    rows = payload.get("data")
    if rows is None:
        rows = payload.get("items") or []
    if not isinstance(rows, list):
        rows = [payload]
    return format_eql_rows(eql, rows)


def list_deviations(ns, access):
    status, raw = eda_request(
        "GET",
        "/apps/core.eda.nokia.com/v1/namespaces/%s/deviations" % ns,
        access,
    )
    if status != 200:
        raise RuntimeError("list deviations http %s (%s)" % (status, raw[:200]))
    items = json.loads(raw.decode()).get("items") or []
    out = []
    for it in items:
        spec = it.get("spec") or {}
        node = spec.get("nodeEndpoint") or ""
        path = spec.get("path") or ""
        if node and path:
            out.append((node, path, (it.get("metadata") or {}).get("name") or ""))
    return out


def post_deviation_action(ns, node, path, action, access=None):
    if access is None:
        access = token()
    name = "discord-%s-%s" % (action.lower(), uuid.uuid4().hex[:10])
    payload = {
        "apiVersion": "core.eda.nokia.com/v1",
        "kind": "DeviationAction",
        "metadata": {"name": name, "namespace": ns},
        "spec": {
            "nodeEndpoint": node,
            "actions": [{"action": action, "path": path}],
        },
    }
    status, raw = eda_request(
        "POST", DA_PATH.format(ns=ns), access, json.dumps(payload)
    )
    return status, name, raw


def act_deviations(ns, action, node="", path=""):
    access = token()
    if node and path:
        targets = [(node, path, "")]
    else:
        targets = list_deviations(ns, access)
        if not targets:
            return {
                "ok": True,
                "status": 200,
                "action": action,
                "namespace": ns,
                "acted": 0,
                "message": "no deviations in namespace",
            }
    results = []
    all_ok = True
    last_status = 200
    for tnode, tpath, dname in targets:
        print(
            "deviation-action",
            action,
            "ns",
            ns,
            "node",
            tnode,
            "path",
            tpath,
            "cr",
            dname,
            flush=True,
        )
        status, name, raw = post_deviation_action(ns, tnode, tpath, action, access)
        ok = 200 <= status < 300
        all_ok = all_ok and ok
        last_status = status
        preview = raw[:300].decode("utf-8", errors="replace")
        print("deviation-action result", status, name, flush=True)
        results.append(
            {
                "ok": ok,
                "status": status,
                "name": name,
                "deviation": dname,
                "nodeEndpoint": tnode,
                "path": tpath,
                "eda": preview,
            }
        )
    return {
        "ok": all_ok,
        "status": last_status if all_ok else last_status,
        "action": action,
        "namespace": ns,
        "acted": len(results),
        "results": results,
    }


def parse_request(handler):
    parsed = urlparse(handler.path)
    qs = {k: (v[-1] if v else "") for k, v in parse_qs(parsed.query).items()}
    if handler.headers.get("Content-Length"):
        n = int(handler.headers.get("Content-Length") or "0")
        raw = handler.rfile.read(n) if n else b""
        ctype = (handler.headers.get("Content-Type") or "").split(";")[0].strip()
        if ctype == "application/json" and raw:
            try:
                qs.update({k: str(v) for k, v in json.loads(raw.decode()).items() if v is not None})
            except json.JSONDecodeError:
                pass
        elif raw and not qs.get("path"):
            text = raw.decode("utf-8", errors="replace")
            extra = parse_qs(text)
            for k, v in extra.items():
                if v and k not in qs:
                    qs[k] = v[-1]
    action = qs.get("action") or qs.get("a") or ""
    ns = qs.get("namespace") or qs.get("ns") or qs.get("n") or ""
    aliases = {
        "c": fabric_ns(),
        "e": "eda",
        "t": "clab-srl-leaf-spine-dcgw",
        "w": "clab-3-tier-leaf-spine-dcgw",
    }
    ns = aliases.get(ns, ns)
    node = qs.get("nodeEndpoint") or qs.get("node") or qs.get("o") or ""
    path = qs.get("path") or qs.get("p") or ""
    return action, ns, node, path


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stderr.write("%s\n" % (fmt % args))

    def _send(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_text(self, code, text):
        data = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        route = parsed.path.rstrip("/") or "/"
        if route in ("/health", "/"):
            self._send(200, {"ok": True})
            return
        if route == "/pretty":
            qs = {k: (v[-1] if v else "") for k, v in parse_qs(parsed.query).items()}
            kind = qs.get("t") or qs.get("table") or ""
            ns = qs.get("ns") or qs.get("namespace") or ""
            try:
                self._send_text(200, pretty_eql(kind, ns))
            except Exception as exc:
                print("pretty-eql failed:", type(exc).__name__, exc, flush=True)
                self._send_text(502, "eql failed: %s" % exc)
            return
        self._handle()

    def do_POST(self):
        self._handle()

    def _handle(self):
        route = urlparse(self.path).path.rstrip("/") or "/"
        if route in ("/health", "/"):
            self._send(200, {"ok": True})
            return
        action, ns, node, path = parse_request(self)
        routes = short_routes()
        if route in routes:
            sa, sn = routes[route]
            action = action or sa
            ns = ns or sn
        elif route not in ("/deviation-action",):
            self._send(404, {"error": "not found"})
            return
        if action not in ALLOWED:
            self._send(400, {"error": "action must be setAccept, clearAccept, or reject"})
            return
        if not ns:
            self._send(400, {"error": "namespace is required"})
            return
        try:
            body = act_deviations(ns, action, node, path)
        except Exception as exc:
            print("deviation-action failed:", type(exc).__name__, exc, flush=True)
            self._send(502, {"error": "eda request failed", "detail": str(exc)})
            return
        code = 200 if body.get("ok") else int(body.get("status") or 500)
        if code < 200 or code > 599:
            code = 500
        self._send(code, body)


def main():
    # Loopback only: Discord HTTP actions in this pod use 127.0.0.1:18080.
    # Do not read EDA_API_PORT from the environment — Kubernetes injects
    # EDA_API_PORT=tcp://... for Service eda-api.
    addr = ("127.0.0.1", LISTEN_PORT)
    httpd = ThreadingHTTPServer(addr, Handler)
    print("deviation-action listening %s:%s" % addr, flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
