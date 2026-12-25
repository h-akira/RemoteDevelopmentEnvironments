import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HOST = Path(__file__).resolve().parents[1] / "ansible" / "files" / "host"
sys.path.insert(0, str(HOST))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dev_operator.__main__ import Application, main
from dev_operator.registry import ProjectError, Registry
from dev_operator.tailnet import Tailnet
from test_dev_operator import FakeRuntime


def completed(returncode=0, stdout="", stderr=""):
  return subprocess.CompletedProcess([], returncode, stdout, stderr)


class TailnetCommandTests(unittest.TestCase):
  def test_not_ready_without_tailscale_command(self):
    with patch("dev_operator.tailnet.shutil.which", return_value=None), patch("dev_operator.tailnet.subprocess.run") as run:
      self.assertFalse(Tailnet().is_ready())
    run.assert_not_called()

  def test_ready_only_when_backend_is_running(self):
    for state, ready in (("Running", True), ("NeedsLogin", False), ("Stopped", False)):
      with self.subTest(state=state), patch("dev_operator.tailnet.shutil.which", return_value="/usr/bin/tailscale"), patch("dev_operator.tailnet.subprocess.run", return_value=completed(stdout=json.dumps({"BackendState": state}))) as run:
        self.assertEqual(Tailnet().is_ready(), ready)
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], ["tailscale", "status", "--json"])

  def test_not_ready_when_status_fails_or_is_not_json(self):
    for result in (completed(returncode=1, stderr="failed to connect"), completed(stdout="not json")):
      with self.subTest(result=result), patch("dev_operator.tailnet.shutil.which", return_value="/usr/bin/tailscale"), patch("dev_operator.tailnet.subprocess.run", return_value=result):
        self.assertFalse(Tailnet().is_ready())

  def test_publish_forwards_the_same_port_to_loopback(self):
    with patch("dev_operator.tailnet.subprocess.run", return_value=completed()) as run:
      Tailnet().publish(22001)
    self.assertEqual(run.call_args.args[0], ["tailscale", "serve", "--bg", "--tcp=22001", "tcp://127.0.0.1:22001"])

  def test_unpublish_turns_the_port_off(self):
    with patch("dev_operator.tailnet.subprocess.run", return_value=completed()) as run:
      Tailnet().unpublish(22001)
    self.assertEqual(run.call_args.args[0], ["tailscale", "serve", "--tcp=22001", "off"])

  def test_failed_serve_command_raises(self):
    for action in ("publish", "unpublish"):
      with self.subTest(action=action), patch("dev_operator.tailnet.subprocess.run", return_value=completed(returncode=1, stderr="boom")), self.assertRaisesRegex(ProjectError, "boom"):
        getattr(Tailnet(), action)(22001)


class FakeTailnet:
  def __init__(self, ready=True, fail=False):
    self.ready = ready
    self.fail = fail
    self.calls = []

  def is_ready(self):
    return self.ready

  def publish(self, port):
    self.calls.append(("publish", port))
    if self.fail:
      raise ProjectError("試験用の serve エラー")

  def unpublish(self, port):
    self.calls.append(("unpublish", port))
    if self.fail:
      raise ProjectError("試験用の serve エラー")


class ApplicationTailnetTests(unittest.TestCase):
  def setUp(self):
    temp = tempfile.TemporaryDirectory()
    self.addCleanup(temp.cleanup)
    self.root = Path(temp.name)
    self.runtime = FakeRuntime()

  def invoke(self, tailnet, *args):
    app = Application(Registry(self.root), self.runtime, lambda: None, tailnet)
    with contextlib.redirect_stdout(io.StringIO()) as output, contextlib.redirect_stderr(io.StringIO()) as errors:
      result = main(args, app)
    return result, output.getvalue(), errors.getvalue()

  def test_create_and_start_publish_ssh_port_on_tailnet(self):
    tailnet = FakeTailnet()
    self.assertEqual(self.invoke(tailnet, "create", "first")[0], 0)
    self.assertEqual(self.invoke(tailnet, "create", "second")[0], 0)
    tailnet.calls.clear()
    code, _, error = self.invoke(tailnet, "start", "--all")
    self.assertEqual(code, 0, error)
    self.assertEqual(sorted(tailnet.calls), [("publish", 22001), ("publish", 22002)])

  def test_create_reports_tailnet_address(self):
    code, output, error = self.invoke(FakeTailnet(), "create", "sample")
    self.assertEqual(code, 0, error)
    self.assertIn("tailnet", output)
    self.assertIn("22001", output)

  def test_nothing_is_published_when_tailnet_is_not_ready(self):
    tailnet = FakeTailnet(ready=False)
    code, output, error = self.invoke(tailnet, "create", "sample")
    self.assertEqual(code, 0, error)
    self.assertEqual(tailnet.calls, [])
    self.assertNotIn("tailnet", output)

  def test_failed_start_does_not_publish(self):
    tailnet = FakeTailnet()
    self.runtime.fail_to_start = True
    self.assertNotEqual(self.invoke(tailnet, "create", "sample")[0], 0)
    self.assertEqual(tailnet.calls, [])

  def test_serve_failure_warns_but_keeps_project_running(self):
    tailnet = FakeTailnet(fail=True)
    code, _, error = self.invoke(tailnet, "create", "sample")
    self.assertEqual(code, 0)
    self.assertIn("試験用の serve エラー", error)
    self.assertEqual(self.runtime.running, {"sample"})

  def test_delete_unpublishes_and_tolerates_failure(self):
    for fail in (False, True):
      with self.subTest(fail=fail):
        tailnet = FakeTailnet(fail=fail)
        name = f"sample{int(fail)}"
        self.assertEqual(self.invoke(tailnet, "create", name)[0], 0)
        port = tailnet.calls[-1][1]
        code, _, error = self.invoke(tailnet, "delete", name)
        self.assertEqual(code, 0, error)
        self.assertEqual(tailnet.calls[-1], ("unpublish", port))

  def test_stop_keeps_publication(self):
    tailnet = FakeTailnet()
    self.assertEqual(self.invoke(tailnet, "create", "sample")[0], 0)
    tailnet.calls.clear()
    self.assertEqual(self.invoke(tailnet, "stop", "sample")[0], 0)
    self.assertEqual(tailnet.calls, [])


if __name__ == "__main__":
  unittest.main()
