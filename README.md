# EDA Discord (bot + ClusterNotifier helper)

Canonical repo for Nokia EDA **Discord app** (`discord.eda.nokia.com`) and the
lab mutating webhook that derived Apps need (Zscaler CA, corporate HTTP proxy,
loopback `DeviationAction` helper).

**GitHub:** https://github.com/dtrichards01/eda-discord  
**Do not commit** bot tokens, webhook URIs, or Keycloak passwords.

| Cluster | kubectl | Fabric namespace | Discord.com egress |
|---------|---------|------------------|--------------------|
| **#3 WSL** Kind | `kind-eda-demo-wsl2` | `clab-3-tier-leaf-spine-dcgw` | Zscaler MITM → inject `SSL_CERT_FILE` |
| **#2 Talos** | SSH `nokia@100.124.186.51` | `clab-srl-leaf-spine-dcgw` | Corporate forward proxy `http://10.158.100.2:8080` → inject `HTTPS_PROXY` |

One Discord **application token** = **one** live `Bot` CR. WSL and Talos cannot
both run `eda-ops` with the same token (guild `/reject` overwrites).

Tech note: [docs/EDA-Discord-Slack-Tech-Note.md](docs/EDA-Discord-Slack-Tech-Note.md) (EDA-CHAT-TN-001) — start with **Introduction — what we built**.

## Layout

| Path | Role |
|------|------|
| `webhook/` | Mutating webhook + `deviation_action.py` (`:18080`) |
| `pipelines/` | Bot / SlashCommand / Notification / ClusterNotifier YAML |
| `scripts/install_webhook.py` | ConfigMap + webhook + helper CM (proxy / fabric NS) |
| `scripts/install_apps.py` | AppInstaller for `discord` + `notifiers` v7 |
| `scripts/copy_secrets.py` | Copy secrets between clusters (never prints values) |
| `scripts/apply_crs.py` | Render `__FABRIC_NS__` and apply Bot/slash |
| `scripts/probe_egress.py` | Direct vs proxy `https://discord.com/` |

## Talos (#2)

```bash
# on k0r4, with corporate proxy for App Store Git
export https_proxy=http://10.158.100.2:8080
export http_proxy=http://10.158.100.2:8080
# from this repo
python3 scripts/probe_egress.py --ssh nokia@100.124.186.51
python3 scripts/install_apps.py --ssh nokia@100.124.186.51
python3 scripts/install_webhook.py --profile talos --ssh nokia@100.124.186.51
python3 scripts/copy_secrets.py --from-context kind-eda-demo-wsl2 --ssh nokia@100.124.186.51
# pauses WSL Bot so the token is free
python3 scripts/apply_crs.py --profile talos --ssh nokia@100.124.186.51 --pause-wsl-bot
```

Direct `curl https://discord.com` from k0r4 **times out**. Through
`http://10.158.100.2:8080` it returns **200**. EngineConfig `proxyMode: None`
so pods do not inherit that proxy unless the webhook injects it.

## WSL (#3)

```bash
python3 scripts/install_webhook.py --profile wsl --context kind-eda-demo-wsl2
# Apps already installed. Secrets already present.
python3 scripts/apply_crs.py --profile wsl --context kind-eda-demo-wsl2
```

After laptop reboot: `~/Projects/eda-mcp-client/scripts/fix_eda_proxy_ca_trust.sh`
then this webhook (or re-run `install_webhook.py --profile wsl`).
