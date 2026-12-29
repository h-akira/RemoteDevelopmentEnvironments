from __future__ import annotations

import json
import os
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from .registry import Project, ProjectError

LABEL = "io.common-development.project-id"
DEVELOPER_ID = 10001
CONTAINER_LIMITS = ("--memory", "2g", "--memory-swap", "2g", "--cpus", "0.75", "--pids-limit", "512")
PROJECT_MOUNTS = (
  ("workspace", "/workspace"),
  ("claude", "/home/developer/.claude"),
  ("codex", "/home/developer/.codex"),
)
# Claude Code reads CLAUDE.md here by itself. Codex reads it through a link in ~/.codex.
INSTRUCTIONS_TARGET = "/etc/claude-code"
CODEX_LINK_TARGET = f"{INSTRUCTIONS_TARGET}/CLAUDE.md"


class Runtime:
  def __init__(
    self, root: Path, public_keys: Path, instructions: Path, image: str = "common-dev-workspace:local",
    container_runtime: str = "sysbox-runc",
  ) -> None:
    self.root = root
    self.public_keys = public_keys
    self.instructions = instructions
    self.image = image
    self.container_runtime = container_runtime

  @staticmethod
  def docker(*args: str, absent_ok: bool = False) -> str | None:
    result = subprocess.run(["docker", *args], capture_output=True, text=True)
    if result.returncode == 0:
      return result.stdout
    error = result.stderr.strip()
    if absent_ok and any(message in error.lower() for message in ("no such container", "no such object", "not found")):
      return None
    raise ProjectError(f"Docker の {args[0]} に失敗しました。{error}")

  @staticmethod
  def is_port_available(port: int) -> bool:
    try:
      with socket.socket() as candidate:
        candidate.bind(("127.0.0.1", port))
      return True
    except OSError:
      return False

  @staticmethod
  def resource_name(project: Project) -> str:
    if project.id is None:
      raise ProjectError(f"プロジェクト {project.name} に ID が割り当てられていません。")
    return "common-dev-" + project.id

  def inspect(self, kind: str, project: Project) -> dict[str, Any] | None:
    if project.id is None:
      return None
    name = self.resource_name(project)
    output = self.docker(kind, "inspect", name, absent_ok=True)
    if output is None:
      return None
    data = json.loads(output)[0]
    labels = data.get("Config", {}).get("Labels") if kind == "container" else data.get("Labels")
    if (labels or {}).get(LABEL) != project.id:
      raise ProjectError(f"Docker の {kind} {name} はこのプロジェクトが所有するリソースではありません。")
    return data

  def is_running(self, project: Project) -> bool:
    container = self.inspect("container", project)
    return container is not None and container["State"]["Running"]

  @staticmethod
  def prepare_directory(path: Path) -> os.stat_result:
    if path.is_symlink():
      raise ProjectError(f"保存先にシンボリックリンクは使用できません。{path}")
    path.mkdir(mode=0o700, exist_ok=True)
    return path.stat()

  @staticmethod
  def seed_codex_config(storage: Path) -> None:
    config = storage / "codex" / "config.toml"
    if config.exists() or config.is_symlink():
      return
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=storage) as initial:
      initial.write('cli_auth_credentials_store = "file"\n')
      initial.flush()
      if os.geteuid() == 0:
        os.fchown(initial.fileno(), DEVELOPER_ID, DEVELOPER_ID)
      try:
        os.link(initial.name, config)
      except FileExistsError:
        pass

  @staticmethod
  def check_codex_instructions(storage: Path) -> bool:
    """Return whether the link exists, and refuse anything else in its place."""
    link = storage / "codex" / "AGENTS.md"
    if link.is_symlink() and os.readlink(link) == CODEX_LINK_TARGET:
      return True
    if link.is_symlink() or link.exists():
      raise ProjectError(
        f"~/.codex/AGENTS.md が、共通の指示 {CODEX_LINK_TARGET} へのリンクではありません。"
        f"残したい内容を /workspace の AGENTS.md などに移し、ホストの {link} を消してから、やり直してください。"
      )
    return False

  def prepare_project(self, project: Project) -> tuple[Path, Path]:
    name = self.resource_name(project)
    assert project.id is not None
    projects = self.root / "projects"
    storage = projects / project.id
    is_root = os.geteuid() == 0
    for parent in (projects, storage):
      info = self.prepare_directory(parent)
      if is_root and (info.st_uid != 0 or info.st_mode & 0o022):
        raise ProjectError(f"保存先の親はホストの root が管理するディレクトリを指定してください。{parent}")
    for folder, _ in PROJECT_MOUNTS:
      path = storage / folder
      self.prepare_directory(path)
      if is_root:
        os.chown(path, DEVELOPER_ID, DEVELOPER_ID, follow_symlinks=False)
    self.seed_codex_config(storage)
    if not self.check_codex_instructions(storage):
      # The target exists only inside the container.
      (storage / "codex" / "AGENTS.md").symlink_to(CODEX_LINK_TARGET)
    key_folder = self.root / "ssh-host-keys" / project.id
    key_folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = key_folder / "ssh_host_ed25519_key"
    if not key.is_file():
      result = subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(key)])
      if result.returncode != 0:
        raise ProjectError(f"プロジェクト {project.name} の SSH ホスト鍵を作成できません。")
    return storage, key

  def start(self, project: Project) -> None:
    name = self.resource_name(project)
    port = project.ssh_port
    if port is None:
      raise ProjectError(f"プロジェクト {project.name} に SSH ポートが割り当てられていません。")
    label = f"{LABEL}={project.id}"
    container = self.inspect("container", project)
    if container is None:
      storage, key = self.prepare_project(project)
      if self.inspect("network", project) is None:
        self.docker("network", "create", "--driver", "bridge", "--label", label, name)
      mounts = []
      for folder, target in PROJECT_MOUNTS:
        mounts.extend(("--mount", f"type=bind,source={storage / folder},target={target}"))
      self.docker(
        # sysbox-runc lets the container run its own Docker, although its root is an ordinary user on the host.
        # The time to stop covers the containers of that Docker.
        "create", "--name", name, "--runtime", self.container_runtime, "--stop-timeout", "30",
        "--label", label, "--network", name, *CONTAINER_LIMITS,
        "--publish", f"127.0.0.1:{port}:22", *mounts,
        "--mount", f"type=bind,source={self.public_keys},target=/run/dev-ssh/keys,readonly",
        "--mount", f"type=bind,source={key},target=/run/dev-ssh/ssh_host_ed25519_key,readonly",
        "--mount", f"type=bind,source={self.instructions},target={INSTRUCTIONS_TARGET},readonly",
        self.image,
      )
    else:
      expected = [{"HostIp": "127.0.0.1", "HostPort": str(port)}]
      if container["HostConfig"]["PortBindings"].get("22/tcp") != expected:
        raise ProjectError(f"プロジェクト {project.name} の保存済み SSH ポートを確認してください。")
      self.docker("update", *CONTAINER_LIMITS, name)
    if container is None or not container["State"]["Running"]:
      self.docker("start", name)
    self.wait_for_ssh(project.name, port)

  @staticmethod
  def wait_for_ssh(name: str, port: int) -> None:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
      try:
        with socket.create_connection(("127.0.0.1", port), timeout=1) as connection:
          if connection.recv(64).startswith(b"SSH-"):
            return
      except OSError:
        pass
      time.sleep(0.2)
    raise ProjectError(f"プロジェクト {name} の SSH サーバーが起動しませんでした。")

  def stop(self, project: Project) -> None:
    if self.is_running(project):
      self.docker("stop", self.resource_name(project))

  def recreate(self, project: Project) -> None:
    """Replace the container with one from the current image, keeping project data."""
    container = self.inspect("container", project)
    if container is None:
      return
    # Fail before removing anything when the replacement could not be created.
    self.docker("image", "inspect", self.image)
    assert project.id is not None
    self.check_codex_instructions(self.root / "projects" / project.id)
    running = container["State"]["Running"]
    if running:
      self.docker("stop", self.resource_name(project))
    self.docker("rm", self.resource_name(project))
    if running:
      self.start(project)

  def delete(self, project: Project) -> None:
    container = self.inspect("container", project)
    network = self.inspect("network", project)
    if container is not None:
      self.stop(project)
      self.docker("rm", self.resource_name(project))
    if network is not None:
      self.docker("network", "rm", self.resource_name(project))
