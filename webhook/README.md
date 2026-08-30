# Webhook + Discord helper

Mutating admission webhook for derived Apps `eda-notifier` and `eda-discord`.

| Inject | When |
|--------|------|
| `SSL_CERT_FILE` | #3 WSL Zscaler MITM (`eda-external-proxy-trust-bundle`) |
| `HTTPS_PROXY` | #2 Talos corporate proxy (`EDA_HTTP_PROXY` on ConfigMap `eda-discord-helper`) |
| sidecar `localhost-eda-api` | TCP `:9443` → `eda-api:443` + `deviation_action.py` on `:18080` |

Do not `kubectl patch` those Deployments — the App controller reverts them.

`python:3.13-slim` sidecar (no apt). Recreate the discord pod after ConfigMap updates; kubelet file sync does not reload Python.
