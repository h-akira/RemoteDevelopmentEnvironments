from __future__ import annotations

import json
import shutil
import subprocess

from .registry import ProjectError


class Tailnet:
  """Publish loopback ports of the host inside the tailnet with `tailscale serve`."""

  def __init__(self, command: str = "tailscale") -> None:
    self.command = command

  def is_ready(self) -> bool:
    """Return True when tailscaled is installed and logged in to a tailnet."""
    if shutil.which(self.command) is None:
      return False
    result = subprocess.run([self.command, "status", "--json"], capture_output=True, text=True)
    if result.returncode != 0:
      return False
    try:
      status = json.loads(result.stdout)
    except json.JSONDecodeError:
      return False
    return isinstance(status, dict) and status.get("BackendState") == "Running"

  def serve(self, *args: str) -> None:
    result = subprocess.run([self.command, "serve", *args], capture_output=True, text=True)
    if result.returncode != 0:
      raise ProjectError(f"tailscale serve に失敗しました。{result.stderr.strip()}")

  def publish(self, port: int) -> None:
    # The services listen only on the host loopback; serve keeps them inside the tailnet.
    self.serve("--bg", f"--tcp={port}", f"tcp://127.0.0.1:{port}")

  def unpublish(self, port: int) -> None:
    self.serve(f"--tcp={port}", "off")
