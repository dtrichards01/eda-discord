#!/usr/bin/env python3
"""kubectl locally or via SSH. Never log secret values."""
import os
import subprocess
import sys


def run(args, input_text=None, check=True):
    r = subprocess.run(
        args,
        input=input_text,
        capture_output=True,
        text=True,
    )
    if check and r.returncode:
        sys.stderr.write((r.stderr or r.stdout or "failed")[:4000] + "\n")
        raise SystemExit(r.returncode)
    return r


class Kube:
    def __init__(self, context="", ssh=""):
        self.context = context
        self.ssh = ssh

    def argv(self, *args):
        kubectl = ["kubectl"]
        if self.context:
            kubectl += ["--context", self.context]
        kubectl += list(args)
        if self.ssh:
            ssh_bin = os.environ.get("EDA_SSH", "ssh")
            return [ssh_bin, "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", self.ssh] + kubectl
        return kubectl

    def __call__(self, *args, input_text=None, check=True):
        return run(self.argv(*args), input_text=input_text, check=check)

    def apply(self, yaml_text):
        return self("apply", "-f", "-", input_text=yaml_text)
