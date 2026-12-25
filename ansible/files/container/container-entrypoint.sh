#!/usr/bin/env bash
set -euo pipefail

exec /usr/sbin/sshd -D -e -f /dev/null \
  -o AuthorizedKeysFile=/run/dev-ssh/keys/authorized_keys \
  -o HostKey=/run/dev-ssh/ssh_host_ed25519_key \
  -o AllowUsers=developer \
  -o PasswordAuthentication=no \
  -o KbdInteractiveAuthentication=no \
  -o PermitRootLogin=no \
  -o SetEnv=CLAUDE_CONFIG_DIR=/home/developer/.claude \
  -o UsePAM=yes \
  -o 'Subsystem=sftp internal-sftp'
