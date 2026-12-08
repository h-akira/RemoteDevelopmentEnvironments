#!/usr/bin/env bash
set -euo pipefail

cd /opt/common-dev
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends curl docker.io e2fsprogs iptables openssh-client python3-venv
python3 -m venv env
env/bin/python -m pip install --requirement requirements.txt
initialize=$(curl --fail --silent --show-error --connect-timeout 3 --max-time 15 \
  --header 'Authorization: Bearer Oracle' http://169.254.169.254/opc/v2/instance/metadata/common_dev_initialize)
[[ "$initialize" == true || "$initialize" == false ]]
sed -i "s/^INITIALIZE_DATA_VOLUME=.*/INITIALIZE_DATA_VOLUME=$initialize/" /etc/common-dev/volume.env
install -D -m 0644 docker-metadata.conf /etc/systemd/system/docker.service.d/common-dev.conf
install -m 0644 dev-data.service /etc/systemd/system/dev-data.service
install -m 0644 dev-projects.service /etc/systemd/system/dev-projects.service
install -m 0755 dev-operator.sh /usr/local/bin/dev-operator
systemctl daemon-reload
systemctl enable --now docker.service
bash metadata-guard.sh
systemctl enable --now dev-data.service
sed -i 's/^INITIALIZE_DATA_VOLUME=.*/INITIALIZE_DATA_VOLUME=false/' /etc/common-dev/volume.env
docker build --tag common-dev-workspace:local /opt/common-dev
systemctl enable --now dev-projects.service
