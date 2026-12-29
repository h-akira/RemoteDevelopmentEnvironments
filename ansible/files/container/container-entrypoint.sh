#!/usr/bin/env bash
set -euo pipefail

# gh can use a proxy that reads its requests only through a Unix socket.
socat UNIX-LISTEN:/run/github-proxy.sock,fork,unlink-early,mode=0666 TCP:github-proxy:80 &

# The Docker of this container only. Without the runtime sysbox-runc it cannot start, which leaves the rest usable.
# The PID files of an earlier run can name a process that exists again.
rm -f /run/docker.pid /run/docker/containerd/containerd.pid
dockerd > /var/log/dockerd.log 2>&1 &
docker=$!

# GH_TOKEN is not a token: gh does not start without one, and the GitHub proxy replaces it.
/usr/sbin/sshd -D -e -f /dev/null \
  -o AuthorizedKeysFile=/run/dev-ssh/keys/authorized_keys \
  -o HostKey=/run/dev-ssh/ssh_host_ed25519_key \
  -o AllowUsers=developer \
  -o PasswordAuthentication=no \
  -o KbdInteractiveAuthentication=no \
  -o PermitRootLogin=no \
  -o 'SetEnv=CLAUDE_CONFIG_DIR=/home/developer/.claude GH_TOKEN=added-by-github-proxy' \
  -o UsePAM=yes \
  -o 'Subsystem=sftp internal-sftp' &
sshd=$!

# Let Docker stop its containers, such as databases, before this container ends.
trap 'kill "$docker" || true; wait "$docker" || true; exit 0' TERM
wait "$sshd"
