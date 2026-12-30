from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import re
import shlex
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

TERRAFORM_VERSION = "1.5.x"
STACK_NAME_PREFIX = "stack-rde-"
STATEFUL_OUTPUTS = ("compartment_ocid", "availability_domain", "data_volume_id", "source_namespace", "source_bucket")
TERRAFORM_VARIABLES = "terraform.tfvars.json"
ACTIVE_JOB_STATES = {"ACCEPTED", "IN_PROGRESS", "CANCELING"}
STATELESS_RESOURCE_TYPES = {
  "oci_core_instance", "oci_core_internet_gateway", "oci_core_route_table",
  "oci_core_security_list", "oci_core_subnet", "oci_core_vcn", "oci_core_volume_attachment",
}


class WorkflowError(Exception):
  pass


class OciCommandError(WorkflowError):
  def __init__(self, message: str, status: int | None = None) -> None:
    super().__init__(message)
    self.status = status


@dataclass(frozen=True)
class Config:
  region: str
  tenancy_ocid: str

  @classmethod
  def load(cls, root: Path) -> Config:
    path = root / working_directory("stateful") / TERRAFORM_VARIABLES
    values = terraform_variables(path.read_bytes(), path)
    for key in ("region", "tenancy_ocid"):
      value = values.get(key)
      if not isinstance(value, str) or not value.strip() or value.startswith("<"):
        raise WorkflowError(f"{path} に {key} を指定してください。")
    if not values["tenancy_ocid"].startswith("ocid1.tenancy."):
      raise WorkflowError(f"{path} の tenancy_ocid にルートコンパートメントの OCID を指定してください。")
    return cls(values["region"], values["tenancy_ocid"])


class Oci:
  def __init__(self, config: Config) -> None:
    self.prefix = ("oci", "--region", config.region, "--output", "json")

  def run(self, args: Sequence[str], *, service: str = "resource-manager") -> bytes:
    # Without input a question of the CLI, such as the one about an expired session, fails with its message.
    # It would wait unseen otherwise, because the output is captured.
    result = subprocess.run([*self.prefix, service, *args], stdin=subprocess.DEVNULL, capture_output=True)
    if result.returncode != 0:
      # The CLI writes that a session has expired, and its question, to the standard output.
      details = b"\n".join((result.stdout, result.stderr)).decode(errors="replace").strip()
      status = re.search(r'"status"\s*:\s*(\d+)', details)
      raise OciCommandError(
        f"OCI CLI の {shlex.join(args[:2])} が失敗しました。\n{details}",
        int(status[1]) if status else None,
      )
    return result.stdout

  def request(self, *args: str) -> Any:
    payload = self.run(args)
    listing = args[:2] in {
      ("stack", "list"), ("job", "list"), ("job-output-summary", "list-job-outputs"),
      ("associated-resource-summary", "list-stack-associated-resources"),
    }
    if listing and not payload.strip():
      return []
    if args[:2] == ("job", "get-job-logs-content"):
      try:
        output = json.loads(payload)
      except json.JSONDecodeError:
        return payload.decode("utf-8", errors="replace")
      return output.get("data", "") if isinstance(output, dict) else output
    response = json.loads(payload)
    if listing and response == {}:
      return []
    if not isinstance(response, dict) or "data" not in response:
      raise WorkflowError(f"OCI CLI の {shlex.join(args[:2])} の応答を読み取れません。")
    return response["data"]

  def download(self, path: Path, *args: str) -> None:
    self.run((*args, "--file", str(path)))

  def instance_state(self, instance_id: str) -> str:
    response = self.run(("instance", "get", "--instance-id", instance_id), service="compute")
    return json.loads(response)["data"]["lifecycle-state"]


def working_directory(scope: str) -> Path:
  return Path("terraform") / "env" / "personal" / scope


def terraform_variables(content: bytes, path: Path) -> dict[str, Any]:
  values = json.loads(content)
  if not isinstance(values, dict):
    raise WorkflowError(f"{path} の Terraform 変数を JSON オブジェクトで指定してください。")
  return values


