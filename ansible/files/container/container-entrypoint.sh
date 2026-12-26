#!/usr/bin/env bash
set -euo pipefail

# gh can use a proxy that reads its requests only through a Unix socket.
socat UNIX-LISTEN:/run/github-proxy.sock,fork,unlink-early,mode=0666 TCP:github-proxy:80 &

# GH_TOKEN is not a token: gh does not start without one, and the GitHub proxy replaces it.
exec /usr/sbin/sshd -D -e -f /dev/null \
  -o AuthorizedKeysFile=/run/dev-ssh/keys/authorized_keys \
  -o HostKey=/run/dev-ssh/ssh_host_ed25519_key \
  -o AllowUsers=developer \
  -o PasswordAuthentication=no \
  -o KbdInteractiveAuthentication=no \
  -o PermitRootLogin=no \
  -o 'SetEnv=CLAUDE_CONFIG_DIR=/home/developer/.claude GH_TOKEN=added-by-github-proxy' \
  -o UsePAM=yes \
  -o 'Subsystem=sftp internal-sftp'
