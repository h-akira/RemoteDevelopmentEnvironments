mock_provider "oci" {
  override_during = plan
}

variables {
  region                = "us-ashburn-1"
  tenancy_ocid          = "ocid1.tenancy.oc1..root"
  availability_domain   = "test:US-ASHBURN-AD-1"
  data_volume_size_gb   = 50
  backup_retention_days = 7
}

run "exports_inputs_for_stateless_stack" {
  command = plan

  override_resource {
    target          = module.persistent_foundation.oci_identity_compartment.dev
    values          = { id = "ocid1.compartment.oc1..child" }
    override_during = plan
  }

  override_resource {
    target          = module.persistent_foundation.oci_core_volume.shared
    values          = { id = "ocid1.volume.oc1.iad.data" }
    override_during = plan
  }

  assert {
    condition     = output.compartment_ocid == "ocid1.compartment.oc1..child" && output.data_volume_id == "ocid1.volume.oc1.iad.data" && output.availability_domain == "test:US-ASHBURN-AD-1"
    error_message = "The stateful root must export the child compartment, data volume and availability domain."
  }
}
