#!/usr/bin/env bash
set -euo pipefail

rule=(-d 169.254.169.254/32 -p tcp -m multiport --dports 80,443 -j REJECT)
iptables -w -C DOCKER-USER "${rule[@]}" 2>/dev/null ||
  iptables -w -I DOCKER-USER 1 "${rule[@]}"

for bridge in 'br-+' docker0; do
  rule=(-i "$bridge" -p tcp --dport 22 -j REJECT)
  iptables -w -C INPUT "${rule[@]}" 2>/dev/null ||
    iptables -w -I INPUT 1 "${rule[@]}"
done