def package(root: Path, destination: Path, scope: str) -> None:
  variables_file = working_directory(scope) / TERRAFORM_VARIABLES
  content = (root / variables_file).read_bytes()
  values = terraform_variables(content, variables_file)
  if scope == "stateless":
    overrides = values.keys() & {"region", *STATEFUL_OUTPUTS}
    if overrides:
      raise WorkflowError(f"{variables_file} から永続側の入力値を取り除いてください。{', '.join(sorted(overrides))}")
  with ZipFile(destination, "w", compression=ZIP_DEFLATED) as archive:
    archive.writestr(variables_file.as_posix(), content)
    for directory in ("terraform/env", "terraform/modules"):
      for path in sorted((root / directory).rglob("*")):
        relative = path.relative_to(root)
        name = relative.name
        if not path.is_file() or path.is_symlink() or name == ".DS_Store" or {".terraform", "__pycache__"} & set(relative.parts):
          continue
        is_terraform = name == ".terraform.lock.hcl" or (
          name.endswith((".tf", ".tf.json")) and not name.endswith((".tftest.hcl", ".tftest.json"))
        )
        is_bootstrap = relative.parent.name == "bootstrap"
        if is_terraform or is_bootstrap:
          archive.write(path, relative.as_posix())


def archive_fingerprint(path: Path) -> str:
  with ZipFile(path) as archive:
    names = sorted(name for name in archive.namelist() if not name.endswith("/"))
    if len(names) != len(set(names)):
      raise WorkflowError("Terraform の構成アーカイブに重複したファイルがあります。")
    return fingerprint({name: hashlib.sha256(archive.read(name)).hexdigest() for name in names})


def fingerprint(data: Any) -> str:
  return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def resource_items(data: Any) -> list[dict[str, Any]]:
  return data["items"] if isinstance(data, dict) else data


