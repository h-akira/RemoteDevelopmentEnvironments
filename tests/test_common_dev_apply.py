"""Run common-dev-apply with its fixed paths moved into a temporary directory and stand-ins for the tools."""
from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "terraform/modules/dev_environment/bootstrap/common-dev-apply"


class CommonDevApplyTest(unittest.TestCase):
  def setUp(self) -> None:
    temporary = tempfile.TemporaryDirectory()
    self.addCleanup(temporary.cleanup)
    self.root = Path(temporary.name)
    text = SCRIPT.read_text()
    for path in ("/usr/local/lib/common-dev", "/opt/common-dev-staging", "/etc/common-dev", "/run/common-dev-update.lock"):
      self.assertIn(path, text)
      text = text.replace(path, f"{self.root}{path}")
    self.script = self.root / "common-dev-apply"
    self.script.write_text(text)
    (self.root / "run").mkdir()
    self.write("etc/common-dev/source.env", "SOURCE_NAMESPACE=namespace\nSOURCE_BUCKET=bucket\n")
    self.write("bin/flock", "#!/bin/sh\n")
    self.write("usr/local/lib/common-dev/env/bin/python", "#!/bin/sh\n")
    self.write("usr/local/lib/common-dev/env/bin/ansible-playbook", '#!/bin/sh\necho "locale=$LC_ALL"\nfor a; do echo "arg=$a"; done\n')

  def write(self, name: str, content: str) -> None:
    path = self.root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    path.chmod(0o755)

  def test_ignores_the_locale_of_the_ssh_client(self) -> None:
    env = {**os.environ, "PATH": f"{self.root / 'bin'}:{os.environ['PATH']}", "LC_ALL": "ja_JP.UTF-8", "LC_CTYPE": "ja_JP.UTF-8"}
    result = subprocess.run(["bash", str(self.script), "--no-cache"], env=env, capture_output=True, text=True)
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertIn("locale=C.UTF-8\n", result.stdout)
    self.assertIn("arg=build_args=--no-cache\n", result.stdout)


if __name__ == "__main__":
  unittest.main()
