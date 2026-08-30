#!/usr/bin/env python3
"""Install Discord + notifiers Store apps (v7) via AppInstaller."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from kube import Kube  # noqa: E402

YAML = """apiVersion: appstore.eda.nokia.com/v1
kind: AppInstaller
metadata:
  name: install-discord-notifiers
  namespace: eda-system
spec:
  dryRun: false
  operation: install
  apps:
    - appId: notifiers.eda.nokia.com
      catalog: eda-catalog-builtin-apps
      version:
        type: semver
        value: v7.0.0
    - appId: discord.eda.nokia.com
      catalog: eda-catalog-builtin-apps
      version:
        type: semver
        value: v7.0.0
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ssh", default="nokia@100.124.186.51")
    ap.add_argument("--context", default="")
    args = ap.parse_args()
    k = Kube(args.context, args.ssh)
    k("delete", "appinstallers.appstore.eda.nokia.com", "install-discord-notifiers",
      "-n", "eda-system", "--ignore-not-found")
    print("apply AppInstaller discord+notifiers v7")
    k.apply(YAML)
    print(k("get", "appinstallers.appstore.eda.nokia.com", "install-discord-notifiers", "-n", "eda-system").stdout)


if __name__ == "__main__":
    main()
