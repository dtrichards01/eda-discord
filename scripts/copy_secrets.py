#!/usr/bin/env python3
"""Copy Discord secrets WSL → Talos without printing values."""
import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from kube import Kube  # noqa: E402

SRC_CTX = "kind-eda-demo-wsl2"
PAIRS = (
    ("clab-3-tier-leaf-spine-dcgw", "discord-bot-token", "clab-srl-leaf-spine-dcgw"),
    ("eda-system", "discord-eda-credentials", "eda-system"),
    ("eda-system", "discord-bot-token", "eda-system"),
)


def strip_meta(yaml_text, dest_ns):
    keep = []
    skip = False
    for line in yaml_text.splitlines():
        if line.startswith("  resourceVersion:") or line.startswith("  uid:") or line.startswith("  creationTimestamp:"):
            continue
        if line.startswith("  namespace:"):
            keep.append("  namespace: %s" % dest_ns)
            continue
        if line.startswith("status:"):
            skip = True
            continue
        if skip and line and not line.startswith(" "):
            skip = False
        if skip:
            continue
        keep.append(line)
    return "\n".join(keep) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-context", default=SRC_CTX)
    ap.add_argument("--ssh", default="nokia@100.124.186.51")
    args = ap.parse_args()
    src = Kube(args.from_context, "")
    dst = Kube("", args.ssh)
    for src_ns, name, dst_ns in PAIRS:
        r = src("get", "secret", name, "-n", src_ns, "-o", "yaml", check=False)
        if r.returncode:
            print("skip missing %s/%s" % (src_ns, name))
            continue
        body = strip_meta(r.stdout, dst_ns)
        if "data:" not in body:
            raise SystemExit("refusing to apply secret without data: %s" % name)
        dst.apply(body)
        print("applied %s → %s/%s (keys only, values not printed)" % (name, dst_ns, name))


if __name__ == "__main__":
    main()
