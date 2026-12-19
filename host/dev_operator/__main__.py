from __future__ import annotations

import argparse
import secrets
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from .registry import FIRST_PORT, LAST_PORT, Project, ProjectError, Registry, validate_name
from .runtime import Runtime
from .tailnet import Tailnet

DATA = Path("/srv/dev-data")
DEVICE = Path("/dev/oracleoci/oraclevdb")
# Containers mount this directory, not the file: Ansible replaces the file, and a mounted file would stay old.
PUBLIC_KEYS = Path("/etc/common-dev/ssh-keys")
UPDATE_SCRIPT = "/usr/local/sbin/common-dev-apply"


def check_data_mount() -> None:
  result = subprocess.run(
    ["findmnt", "-rn", "-o", "SOURCE", "--mountpoint", str(DATA)],
    capture_output=True, text=True,
  )
  source = result.stdout.strip()
  if result.returncode != 0 or not source or Path(source).resolve() != DEVICE.resolve():
    raise ProjectError("所定の共有ボリュームが /srv/dev-data にマウントされていません。")


def update(*, no_cache: bool) -> None:
  flags = ["--pull", "--no-cache"] if no_cache else []
  if subprocess.run(["/bin/bash", UPDATE_SCRIPT, *flags]).returncode != 0:
    raise ProjectError("更新に失敗しました。直前の出力を確認してください。")
  print("更新しました。既存のプロジェクトには dev-operator recreate <プロジェクト名> で反映します。")


class Application:
  def __init__(
    self, registry: Registry, runtime: Runtime, check_mount: Callable[[], None], tailnet: Tailnet | None = None,
  ) -> None:
    self.registry = registry
    self.runtime = runtime
    self.check_mount = check_mount
    self.tailnet = tailnet

  def allocate(self, project: Project, projects: dict[str, Project]) -> Project:
    identity = project.id
    if identity is None:
      used = {item.id for item in projects.values()}
      while identity is None or identity in used or (self.registry.root / "projects" / identity).exists():
        identity = secrets.token_hex(6)
    port = project.ssh_port
    if port is None:
      reserved = {item.ssh_port for item in projects.values()}
      port = next((
        candidate for candidate in range(FIRST_PORT, LAST_PORT + 1)
        if candidate not in reserved and self.runtime.is_port_available(candidate)
      ), None)
    if port is None:
      raise ProjectError("割り当て可能な SSH ポートがありません。")
    return replace(project, id=identity, ssh_port=port)

  @staticmethod
  def ssh_config(project: Project) -> None:
    print(f"""Host {project.name}
  HostName 127.0.0.1
  Port {project.ssh_port}
  User developer
  ProxyJump oci-dev
  HostKeyAlias common-dev-{project.id}""")

  @staticmethod
  def get(projects: dict[str, Project], name: str, *, include_deleted: bool = False) -> Project:
    project = projects.get(validate_name(name))
    if project is None or (project.deleted and not include_deleted):
      raise ProjectError(f"プロジェクト {name} は利用できません。")
    return project

  def handle(self, args: argparse.Namespace) -> None:
    self.check_mount()
    with self.registry.locked():
      projects = self.registry.load()
      if args.command == "list":
        print("名前\t状態\t一括起動\tID\tSSH ポート")
        for project in sorted(projects.values(), key=lambda entry: entry.name):
          state = "削除済み" if project.deleted else ("稼働中" if self.runtime.is_running(project) else "停止中")
          auto = "対象" if project.autostart and not project.deleted else "対象外"
          print(f"{project.name}\t{state}\t{auto}\t{project.id or '-'}\t{project.ssh_port or '-'}")
      elif args.command == "create":
        name = validate_name(args.name)
        project = projects.get(name, Project(name))
        if project.deleted:
          raise ProjectError(f"プロジェクト {name} は削除済みです。別の名前を指定してください。")
        self.start(projects, [project], show_ssh=True)
      elif args.command == "start":
        targets = (
          [item for item in projects.values() if item.autostart and not item.deleted]
          if args.all else [self.get(projects, args.name)]
        )
        self.start(projects, targets, show_ssh=not args.all)
      elif args.command == "stop":
        targets = (
          [item for item in projects.values() if not item.deleted]
          if args.all else [self.get(projects, args.name)]
        )
        self.for_each(self.runtime.stop, targets)
      elif args.command == "recreate":
        targets = (
          [item for item in projects.values() if not item.deleted]
          if args.all else [self.get(projects, args.name)]
        )
        self.for_each(self.runtime.recreate, targets)
      elif args.command == "autostart":
        project = self.get(projects, args.name)
        projects[project.name] = replace(project, autostart=args.enabled == "on")
        self.registry.save(projects)
      else:
        project = self.get(projects, args.name, include_deleted=True)
        if not project.deleted:
          self.runtime.delete(project)
          self.unpublish(project)
          projects[project.name] = replace(project, deleted=True, autostart=False)
          self.registry.save(projects)

  def start(self, projects: dict[str, Project], selected: list[Project], *, show_ssh: bool) -> None:
    targets = []
    changed = False
    for project in selected:
      ready = self.allocate(project, projects)
      changed = changed or ready != projects.get(ready.name)
      projects[ready.name] = ready
      targets.append(ready)
    if changed:
      self.registry.save(projects)
    published = self.tailnet is not None and self.tailnet.is_ready()

    def start_one(project: Project) -> None:
      self.runtime.start(project)
      if published:
        self.publish(project)

    self.for_each(start_one, targets)
    if show_ssh:
      for target in targets:
        self.ssh_config(target)
        if published:
          print(f"# tailnet: ホストの tailnet 名のポート {target.ssh_port} でも、このコンテナに直接接続できます。")

  def publish(self, project: Project) -> None:
    # A serve failure must not stop the project: SSH through the host still works.
    assert self.tailnet is not None and project.ssh_port is not None
    try:
      self.tailnet.publish(project.ssh_port)
    except (ProjectError, OSError) as error:
      print(f"警告: {project.name} を tailnet に公開できませんでした。{error}", file=sys.stderr)

  def unpublish(self, project: Project) -> None:
    if self.tailnet is None or project.ssh_port is None or not self.tailnet.is_ready():
      return
    try:
      self.tailnet.unpublish(project.ssh_port)
    except (ProjectError, OSError) as error:
      print(f"警告: {project.name} の tailnet への公開を解除できませんでした。{error}", file=sys.stderr)

  @staticmethod
  def for_each(action: Callable[[Project], None], projects: list[Project]) -> None:
    errors = []
    for project in projects:
      try:
        action(project)
      except (ProjectError, OSError) as error:
        errors.append(f"{project.name}: {error}")
    if errors:
      raise ProjectError("\n".join(errors))


