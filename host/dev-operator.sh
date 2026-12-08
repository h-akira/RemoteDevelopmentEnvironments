#!/usr/bin/env bash
set -euo pipefail

if (( EUID != 0 )); then
  exec sudo -- /usr/local/bin/dev-operator "$@"
fi
cd /opt/common-dev
exec env/bin/python -m dev_operator "$@"
