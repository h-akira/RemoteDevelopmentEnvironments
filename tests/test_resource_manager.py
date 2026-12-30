import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from scripts import resource_manager as rm


class FakeOci:
  def __init__(self):
    self.calls = []
    self.stacks = {}
    self.jobs = {}
    self.log_conflicts = 0
    self.instance_lifecycle = "RUNNING"
    self.associated = []
    self.plan_changes = []
    self.outputs = {
      "compartment_ocid": "child-a",
      "availability_domain": "ad-1",
      "data_volume_id": "volume-a",
      "source_namespace": "namespace-a",
      "source_bucket": "bucket-a",
      "public_ipv4": "198.51.100.23",
    }

  def request(self, *args):
    self.calls.append(args)
    action = args[:2]
    option = lambda name: args[args.index(name) + 1]
    if action == ("stack", "list"):
      name = option("--display-name")
      return [self.stacks[name]] if name in self.stacks else []
    if action in {("stack", "create"), ("stack", "update")}:
      if action[1] == "create":
        name = option("--display-name")
        self.stacks[name] = {"id": name}
        self.jobs[name] = []
      else:
        name = option("--stack-id")
      stack = self.stacks[name]
      stack.update({
        "variables": json.loads(Path(option("--variables").removeprefix("file://")).read_text()),
        "config-source": {"working-directory": option("--working-directory"), "config-source-type": "ZIP_UPLOAD"},
        "terraform-version": option("--terraform-version"),
        "archive": Path(option("--config-source")).read_bytes(),
      })
      return stack
    if action == ("stack", "get"):
      return self.stacks[option("--stack-id")]
    if action == ("job", "list"):
      return self.jobs[option("--stack-id")]
    if action in {("job", "create-plan-job"), ("job", "create-apply-job"), ("job", "create-destroy-job")}:
      name = option("--stack-id")
      history = self.jobs[name]
      job = {
        "id": f"{name}-{len(history)}",
        "operation": {"create-plan-job": "PLAN", "create-apply-job": "APPLY", "create-destroy-job": "DESTROY"}[action[1]],
        "lifecycle-state": "SUCCEEDED",
      }
      history.insert(0, job)
      return job
    if action == ("job", "get"):
      return next(job for history in self.jobs.values() for job in history if job["id"] == option("--job-id"))
    if action == ("job", "get-job-logs-content"):
      if self.log_conflicts:
        self.log_conflicts -= 1
        raise rm.OciCommandError("ジョブログの生成中", status=409)
      return "Plan or apply output"
    if action == ("job-output-summary", "list-job-outputs"):
      return [{"output-name": name, "output-value": val, "is-sensitive": False} for name, val in self.outputs.items()]
    if action == ("associated-resource-summary", "list-stack-associated-resources"):
      return self.associated
    raise AssertionError(args)

  def download(self, path, *args):
    if args[:2] == ("job", "get-job-tf-plan"):
      path.write_text(json.dumps({"resource_changes": self.plan_changes}))
    else:
      assert args[:2] == ("stack", "get-stack-tf-config")
      path.write_bytes(self.stacks[args[3]]["archive"])

  def instance_state(self, instance_id):
    return self.instance_lifecycle


