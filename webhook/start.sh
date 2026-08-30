#!/bin/bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
if [[ -f /etc/ssl/certs/external-proxy-trust.pem ]]; then
  export SSL_CERT_FILE=/etc/ssl/certs/external-proxy-trust.pem
  export GIT_SSL_CAINFO=/etc/ssl/certs/external-proxy-trust.pem
  export REQUESTS_CA_BUNDLE=/etc/ssl/certs/external-proxy-trust.pem
fi
if ! command -v python3 >/dev/null 2>&1; then
  echo "installing python3"
  apt-get update -qq
  apt-get install -y -qq python3
fi
exec python3 /webhook/server.py
