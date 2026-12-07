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
  name           = "compartment-cde-main"
  description    = "Dedicated compartment for the development VM and its persistent data."
  enable_delete  = false

  lifecycle {
    prevent_destroy = true
  }
}

resource "oci_core_volume" "shared" {
  compartment_id      = oci_identity_compartment.dev.id
  availability_domain = var.availability_domain
  display_name        = "volume-cde-data"
  size_in_gbs         = var.data_volume_size_gb

  lifecycle {
    prevent_destroy = true
  }
}

resource "oci_core_volume_backup_policy" "daily" {
  compartment_id = oci_identity_compartment.dev.id
  display_name   = "backup-policy-cde-daily"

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
