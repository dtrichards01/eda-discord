#!/usr/bin/env python3
"""Compare direct vs corporate-proxy reachability of discord.com."""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from kube import run  # noqa: E402

PROXY = "http://10.158.100.2:8080"
CURL = (
    "curl -sS -o /dev/null -w '%{http_code} t=%{time_connect}\\n' "
    "--connect-timeout 8 --max-time 15 https://discord.com/"
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ssh", default="nokia@100.124.186.51")
    args = ap.parse_args()
    ssh_bin = os.environ.get("EDA_SSH", "ssh")
    ssh = [ssh_bin, "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", args.ssh]
    print("direct (no proxy)")
    r = run(ssh + [CURL], check=False)
    sys.stdout.write(r.stdout or r.stderr or "")
    print("via", PROXY)
    r = run(
        ssh + ["env", "https_proxy=" + PROXY, "http_proxy=" + PROXY, "bash", "-lc", CURL],
        check=False,
    )
    sys.stdout.write(r.stdout or r.stderr or "")
    print("toolbox pod direct")
    r = run(
        ssh
        + [
            "kubectl",
            "-n",
            "eda-system",
            "exec",
            "deploy/eda-toolbox",
            "--",
            "curl",
            "-sS",
            "-o",
            "/dev/null",
            "-w",
            "%{http_code} t=%{time_connect}\\n",
            "--connect-timeout",
            "8",
            "--max-time",
            "15",
            "https://discord.com/",
        ],
        check=False,
    )
    sys.stdout.write(r.stdout or r.stderr or "")
    print("toolbox pod via proxy")
    r = run(
        ssh
        + [
            "kubectl",
            "-n",
            "eda-system",
            "exec",
            "deploy/eda-toolbox",
            "--",
            "env",
            "https_proxy=" + PROXY,
            "http_proxy=" + PROXY,
            "curl",
            "-sS",
            "-o",
            "/dev/null",
            "-w",
            "%{http_code} t=%{time_connect}\\n",
            "--connect-timeout",
            "8",
            "--max-time",
            "15",
            "https://discord.com/",
        ],
        check=False,
    )
    sys.stdout.write(r.stdout or r.stderr or "")


if __name__ == "__main__":
    main()
