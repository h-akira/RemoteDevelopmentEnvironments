#!/usr/bin/env bash
set -euo pipefail

cd "$(cd -- "$(dirname -- "$0")/.." && pwd -P)"
"${PYTHON:-env/bin/python}" - <<'PY'
import os
import shlex
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

root = Path.cwd()
host = root / "terraform/modules/dev_environment/host"
sys.path.insert(0, str(host))
from dev_operator.__main__ import Application, main
from dev_operator.registry import Registry
from dev_operator.runtime import Runtime


def run(*args, **kwargs):
  return subprocess.run(args, check=True, text=True, **kwargs)


class SmokeRuntime(Runtime):
  def prepare_workspace(self, project):
    workspace, key = super().prepare_workspace(project)
    # The bind mount preserves the host UID on Docker Desktop.
    if os.geteuid() != 0:
      workspace.chmod(0o777)
    return workspace, key


with tempfile.TemporaryDirectory(dir=root / "tmp") as folder:
  data = Path(folder)
  identity = data / "client"
  run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(identity))
  tag = f"common-dev-ssh-smoke:{uuid.uuid4().hex[:12]}"
  registry = Registry(data)
  runtime = SmokeRuntime(data, identity.with_suffix(".pub"), tag)
  app = Application(registry, runtime, lambda: None)

  def cli(*args):
    assert main(args, app) == 0

  def ssh(project, command):
    return run(
      "ssh", "-F", "/dev/null", "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
      "-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={data / 'known_hosts'}",
      "-o", f"HostKeyAlias={runtime.resource_name(project)}", "-i", str(identity),
      "-p", str(project.ssh_port), "developer@127.0.0.1", command,
      capture_output=True,
    ).stdout.strip()

  run("docker", "build", "--tag", tag, str(host))
  try:
    cli("create", "smoke-first")
    cli("create", "smoke-second")
    projects = registry.load()
    first, second = projects["smoke-first"], projects["smoke-second"]
    assert first.ssh_port != second.ssh_port
    for project in (first, second):
      limits = runtime.inspect("container", project)["HostConfig"]
      assert (limits["Memory"], limits["MemorySwap"], limits["NanoCpus"], limits["PidsLimit"]) == (2**31, 2**31, 750000000, 512)
    assert ssh(first, "id -un; id -u; echo data > /workspace/first.txt") == "developer\n10001"
    assert ssh(first, "sudo -n id -u") == "0"
    ssh(first, "sudo -n apt-get -qq update && sudo -n apt-get -qq install -y --no-install-recommends hostname vim-tiny")
    assert ssh(first, "command -v hostname >/dev/null && command -v vi >/dev/null && id -un") == "developer"
    assert ssh(second, "test ! -e /workspace/first.txt && id -un") == "developer"
    second_ip = next(iter(runtime.inspect("container", second)["NetworkSettings"]["Networks"].values()))["IPAddress"]
    result = subprocess.run(
      ["docker", "exec", runtime.resource_name(first), "timeout", "4", "bash", "-c",
       f"exec 3<>/dev/tcp/{shlex.quote(second_ip)}/22"],
      capture_output=True,
    )
    assert result.returncode in (1, 124), f"Unexpected inter-project connection status: {result.returncode}"
    cli("autostart", "smoke-second", "off")
    cli("stop", "--all")
    assert not runtime.is_running(first) and not runtime.is_running(second)
    cli("start", "--all")
    assert runtime.is_running(first) and not runtime.is_running(second)
    assert ssh(first, "cat /workspace/first.txt") == "data"
    ssh(first, "command -v hostname >/dev/null && command -v vi >/dev/null")
    cli("delete", "smoke-first")
    assert (data / "projects" / first.id / "first.txt").read_text().strip() == "data"
    assert runtime.inspect("container", first) is None
    assert runtime.inspect("network", first) is None
    print("コンテナ2件の SSH、sudo によるパッケージ導入、分離、再起動、データ保持を確認しました。")
  finally:
    for project in registry.load().values():
      runtime.delete(project)
    run("docker", "image", "rm", tag, stdout=subprocess.DEVNULL)
PY
