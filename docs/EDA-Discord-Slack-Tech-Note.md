# Nokia EDA — Discord bot, notifiers, and Slack guidelines

| | |
|---|---|
| **Document ID** | EDA-CHAT-TN-001 |
| **Document owner** | Darren Richards, Cloud & Enterprise |
| **Status** | Lab tech note |
| **Scope** | Outbound ClusterNotifier (Discord/Slack webhooks), inbound Discord app (`discord.eda.nokia.com` v7), Accept/Reject from chat, Zscaler/Kind localhost:9443 |
| **EDA release** | 26.8.1 |
| **Last updated** | 2026-09-18 |
| **Canonical repo** | https://github.com/dtrichards01/eda-discord |
| **Labs** | **#3 WSL** `kind-eda-demo-wsl2` (`https://127.0.0.1:9443`); **#2 Talos** SSH `nokia@100.124.186.51` (`https://100.124.186.55/`) |
| **YAML** | this repo `pipelines/` (lab copies also under `netbox-eda-lab/pipelines/`) |

This is lab documentation, not Nokia product documentation. Notifiers: [Notifier app](https://docs.eda.dev/latest/apps/notifier/). Pipelines are a different subsystem — see [EDA-PIPE-TD-001](EDA-PipelineDefinitions-Technical-Documentation.md).

**Do not commit** Discord bot tokens, webhook URIs, Slack webhook URLs, or Keycloak passwords. Do not paste them into chat or git.

---

## Purpose

EDA can **push** alarms and query rows to a chat tool, and (with the Discord app) **act** from that chat. This note records what is installed on **#3 WSL** and how to bring the same stack up on **#2 Talos** (corporate HTTP proxy). One Discord application token = **one** live `Bot` CR across clusters.

**Audience:** operators using the EDA-Discord lab guild, and anyone adding Slack later.

---

## Introduction — what we built

This lab puts EDA day-2 ops in Discord so an operator can see drift and close it without the UI. EDA 26.8.1. Live Gateway is **#3 WSL**. Proven September 2026: `/reject` restored `leaf-1` `ethernet-1/1` intended `enable`.

**Outbound (ClusterNotifier).** Disable a leaf interface and alarms plus a deviation card land in `#alarms-events-dcf`. Those webhook cards have no buttons — they are a firehose, not an operator.

**Inbound (Discord app `eda-ops`).** Store app `discord.eda.nokia.com` v7. Three CRs in the fabric namespace: `Bot`, `Notification`, `SlashCommand`. Slash `/alarms-summary` (native card), `/deviations` `/interfaces` `/alarms` (pretty EQL via helper `/pretty` — Nokia `provider.eql` is an ASCII dump with no template), `/reject` `/accept` (helper writes `DeviationAction`).

**Why a helper.** Discord HTTP actions cannot attach EDA auth. Notification callback buttons encode the whole row and hit Discord’s 100-character `custom_id` limit (**400**). `deviation_action.py` listens on `127.0.0.1:18080` in the Discord pod: password-grant, POST `DeviationAction`, short `/rc` `/sc` routes.

**Why a webhook, not a Deployment patch.** Derived Apps revert `kubectl patch` in about three minutes. A mutating webhook injects Zscaler CA (WSL) or `HTTPS_PROXY` (Talos) on Pod CREATE. Discord’s Go Gateway uses `eda-external-trust-bundle` (`eda.nokia.com/ca=external`); it ignores `SSL_CERT_FILE`. `eda-ops` **CONNECTED=true** on WSL after 2026-09-01. One Discord application token = one live `Bot` CR. WSL owns the token; Talos plumbing works through the corporate proxy but must not run a second Bot with the same token.

**Not in this work.** Slack slash or buttons (outbound webhook only, paused). Dual-live WSL + Talos on the same token (guild `/reject` overwrites). MCP chat (`eda-mcp`) and the live alarm OSS WebSocket (`eda-alarm-watch`).

---

## Table of contents

0. [Introduction — what we built](#introduction--what-we-built)
1. [Two integrations (do not conflate them)](#1-two-integrations-do-not-conflate-them)
2. [Lab inventory](#2-lab-inventory)
3. [Guidelines — Discord](#3-guidelines--discord)
4. [Guidelines — Slack](#4-guidelines--slack)
5. [Outbound ClusterNotifier](#5-outbound-clusternotifier)
6. [Inbound Discord bot](#6-inbound-discord-bot)
7. [Accept / Reject from chat](#7-accept--reject-from-chat)
8. [Zscaler and Kind localhost:9443](#8-zscaler-and-kind-localhost9443)
9. [Secrets and namespaces](#9-secrets-and-namespaces)
10. [What not to do](#10-what-not-to-do)
11. [#2 Talos corporate proxy](#11-2-talos-corporate-proxy)

---

## 1. Two integrations (do not conflate them)

| | **A. ClusterNotifier** (notifiers app) | **B. Discord app** (`discord.eda.nokia.com` v7) |
|--|----------------------------------------|--------------------------------------------------|
| Direction | **Outbound only** | **Inbound** bot + optional Notification posts |
| Auth | Shoutrrr URI in `ClusterProvider` (`discord://…` or `slack://…`) | Discord **application bot token** + EDA Keycloak secret |
| CRs | `ClusterProvider` + `ClusterNotifier` in **`eda-system`** | `Bot`, `SlashCommand`, `Notification` in a **user** namespace |
| Buttons / slash commands | None | Yes (EQL, HTTP, workflow, alarm ack) |
| Can it be Slack? | **Yes** — new provider URI, retarget notifiers | **No** — this app is Discord Gateway only |
| Lab webhook provider | `discord-eda-cluster` (already used for alarms) | — |
| Lab bot | — | `eda-ops` (user **eda chat bot**) |

A Discord **Notification** CR cannot send to Slack. A Slack Incoming Webhook cannot register slash commands.

Nokia’s Discord app docs in the catalog are still stubs (“Documentation coming soon”). Behaviour below is from CRDs + lab.

---

## 2. Lab inventory

Guild **EDA-Discord server** (`serverID` `1292924125613916411`).

| Channel | ID | Use |
|---------|-----|-----|
| `general` | `1292924125613916414` | Bot allowed; not the alarm dump |
| `alarms-events-dcf` | `1382710922757541971` | Alarms, deviation cards, Accept/Reject |

| Object | Namespace | Notes |
|--------|-----------|--------|
| `ClusterProvider` `discord-eda-cluster` | `eda-system` | Webhook URI in `spec.uri` — never print |
| `ClusterNotifier` `interface-down-query-to-discord` | `eda-system` | Working alarm feed |
| `ClusterNotifier` `deviations-to-discord` | `eda-system` | YAML `pipelines/discord-deviations-notifier.yaml` |
| `Bot` `eda-ops` | fabric NS only | **#3** `clab-3-tier-leaf-spine-dcgw` **or** **#2** `clab-srl-leaf-spine-dcgw` — never both with the same token |
| Slash `/interfaces` `/deviations` `/alarms` `/accept` `/reject` | same NS as Bot | `/interfaces` etc. are HTTP helper pretty-print (all fields). Nokia `provider.eql` has no template. |
| Notification `deviation-ops` | same NS as Bot | Detail card; slash is the reject path (callback buttons 400 on `custom_id`) |
| Secret `discord-bot-token` (key `token`) | same NS as Bot | Application token, not the webhook |
| Secret `discord-eda-credentials` | `eda-system` + user NS | Keycloak password-grant (same client as MCP). Keys include `clientName` / `clientKey` / `username` / `password` |

User namespaces visible in the EDA UI picker: **`eda`**, **`clab-3-tier-leaf-spine-dcgw`**, `fabric-dc2`. **`eda-system` is hidden** — do not put Bot CRs only there if you want them in the UI.

YAML:

| File | Role |
|------|------|
| `pipelines/discord-ops.yaml` | Bot + slash + Notification (`__FABRIC_NS__`) |
| `pipelines/discord-deviations-notifier.yaml` | Outbound deviation ClusterNotifier (disabled) |

---

## 3. Guidelines — Discord

**Channels**

- Put **alarms and deviations** in `alarms-events-dcf`, not `general`.
- Restrict the Bot with `spec.allowedChannels`. Do not enable `allowDMs` unless you intend DMs.
- ClusterNotifier and the Discord Notification can both post into the same channel; that is OK if the templates are distinct. Expect two styles of message (webhook bot name vs **eda chat bot**).

**Which tool for which job**

| Need | Use |
|------|-----|
| Firehose of alarms when a link drops | ClusterNotifier query/alarm source → Discord webhook |
| List deviations / alarms on demand | Slash `/deviations` `/alarms` (EQL, ephemeral) |
| Accept or reject a deviation **in Discord** | Notification buttons or `/accept` `/reject` — not a `style: link` URL to the EDA UI |
| Drill into one deviation | **Details** button (EQL), not Accept |

**Deviation queries**

- Table: `.namespace.resources.cr.core_eda_nokia_com.v1.deviation`
- Unaccepted rows often **omit** `spec.accepted` rather than set `false`. Filters `where spec.accepted != true`, `= false`, and `not (spec.accepted = true)` returned **zero rows** on 26.8.1 WSL. **Do not add that where clause** until Nokia’s EQL treats omitted bools as false.
- `kubectl get deviations` can be empty while EQL still shows rows. Use EQL (or the Discord Details button).

**Buttons (Notification CRD)**

| Style / action | Behaviour |
|----------------|-----------|
| `success` / `danger` + `http` or `eql` or `workflow` | Stays in Discord (interaction) |
| `style: link` + `url` | Opens a **browser** — operators then hit the EDA login. Do not use this for Accept/Reject |
| `ackAlarm` / `suppressAlarm` | Alarms only, not deviations |
| `workflow` | `workflow:` name string only — **no input mapping in the CRD**. Click context may be passed implicitly; do not rely on it for `DeviationAction` |
| `http` | Generic HTTP. **No** `includeEDAAuth`. Do not put a Bearer token in the CR |

**CRs and the UI**

- Create Bot / SlashCommand / Notification in a **user** namespace the picker can select.
- `tokenRef` has **no namespace** — the Secret must be in the **same** namespace as the Bot.
- Two Bots with one Discord token = two Gateway sessions. Fine for lab; avoid duplicating slash names that Discord would collapse in the guild.

**EQL `where` on Notifications**

EDA Discord does not spawn a new Kubernetes object per event. It posts when the query matches. Keep the query cheap (no heavy joins).

---

## 4. Guidelines — Slack

Slack is **outbound only** in this lab until a dedicated Slack app is written (there is none in the Nokia catalog today).

**Do**

- Create a Slack **Incoming Webhook** for the target channel.
- Convert `https://hooks.slack.com/services/T…/B…/…` to shoutrrr: `slack://T…/B…/…` (scheme `slack`, same three path segments). Optional `?username=EDA`.
- Create a **new** `ClusterProvider` in `eda-system` (e.g. `slack-eda-cluster`) with that `uri`. Do not overwrite `discord-eda-cluster`.
- Point selected `ClusterNotifier` `spec.providers` at the Slack provider **or** list both providers if you want Discord **and** Slack for the same query.
- Keep the URI in a Secret/annotation discipline consistent with Discord: **not in git**.

**Do not**

- Expect Discord Notification buttons or `/accept` to appear in Slack.
- Put the Slack webhook into a Discord `Bot` CR.
- Reuse the Discord application bot token as a Slack token.

**Status:** Slack was requested, then paused pending a webhook URL. **Not implemented** on WSL as of 2026-08-30. When a webhook is provided, add the provider and retarget notifiers; leave the Discord bot as-is.

Product reference: [Notifier — Discord / Slack URI](https://docs.eda.dev/latest/apps/notifier/).

---

## 5. Outbound ClusterNotifier

`ClusterNotifier` + `ClusterProvider` are the Nokia notifiers app (`notifiers.eda.nokia.com`).

Lab alarm path already proven: disable leaf-1 `ethernet-1/1` → BFD/BGP/interface alarms in Discord via `interface-down-query-to-discord`.

Deviations: `deviations-to-discord` uses the **same** `discord-eda-cluster` provider (no new secret). Template tells operators to use Accept/Reject on the **bot** cards (or slash commands), not the webhook message (webhooks have no buttons).

Provider `spec.uri` schemes (shoutrrr): `discord://discord.com/api/webhooks/<id>/<token>`, `slack://T…/B…/…`.

---

## 6. Inbound Discord bot

Install the **Discord** app from the EDA App Store (`discord.eda.nokia.com`). Derived Deployment: do not `kubectl patch` it (reverts in ~3 minutes). See §8.

### 6.1 Bot CR

- `spec.serverID` = guild snowflake
- `spec.tokenRef.name` / `key` = Secret in the same namespace
- `spec.allowedChannels` = channel snowflakes

### 6.2 Slash commands

`metadata.name` is the Discord command (`/accept`, not `/eda-accept`). Providers:

| Provider | Use |
|----------|-----|
| `eql` | Read-only list (`/deviations`, `/alarms`) |
| `http` | Call the loopback helper for Accept/Reject |
| `workflow` | Trigger a `WorkflowDefinition` by name |

Options (`node`, `path`, …) are Discord args. HTTP body/url Go templates are evaluated against those args (`{{ index . "node" }}`).

### 6.3 Notification CR

`sources.query.table` is an EQL table. `fields` are copied into the row map for templates (`{{ index . "spec.nodeEndpoint" }}`). `buttons[]` attach to **new** messages only; editing the CR does not retrofit old Discord messages.

---

## 7. Accept / Reject from chat

Deviations are **read-only**. The write API is **`DeviationAction`** (`core.eda.nokia.com/v1`):

| `actions[].action` | Meaning |
|--------------------|---------|
| `setAccept` | Accept running config (keep the drift as intended) |
| `clearAccept` | Clear a previous accept |
| `reject` | Push intended config back (e.g. re-enable an interface you disabled on the box) |

Required: `spec.nodeEndpoint` + `actions[].path` (optional `recurse`).

The Discord HTTP action cannot attach an EDA Bearer. Slash `/accept` `/reject` call a loopback helper (`deviation_action.py` on `127.0.0.1:18080`) that password-grants and POSTs `DeviationAction` to `eda-api.eda-system.svc`. Short routes `/sc` `/rc` (and `/se` `/re`) with **no** node/path list every deviation in that namespace and apply the action — that keeps Discord button `custom_id` under 100 characters.

**Two Discord surfaces (do not conflate):**

| Surface | What you see | Buttons | Details |
|---------|--------------|---------|---------|
| ClusterNotifier webhook (`deviations-to-discord`) | Username is the webhook, title “Configuration deviation” | No (incoming webhooks cannot) | Intended / running / associated CR |
| Chatbot (`eda chat bot`) `deviation-chat` + `deviation-act` | Bot user posts a detail card and a second card with **Accept** / **Reject** | Yes, on `deviation-act` | Same CR fields on `deviation-chat` |

**Operator procedure (leaf-1 ethernet-1/1)**

One Discord bot token = **one** Bot CR. A second Bot in namespace `eda` with the same token overwrites guild `/reject` so it targeted the empty `eda` namespace (looked like a no-op). Live Bot is only in `clab-3-tier-leaf-spine-dcgw`.

In Discord **EDA-Discord server** → **#alarms-events-dcf**, click the message box, type `/reject`, press Enter. No `node`/`path`. The reply is visible in the channel. That restores intended (`admin-state: enable`). `/accept` keeps running (`disable`).

The orange **Configuration deviation** card is a **webhook**, not the chatbot — it has no buttons. Slash `/reject` is the chatbot reject path.

Do not put `EDA_API_PORT` in the helper process environment as an override: Kubernetes sets `EDA_API_PORT=tcp://…` for Service `eda-api`, which is not an integer port.

---

## 8. Zscaler and Kind localhost:9443

| Problem | Cause | Fix |
|---------|--------|-----|
| `eda-notifier` / Discord webhook `x509: certificate signed by unknown authority` to `discord.com` | Zscaler MITM; derived App strips Deployment `SSL_CERT_FILE` | Mutating webhook injects CA on **Pod CREATE**. `~/Projects/eda-mcp-client/scripts/fix_eda_proxy_ca_trust.sh` |
| Discord bot cannot get a Keycloak token (`connection refused` `[::1]:9443`) | Playground `EngineConfig` `cluster.external` advertises `https://localhost:9443/…/token` | Same sidecar **TCP** `[::]:9443` → `eda-api:443` (TLS end-to-end; SAN includes localhost) |

Sources: `scripts/zscaler-notifier-trust/` (also copied under `eda-mcp-client/scripts/zscaler-notifier-trust/`). `failurePolicy: Ignore` — wait for webhook logs `listening :8443` **and** MutatingWebhook `caBundle` before deleting Discord/notifier pods.

Do **not** `kubectl patch deploy eda-notifier` or `eda-discord`.

After laptop / kind reboot, re-run the trust script (core Deployments lose CA mounts; webhook Deployment is not an EDA App but still needs re-apply on cluster recreate).

---

## 9. Secrets and namespaces

| Secret | Where | Contents (names only) |
|--------|-------|------------------------|
| `discord-bot-token` | Each Bot namespace | key `token` |
| `discord-eda-credentials` | `eda-system` (helper + operator) and user NS if the operator expects it there | `clientName` / `clientKey` / `username` / `password` (aliases `client_id` / `client_secret` may exist) |
| ClusterProvider `uri` | `eda-system` CR | Discord or Slack webhook — treat as a secret |

Create `discord-eda-credentials` from the MCP `.env` (`EDA_MCP_*`) — do not copy those values into YAML in git.

Webhook injects `discord-eda-credentials` into the sidecar as `optional: true` so a missing secret does not block the pod; Accept/Reject then fail until the secret exists.

---

## 10. What not to do

- Do not use Notification `style: link` to “accept in the UI”.
- Do not filter deviations with `spec.accepted != true` until EQL on this release returns rows.
- Do not enable more than one OS-upgrade `PipelineDefinition` at a time (see pipeline tech doc). Unrelated, but do not paste pipeline webhook URIs into Discord CRs either.
- Do not log or commit shoutrrr URIs, bot tokens, or passwords.
- Do not assume Slack Incoming Webhooks give you buttons or slash commands.
- Do not put Bot CRs only in `eda-system` if operators need them in the namespace picker.
- Do not fight derived-app Deployments with kubectl patches.
- Do not run two `Bot` CRs (WSL + Talos, or two namespaces) with the same Discord token.

---

## 11. #2 Talos corporate proxy

k0r4 playground scripts set `https_proxy=http://10.158.100.2:8080`. EngineConfig `cluster.external.proxyMode` is **`None`**, so EDA pods do **not** inherit it.

| Test (2026-08-30) | Result |
|-------------------|--------|
| `curl https://discord.com` on k0r4 | **timeout** |
| same with `https_proxy=http://10.158.100.2:8080` | **HTTP 200** |

Install `notifiers` + `discord` Store apps (`scripts/install_apps.py`), then the mutating webhook (`scripts/install_webhook.py --profile talos`) so `eda-discord` / `eda-notifier` get `HTTPS_PROXY` on **Pod CREATE**. Sidecar `:18080` still posts `DeviationAction`; `:9443` is mainly a Kind/localhost hack (Talos identity is `https://100.124.186.55`).

Pause the WSL `Bot` before applying the Talos `Bot` (`apply_crs.py --pause-wsl-bot`).

Optional firewall allowlist (do **not** edit the egress Word master unless Darren approves): `discord.com`, `gateway.discord.gg`.

---

## Official references

| Topic | URL |
|-------|-----|
| Notifier (Discord / Slack URI) | https://docs.eda.dev/latest/apps/notifier/ |
| EDA REST / Apps API | https://docs.eda.dev/latest/development/api/ |
| Pipelines (separate) | `netbox-eda-lab` EDA-PIPE-TD-001 |
| Zscaler webhook README | `scripts/zscaler-notifier-trust/README.md` |
