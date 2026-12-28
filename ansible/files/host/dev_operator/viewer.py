from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from .registry import Project
from .runtime import DEVELOPER_ID, Runtime

NAME = "common-dev-viewer"
IMAGE = "caddy:2.11.9-alpine"


class Viewer:
  """One Caddy container that shows the workspaces of all projects, read-only, to a browser."""

  def __init__(self, root: Path, config: Path, port: int = 23000) -> None:
    self.root = root
    self.config = config
    self.port = port

  def remove(self) -> None:
    Runtime.docker("rm", "--force", NAME, absent_ok=True)

  def rebuild(self, projects: Iterable[Project]) -> None:
    """Replace the container with one that shows the given projects. Docker cannot add a mount to a running one."""
    mounts = []
    for project in projects:
      # Only the workspace: the folders next to it hold the credentials of the AI agents.
      workspace = self.root / "projects" / str(project.id) / "workspace"
      if not project.deleted and project.id is not None and workspace.is_dir():
        mounts.extend(("--mount", f"type=bind,source={workspace},target=/srv/{project.name},readonly"))
    self.remove()
    # The user owns the workspaces. on-failure, unlike always, does not start the container with Docker,
    # which would be before the data volume is mounted.
    Runtime.docker(
      "run", "--detach", "--name", NAME, "--restart", "on-failure", "--publish", f"127.0.0.1:{self.port}:8080",
      "--user", f"{DEVELOPER_ID}:{DEVELOPER_ID}", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
      "--memory", "128m", "--pids-limit", "64",
      "--mount", f"type=bind,source={self.config},target=/etc/caddy,readonly", *mounts, IMAGE,
    )