class ResourceManager:
  def __init__(self, root: Path, config: Config, oci: Oci) -> None:
    self.root = root
    self.config = config
    self.oci = oci
    self.work = root / "tmp/resource-manager"

  def stack(self, scope: str, *, required: bool = True) -> dict[str, Any] | None:
    name = f"{STACK_NAME_PREFIX}{scope}"
    stacks = resource_items(self.oci.request(
      "stack", "list", "--compartment-id", self.config.tenancy_ocid,
      "--display-name", name, "--sort-by", "DISPLAYNAME", "--all",
    ))
    matches = [item for item in stacks if item.get("lifecycle-state") != "DELETED"]
    if len(matches) > 1:
      raise WorkflowError(f"同名のスタックが複数あります。{name}")
    if not matches:
      if required:
        raise WorkflowError(f"スタックが見つかりません。{name}")
      return None
    if matches[0].get("lifecycle-state", "ACTIVE") != "ACTIVE":
      raise WorkflowError(f"スタックが操作可能な状態になるまでお待ちください。{name}")
    return matches[0]

  def job_history(self, stack_id: str) -> list[dict[str, Any]]:
    return resource_items(self.oci.request(
      "job", "list", "--stack-id", stack_id, "--sort-by", "TIMECREATED",
      "--sort-order", "DESC", "--all",
    ))

  def read_outputs(self, job_id: str, names: Sequence[str]) -> dict[str, str]:
    items = resource_items(self.oci.request("job-output-summary", "list-job-outputs", "--job-id", job_id, "--all"))
    output = {}
    for item in items:
      name, value = item["output-name"], item["output-value"]
      if name not in names or item.get("is-sensitive") or not isinstance(value, str):
        continue
      if value.startswith('"') and value.endswith('"'):
        value = json.loads(value)
      if value:
        output[name] = value
    if any(name not in output for name in names):
      raise WorkflowError(f"Terraform の必要な出力を取得できません。ジョブ ID は {job_id} です。")
    return output

  def latest_outputs(self, scope: str, names: Sequence[str]) -> dict[str, str]:
    stack = self.stack(scope)
    assert stack is not None
    for job in self.job_history(stack["id"]):
      if job["operation"] == "DESTROY":
        break
      if job["lifecycle-state"] == "SUCCEEDED":
        if job["operation"] in {"APPLY", "APPLY_ROLLBACK"}:
          return self.read_outputs(job["id"], names)
    raise WorkflowError(f"{scope} スタックを先に適用してください。")

  def variables(self, scope: str) -> dict[str, str]:
    if scope == "stateful":
      return {}
    return {"region": self.config.region, **self.latest_outputs("stateful", STATEFUL_OUTPUTS)}

  def read_job_log(self, job_id: str) -> str:
    for attempt in range(5):
      try:
        log = self.oci.request("job", "get-job-logs-content", "--job-id", job_id)
        if isinstance(log, str) and log.strip():
          return log
      except OciCommandError as error:
        if error.status != 409:
          raise
      if attempt < 4:
        time.sleep(2)
    raise WorkflowError(f"ジョブ {job_id} のログを取得できませんでした。")

  def wait_for_job(self, job_id: str, *, require_log: bool = True) -> None:
    print(f"Resource Manager ジョブ {job_id}", flush=True)
    deadline = time.monotonic() + 1800
    while True:
      job = self.oci.request("job", "get", "--job-id", job_id)
      state = job["lifecycle-state"]
      if state not in ACTIVE_JOB_STATES:
        break
      if time.monotonic() >= deadline:
        raise WorkflowError(f"ジョブの待機時間を超えました。ジョブ ID は {job_id} です。")
      time.sleep(5)
    try:
      print(self.read_job_log(job_id))
    except WorkflowError as error:
      if require_log and state == "SUCCEEDED":
        raise
      print(f"ジョブログの表示に失敗しました。{error}", file=sys.stderr)
    if state != "SUCCEEDED":
      raise WorkflowError(f"ジョブ {job_id} は状態 {state} で終了しました。")

  def record_path(self, scope: str) -> Path:
    identity = [self.config.region, self.config.tenancy_ocid, f"{STACK_NAME_PREFIX}{scope}", scope]
    return self.work / f"{scope}-{fingerprint(identity)}.json"

  def require_stopped(self, instance_id: str) -> None:
    if not isinstance(instance_id, str) or not instance_id.startswith("ocid1.instance."):
      raise WorkflowError("共有ボリュームの切り離し対象の VM を確認できませんでした。")
    if self.oci.instance_state(instance_id) != "STOPPED":
      raise WorkflowError("共有ボリュームを切り離す前に、VM を正常停止してください。")

  def stack_resources(self, stack_id: str) -> list[dict[str, Any]]:
    return resource_items(self.oci.request(
      "associated-resource-summary", "list-stack-associated-resources", "--stack-id", stack_id, "--all",
    ))

  def plan(self, scope: str) -> None:
    self.work.mkdir(parents=True, exist_ok=True)
    record = self.record_path(scope)
    record.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=self.work) as directory:
      snapshot = Path(directory)
      archive = snapshot / "terraform.zip"
      package(self.root, archive, scope)
      config_hash = archive_fingerprint(archive)
      inputs = self.variables(scope)
      inputs_path = snapshot / "variables.json"
      inputs_path.write_text(json.dumps(inputs))
      options = (
        "--config-source", str(archive), "--working-directory", working_directory(scope).as_posix(),
        "--variables", inputs_path.as_uri(), "--terraform-version", TERRAFORM_VERSION,
        "--wait-for-state", "ACTIVE",
      )
      stack = self.stack(scope, required=False)
      if stack is None:
        stack = self.oci.request(
          "stack", "create", "--compartment-id", self.config.tenancy_ocid,
          "--display-name", f"{STACK_NAME_PREFIX}{scope}", *options,
        )
      else:
        stack = self.oci.request("stack", "update", "--stack-id", stack["id"], "--force", *options)
      stack_id = stack["id"]
      job = self.oci.request("job", "create-plan-job", "--stack-id", stack_id)
      self.wait_for_job(job["id"])
      pending = snapshot / "plan.json"
      pending.write_text(json.dumps({
        "stack_id": stack_id, "job_id": job["id"],
        "config": config_hash, "inputs": fingerprint(inputs),
      }))
      pending.replace(record)

  def apply(self, scope: str) -> dict[str, str]:
    record = self.record_path(scope)
    plan_target = "stateful-plan" if scope == "stateful" else "plan"
    invalid = f"適用できる確認済みの計画がありません。make {plan_target} を実行してください。"
    try:
      saved = json.loads(record.read_text())
    except (FileNotFoundError, json.JSONDecodeError) as error:
      raise WorkflowError(invalid) from error

    stack = self.stack(scope)
    assert stack is not None
    if stack["id"] != saved["stack_id"]:
      raise WorkflowError(invalid)
    inputs = self.variables(scope)
    if fingerprint(inputs) != saved["inputs"]:
      raise WorkflowError(invalid)

    with tempfile.TemporaryDirectory(dir=self.work) as directory:
      current_archive = Path(directory) / "local.zip"
      remote_archive = Path(directory) / "remote.zip"
      package(self.root, current_archive, scope)
      if archive_fingerprint(current_archive) != saved["config"]:
        raise WorkflowError(invalid)
      details = self.oci.request("stack", "get", "--stack-id", stack["id"])
      config_source = details.get("config-source") or {}
      remote_working_directory = PurePosixPath(config_source.get("working-directory") or ".")
      if (
        (details.get("variables") or {}) != inputs or details.get("terraform-version") != TERRAFORM_VERSION
        or config_source.get("config-source-type") != "ZIP_UPLOAD"
        or remote_working_directory != working_directory(scope)
      ):
        raise WorkflowError(invalid)
      self.oci.download(remote_archive, "stack", "get-stack-tf-config", "--stack-id", stack["id"])
      if archive_fingerprint(remote_archive) != saved["config"]:
        raise WorkflowError(invalid)
      if scope == "stateless":
        remote_plan = Path(directory) / "remote-plan.json"
        self.oci.download(remote_plan, "job", "get-job-tf-plan", "--job-id", saved["job_id"], "--tf-plan-format", "JSON")
        changes = json.loads(remote_plan.read_bytes()).get("resource_changes") or []
        for item in changes:
          transition = item["change"]
          if item["type"] == "oci_core_volume_attachment" and "delete" in transition["actions"]:
            self.require_stopped(transition["before"]["instance_id"])

    history = self.job_history(stack["id"])
    if not history or (
      history[0]["id"], history[0]["operation"], history[0]["lifecycle-state"]
    ) != (saved["job_id"], "PLAN", "SUCCEEDED"):
      raise WorkflowError(invalid)
    job = self.oci.request(
      "job", "create-apply-job", "--stack-id", stack["id"],
      "--execution-plan-strategy", "FROM_PLAN_JOB_ID", "--execution-plan-job-id", saved["job_id"],
    )
    self.wait_for_job(job["id"], require_log=False)
    record.unlink()
    names = STATEFUL_OUTPUTS if scope == "stateful" else ("public_ipv4",)
    return self.read_outputs(job["id"], names)

  def destroy(self) -> None:
    stack = self.stack("stateless")
    assert stack is not None
    stack_id = stack["id"]
    resources = self.stack_resources(stack_id)
    if not resources:
      print("VM 側のスタックに削除対象のリソースはありません。")
      return
    resource_types = {item["resource-type"] for item in resources}
    if resource_types - STATELESS_RESOURCE_TYPES or (
      "oci_core_volume_attachment" in resource_types and "oci_core_instance" not in resource_types
    ):
      raise WorkflowError("VM 側のスタックの削除対象を確認できませんでした。")
    stack_name = f"{STACK_NAME_PREFIX}stateless"
    print(f"削除対象は VM 側のスタック {stack_name} の管理リソースです。")
    for item in resources:
      print(f"  {item.get('resource-name') or item['resource-type']}")
    try:
      confirmed = input(f"実行する場合は {stack_name} と入力してください。 ")
    except EOFError:
      confirmed = ""
    if confirmed.strip() != stack_name:
      raise WorkflowError("削除を中止しました。")
    displayed = {(item["resource-type"], item["resource-id"]) for item in resources}
    current = {(item["resource-type"], item["resource-id"]) for item in self.stack_resources(stack_id)}
    if displayed != current or any(job["lifecycle-state"] in ACTIVE_JOB_STATES for job in self.job_history(stack_id)):
      raise WorkflowError("削除対象またはジョブの状態が変わったため、削除を中止しました。")
    for item in resources:
      if item["resource-type"] == "oci_core_instance":
        self.require_stopped(item["resource-id"])
    job = self.oci.request(
      "job", "create-destroy-job", "--stack-id", stack_id, "--execution-plan-strategy", "AUTO_APPROVED",
    )
    self.wait_for_job(job["id"], require_log=False)
    self.record_path("stateless").unlink(missing_ok=True)


