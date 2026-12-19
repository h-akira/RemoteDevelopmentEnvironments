mock_provider "oci" {
  override_during = plan
}

variables {
  tenancy_ocid          = "ocid1.tenancy.oc1..root"
  availability_domain   = "test:US-ASHBURN-AD-1"
  data_volume_size_gb   = 50
  backup_retention_days = 7
}

run "assigns_daily_backup_to_data_volume" {
  command = plan

  override_resource {
    target          = oci_core_volume.shared
    values          = { id = "ocid1.volume.oc1.iad.data" }
    override_during = plan
  }

  override_resource {
    target          = oci_core_volume_backup_policy.daily
    values          = { id = "ocid1.volumebackuppolicy.oc1.iad.daily" }
    override_during = plan
  }

  assert {
    condition     = oci_identity_compartment.dev.compartment_id == "ocid1.tenancy.oc1..root" && oci_identity_compartment.dev.name == "compartment-rde-main" && oci_core_volume.shared.display_name == "volume-rde-data" && oci_core_volume_backup_policy.daily.display_name == "backup-policy-rde-daily"
    error_message = "Persistent resources must follow the RDE naming convention and use the tenancy root as the parent."
  }

  assert {
    condition     = oci_core_volume.shared.size_in_gbs == "50" && oci_core_volume.shared.availability_domain == var.availability_domain
    error_message = "The data volume must use the selected AD and storage size."
  }

  assert {
    condition     = oci_core_volume_backup_policy_assignment.shared.asset_id == oci_core_volume.shared.id && oci_core_volume_backup_policy_assignment.shared.policy_id == oci_core_volume_backup_policy.daily.id
    error_message = "The backup policy must be assigned to the data volume."
  }

  assert {
    condition     = one(oci_core_volume_backup_policy.daily.schedules).period == "ONE_DAY" && one(oci_core_volume_backup_policy.daily.schedules).retention_seconds == 604800
    error_message = "The backup schedule must run daily and retain backups for the configured period."
  }
}

run "rejects_undersized_data_volume" {
  command = plan

  variables {
    data_volume_size_gb = 49
  }

  expect_failures = [var.data_volume_size_gb]
}

run "lets_only_the_vm_compartment_read_the_private_source_bucket" {
  command = plan

  override_resource {
    target          = oci_identity_compartment.dev
    values          = { id = "ocid1.compartment.oc1..child" }
    override_during = plan
  }

  assert {
    condition     = oci_objectstorage_bucket.source.access_type == "NoPublicAccess" && oci_objectstorage_bucket.source.compartment_id == "ocid1.compartment.oc1..child"
    error_message = "The source bucket must be private and belong to the development compartment."
  }

  assert {
    condition     = oci_objectstorage_bucket.source.versioning == "Enabled"
    error_message = "The source bucket must keep earlier versions of its objects."
  }

  assert {
    condition     = oci_identity_dynamic_group.vm.compartment_id == var.tenancy_ocid && oci_identity_dynamic_group.vm.matching_rule == "instance.compartment.id = 'ocid1.compartment.oc1..child'"
    error_message = "The dynamic group must contain only instances in the development compartment."
  }

  assert {
    condition     = oci_identity_policy.vm_source.statements == tolist(["Allow dynamic-group dynamic-group-rde-vm to read objects in compartment id ocid1.compartment.oc1..child where target.bucket.name='bucket-rde-source'"])
    error_message = "The VM may only read objects in the source bucket."
  }
}
