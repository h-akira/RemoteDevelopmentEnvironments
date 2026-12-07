from __future__ import annotations

import json
import os
import socket
import subprocess
import time
from pathlib import Path
from typing import Any

from .registry import Project, ProjectError

LABEL = "io.common-development.project-id"
DEVELOPER_ID = 10001
CONTAINER_LIMITS = ("--memory", "2g", "--memory-swap", "2g", "--cpus", "0.75", "--pids-limit", "512")


class Runtime:
  def __init__(self, root: Path, public_key: Path, image: str = "common-dev-workspace:local") -> None:
    self.root = root
    self.public_key = public_key
    self.image = image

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

  def prepare_workspace(self, project: Project) -> tuple[Path, Path]:
    name = self.resource_name(project)
    assert project.id is not None
    workspace = self.root / "projects" / project.id
    try:
      workspace.mkdir(parents=True)
    except FileExistsError:
      if not workspace.is_dir() or workspace.is_symlink():
        raise ProjectError(f"プロジェクト {project.name} の作業ディレクトリを使用できません。")
    if os.geteuid() == 0:
      os.chown(workspace, DEVELOPER_ID, DEVELOPER_ID)
    key_folder = self.root / "ssh-host-keys" / project.id
    key_folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = key_folder / "ssh_host_ed25519_key"
    if not key.is_file():
      result = subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(key)])
      if result.returncode != 0:
        raise ProjectError(f"プロジェクト {project.name} の SSH ホスト鍵を作成できません。")
    return workspace, key

  def start(self, project: Project) -> None:
    name = self.resource_name(project)
    port = project.ssh_port
    if port is None:
      raise ProjectError(f"プロジェクト {project.name} に SSH ポートが割り当てられていません。")
    workspace, key = self.prepare_workspace(project)
    label = f"{LABEL}={project.id}"
    if self.inspect("network", project) is None:
      self.docker("network", "create", "--driver", "bridge", "--label", label, name)
    container = self.inspect("container", project)
    if container is None:
      self.docker(
        "create", "--name", name, "--label", label, "--network", name, *CONTAINER_LIMITS,
        "--publish", f"127.0.0.1:{port}:22", "--mount", f"type=bind,source={workspace},target=/workspace",
        "--mount", f"type=bind,source={self.public_key},target=/run/dev-ssh/authorized_keys,readonly",
        "--mount", f"type=bind,source={key},target=/run/dev-ssh/ssh_host_ed25519_key,readonly",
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

  def delete(self, project: Project) -> None:
    container = self.inspect("container", project)
    network = self.inspect("network", project)
    if container is not None:
      self.stop(project)
      self.docker("rm", self.resource_name(project))
    if network is not None:
      self.docker("network", "rm", self.resource_name(project))