class ResourceManagerTests(unittest.TestCase):
  def setUp(self):
    directory = tempfile.TemporaryDirectory()
    self.addCleanup(directory.cleanup)
    self.root = Path(directory.name)
    self.oci = FakeOci()
    self.tf_file = self.root / "terraform/env/personal/stateless/main.tf"
    self.tf_file.parent.mkdir(parents=True)
    self.tf_file.write_text("terraform {}\n")
    (self.root / "terraform/modules/dev_environment").mkdir(parents=True)
    (self.root / "terraform/modules/dev_environment/main.tf").write_text("terraform {}\n")
    self.stateful_file = self.root / "terraform/env/personal/stateful/terraform.tfvars.json"
    self.stateful_file.parent.mkdir()
    self.stateful_file.write_text(json.dumps({
      "region": "test-region",
      "tenancy_ocid": "ocid1.tenancy.oc1..root",
      "availability_domain": "ad-1",
      "data_volume_size_gb": 50,
      "backup_retention_days": 7,
    }))
    self.stateless_file = self.tf_file.parent / "terraform.tfvars.json"
    self.stateless_inputs = {
      "ssh_source_cidr": "203.0.113.42/32",
      "instance_image_id": "image",
      "instance_shape": "VM.Standard.A1.Flex",
      "instance_ocpus": 1,
      "instance_memory_gbs": 6,
    }
    self.stateless_file.write_text(json.dumps(self.stateless_inputs))
    self.app = rm.ResourceManager(self.root, rm.Config.load(self.root), self.oci)

  def stateful_apply(self):
    self.app.plan("stateful")
    self.app.apply("stateful")

  def test_package_contains_only_terraform(self):
    for name in (".terraform/cache", "topology.tftest.hcl", "private.tfvars"):
      path = self.tf_file.parent / name
      path.parent.mkdir(parents=True, exist_ok=True)
      path.write_text("ignore")
    # The VM files travel through the bucket, so none of them belong in the stack.
    sources = {
      "terraform/modules/dev_environment/bootstrap/common-dev-apply": True,
      "terraform/modules/dev_environment/bootstrap/__pycache__/x.pyc": False,
      "ansible/files/host/dev_operator/__main__.py": False, "ansible/files/container/Dockerfile": False, "docs/guide.md": False,
    }
    for name in sources:
      path = self.root / name
      path.parent.mkdir(parents=True, exist_ok=True)
      path.write_text("source")
    archive = self.root / "fixture.zip"
    rm.package(self.root, archive, "stateful")
    with zipfile.ZipFile(archive) as bundle:
      self.assertFalse([name for name in bundle.namelist() if not name.startswith("terraform/")])
    rm.package(self.root, archive, "stateless")
    with zipfile.ZipFile(archive) as bundle:
      self.assertEqual(
        sorted(bundle.namelist()),
        sorted([
          "terraform/env/personal/stateless/main.tf", "terraform/env/personal/stateless/terraform.tfvars.json",
          "terraform/modules/dev_environment/main.tf", *(name for name, included in sources.items() if included),
        ]),
      )
      self.assertEqual(bundle.read("terraform/env/personal/stateless/terraform.tfvars.json"), self.stateless_file.read_bytes())

  def test_oci_cli_handles_empty_list_responses(self):
    oci = rm.Oci(rm.Config.load(self.root))
    for payload in (b"", b"\n", b"{}", b'{"data": []}'):
      with self.subTest(payload=payload), patch.object(oci, "run", return_value=payload):
        self.assertEqual(oci.request("stack", "list", "--all"), [])

    with patch.object(oci, "run", return_value=b"{}"), self.assertRaises(rm.WorkflowError):
      oci.request("stack", "get")

  def test_stack_configuration_requires_the_tenancy_root_ocid(self):
    inputs = json.loads(self.stateful_file.read_text())
    self.stateful_file.write_text(json.dumps({**inputs, "tenancy_ocid": "ocid1.compartment.oc1..afp"}))
    with self.assertRaisesRegex(rm.WorkflowError, "ルートコンパートメント"):
      rm.Config.load(self.root)

  def test_stateless_plan_transfers_stateful_outputs(self):
    self.stateful_apply()
    self.app.plan("stateless")
    stack = self.oci.stacks["stack-rde-stateless"]
    self.assertEqual(
      stack["variables"],
      {"region": "test-region", "compartment_ocid": "child-a", "data_volume_id": "volume-a", "availability_domain": "ad-1", "source_namespace": "namespace-a", "source_bucket": "bucket-a"},
    )
    with zipfile.ZipFile(io.BytesIO(stack["archive"])) as archive:
      self.assertEqual(json.loads(archive.read("terraform/env/personal/stateless/terraform.tfvars.json")), self.stateless_inputs)
    self.assertEqual(self.oci.stacks["stack-rde-stateful"]["variables"], {})

  def test_stateless_plan_refuses_local_override_of_stateful_output(self):
    self.stateless_file.write_text(json.dumps({**self.stateless_inputs, "data_volume_id": "other-volume"}))
    with self.assertRaisesRegex(rm.WorkflowError, "data_volume_id"):
      self.app.plan("stateless")
    self.assertFalse(any(call[:2] in {("stack", "create"), ("stack", "update")} for call in self.oci.calls))

  def test_apply_rejects_changed_inputs(self):
    self.stateful_apply()
    for change in ("terraform", "variable", "stateful", "remote", "archive", "job"):
      with self.subTest(change=change):
        self.tf_file.write_text("terraform {}\n")
        self.stateless_file.write_text(json.dumps(self.stateless_inputs))
        self.oci.outputs["data_volume_id"] = "volume-a"
        self.app.plan("stateless")
        stack = self.oci.stacks["stack-rde-stateless"]
        if change == "terraform":
          self.tf_file.write_text("terraform { }\n")
        elif change == "variable":
          self.stateless_file.write_text(json.dumps({**self.stateless_inputs, "ssh_source_cidr": "203.0.113.43/32"}))
        elif change == "stateful":
          self.oci.outputs["data_volume_id"] = "volume-b"
        elif change == "remote":
          stack["variables"]["region"] = "other-region"
        elif change == "archive":
          with zipfile.ZipFile(self.root / "changed.zip", "w") as bundle:
            bundle.writestr("terraform/env/personal/stateless/main.tf", "change")
          stack["archive"] = (self.root / "changed.zip").read_bytes()
        else:
          self.oci.jobs["stack-rde-stateless"].insert(0, {"id": "new-job", "operation": "PLAN", "lifecycle-state": "SUCCEEDED"})
        index = len(self.oci.calls)
        with self.assertRaises(rm.WorkflowError):
          self.app.apply("stateless")
        self.assertFalse(any(call[:2] == ("job", "create-apply-job") for call in self.oci.calls[index:]))

  def test_apply_uses_approved_plan_id(self):
    self.stateful_apply()
    self.app.plan("stateless")
    self.assertEqual(self.app.apply("stateless"), {"public_ipv4": "198.51.100.23"})
    self.assertIn(
      ("job", "create-apply-job", "--stack-id", "stack-rde-stateless", "--execution-plan-strategy", "FROM_PLAN_JOB_ID", "--execution-plan-job-id", "stack-rde-stateless-0"),
      self.oci.calls,
    )

  def test_waits_for_job_logs_to_become_available(self):
    self.oci.log_conflicts = 1
    with patch.object(rm.time, "sleep"):
      self.app.plan("stateful")
    attempts = [call for call in self.oci.calls if call[:2] == ("job", "get-job-logs-content")]
    self.assertEqual(len(attempts), 2)
    self.assertTrue(self.app.record_path("stateful").is_file())

  def test_apply_requires_vm_stop_before_replacing_data_attachment(self):
    self.stateful_apply()
    self.app.plan("stateless")
    self.oci.plan_changes = [{"type": "oci_core_volume_attachment", "change": {"actions": ["delete", "create"], "before": {"instance_id": "ocid1.instance.oc1..current"}}}]
    with self.assertRaisesRegex(rm.WorkflowError, "停止"):
      self.app.apply("stateless")
    self.assertEqual(sum(call[:2] == ("job", "create-apply-job") for call in self.oci.calls), 1)
    self.oci.instance_lifecycle = "STOPPED"
    self.assertEqual(self.app.apply("stateless"), {"public_ipv4": "198.51.100.23"})

  def test_destroy_only_runs_for_stopped_stateless_vm_after_confirmation(self):
    self.stateful_apply()
    self.app.plan("stateless")
    self.app.apply("stateless")
    self.oci.associated = [
      {"resource-type": "oci_core_instance", "resource-id": "ocid1.instance.oc1..current"},
      {"resource-type": "oci_core_vcn", "resource-id": "ocid1.vcn.oc1..current"},
    ]
    with self.assertRaisesRegex(rm.WorkflowError, "停止"), patch("builtins.input", return_value="stack-rde-stateless"):
      self.app.destroy()
    self.oci.instance_lifecycle = "STOPPED"
    with self.assertRaisesRegex(rm.WorkflowError, "中止"), patch("builtins.input", return_value="stack-rde-stateful"):
      self.app.destroy()
    self.assertFalse(any(call[:2] == ("job", "create-destroy-job") for call in self.oci.calls))
    with patch("builtins.input", return_value="stack-rde-stateless"):
      self.app.destroy()
    self.assertIn(("job", "create-destroy-job", "--stack-id", "stack-rde-stateless", "--execution-plan-strategy", "AUTO_APPROVED"), self.oci.calls)
    with self.assertRaises(rm.WorkflowError):
      self.app.latest_outputs("stateless", ("public_ipv4",))

  def test_destroy_rejects_a_persistent_volume_in_the_stateless_stack(self):
    self.stateful_apply()
    self.app.plan("stateless")
    self.oci.associated = [{"resource-type": "oci_core_volume", "resource-id": "ocid1.volume.oc1..data"}]
    with self.assertRaisesRegex(rm.WorkflowError, "削除対象"), patch("builtins.input") as confirm:
      self.app.destroy()
    confirm.assert_not_called()
    self.assertFalse(any(call[:2] == ("job", "create-destroy-job") for call in self.oci.calls))

  def test_destroy_rechecks_resources_after_confirmation(self):
    self.stateful_apply()
    self.app.plan("stateless")
    self.oci.associated = [{"resource-type": "oci_core_instance", "resource-id": "ocid1.instance.oc1..first"}]
    self.oci.instance_lifecycle = "STOPPED"

    def confirm(_prompt):
      self.oci.associated = [{"resource-type": "oci_core_instance", "resource-id": "ocid1.instance.oc1..second"}]
      return "stack-rde-stateless"

    with self.assertRaisesRegex(rm.WorkflowError, "変わった"), patch("builtins.input", side_effect=confirm):
      self.app.destroy()
    self.assertFalse(any(call[:2] == ("job", "create-destroy-job") for call in self.oci.calls))

  def test_question_of_the_cli_fails_instead_of_waiting(self) -> None:
    # Like the CLI with an expired session: it explains and asks on the standard output.
    question = "import sys; print('This CLI session has expired'); sys.exit(0 if sys.stdin.readline() else 1)"
    oci = rm.Oci(rm.Config.load(self.root))
    oci.prefix = (sys.executable, "-c", question)
    reader, writer = os.pipe()
    terminal = os.dup(0)
    try:
      os.write(writer, b"y\n")
      os.dup2(reader, 0)
      with self.assertRaisesRegex(rm.OciCommandError, "session has expired"):
        oci.request("stack", "list")
    finally:
      os.dup2(terminal, 0)
      for descriptor in (terminal, reader, writer):
        os.close(descriptor)

  def test_failed_destroy_hides_stale_public_address(self):
    self.stateful_apply()
    self.app.plan("stateless")
    self.app.apply("stateless")
    self.oci.jobs["stack-rde-stateless"].insert(0, {"id": "failed-destroy", "operation": "DESTROY", "lifecycle-state": "FAILED"})
    with self.assertRaises(rm.WorkflowError):
      self.app.latest_outputs("stateless", ("public_ipv4",))
