terraform {
  required_version = ">= 1.5.7, < 2.0"

  required_providers {
    oci = {
      source  = "oracle/oci"
      version = "= 9.15.0"
    }
  }
}

provider "oci" {
  region = var.region
}

module "persistent_foundation" {
  source = "../../../modules/persistent_foundation"

  tenancy_ocid          = var.tenancy_ocid
  availability_domain   = var.availability_domain
  data_volume_size_gb   = var.data_volume_size_gb
  backup_retention_days = var.backup_retention_days
}
