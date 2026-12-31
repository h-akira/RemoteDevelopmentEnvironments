#!/usr/bin/env bash
set -euo pipefail

cd "$(cd -- "$(dirname -- "$0")/.." && pwd -P)"
"${PYTHON:-env/bin/python}" - <<'PY'
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

root = Path.cwd()
host = root / "ansible/files/host"
sys.path.insert(0, str(host))
from dev_operator.__main__ import Application, main
from dev_operator.registry import Registry
from dev_operator.runtime import Runtime


def run(*args, **kwargs):
  return subprocess.run(args, check=True, text=True, **kwargs)


class SmokeRuntime(Runtime):
  def prepare_project(self, project):
    storage, key = super().prepare_project(project)
    # The bind mount preserves the host UID on Docker Desktop.
    if os.geteuid() != 0:
      for name in ("workspace", "claude", "codex"):
        (storage / name).chmod(0o777)
      (storage / "codex" / "config.toml").chmod(0o644)
    return storage, key


with tempfile.TemporaryDirectory(dir=root / "tmp") as folder:
  data = Path(folder)
  identity = data / "client"
  run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(identity))
  # dev-operator mounts the directory, as Ansible installs it on the host.
  public_keys = data / "ssh-keys"
  public_keys.mkdir()
  (public_keys / "authorized_keys").write_text(identity.with_suffix(".pub").read_text())
  instructions = data / "claude-code"
  instructions.mkdir()
  for name in ("CLAUDE.md", "managed-settings.json"):
    (instructions / name).write_text((root / "ansible/files/claude-code" / name).read_text())
  tag = f"common-dev-ssh-smoke:{uuid.uuid4().hex[:12]}"
  registry = Registry(data)
  # Docker Desktop has no sysbox-runc. The Docker inside is checked on the VM, by container_docker_check.sh.
  runtime = SmokeRuntime(data, public_keys, instructions, tag, container_runtime="runc")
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

  run("docker", "build", "--tag", tag, str(root / "ansible/files/container"))

  def image(command):
    # No network: everything must already be installed in the image.
    return run(
      "docker", "run", "--rm", "--network", "none", "--entrypoint", "", "--user", "developer",
      "--env", "HOME=/home/developer", "--env", "TERM=xterm-256color", tag, "sh", "-c", command,
      capture_output=True,
    ).stdout.strip()

  try:
    config = run("docker", "image", "inspect", tag, "--format", "{{json .Config.Env}}", capture_output=True).stdout
    assert "/home/developer" not in config, config
    assert image("getent passwd developer | cut -d: -f7") == "/usr/bin/zsh"
    assert image("zsh -c 'node --version'").startswith("v26.")
    image("zsh -ec 'npm --version; claude --version; codex --version; python3 -m venv /tmp/venv; tmux -V; vim --version'")
    assert image("zsh -c 'command -v claude; command -v codex'") == "/home/developer/.local/bin/claude\n/home/developer/.local/bin/codex"
    shell = image("""zsh -ic 'print -r -- "$+functions[p10k] $+functions[zinit] $options[autocd]"; bindkey "^R"; locale charmap' 2>&1""")
    assert shell.splitlines() == ['1 1 on', '"^R" history-search-multi-word', 'UTF-8'], shell
    editor = image("""vim -N -es -i NONE -u ~/.vimrc -c 'redir! > /tmp/vim.txt' -c 'echo g:colors_name exists(":NERDTree") exists(":TComment")' -c 'scriptnames' -c 'redir END' -c 'qa!'; cat /tmp/vim.txt""")
    assert "atom-dark-256 2 2" in editor, editor
    assert not any(word in editor for word in ("copilot", "ddc", "denops", "lsp")), editor
    prompt = image("tmux new-session -d && sleep 4 && tmux capture-pane -e -p && tmux kill-server")
    assert re.search(r"\x1b\[38;5;50m", prompt), repr(prompt)
    assert image("git config init.defaultBranch; git config pull.rebase") == "main\nfalse"
    assert image("command -v deno || true") == ""
    # Build-time tool state must not leak into new projects.
    image("test ! -e ~/.claude && test ! -e ~/.codex && test ! -e ~/.claude.json")
    tmux = image("tmux new-session -d && sleep 2 && tmux show-options -gv prefix && tmux show-options -gv status-right && tmux kill-server")
    assert tmux.startswith("C-q\n") and "plugins/tmux/scripts/cpu_info.sh" in tmux, tmux
    cli("create", "smoke-first")
    cli("create", "smoke-second")
    projects = registry.load()
    first, second = projects["smoke-first"], projects["smoke-second"]
    assert first.ssh_port != second.ssh_port
    for project in (first, second):
      limits = runtime.inspect("container", project)["HostConfig"]
      assert (limits["Memory"], limits["MemorySwap"], limits["NanoCpus"], limits["PidsLimit"]) == (4 * 2**30, 4 * 2**30, 750000000, 512)
    assert ssh(first, 'printf "%s" "$CLAUDE_CONFIG_DIR"') == "/home/developer/.claude"
    assert ssh(first, "cat ~/.codex/config.toml") == 'cli_auth_credentials_store = "file"'
    # Codex leaves the sandboxing to the container, unless the project says otherwise.
    assert "danger-full-access" in ssh(first, "cd /workspace && ~/.local/bin/codex debug prompt-input hello")
    assert "read-only" in ssh(first, "cd /workspace && ~/.local/bin/codex -c sandbox_mode=read-only debug prompt-input hello")
    # Both agents read the shared instructions, which nobody can change from inside.
    shared = (instructions / "CLAUDE.md").read_text().strip()
    assert ssh(first, "cat /etc/claude-code/CLAUDE.md") == shared
    assert ssh(first, "cat ~/.codex/AGENTS.md") == shared
    # Claude Code signs neither commits nor pull requests.
    settings = json.loads(ssh(first, "cat /etc/claude-code/managed-settings.json"))
    assert settings["attribution"] == {"commit": "", "pr": "", "sessionUrl": False}
    assert ssh(first, "sudo -n touch /etc/claude-code/x 2>/dev/null || echo refused") == "refused"
    assert "作り直しても残るのは" in ssh(first, "cd /workspace && ~/.local/bin/codex debug prompt-input hello")
    # Ansible replaces the file. A running container shows the new one.
    (instructions / "new").write_text("replaced")
    (instructions / "new").replace(instructions / "CLAUDE.md")
    assert ssh(first, "cat ~/.codex/AGENTS.md") == "replaced"
    ssh(first, '''set -e
      mkdir -p ~/.claude/projects ~/.codex/sessions
      echo claude-history > ~/.claude/projects/fixture.jsonl
      echo codex-history > ~/.codex/sessions/fixture.jsonl
      echo claude-auth-fixture > ~/.claude/.credentials.json
      echo codex-auth-fixture > ~/.codex/auth.json
      echo claude-config-fixture > "$CLAUDE_CONFIG_DIR/.claude.json"
    ''')
    ssh(second, "test ! -e ~/.claude/.credentials.json && test ! -e ~/.codex/auth.json")
    ssh(first, "test ! -e /workspace/claude && test ! -e /workspace/codex")
    assert ssh(first, "id -un; id -u; echo data > /workspace/first.txt") == "developer\n10001"
    assert ssh(first, "sudo -n id -u") == "0"
    ssh(first, "sudo -n apt-get -qq update && sudo -n apt-get -qq install -y --no-install-recommends hostname tree")
    assert ssh(first, "command -v hostname >/dev/null && command -v tree >/dev/null && id -un") == "developer"
    assert ssh(second, "test ! -e /workspace/first.txt && id -un") == "developer"
    second_ip = next(iter(runtime.inspect("container", second)["NetworkSettings"]["Networks"].values()))["IPAddress"]
    result = subprocess.run(
      ["docker", "exec", runtime.resource_name(first), "timeout", "4", "bash", "-c",
       f"exec 3<>/dev/tcp/{shlex.quote(second_ip)}/22"],
      capture_output=True,
    )
    # Docker Desktop lets containers reach published ports on other bridge networks; Docker on Linux does not.
    if run("docker", "info", "--format", "{{.OperatingSystem}}", capture_output=True).stdout.strip() == "Docker Desktop":
      print("未確認: Docker Desktop では、プロジェクト間の通信の遮断を確かめられません。")
    else:
      assert result.returncode in (1, 124), f"Unexpected inter-project connection status: {result.returncode}"
    cli("autostart", "smoke-second", "off")
    cli("stop", "--all")
    assert not runtime.is_running(first) and not runtime.is_running(second)
    cli("start", "--all")
    assert runtime.is_running(first) and not runtime.is_running(second)
    assert ssh(first, "cat /workspace/first.txt") == "data"
    ssh(first, "command -v hostname >/dev/null && command -v tree >/dev/null")
    # Recreating picks up the current image: added packages go away, project data stays.
    old_ids = {name: runtime.inspect("container", item)["Id"] for name, item in (("first", first), ("second", second))}
    cli("recreate", "--all")
    assert runtime.inspect("container", first)["Id"] != old_ids["first"]
    assert runtime.is_running(first) and not runtime.is_running(second)
    assert runtime.inspect("container", second) is None
    assert ssh(first, "cat /workspace/first.txt; command -v tree >/dev/null || echo removed") == "data\nremoved"
    assert ssh(first, "node --version && claude --version >/dev/null && echo ok").endswith("ok")
    previous_id = runtime.inspect("container", first)["Id"]
    runtime.delete(first)
    cli("start", "smoke-first")
    assert runtime.inspect("container", first)["Id"] != previous_id
    assert ssh(first, '''cat /workspace/first.txt ~/.claude/projects/fixture.jsonl ~/.codex/sessions/fixture.jsonl \\
      ~/.claude/.credentials.json ~/.codex/auth.json "$CLAUDE_CONFIG_DIR/.claude.json"''') == (
      "data\nclaude-history\ncodex-history\nclaude-auth-fixture\ncodex-auth-fixture\nclaude-config-fixture"
    )
    cli("delete", "smoke-first")
    storage = data / "projects" / first.id
    assert (storage / "workspace" / "first.txt").read_text().strip() == "data"
    assert (storage / "claude" / ".credentials.json").read_text().strip() == "claude-auth-fixture"
    assert (storage / "codex" / "auth.json").read_text().strip() == "codex-auth-fixture"
    assert runtime.inspect("container", first) is None
    assert runtime.inspect("network", first) is None
    print("コンテナ2件の SSH、sudo、プロジェクト分離、停止・再開、再作成後の開発データとツール状態の保持、標準ツールとシェル設定、AI 向けの共通の指示を確認しました。")
  finally:
    for project in registry.load().values():
      runtime.delete(project)
    run("docker", "image", "rm", tag, stdout=subprocess.DEVNULL)
PY