def main(argv: Sequence[str] | None = None, app: Application | None = None) -> int:
  parser = argparse.ArgumentParser(prog="dev-operator", description="OCI VM の開発コンテナを管理します。")
  commands = parser.add_subparsers(dest="command", required=True)
  commands.add_parser("list", help="登録済みのプロジェクトを表示します。")
  for command, help_text in (("create", "作成して起動します。"), ("delete", "コンテナとネットワークを削除します。")):
    commands.add_parser(command, help=help_text).add_argument("name", metavar="プロジェクト名")
  for command, help_text in (
    ("start", "プロジェクトを起動します。"), ("stop", "プロジェクトを停止します。"),
    ("recreate", "現在のイメージでコンテナを作り直します。"),
  ):
    target = commands.add_parser(command, help=help_text).add_mutually_exclusive_group(required=True)
    target.add_argument("name", nargs="?", metavar="プロジェクト名")
    target.add_argument("--all", action="store_true", help="対象プロジェクトをまとめて操作します。")
  autostart = commands.add_parser("autostart", help="一括起動の対象を設定します。")
  autostart.add_argument("name", metavar="プロジェクト名")
  autostart.add_argument("enabled", choices=("on", "off"))
  update_parser = commands.add_parser("update", help="配布元から取得し、ホストの処理と共通イメージを更新します。")
  update_parser.add_argument("--no-cache", action="store_true", help="キャッシュを使わず、ツールも最新版で作り直します。")
  args = parser.parse_args(argv)
  app = app or Application(Registry(DATA), Runtime(DATA, PUBLIC_KEYS), check_data_mount, Tailnet())
  try:
    if args.command == "update":
      update(no_cache=args.no_cache)
    else:
      app.handle(args)
  except (OSError, ProjectError, ValueError) as error:
    print(f"エラー: {error}", file=sys.stderr)
    return 1
  return 0


if __name__ == "__main__":
  sys.exit(main())
