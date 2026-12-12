#!/usr/bin/env bash
# Keep development containers away from the instance metadata, the host SSH server and the tailnet.
set -euo pipefail

# Tailscale assigns tailnet addresses from the CGNAT range.
TAILNET=100.64.0.0/10

ensure() {
  local table=$1 chain=$2
  shift 2
  iptables -w -t "$table" -C "$chain" "$@" 2>/dev/null ||
    iptables -w -t "$table" -I "$chain" 1 "$@"
}

ensure filter DOCKER-USER -d 169.254.169.254/32 -p tcp -m multiport --dports 80,443 -j REJECT

for bridge in 'br-+' docker0; do
  ensure filter INPUT -i "$bridge" -p tcp --dport 22 -j REJECT
  # Drop before routing: tailscaled puts its own ACCEPT rules at the top of FORWARD whenever it
  # starts, so a filter rule could be bypassed. This covers other tailnet devices and the host's
  # own tailnet address, where `tailscale serve` listens.
  ensure raw PREROUTING -i "$bridge" -d "$TAILNET" -j DROP
done
