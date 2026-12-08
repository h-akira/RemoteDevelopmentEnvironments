#!/usr/bin/env bash
# Fixed at VM launch: fetch the current sources and hand over to host/install.sh.
# Arguments are passed on to `docker build`.
set -euo pipefail

cd /
lib=/usr/local/lib/common-dev
staging=/opt/common-dev.new
source /etc/common-dev/source.env

exec 9> /run/common-dev-update.lock
flock --nonblock 9 || { echo "別の更新処理が実行中です。" >&2; exit 1; }

if ! "$lib/env/bin/python" -c 'import oci' 2>/dev/null; then
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends python3-venv
  python3 -m venv "$lib/env"
  "$lib/env/bin/python" -m pip install oci==2.194.0
fi
rm -rf "$staging"
"$lib/env/bin/python" "$lib/fetch.py" "$SOURCE_NAMESPACE" "$SOURCE_BUCKET" "$staging"
bash "$staging/host/install.sh" "$@"
