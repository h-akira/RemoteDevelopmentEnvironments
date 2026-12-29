"""Check the make targets that use SSH, with a stand-in for the ssh command."""
from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

MAKEFILE = Path(__file__).resolve().parents[1] / "Makefile"
# Like the real one, `ssh -G` prints the user of the PC for a host without an entry.
SSH = """#!/bin/sh
if [ "$1" = -G ]; then
  case "$2" in
    oci-dev) echo "user dev-admin" ;;
    demo) echo "user developer" ;;
    *) echo "user somebody" ;;
  esac
  exit
fi
echo "$@" >> "$CALLS"
"""


class SshTargetsTest(unittest.TestCase):
  def setUp(self) -> None:
    temporary = tempfile.TemporaryDirectory()
    self.addCleanup(temporary.cleanup)
    self.root = Path(temporary.name)
    self.calls = self.root / "calls"
    ssh = self.root / "bin/ssh"
    ssh.parent.mkdir()
    ssh.write_text(SSH)
    ssh.chmod(0o755)

  def make(self, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PATH": f"{self.root / 'bin'}:{os.environ['PATH']}", "CALLS": str(self.calls)}
    # PYTHON=true keeps github-token from opening a browser.
    command = ["make", "-f", str(MAKEFILE), "PYTHON=true", *args]
    return subprocess.run(command, cwd=self.root, env=env, capture_output=True, text=True)

  def test_viewer_opens_a_tunnel_to_the_host(self) -> None:
    result = self.make("viewer")
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertIn("http://localhost:23000/", result.stdout)
    self.assertEqual(self.calls.read_text(), "-N -o ExitOnForwardFailure=yes -L 127.0.0.1:23000:127.0.0.1:23000 -L [::1]:23000:127.0.0.1:23000 oci-dev\n")

  def test_tunnel_opens_a_tunnel_to_the_container(self) -> None:
    result = self.make("tunnel", "PROJECT=demo", "PORT=8080")
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertIn("http://localhost:8080/", result.stdout)
    self.assertEqual(self.calls.read_text(), "-N -o ExitOnForwardFailure=yes -L 127.0.0.1:8080:localhost:8080 -L [::1]:8080:localhost:8080 demo\n")

  def test_tunnel_needs_a_project_and_a_port(self) -> None:
    for args in ((), ("PROJECT=demo",), ("PORT=8080",)):
      with self.subTest(args=args):
        result = self.make("tunnel", *args)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("PROJECT=", result.stderr)
        self.assertFalse(self.calls.exists())

  def test_stops_before_connecting_without_an_ssh_entry(self) -> None:
    for args, guide in (
      (("viewer", "SSH_HOST=missing"), "usage/02_ssh_connection.md"),
      (("github-list", "SSH_HOST=missing"), "usage/02_ssh_connection.md"),
      (("github-token", "PROJECT=demo", "SSH_HOST=missing"), "usage/02_ssh_connection.md"),
      (("tunnel", "PROJECT=missing", "PORT=8080"), "usage/03_project_management.md"),
    ):
      with self.subTest(args=args):
        result = self.make(*args)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Host missing", result.stderr)
        self.assertIn(guide, result.stderr)
        self.assertFalse(self.calls.exists())

  def test_github_targets_connect_with_an_ssh_entry(self) -> None:
    self.assertEqual(self.make("github-list").returncode, 0)
    self.assertEqual(self.make("github-token", "PROJECT=demo").returncode, 0)
    self.assertIn("-t oci-dev dev-operator github-token demo", self.calls.read_text())


if __name__ == "__main__":
  unittest.main()
