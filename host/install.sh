#!/usr/bin/env bash
# Install or update the host from the fetched sources. Runs at first boot and on `dev-operator update`.
# Arguments are passed on to `docker build`.
set -euo pipefail

new=$(cd -- "$(dirname -- "$0")/.." && pwd -P)
current=/opt/common-dev
export DEBIAN_FRONTEND=noninteractive

# Tailscale's apt repository. The signing key is fetched once; later updates reuse it.
. /etc/os-release
keyring=/usr/share/keyrings/tailscale-archive-keyring.gpg
if [[ ! -s "$keyring" ]]; then
  install -d -m 0755 "$(dirname -- "$keyring")"
  curl --fail --silent --show-error --location \
    "https://pkgs.tailscale.com/stable/ubuntu/$VERSION_CODENAME.noarmor.gpg" > "$keyring.tmp"
  mv "$keyring.tmp" "$keyring"
fi
echo "deb [signed-by=$keyring] https://pkgs.tailscale.com/stable/ubuntu $VERSION_CODENAME main" \
  > /etc/apt/sources.list.d/tailscale.list

# --no-upgrade: upgrading docker.io would restart the running development containers, and
# upgrading tailscale would drop the connections made through the tailnet.
# docker-buildx keeps its build cache apart from images, so `docker image prune` below does not discard it.
apt-get update
apt-get install -y --no-install-recommends --no-upgrade \
  curl docker-buildx docker.io e2fsprogs iptables openssh-client tailscale
/usr/local/lib/common-dev/env/bin/python -m pip install --requirement "$new/host/requirements.txt"

# Build before switching, so a failed build leaves the current files and image in use.
systemctl start docker.service
bash "$new/host/metadata-guard.sh"
docker image prune --force
docker build "$@" --tag common-dev-workspace:local "$new/container"

rm -rf "$current.old"
if [[ -e "$current" ]]; then
  mv "$current" "$current.old"
fi
mv "$new" "$current"
rm -rf "$current.old"

cd "$current/host"
install -D -m 0644 docker-metadata.conf /etc/systemd/system/docker.service.d/common-dev.conf
install -m 0644 dev-data.service /etc/systemd/system/dev-data.service
install -m 0644 dev-projects.service /etc/systemd/system/dev-projects.service
install -m 0755 dev-operator.sh /usr/local/bin/dev-operator
systemctl daemon-reload
systemctl enable docker.service
# Joining the tailnet is left to a person: `sudo tailscale up --advertise-tags=tag:dev-vm`.
systemctl enable --now tailscaled.service

if ! systemctl is-active --quiet dev-data.service; then
  initialize=$(curl --fail --silent --show-error --connect-timeout 3 --max-time 15 \
    --header 'Authorization: Bearer Oracle' http://169.254.169.254/opc/v2/instance/metadata/common_dev_initialize)
  [[ "$initialize" == true || "$initialize" == false ]]
  sed -i "s/^INITIALIZE_DATA_VOLUME=.*/INITIALIZE_DATA_VOLUME=$initialize/" /etc/common-dev/volume.env
fi
systemctl enable --now dev-data.service
sed -i 's/^INITIALIZE_DATA_VOLUME=.*/INITIALIZE_DATA_VOLUME=false/' /etc/common-dev/volume.env
systemctl enable --now dev-projects.service
