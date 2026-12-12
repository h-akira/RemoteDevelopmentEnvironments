#!/usr/bin/env bash
# Run the real bootstrap, fetch and install scripts in a throwaway container with stubbed system commands.
set -euo pipefail

cd "$(cd -- "$(dirname -- "$0")/.." && pwd -P)"
docker run --rm --interactive --network none \
  --volume "$PWD/host:/repo/host:ro" --volume "$PWD/container:/repo/container:ro" \
  --volume "$PWD/terraform/modules/dev_environment/bootstrap:/repo/bootstrap:ro" \
  python:3.12-slim bash -euo pipefail <<'INNER'
lib=/usr/local/lib/common-dev
mkdir -p /bucket /stubs "$lib/env/bin" /etc/common-dev /fake/oci /state
cp /repo/bootstrap/* "$lib/"
cp -r /repo/host /repo/container /bucket/
printf 'SOURCE_NAMESPACE=namespace\nSOURCE_BUCKET=bucket\n' > /etc/common-dev/source.env
printf 'DEV_DATA_DEVICE=/dev/x\nINITIALIZE_DATA_VOLUME=false\n' > /etc/common-dev/volume.env

# Object Storage backed by /bucket.
cat > /fake/oci/__init__.py <<'PY'
from pathlib import Path
from types import SimpleNamespace as N
class ServiceError(Exception): pass
class Client:
  def __init__(self, config, **kwargs): pass
  def list_objects(self, namespace, bucket, start=None):
    names = sorted(p.relative_to("/bucket").as_posix() for p in Path("/bucket").rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    return N(data=N(objects=[N(name=n) for n in names], next_start_with=None))
  def get_object(self, namespace, bucket, name):
    return N(data=N(content=Path("/bucket", name).read_bytes()))
auth = N(signers=N(InstancePrincipalsSecurityTokenSigner=lambda: N(region="test")))
object_storage = N(ObjectStorageClient=Client)
retry = N(DEFAULT_RETRY_STRATEGY=None)
exceptions = N(ServiceError=ServiceError)
PY
cat > "$lib/env/bin/python" <<'SH'
#!/bin/bash
[[ "$*" == "-m pip "* ]] && { echo "pip $*" >> /state/trace; exit 0; }
PYTHONPATH=/fake exec /usr/local/bin/python3 "$@"
SH
cat > /stubs/stub <<'SH'
#!/bin/bash
name=${0##*/}
echo "$name $*" >> /state/trace
case "$name $*" in
  "docker build"*) [[ ! -e /state/fail-build ]] ;;
  "systemctl is-active"*) [[ -e /state/data-active ]] ;;
  "systemctl enable --now dev-data.service") cp /etc/common-dev/volume.env /state/volume-at-start; touch /state/data-active ;;
  curl*) echo true ;;
esac
SH
chmod +x /stubs/stub "$lib/env/bin/python"
for name in apt-get docker systemctl iptables curl; do ln -s stub "/stubs/$name"; done
export PATH=/stubs:$PATH
update() { : > /state/trace; bash "$lib/update.sh" "$@"; }

# First boot installs everything and allows volume initialization only once.
update
diff -r /bucket /opt/common-dev
test -x /usr/local/bin/dev-operator
grep -qx INITIALIZE_DATA_VOLUME=true /state/volume-at-start
grep -qx INITIALIZE_DATA_VOLUME=false /etc/common-dev/volume.env
grep -q 'apt-get install .*--no-upgrade .*tailscale' /state/trace
grep -qx 'systemctl enable --now tailscaled.service' /state/trace
test -s /usr/share/keyrings/tailscale-archive-keyring.gpg
grep -q '^deb \[signed-by=/usr/share/keyrings/tailscale-archive-keyring.gpg\] https://pkgs.tailscale.com/stable/ubuntu ' /etc/apt/sources.list.d/tailscale.list

# An update replaces changed files, drops removed ones and forwards build flags.
echo '# changed' >> /bucket/container/Dockerfile
rm /bucket/container/dotfiles/vim/template/template.js
update --pull --no-cache
diff -r /bucket /opt/common-dev
grep -qx 'docker build --pull --no-cache --tag common-dev-workspace:local /opt/common-dev.new/container' /state/trace
grep -q 'apt-get install .*--no-upgrade .*docker-buildx' /state/trace
! grep -qE 'curl|systemctl (restart|stop)' /state/trace
test ! -e /opt/common-dev.new && test ! -e /opt/common-dev.old

# A failed build keeps the installed version, and a later retry succeeds.
cp -r /opt/common-dev /state/before
echo '# broken' >> /bucket/container/Dockerfile
touch /state/fail-build
if update; then echo "update must fail" >&2; exit 1; fi
diff -r /state/before /opt/common-dev
rm /state/fail-build
update
diff -r /bucket /opt/common-dev

# The installed command starts from the new location.
mkdir -p /fake/yaml && printf 'class SafeLoader: pass\nclass MappingNode: pass\nclass YAMLError(Exception): pass\n' > /fake/yaml/__init__.py
dev-operator update --help | grep -q -- --no-cache

# Concurrent updates are refused.
exec 8> /run/common-dev-update.lock
flock 8
if update; then echo "concurrent update must fail" >&2; exit 1; fi
echo "初回起動、更新、ビルド失敗時の維持、再実行、同時実行の拒否を確認しました。"
INNER