def main(argv: Sequence[str] | None = None) -> int:
  parser = argparse.ArgumentParser(description="OCI Resource Manager で共通開発環境を構築します。")
  parser.add_argument("action", choices=("stateful-plan", "stateful-apply", "plan", "apply", "destroy", "outputs"))
  args = parser.parse_args(argv)
  try:
    root = Path(__file__).resolve().parents[1]
    config = Config.load(root)
    app = ResourceManager(root, config, Oci(config))
    app.work.mkdir(parents=True, exist_ok=True)
    with (app.work / "workflow.lock").open("a") as lock:
      fcntl.flock(lock, fcntl.LOCK_EX)
      scope = "stateful" if args.action.startswith("stateful-") else "stateless"
      if args.action.endswith("plan"):
        app.plan(scope)
        return 0
      if args.action == "destroy":
        app.destroy()
        return 0
      outputs = (
        app.latest_outputs("stateless", ("public_ipv4",))
        if args.action == "outputs" else app.apply(scope)
      )
    for name, value in outputs.items():
      print(f"{name} = {value}")
    return 0
  except (WorkflowError, OSError, ValueError, KeyError, TypeError, BadZipFile) as error:
    print(f"エラー: {error}", file=sys.stderr)
    return 1


if __name__ == "__main__":
  sys.exit(main())
