import os
import subprocess
import tempfile
import unittest
from pathlib import Path

HOST = Path(__file__).resolve().parents[1] / "ansible" / "files" / "host"

FAKE_TOOL = """#!/bin/bash
set -eu
name=${0##*/}
printf '%s %s\\n' "$name" "$*" >> "$TRACE"
case "$name" in
  readlink) printf '%s\\n' "${!#}" ;;
  lsblk)
    case "$*" in
      *--inverse*) printf '%s\\n' "${ROOT_DEVICES:-/dev/root}" ;;
      *--nodeps*) if [ "${WAIT_FOR_DEVICE:-false}" = true ] && [ ! -f "$TRACE.ready" ]; then exit 1; fi
        printf '%s\\n' disk ;;
      *) printf '%s\\n' disk; if [ "${HAS_PARTITION:-false}" = true ]; then printf '%s\\n' part; fi ;;
    esac ;;
  findmnt)
    case "$*" in
      *'--mountpoint /') printf '%s\\n' /dev/root ;;
      *'--mountpoint /srv/dev-data') [ -n "${MOUNTED_DEVICE:-}" ] && printf '%s\\n' "$MOUNTED_DEVICE" ;;
      *) exit 1 ;;
    esac ;;
  wipefs) if [ -n "${DISK_FORMAT:-}" ]; then printf '%s\\n' "$DISK_FORMAT"; fi ;;
  sleep) touch "$TRACE.ready" ;;
  mkdir|mount|mkfs.ext4|umount) ;;
  *) exit 2 ;;
esac
"""


class VolumeTests(unittest.TestCase):
  def setUp(self):
    folder = tempfile.TemporaryDirectory()
    self.addCleanup(folder.cleanup)
    root = Path(folder.name)
    self.trace = root / "trace"
    self.env = dict(os.environ, PATH=f"{root}:{os.environ['PATH']}", TRACE=str(self.trace))
    for name in ("readlink", "lsblk", "findmnt", "wipefs", "sleep", "mkdir", "mount", "mkfs.ext4", "umount"):
      tool = root / name
      tool.write_text(FAKE_TOOL)
      tool.chmod(0o755)

  def run_volume(self, initialize="true", device="/dev/oracleoci/oraclevdb", **env):
    self.trace.write_text("")
    result = subprocess.run(
      ["bash", str(HOST / "volume.sh"), device, initialize],
      env={**self.env, **env}, text=True, capture_output=True,
    )
    return result, self.trace.read_text()

  def test_volume_waits_for_attachment(self):
    result, trace = self.run_volume(WAIT_FOR_DEVICE="true", DISK_FORMAT="ext4")
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertLess(trace.index("sleep "), trace.index("mount -t ext4"))

  def test_volume_refuses_wrong_device(self):
    for device, settings in [
      ("/dev/oracleoci/oraclevda", {}),
      ("/dev/oracleoci/oraclevdb", {"MOUNTED_DEVICE": "/dev/other"}),
      ("/dev/oracleoci/oraclevdb", {"ROOT_DEVICES": "/dev/oracleoci/oraclevdb"}),
      ("/dev/oracleoci/oraclevdb", {"HAS_PARTITION": "true"}),
    ]:
      with self.subTest(device=device, settings=settings):
        result, trace = self.run_volume(device=device, **settings)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("mkfs.ext4 ", trace)

  def test_volume_formats_only_empty_opt_in(self):
    result, trace = self.run_volume("false")
    self.assertNotEqual(result.returncode, 0)
    self.assertNotIn("mkfs.ext4 ", trace)
    result, trace = self.run_volume("true")
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertEqual(trace.count("mkfs.ext4 "), 1)

  def test_volume_preserves_existing_ext4(self):
    result, trace = self.run_volume("true", DISK_FORMAT="ext4")
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertNotIn("mkfs.ext4 ", trace)
    self.assertIn("mount -t ext4", trace)

  def test_volume_stop_unmounts_without_force(self):
    result, trace = self.run_volume(device="unmount", MOUNTED_DEVICE="/dev/oracleoci/oraclevdb")
    self.assertEqual(result.returncode, 0, result.stderr)
    self.assertEqual(trace.splitlines()[-1], "umount -- /srv/dev-data")
    self.assertIn("ExecStop=/bin/bash /opt/common-dev/host/volume.sh unmount", (HOST / "dev-data.service").read_text())

  def test_metadata_guard_preserves_oci_dns(self):
    tool = self.trace.parent / "iptables"
    # Arguments are `-w -t <table> -C|-I ...`; report every rule as missing so that it is inserted.
    tool.write_text('#!/bin/bash\nprintf "%s\\n" "$*" >> "$TRACE"\n[ "$4" = -I ]\n')
    tool.chmod(0o755)
    subprocess.run(["bash", str(HOST / "metadata-guard.sh")], env=self.env, check=True)
    self.assertIn("-t filter -I DOCKER-USER 1 -d 169.254.169.254/32 -p tcp -m multiport --dports 80,443 -j REJECT", self.trace.read_text())
    for bridge in ("br-+", "docker0"):
      self.assertIn(f"-t filter -I INPUT 1 -i {bridge} -p tcp --dport 22 -j REJECT", self.trace.read_text())
