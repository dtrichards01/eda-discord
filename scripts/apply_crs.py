#!/usr/bin/env python3
"""Render __FABRIC_NS__ and apply Discord CRs. Optionally pause the WSL Bot."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).parent))
from kube import Kube  # noqa: E402

PROFILES = {
    "wsl": {
        "fabric_ns": "clab-3-tier-leaf-spine-dcgw",
        "context": "kind-eda-demo-wsl2",
        "ssh": "",
    },
    "talos": {
        "fabric_ns": "clab-srl-leaf-spine-dcgw",
        "context": "",
        "ssh": "nokia@100.124.186.51",
    },
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=sorted(PROFILES), required=True)
    ap.add_argument("--pause-wsl-bot", action="store_true")
    args = ap.parse_args()
    p = PROFILES[args.profile]
    if args.pause_wsl_bot:
        wsl = Kube("kind-eda-demo-wsl2", "")
        print("delete WSL Bot so the Discord token is free")
        wsl(
            "delete",
            "bot.discord.eda.nokia.com",
            "eda-ops",
            "-n",
            "clab-3-tier-leaf-spine-dcgw",
            "--ignore-not-found",
        )
    raw = (ROOT / "pipelines" / "discord-ops.yaml").read_text(encoding="utf-8")
    raw = raw.replace("\r\n", "\n").replace("__FABRIC_NS__", p["fabric_ns"])
    k = Kube(p["context"], p["ssh"])
    print("apply CRs ns", p["fabric_ns"])
    k.apply(raw)
    notifier = (ROOT / "pipelines" / "discord-deviations-notifier.yaml").read_text(encoding="utf-8").replace("\r\n", "\n")
    k.apply(notifier)
    print(k("get", "bots.discord.eda.nokia.com,slashcommands.discord.eda.nokia.com", "-n", p["fabric_ns"]).stdout)


if __name__ == "__main__":
    main()
