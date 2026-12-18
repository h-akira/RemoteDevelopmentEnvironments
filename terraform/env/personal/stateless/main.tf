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

module "dev_environment" {
  source = "../../../modules/dev_environment"

  compartment_ocid       = var.compartment_ocid
  availability_domain    = var.availability_domain
  data_volume_id         = var.data_volume_id
  source_namespace       = var.source_namespace
  source_bucket          = var.source_bucket
  ssh_source_cidr        = var.ssh_source_cidr
  ssh_public_key         = var.ssh_public_key
  ssh_public_keys        = var.ssh_public_keys
  initialize_data_volume = var.initialize_data_volume
  instance_image_id      = var.instance_image_id
  instance_shape         = var.instance_shape
  instance_ocpus         = var.instance_ocpus
  instance_memory_gbs    = var.instance_memory_gbs
}
