#!/bin/sh
set -eu
python3 /webhook/proxy9443.py &
exec python3 /webhook/deviation_action.py
