import os
import subprocess
import tempfile
import unittest
from pathlib import Path

GUARD = Path(__file__).resolve().parents[1] / "ansible" / "files" / "host" / "metadata-guard.sh"

# A stub iptables that keeps rules in a file: -C checks, -I inserts.
STUB = """#!/bin/bash
rules="$RULES"
touch "$rules"
args=("$@")
[[ ${args[0]} == -w ]] && args=("${args[@]:1}")
table=filter
[[ ${args[0]} == -t ]] && { table=${args[1]}; args=("${args[@]:2}"); }
op=${args[0]} chain=${args[1]}
if [[ $op == -I ]]; then rest=("${args[@]:3}"); else rest=("${args[@]:2}"); fi
line="$table $chain ${rest[*]}"
case $op in
  -C) grep -qxF -- "$line" "$rules" ;;
  -I) echo "$line" >> "$rules" ;;
  *) exit 2 ;;
esac
"""


class MetadataGuardTests(unittest.TestCase):
  def run_guard(self, folder: Path) -> list[str]:
    env = {**os.environ, "PATH": f"{folder}:{os.environ['PATH']}", "RULES": str(folder / "rules")}
    subprocess.run(["bash", str(GUARD)], check=True, env=env)
    return (folder / "rules").read_text().splitlines()

  def test_rules_block_metadata_host_ssh_and_tailnet_once(self):
    with tempfile.TemporaryDirectory() as temp:
      folder = Path(temp)
      stub = folder / "iptables"
      stub.write_text(STUB)
      stub.chmod(0o755)
      first = self.run_guard(folder)
      self.assertEqual(self.run_guard(folder), first, "rules must not be duplicated")
    expected = {"filter DOCKER-USER -d 169.254.169.254/32 -p tcp -m multiport --dports 80,443 -j REJECT"}
    for bridge in ("br-+", "docker0"):
      expected.add(f"filter INPUT -i {bridge} -p tcp --dport 22 -j REJECT")
      # Before routing, so tailscaled's FORWARD rules cannot bypass it.
      expected.add(f"raw PREROUTING -i {bridge} -d 100.64.0.0/10 -j DROP")
    self.assertEqual(set(first), expected)
    self.assertEqual(len(first), len(expected))


if __name__ == "__main__":
  unittest.main()
