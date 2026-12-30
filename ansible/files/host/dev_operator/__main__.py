from __future__ import annotations

import argparse
import getpass
import os
import re
import secrets
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from .github import Access, GitHub, query
from .registry import FIRST_PORT, LAST_PORT, Project, ProjectError, Registry, validate_name
from .runtime import Runtime
from .tailnet import Tailnet
from .viewer import Viewer

DATA = Path("/srv/dev-data")
DEVICE = Path("/dev/oracleoci/oraclevdb")
# Containers mount these directories, not the files: Ansible replaces the files, and a mounted file would stay old.
PUBLIC_KEYS = Path("/etc/common-dev/ssh-keys")
INSTRUCTIONS = Path("/etc/common-dev/claude-code")
VIEWER_CONFIG = Path("/etc/common-dev/viewer")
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
    github: GitHub | None = None, viewer: Viewer | None = None,
  ) -> None:
    self.registry = registry
    self.runtime = runtime
    self.check_mount = check_mount
    self.tailnet = tailnet
    self.github = github
    self.viewer = viewer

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

  def connect(self, host: str) -> None:
    """Become a connection to the SSH server of a project, for the ProxyCommand of the PCs."""
    name = re.sub(r"^rdet?-", "", host)
    self.check_mount()
    # Not locked: the file is replaced as a whole, and an operation on another project may take minutes.
    project = self.get(self.registry.load(), name)
    if project.ssh_port is None or not self.runtime.is_running(project):
      raise ProjectError(f"プロジェクト {name} は停止中です。ホストで dev-operator start {name} を実行してください。")
    # -N passes the end of the input on. Without it, nc would outlive a connection that was cut.
    os.execvp("nc", ["nc", "-N", "127.0.0.1", str(project.ssh_port)])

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
        self.start(projects, [project], show_ssh=True, rebuild_viewer=True)
      elif args.command == "start":
        targets = (
          [item for item in projects.values() if item.autostart and not item.deleted]
          if args.all else [self.get(projects, args.name)]
        )
        self.start(projects, targets, show_ssh=not args.all, rebuild_viewer=args.all)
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
        self.for_each(self.recreate, targets)
      elif args.command == "autostart":
        project = self.get(projects, args.name)
        projects[project.name] = replace(project, autostart=args.enabled == "on")
        self.registry.save(projects)
      elif args.command == "viewer":
        self.rebuild_viewer(projects)
      else:
        project = self.get(projects, args.name, include_deleted=True)
        if not project.deleted:
          if self.github is not None:
            self.github.forget(project)
          self.runtime.delete(project)
          self.unpublish(project)
          projects[project.name] = replace(project, deleted=True, autostart=False)
          self.registry.save(projects)
          self.try_rebuild_viewer(projects)

  def start(self, projects: dict[str, Project], selected: list[Project], *, show_ssh: bool, rebuild_viewer: bool) -> None:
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
        self.publish(project.name, project.ssh_port)
      self.connect_github(project)

    try:
      self.for_each(start_one, targets)
    finally:
      if rebuild_viewer:
        self.try_rebuild_viewer(projects)
    if show_ssh:
      for target in targets:
        print(f"接続: ssh rde-{target.name}（Tailscale を通るときは ssh rdet-{target.name}）")
        if published:
          print(f"# tailnet: ホストの tailnet 名のポート {target.ssh_port} でも、このコンテナに直接接続できます。")
          if self.viewer is not None:
            print(f"# ブラウザ: http://<ホストの tailnet 名>:{self.viewer.port}/{target.name}/ で、/workspace のファイルを見られます。")

  def rebuild_viewer(self, projects: dict[str, Project]) -> None:
    """The only operation on the viewer: it always follows the registry."""
    if self.viewer is None:
      return
    self.viewer.rebuild(projects.values())
    if self.tailnet is not None and self.tailnet.is_ready():
      self.tailnet.publish(self.viewer.port)

  def try_rebuild_viewer(self, projects: dict[str, Project]) -> None:
    # The projects are usable without the viewer, so a failure must not stop them.
    try:
      self.rebuild_viewer(projects)
    except (ProjectError, OSError) as error:
      print(f"警告: ファイルをブラウザで見るための Caddy を作り直せませんでした。{error}", file=sys.stderr)

  def recreate(self, project: Project) -> None:
    self.runtime.recreate(project)
    if self.runtime.is_running(project):
      self.connect_github(project)

  def connect_github(self, project: Project) -> None:
    if self.github is None:
      return
    # The project is usable without GitHub, so a failure must not stop it.
    try:
      self.github.connect(project)
    except (ProjectError, OSError) as error:
      print(f"警告: {project.name} を GitHub 用の nginx につなげませんでした。{error}", file=sys.stderr)

  def github_list(self, name: str | None) -> None:
    assert self.github is not None
    self.check_mount()
    with self.registry.locked():
      projects = self.registry.load()
      targets = [self.get(projects, name)] if name else sorted(
        (item for item in projects.values() if not item.deleted), key=lambda entry: entry.name,
      )
      tokens = [(project.name, self.github.token(project)) for project in targets]
    # GitHub may answer slowly, so the registry is not locked here.
    for project_name, token in tokens:
      if token is None:
        print(f"{project_name}: 未登録")
        continue
      try:
        access = query(token)
      except ProjectError as error:
        print(f"{project_name}: 確認できません（{error}）")
        continue
      if access is None:
        print(f"{project_name}: 無効（期限切れか、GitHub で削除済み）")
      else:
        print(f"{project_name}: 有効")
        self.show_access(access)

  @staticmethod
  def show_access(access: Access) -> None:
    print(f"  期限: {access.expiration or 'なし'}")
    print("  リポジトリ:" if access.repositories else "  リポジトリ: なし")
    for repository in access.repositories:
      print(f"    {repository}")

  def github_token(self, name: str) -> None:
    """Ask for a token, show what it reaches, and store it only after a yes."""
    assert self.github is not None
    self.check_mount()
    with self.registry.locked():
      project = self.get(self.registry.load(), name)
      if project.id is None:
        raise ProjectError(f"プロジェクト {name} を先に起動してください。")
      replacing = self.github.token(project) is not None
    # Not locked while a person is typing.
    token = getpass.getpass("PAT を貼り付けて Enter（画面には表示されません）: ").strip()
    # Pasting into a terminal can lose characters without any sign.
    print(f"受け取った文字列: {len(token)} 文字、末尾は {token[-4:]}")
    # The token becomes a part of the nginx configuration, so nothing but these characters may pass.
    if not re.fullmatch(r"github_pat_[A-Za-z0-9_]+", token):
      raise ProjectError("fine-grained PAT（github_pat_ で始まる文字列）を貼り付けてください。何も変更していません。")
    access = query(token)
    if access is None:
      raise ProjectError("この PAT は GitHub に拒否されました。何も変更していません。")
    print("この PAT で触れる非公開リポジトリ:")
    self.show_access(access)
    if not access.repositories:
      raise ProjectError("触れる非公開リポジトリがありません。GitHub の画面で、リポジトリを選んでください。何も変更していません。")
    question = "登録済みの PAT を、この PAT に置き換えますか？" if replacing else f"{name} に登録しますか？"
    if input(f"{question} [y/N]: ").strip().lower() != "y":
      print("中止しました。何も変更していません。")
      return
    with self.registry.locked():
      project = self.get(self.registry.load(), name)
      self.github.register(project, token)
      if self.runtime.is_running(project):
        self.connect_github(project)
    print(f"{name} に登録しました。")
    if replacing:
      print("前の PAT は、GitHub では期限まで有効です。https://github.com/settings/personal-access-tokens で削除してください。")

  def publish(self, name: str, port: int | None) -> None:
    # A serve failure must not stop the project: SSH through the host still works.
    assert self.tailnet is not None and port is not None
    try:
      self.tailnet.publish(port)
    except (ProjectError, OSError) as error:
      print(f"警告: {name} を tailnet に公開できませんでした。{error}", file=sys.stderr)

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
  connect = commands.add_parser("connect", help="標準入出力を開発コンテナの SSH につなぎます（PC の ~/.ssh/config の ProxyCommand 用）。")
  connect.add_argument("name", metavar="接続名", help="rde-<プロジェクト名> か rdet-<プロジェクト名>")
  autostart = commands.add_parser("autostart", help="一括起動の対象を設定します。")
  autostart.add_argument("name", metavar="プロジェクト名")
  autostart.add_argument("enabled", choices=("on", "off"))
  token = commands.add_parser("github-token", help="プロジェクトが使う GitHub の PAT を登録するか、置き換えます。")
  token.add_argument("name", metavar="プロジェクト名")
  token_list = commands.add_parser("github-list", help="登録済みの PAT の状態、期限、リポジトリを表示します。")
  token_list.add_argument("name", nargs="?", metavar="プロジェクト名")
  commands.add_parser("viewer", help="ファイルをブラウザで見るための Caddy を、今のプロジェクトの一覧で作り直します。")
  update_parser = commands.add_parser("update", help="配布元から取得し、ホストの処理と共通イメージを更新します。")
  update_parser.add_argument("--no-cache", action="store_true", help="キャッシュを使わず、ツールも最新版で作り直します。")
  args = parser.parse_args(argv)
  app = app or Application(Registry(DATA), Runtime(DATA, PUBLIC_KEYS, INSTRUCTIONS), check_data_mount, Tailnet(), GitHub(DATA), Viewer(DATA, VIEWER_CONFIG))
  try:
    if args.command == "update":
      update(no_cache=args.no_cache)
    elif args.command == "connect":
      app.connect(args.name)
    elif args.command == "github-list":
      app.github_list(args.name)
    elif args.command == "github-token":
      app.github_token(args.name)
    else:
      app.handle(args)
  except (EOFError, KeyboardInterrupt):
    print("\n中止しました。", file=sys.stderr)
    return 1
  except (OSError, ProjectError, ValueError) as error:
    print(f"エラー: {error}", file=sys.stderr)
    return 1
  return 0


if __name__ == "__main__":
  sys.exit(main())
