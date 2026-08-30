#!/usr/bin/env python3
"""TCP proxy [::]:9443 -> eda-api.eda-system.svc:443.

Kind/playground Keycloak advertises token_endpoint on https://localhost:9443
(cluster.external). In-cluster apps (eda-discord) then dial [::1]:9443 and get
connection refused. TLS is end-to-end to eda-api (SAN includes localhost).
"""
import select
import socket
import threading

LISTEN_PORT = 9443
TARGET = ("eda-api.eda-system.svc", 443)


def pump(a, b):
    try:
        while True:
            ready, _, _ = select.select([a, b], [], [], 60)
            if not ready:
                continue
            for sock in ready:
                other = b if sock is a else a
                data = sock.recv(65536)
                if not data:
                    return
                other.sendall(data)
    except Exception:
        pass
    finally:
        for sock in (a, b):
            try:
                sock.close()
            except Exception:
                pass


def handle(client):
    try:
        upstream = socket.create_connection(TARGET, timeout=10)
    except Exception as exc:
        print("upstream", exc, flush=True)
        client.close()
        return
    threading.Thread(target=pump, args=(client, upstream), daemon=True).start()
    pump(upstream, client)


def main():
    sock = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
    except Exception:
        pass
    sock.bind(("::", LISTEN_PORT))
    sock.listen(32)
    print("proxy9443 listening [::]:%s -> %s:%s" % (LISTEN_PORT, TARGET[0], TARGET[1]), flush=True)
    while True:
        client, _addr = sock.accept()
        threading.Thread(target=handle, args=(client,), daemon=True).start()


if __name__ == "__main__":
    main()
