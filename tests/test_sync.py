"""Check what `make sync` sends to the bucket, with a stand-in for the OCI CLI."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

MAKEFILE = Path(__file__).resolve().parents[1] / "Makefile"


class SyncTest(unittest.TestCase):
  def setUp(self) -> None:
    temporary = tempfile.TemporaryDirectory()
    self.addCleanup(temporary.cleanup)
    self.root = Path(temporary.name)
    shutil.copyfile(MAKEFILE, self.root / "Makefile")
    self.files = self.root / "ansible/files"
    (self.files / "host/__pycache__").mkdir(parents=True)
    (self.files / "host/__pycache__/x.pyc").write_text("")
    (self.files / "host/volume.sh").write_text("")
    (self.root / "ansible/site.yml").write_text("")
    self.keys = self.files / "authorized_keys"
    self.calls = self.root / "calls"
    oci = self.root / "bin/oci"
    oci.parent.mkdir()
    oci.write_text(f'#!/bin/sh\necho "$@" >> "{self.calls}"\n')
    oci.chmod(0o755)

  def sync(self) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PATH": f"{self.root / 'bin'}:{os.environ['PATH']}"}
    return subprocess.run(["make", "sync"], cwd=self.root, env=env, capture_output=True, text=True)

  def test_sends_only_the_ansible_directory(self) -> None:
    self.keys.write_text("ssh-ed25519 AAAA test\n")
    self.assertEqual(self.sync().returncode, 0)
    bucket = self.root / "build/bucket"
    self.assertEqual(
      sorted(str(path.relative_to(bucket)) for path in bucket.rglob("*") if path.is_file()),
      ["ansible/files/authorized_keys", "ansible/files/host/volume.sh", "ansible/site.yml"],
    )
    self.assertIn("os object sync", self.calls.read_text())

  def test_stops_before_the_bucket_without_public_keys(self) -> None:
    for content in (None, ""):
      with self.subTest(content=content):
        if content is not None:
          self.keys.write_text(content)
        result = self.sync()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("authorized_keys", result.stderr)
        self.assertFalse(self.calls.exists())


if __name__ == "__main__":
  unittest.main()
