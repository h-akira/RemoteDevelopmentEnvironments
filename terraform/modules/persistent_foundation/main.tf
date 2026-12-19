terraform {
  required_version = ">= 1.5.7, < 2.0"

  required_providers {
    oci = {
      source  = "oracle/oci"
      version = "= 9.15.0"
    }
  }
}

resource "oci_identity_compartment" "dev" {
  compartment_id = var.tenancy_ocid
  name           = "compartment-rde-main"
  description    = "Dedicated compartment for the development VM and its persistent data."
  enable_delete  = false

  lifecycle {
    prevent_destroy = true
  }
}

resource "oci_core_volume" "shared" {
  compartment_id      = oci_identity_compartment.dev.id
  availability_domain = var.availability_domain
  display_name        = "volume-rde-data"
  size_in_gbs         = var.data_volume_size_gb

  lifecycle {
    prevent_destroy = true
  }
}

resource "oci_core_volume_backup_policy" "daily" {
  compartment_id = oci_identity_compartment.dev.id
  display_name   = "backup-policy-rde-daily"

  schedules {
    backup_type       = "INCREMENTAL"
    period            = "ONE_DAY"
    retention_seconds = var.backup_retention_days * 86400
    offset_type       = "STRUCTURED"
    hour_of_day       = 16
    time_zone         = "UTC"
  }
}

resource "oci_core_volume_backup_policy_assignment" "shared" {
  asset_id  = oci_core_volume.shared.id
  policy_id = oci_core_volume_backup_policy.daily.id
}

data "oci_objectstorage_namespace" "tenancy" {
  compartment_id = var.tenancy_ocid
}

# The VM runs these files as root, so write access to this bucket is equivalent to root on the VM.
resource "oci_objectstorage_bucket" "source" {
  compartment_id = oci_identity_compartment.dev.id
  namespace      = data.oci_objectstorage_namespace.tenancy.namespace
  name           = "bucket-rde-source"
  access_type    = "NoPublicAccess"

  # Overwriting or deleting an object keeps the earlier version, so a bad upload can be undone.
  # No rule deletes old versions automatically.
  versioning = "Enabled"
}

resource "oci_identity_dynamic_group" "vm" {
  compartment_id = var.tenancy_ocid
  name           = "dynamic-group-rde-vm"
  description    = "Development VM instances in compartment-rde-main."
  matching_rule  = "instance.compartment.id = '${oci_identity_compartment.dev.id}'"
}

resource "oci_identity_policy" "vm_source" {
  compartment_id = oci_identity_compartment.dev.id
  name           = "policy-rde-vm-source"
  description    = "Allow the development VM to read its source files."
  statements = [
    "Allow dynamic-group ${oci_identity_dynamic_group.vm.name} to read objects in compartment id ${oci_identity_compartment.dev.id} where target.bucket.name='${oci_objectstorage_bucket.source.name}'",
  ]
}
