from __future__ import annotations

import fcntl
import os
import re
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

FIRST_PORT = 22001
LAST_PORT = 22999


class ProjectError(Exception):
  pass


def validate_name(name: Any) -> str:
  if not isinstance(name, str) or name == "oci-dev" or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", name):
    raise ProjectError("プロジェクト名は1〜63文字の小文字・数字・ハイフンで指定してください。先頭と末尾は英数字にし、oci-dev は使用できません。")
  return name


@dataclass(frozen=True)
class Project:
  name: str
  id: str | None = None
  ssh_port: int | None = None
  autostart: bool = True
  deleted: bool = False

  @classmethod
  def from_entry(cls, key: Any, value: Any) -> Project:
    name = validate_name(key)
    fields = {"id", "ssh_port", "autostart", "deleted"}
    if not isinstance(value, dict) or set(value) - fields:
      raise ProjectError(f"プロジェクト {name} の設定項目が不正です。")
    project = cls(name, **value)
    if project.id is not None and (
      not isinstance(project.id, str) or not re.fullmatch(r"[0-9a-f]{12}", project.id)
    ):
      raise ProjectError(f"プロジェクト {name} の ID は16進数の小文字12桁で指定してください。")
    if project.ssh_port is not None and (
      type(project.ssh_port) is not int or not FIRST_PORT <= project.ssh_port <= LAST_PORT
    ):
      raise ProjectError(f"プロジェクト {name} の SSH ポートは {FIRST_PORT}〜{LAST_PORT} で指定してください。")
    if type(project.autostart) is not bool or type(project.deleted) is not bool:
      raise ProjectError(f"プロジェクト {name} の autostart と deleted は真偽値で指定してください。")
    return project

  def entry(self) -> dict[str, str | int | bool]:
    entry: dict[str, str | int | bool] = {}
    if self.id is not None:
      entry["id"] = self.id
    if self.ssh_port is not None:
      entry["ssh_port"] = self.ssh_port
    entry["autostart"] = self.autostart
    if self.deleted:
      entry["deleted"] = True
    return entry


class UniqueKeyLoader(yaml.SafeLoader):
  def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
    mapping = {}
    for key, value in self.construct_pairs(node, deep=deep):
      if not isinstance(key, str):
        raise ProjectError("マスター YAML のキーは文字列で指定してください。")
      if key in mapping:
        raise ProjectError(f"マスター YAML でキー {key} が重複しています。")
      mapping[key] = value
    return mapping


class Registry:
  def __init__(self, root: Path) -> None:
    self.root = root
    self.path = root / "projects.yaml"
    self.previous: bytes | None = None

  @contextmanager
  def locked(self) -> Iterator[None]:
    with (self.root / ".dev-operator.lock").open("a") as lock:
      fcntl.flock(lock, fcntl.LOCK_EX)
      yield

  def read(self) -> bytes | None:
    try:
      return self.path.read_bytes()
    except FileNotFoundError:
      return None

  def load(self) -> dict[str, Project]:
    self.previous = self.read()
    if self.previous is None:
      return {}
    try:
      data = yaml.load(self.previous, Loader=UniqueKeyLoader)
    except yaml.YAMLError as error:
      raise ProjectError(f"マスター YAML を読み込めません。{error}") from error
    if not isinstance(data, dict) or set(data) != {"projects"} or not isinstance(data["projects"], dict):
      raise ProjectError("マスター YAML に projects のマッピングを指定してください。")
    projects = {key: Project.from_entry(key, entry) for key, entry in data["projects"].items()}
    for field, label in (("id", "ID"), ("ssh_port", "SSH ポート")):
      values = [getattr(project, field) for project in projects.values() if getattr(project, field) is not None]
      if len(values) != len(set(values)):
        raise ProjectError(f"マスター YAML で {label} が重複しています。")
    return projects

  def save(self, projects: Mapping[str, Project]) -> None:
    data = {"projects": {name: project.entry() for name, project in projects.items()}}
    content = yaml.safe_dump(data, allow_unicode=True, sort_keys=False).encode()
    if self.read() != self.previous:
      raise ProjectError("マスター YAML が別の操作で更新されました。設定を確認してから再実行してください。")
    with tempfile.NamedTemporaryFile(dir=self.root, prefix=".projects-", delete=False) as pending:
      filename = Path(pending.name)
      try:
        pending.write(content)
        pending.flush()
        os.fsync(pending.fileno())
        filename.replace(self.path)
      finally:
        filename.unlink(missing_ok=True)
    self.previous = content
