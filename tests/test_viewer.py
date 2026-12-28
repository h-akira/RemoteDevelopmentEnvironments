import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HOST = Path(__file__).resolve().parents[1] / "ansible" / "files" / "host"
sys.path.insert(0, str(HOST))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dev_operator.__main__ import Application, main
from dev_operator.registry import Project, ProjectError, Registry
from dev_operator.viewer import NAME, Viewer
from test_dev_operator import FakeRuntime
from test_tailnet import FakeTailnet


class ViewerCommandTests(unittest.TestCase):
  def setUp(self):
    temp = tempfile.TemporaryDirectory()
    self.addCleanup(temp.cleanup)
    self.root = Path(temp.name)

  def rebuild(self, *projects):
    with patch("dev_operator.viewer.Runtime.docker") as docker:
      Viewer(self.root, Path("/config")).rebuild(projects)
    return [call.args for call in docker.call_args_list]

  def test_replaces_the_container_and_mounts_only_the_workspaces_read_only(self):
    for identity in ("a" * 12, "b" * 12):
      for folder in ("workspace", "claude", "codex"):
        (self.root / "projects" / identity / folder).mkdir(parents=True)
    remove, run = self.rebuild(
      Project("one", id="a" * 12, ssh_port=22001), Project("gone", id="b" * 12, ssh_port=22002, deleted=True),
      Project("new"), Project("no-folder", id="c" * 12, ssh_port=22003),
    )
    self.assertEqual(remove, ("rm", "--force", NAME))
    mounts = [value for option, value in zip(run, run[1:]) if option == "--mount"]
    self.assertEqual(mounts, [
      "type=bind,source=/config,target=/etc/caddy,readonly",
      f"type=bind,source={self.root}/projects/{'a' * 12}/workspace,target=/srv/one,readonly",
    ])
    self.assertIn("127.0.0.1:23000:8080", run)

  def test_runs_without_projects(self):
    self.assertEqual(self.rebuild()[1][0], "run")


class FakeViewer:
  port = 23000

  def __init__(self, fail=False):
    self.fail = fail
    self.shown = []

  def rebuild(self, projects):
    self.shown.append(sorted(project.name for project in projects if not project.deleted))
    if self.fail:
      raise ProjectError("試験用の Caddy エラー")


class ApplicationViewerTests(unittest.TestCase):
  def setUp(self):
    temp = tempfile.TemporaryDirectory()
    self.addCleanup(temp.cleanup)
    self.root = Path(temp.name)
    self.runtime = FakeRuntime()
    self.viewer = FakeViewer()
    self.tailnet = FakeTailnet(ready=False)

  def invoke(self, *args):
    app = Application(Registry(self.root), self.runtime, lambda: None, self.tailnet, viewer=self.viewer)
    with contextlib.redirect_stdout(io.StringIO()) as output, contextlib.redirect_stderr(io.StringIO()) as errors:
      result = main(args, app)
    return result, output.getvalue(), errors.getvalue()

  def test_follows_create_delete_start_all_and_viewer_only(self):
    self.invoke("create", "one")
    self.invoke("create", "two")
    self.invoke("autostart", "two", "off")
    self.invoke("stop", "one")
    self.invoke("start", "one")
    self.invoke("recreate", "one")
    self.invoke("stop", "--all")
    self.assertEqual(self.viewer.shown, [["one"], ["one", "two"]])
    self.invoke("start", "--all")  # Also shows the projects that are not started.
    self.invoke("viewer")
    self.invoke("delete", "one")
    self.assertEqual(self.viewer.shown[2:], [["one", "two"], ["one", "two"], ["two"]])

  def test_is_rebuilt_even_if_a_project_fails_to_start(self):
    self.invoke("create", "one")
    self.runtime.fail_to_start = True
    self.assertEqual(self.invoke("start", "--all")[0], 1)
    self.assertEqual(len(self.viewer.shown), 2)

  def test_failure_only_warns_except_for_the_viewer_command(self):
    self.viewer.fail = True
    for args in (("create", "one"), ("start", "--all"), ("delete", "one")):
      with self.subTest(args=args):
        code, _, error = self.invoke(*args)
        self.assertEqual(code, 0)
        self.assertIn("試験用の Caddy エラー", error)
    self.assertEqual(self.invoke("viewer")[0], 1)

  def test_is_published_only_in_a_tailnet(self):
    self.invoke("viewer")
    self.assertEqual(self.tailnet.calls, [])
    self.tailnet.ready = True
    _, output, _ = self.invoke("create", "one")
    self.assertEqual(self.tailnet.calls, [("publish", 22001), ("publish", 23000)])
    self.assertIn(":23000/one/", output)


if __name__ == "__main__":
  unittest.main()
