import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

HOST = Path(__file__).resolve().parents[1] / "ansible" / "files" / "host"
sys.path.insert(0, str(HOST))

from dev_operator.__main__ import Application, main
from dev_operator.registry import Project, ProjectError, Registry
from dev_operator.runtime import Runtime


class FakeRuntime:
  def __init__(self):
    self.calls = []
    self.running = set()
    self.fail_to_start = False
    self.occupied_ports = set()

  def is_port_available(self, port):
    return port not in self.occupied_ports

  def start(self, project):
    self.calls.append(("start", project.name))
    if self.fail_to_start:
      raise ProjectError("試験用の起動エラー")
    self.running.add(project.name)

  def stop(self, project):
    self.calls.append(("stop", project.name))
    self.running.discard(project.name)

  def delete(self, project):
    self.calls.append(("delete", project.name))
    self.running.discard(project.name)

  def recreate(self, project):
    self.calls.append(("recreate", project.name))

  def is_running(self, project):
    return project.name in self.running


class OperatorTests(unittest.TestCase):
  def setUp(self):
    temp = tempfile.TemporaryDirectory()
    self.addCleanup(temp.cleanup)
    self.root = Path(temp.name)
    self.registry_path = self.root / "projects.yaml"
    self.runtime = FakeRuntime()
    self.app = Application(Registry(self.root), self.runtime, lambda: None)

  def invoke(self, *args):
    with contextlib.redirect_stdout(io.StringIO()) as output, contextlib.redirect_stderr(io.StringIO()) as errors:
      result = main(args, self.app)
    return result, output.getvalue(), errors.getvalue()

  def load(self):
    return yaml.safe_load(self.registry_path.read_text())["projects"]

  def test_docker_runtime_limits_new_and_existing_containers(self):
    runtime = Runtime(self.root, self.root / "ssh-keys", self.root / "claude-code")
    project = Project("limited", id="aaaaaaaaaaaa", ssh_port=22001)
    existing = {"HostConfig": {"PortBindings": {"22/tcp": [{"HostIp": "127.0.0.1", "HostPort": "22001"}]}}, "State": {"Running": True}}
    for container, command in ((None, "create"), (existing, "update")):
      with self.subTest(command=command), patch.object(runtime, "prepare_project", return_value=(self.root, self.root / "key")), patch.object(runtime, "inspect", side_effect=[container, {}]), patch.object(runtime, "docker") as docker, patch.object(runtime, "wait_for_ssh"):
        runtime.start(project)
        arguments = next(call.args for call in docker.call_args_list if call.args[0] == command)
        for flag, value in (("--memory", "3g"), ("--memory-swap", "3g"), ("--cpus", "0.75"), ("--pids-limit", "512")):
          self.assertEqual(arguments[arguments.index(flag) + 1], value)

  def test_new_container_can_run_its_own_docker_without_privileges(self) -> None:
    runtime = Runtime(self.root, self.root / "ssh-keys", self.root / "claude-code")
    project = Project("sample", id="aaaaaaaaaaaa", ssh_port=22001)
    with patch.object(runtime, "prepare_project", return_value=(self.root, self.root / "key")), patch.object(runtime, "inspect", side_effect=[None, {}]), patch.object(runtime, "docker") as docker, patch.object(runtime, "wait_for_ssh"):
      runtime.start(project)
    arguments = next(call.args for call in docker.call_args_list if call.args[0] == "create")
    self.assertEqual(arguments[arguments.index("--runtime") + 1], "sysbox-runc")
    self.assertNotIn("--privileged", arguments)
    self.assertFalse([argument for argument in arguments if "docker.sock" in argument])

  def test_new_container_mounts_the_public_key_directory_read_only(self):
    keys = self.root / "ssh-keys"
    runtime = Runtime(self.root, keys, self.root / "claude-code")
    project = Project("sample", id="aaaaaaaaaaaa", ssh_port=22001)
    with patch.object(runtime, "prepare_project", return_value=(self.root, self.root / "key")), patch.object(runtime, "inspect", side_effect=[None, {}]), patch.object(runtime, "docker") as docker, patch.object(runtime, "wait_for_ssh"):
      runtime.start(project)
    arguments = next(call.args for call in docker.call_args_list if call.args[0] == "create")
    # A directory, not the file: replacing the file would not reach a running container that mounts the file.
    self.assertIn(f"type=bind,source={keys},target=/run/dev-ssh/keys,readonly", arguments)
    self.assertFalse([argument for argument in arguments if "/run/dev-ssh/authorized_keys" in argument])

  def test_start_prepares_project_storage_and_preserves_codex_settings(self):
    runtime = Runtime(self.root, self.root / "ssh-keys", self.root / "claude-code")
    project = Project("sample", id="aaaaaaaaaaaa", ssh_port=22001)
    storage = self.root / "projects" / project.id
    config = storage / "codex" / "config.toml"
    with patch.object(runtime, "inspect", return_value=None), patch.object(runtime, "docker"), patch.object(runtime, "wait_for_ssh"):
      runtime.start(project)
      for name in ("workspace", "claude", "codex"):
        self.assertTrue((storage / name).is_dir(), name)
      self.assertEqual(config.read_text(), 'cli_auth_credentials_store = "file"\n')
      self.assertEqual(config.stat().st_mode & 0o777, 0o600)
      config.write_text('cli_auth_credentials_store = "file"\nmodel = "custom-model"\n')
      runtime.start(project)
    self.assertIn('model = "custom-model"', config.read_text())

  def test_new_container_reads_the_shared_instructions(self) -> None:
    runtime = Runtime(self.root, self.root / "ssh-keys", self.root / "claude-code")
    project = Project("sample", id="aaaaaaaaaaaa", ssh_port=22001)
    link = self.root / "projects" / project.id / "codex" / "AGENTS.md"
    # The second start finds the correct link.
    for _ in range(2):
      with patch.object(runtime, "inspect", return_value=None), patch.object(runtime, "docker") as docker, patch.object(runtime, "wait_for_ssh"):
        runtime.start(project)
      arguments = next(call.args for call in docker.call_args_list if call.args[0] == "create")
      # A directory, not the file, for the same reason as the public keys.
      self.assertIn(f"type=bind,source={self.root / 'claude-code'},target=/etc/claude-code,readonly", arguments)
      self.assertEqual(os.readlink(link), "/etc/claude-code/CLAUDE.md")

  def test_another_codex_instruction_file_stops_before_any_change(self) -> None:
    runtime = Runtime(self.root, self.root / "ssh-keys", self.root / "claude-code")
    project = Project("sample", id="aaaaaaaaaaaa", ssh_port=22001)
    link = self.root / "projects" / project.id / "codex" / "AGENTS.md"
    link.parent.mkdir(parents=True)
    running = {"State": {"Running": True}}
    for kind in ("file", "other link"):
      link.unlink(missing_ok=True)
      if kind == "file":
        link.write_text("mine")
      else:
        link.symlink_to("/workspace/AGENTS.md")
      with self.subTest(kind=kind, action="create"), patch.object(runtime, "inspect", return_value=None), patch.object(runtime, "docker") as docker:
        with self.assertRaisesRegex(ProjectError, "AGENTS.md"):
          runtime.start(project)
        docker.assert_not_called()
      with self.subTest(kind=kind, action="recreate"), patch.object(runtime, "inspect", return_value=running), patch.object(runtime, "docker") as docker:
        with self.assertRaisesRegex(ProjectError, "AGENTS.md"):
          runtime.recreate(project)
        docker.assert_called_once_with("image", "inspect", runtime.image)
      self.assertEqual(link.read_text() if kind == "file" else os.readlink(link), "mine" if kind == "file" else "/workspace/AGENTS.md")

  def test_start_refuses_symlink_as_project_storage(self):
    runtime = Runtime(self.root, self.root / "ssh-keys", self.root / "claude-code")
    project = Project("sample", id="aaaaaaaaaaaa", ssh_port=22001)
    storage = self.root / "projects" / project.id
    storage.mkdir(parents=True)
    other_project = self.root / "projects" / "bbbbbbbbbbbb"
    other_project.mkdir()
    (storage / "codex").symlink_to(other_project, target_is_directory=True)
    with patch.object(runtime, "inspect", return_value=None), patch.object(runtime, "docker") as docker, patch.object(runtime, "wait_for_ssh"), self.assertRaises(ProjectError):
      runtime.start(project)
    docker.assert_not_called()
    self.assertEqual(list(other_project.iterdir()), [])

  def test_restart_uses_existing_container_mounts(self):
    runtime = Runtime(self.root, self.root / "ssh-keys", self.root / "claude-code")
    project = Project("sample", id="aaaaaaaaaaaa", ssh_port=22001)
    storage = self.root / "projects" / project.id
    storage.mkdir(parents=True)
    (storage / "codex").symlink_to(self.root, target_is_directory=True)
    container = {
      "HostConfig": {"PortBindings": {"22/tcp": [{"HostIp": "127.0.0.1", "HostPort": "22001"}]}},
      "State": {"Running": False},
    }
    with patch.object(runtime, "inspect", return_value=container), patch.object(runtime, "docker") as docker, patch.object(runtime, "wait_for_ssh"):
      runtime.start(project)
    docker.assert_called_with("start", "common-dev-aaaaaaaaaaaa")
    self.assertFalse((storage / "workspace").exists())

  def test_recreate_replaces_container_and_keeps_running_state(self):
    runtime = Runtime(self.root, self.root / "ssh-keys", self.root / "claude-code")
    project = Project("sample", id="aaaaaaaaaaaa", ssh_port=22001)
    for running in (True, False):
      with self.subTest(running=running), patch.object(runtime, "inspect", return_value={"State": {"Running": running}}), patch.object(runtime, "docker") as docker, patch.object(runtime, "start") as start:
        runtime.recreate(project)
        commands = [call.args[:2] for call in docker.call_args_list]
        expected = [("image", "inspect")]
        if running:
          expected.append(("stop", "common-dev-aaaaaaaaaaaa"))
        expected.append(("rm", "common-dev-aaaaaaaaaaaa"))
        self.assertEqual(commands, expected)
        self.assertEqual(start.call_count, int(running))

  def test_recreate_keeps_container_when_image_is_missing(self):
    runtime = Runtime(self.root, self.root / "ssh-keys", self.root / "claude-code")
    project = Project("sample", id="aaaaaaaaaaaa", ssh_port=22001)
    with patch.object(runtime, "inspect", return_value={"State": {"Running": True}}), patch.object(runtime, "docker", side_effect=ProjectError("no image")) as docker, self.assertRaises(ProjectError):
      runtime.recreate(project)
    docker.assert_called_once_with("image", "inspect", runtime.image)

  def test_recreate_without_container_does_nothing(self):
    runtime = Runtime(self.root, self.root / "ssh-keys", self.root / "claude-code")
    with patch.object(runtime, "inspect", return_value=None), patch.object(runtime, "docker") as docker:
      runtime.recreate(Project("sample", id="aaaaaaaaaaaa", ssh_port=22001))
    docker.assert_not_called()

  def test_recreate_command_targets_registered_projects(self):
    for args in (("create", "first"), ("create", "second"), ("autostart", "second", "off"), ("create", "removed"), ("delete", "removed")):
      self.assertEqual(self.invoke(*args)[0], 0)
    before = self.load()
    self.runtime.calls.clear()
    self.assertEqual(self.invoke("recreate", "first")[0], 0)
    self.assertEqual(self.invoke("recreate", "--all")[0], 0)
    self.assertEqual(self.runtime.calls, [("recreate", "first"), ("recreate", "first"), ("recreate", "second")])
    self.assertNotEqual(self.invoke("recreate", "removed")[0], 0)
    self.assertEqual(self.load(), before)

  def test_invalid_registry_leaves_runtime_untouched(self):
    for broken in (
      "projects:\n  sample: {autostart: true}\n  sample: {autostart: false}\n",
      "projects:\n  a: {id: aaaaaaaaaaaa, autostart: true}\n  b: {id: aaaaaaaaaaaa, autostart: true}\n",
      "projects:\n  a: {ssh_port: 22001, autostart: true, deleted: true}\n  b: {ssh_port: 22001, autostart: true}\n",
      "projects:\n  sample: {autostart: 'false'}\n",
    ):
      with self.subTest(broken=broken):
        self.registry_path.write_text(broken)
        self.assertNotEqual(self.invoke("create", "sample-project")[0], 0)
        self.assertEqual(self.runtime.calls, [])
        self.assertEqual(self.registry_path.read_text(), broken)

  def test_create_reuses_allocation_after_runtime_failure(self):
    self.runtime.fail_to_start = True
    code, output, _ = self.invoke("create", "sample-project")
    self.assertNotEqual(code, 0)
    self.assertNotIn("rde-sample-project", output)
    entry = self.load()
    self.runtime.fail_to_start = False
    self.assertEqual(self.invoke("create", "sample-project")[0], 0)
    self.assertEqual(self.load(), entry)
    self.assertRegex(entry["sample-project"]["id"], r"^[0-9a-f]{12}$")

  def test_create_skips_a_used_port_and_prints_the_names_to_connect_to(self) -> None:
    self.runtime.occupied_ports.add(22001)
    code, output, error = self.invoke("create", "hoge-project")
    self.assertEqual(code, 0, error)
    self.assertEqual(self.load()["hoge-project"]["ssh_port"], 22002)
    for text in ("ssh rde-hoge-project", "ssh rdet-hoge-project"):
      self.assertIn(text, output)

  def test_connect_finds_the_port_by_name(self) -> None:
    for name in ("first", "second"):
      self.assertEqual(self.invoke("create", name)[0], 0)
    port = str(self.load()["second"]["ssh_port"])
    for host in ("rde-second", "rdet-second"):
      with self.subTest(host=host), patch("os.execvp") as execute:
        self.assertEqual(self.invoke("connect", host)[0], 0)
        execute.assert_called_once_with("nc", ["nc", "-N", "127.0.0.1", port])

  def test_connect_does_not_wait_for_another_operation(self) -> None:
    self.assertEqual(self.invoke("create", "sample")[0], 0)
    with self.app.registry.locked(), patch("os.execvp") as execute:
      self.assertEqual(self.invoke("connect", "rde-sample")[0], 0)
    execute.assert_called_once()

  def test_connect_explains_why_it_cannot_connect(self) -> None:
    for args in (("create", "stopped"), ("stop", "stopped"), ("create", "removed"), ("delete", "removed")):
      self.assertEqual(self.invoke(*args)[0], 0)
    for host, reason in (("rde-stopped", "dev-operator start stopped"), ("rde-removed", "利用できません"), ("rde-missing", "利用できません")):
      with self.subTest(host=host), patch("os.execvp") as execute:
        code, output, error = self.invoke("connect", host)
        self.assertNotEqual(code, 0)
        # The standard output belongs to the SSH connection.
        self.assertEqual(output, "")
        self.assertIn(reason, error)
        execute.assert_not_called()

  def test_manual_project_stops_and_does_not_autostart(self):
    for args in [
      ("create", "automatic"), ("create", "manual"), ("autostart", "manual", "off"), ("stop", "--all"), ("start", "--all"),
    ]:
      code, _, error = self.invoke(*args)
      self.assertEqual(code, 0, error)
    self.assertIn(("stop", "manual"), self.runtime.calls)
    self.assertEqual(self.runtime.running, {"automatic"})

  def test_start_completes_manual_yaml_entry(self):
    self.registry_path.write_text("projects:\n  edited: {autostart: false}\n")
    code, output, error = self.invoke("start", "edited")
    self.assertEqual(code, 0, error)
    self.assertIn("ssh rde-edited", output)
    self.assertRegex(self.load()["edited"]["id"], r"^[0-9a-f]{12}$")
    self.assertEqual(self.load()["edited"]["ssh_port"], 22001)
    self.assertFalse(self.load()["edited"]["autostart"])

  def test_delete_keeps_workspace(self):
    self.assertEqual(self.invoke("create", "sample")[0], 0)
    before = self.load()["sample"]
    data = self.root / "projects" / before["id"] / "workspace"
    data.mkdir(parents=True)
    (data / "work.txt").write_text("keep")
    self.assertEqual(self.invoke("delete", "sample")[0], 0)
    self.assertEqual((data / "work.txt").read_text(), "keep")
    self.assertEqual(self.load()["sample"], {**before, "deleted": True, "autostart": False})
    self.assertEqual(self.invoke("delete", "sample")[0], 0)
    self.assertNotEqual(self.invoke("start", "sample")[0], 0)

  def test_list_reports_runtime_state(self):
    self.assertEqual(self.invoke("create", "sample")[0], 0)
    self.runtime.running.clear()
    code, output, error = self.invoke("list")
    self.assertEqual(code, 0, error)
    self.assertIn("sample", output)
    self.assertIn("停止中", output)

  def test_update_runs_without_data_mount_and_reports_failure(self):
    app = Application(Registry(self.root), self.runtime, lambda: self.fail("update must not need the data volume"))
    for args, flags, code in ((["update"], [], 0), (["update", "--no-cache"], ["--pull", "--no-cache"], 0), (["update"], [], 3)):
      with self.subTest(args=args, code=code), patch("dev_operator.__main__.subprocess.run") as run, contextlib.redirect_stdout(io.StringIO()) as output, contextlib.redirect_stderr(io.StringIO()):
        run.return_value.returncode = code
        self.assertEqual(main(args, app), int(code != 0))
        run.assert_called_once_with(["/bin/bash", "/usr/local/sbin/common-dev-apply", *flags])
        self.assertEqual("dev-operator recreate" in output.getvalue(), code == 0)
    self.assertEqual(self.runtime.calls, [])

  def test_bad_mount_does_not_open_registry(self):
    class UnusableRuntime:
      def __getattr__(self, name):
        raise AssertionError(name)

    def bad_mount():
      raise ProjectError("マウントなし")

    result = main(["create", "sample"], Application(Registry(self.root), UnusableRuntime(), bad_mount))
    self.assertEqual(result, 1)
    self.assertEqual(list(self.root.iterdir()), [])
