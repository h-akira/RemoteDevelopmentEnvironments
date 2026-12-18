terraform {
  required_version = ">= 1.5.7, < 2.0"

  required_providers {
    oci = {
      source  = "oracle/oci"
      version = "= 9.15.0"
    }
  }
}

locals {
  data_device = "/dev/oracleoci/oraclevdb"
  flex_shape  = endswith(var.instance_shape, ".Flex")
  vcn_cidr    = "10.42.0.0/16"
  subnet_cidr = "10.42.0.0/24"
}

resource "oci_core_vcn" "dev" {
  compartment_id = var.compartment_ocid
  cidr_blocks    = [local.vcn_cidr]
  display_name   = "vcn-rde-main"
}

resource "oci_core_internet_gateway" "dev" {
  compartment_id = var.compartment_ocid
  vcn_id         = oci_core_vcn.dev.id
  display_name   = "igw-rde-main"
  enabled        = true
}

resource "oci_core_route_table" "dev" {
  compartment_id = var.compartment_ocid
  vcn_id         = oci_core_vcn.dev.id
  display_name   = "rt-rde-public"

  route_rules {
    destination       = "0.0.0.0/0"
    destination_type  = "CIDR_BLOCK"
    network_entity_id = oci_core_internet_gateway.dev.id
  }
}

resource "oci_core_security_list" "ssh" {
  compartment_id = var.compartment_ocid
  vcn_id         = oci_core_vcn.dev.id
  display_name   = "seclist-rde-vm"

  ingress_security_rules {
    protocol    = "6"
    source      = var.ssh_source_cidr
    source_type = "CIDR_BLOCK"
    stateless   = false

    tcp_options {
      min = 22
      max = 22
    }
  }

  egress_security_rules {
    protocol         = "all"
    destination      = "0.0.0.0/0"
    destination_type = "CIDR_BLOCK"
    stateless        = false
  }
}

resource "oci_core_subnet" "dev" {
  compartment_id             = var.compartment_ocid
  vcn_id                     = oci_core_vcn.dev.id
  cidr_block                 = local.subnet_cidr
  display_name               = "subnet-rde-public"
  prohibit_public_ip_on_vnic = false
  route_table_id             = oci_core_route_table.dev.id
  security_list_ids          = [oci_core_security_list.ssh.id]
}

resource "oci_objectstorage_object" "source" {
  for_each = local.source_files

  namespace = var.source_namespace
  bucket    = var.source_bucket
  object    = each.value
  content   = file("${local.repository_root}/${each.value}")
}

resource "oci_core_instance" "dev" {
  # The first boot downloads the sources. Later changes to them do not replace the VM.
  depends_on = [oci_objectstorage_object.source]

  compartment_id      = var.compartment_ocid
  availability_domain = var.availability_domain
  display_name        = "vm-rde-main"
  shape               = var.instance_shape

  dynamic "shape_config" {
    for_each = local.flex_shape ? [1] : []

    content {
      ocpus         = var.instance_ocpus
      memory_in_gbs = var.instance_memory_gbs
    }
  }

  create_vnic_details {
    subnet_id        = oci_core_subnet.dev.id
    assign_public_ip = true
  }

  source_details {
    source_type = "image"
    source_id   = var.instance_image_id
  }

  metadata = {
    user_data             = local.user_data
    common_dev_initialize = tostring(var.initialize_data_volume)
  }

  lifecycle {
    precondition {
      condition     = length(local.authorized_keys) > 0
      error_message = "Provide at least one SSH public key."
    }

    precondition {
      condition     = local.flex_shape ? try(var.instance_ocpus > 0 && var.instance_memory_gbs > 0, false) : var.instance_ocpus == null && var.instance_memory_gbs == null
      error_message = "Set both instance_ocpus and instance_memory_gbs for Flex shapes; omit both for other shapes."
    }

    precondition {
      condition     = length(local.user_data) <= 16384
      error_message = "The encoded cloud-init configuration must fit within the OCI user_data limit."
    }
  }
}

resource "oci_core_volume_attachment" "shared" {
  display_name    = "volume-attachment-rde-data"
  attachment_type = "paravirtualized"
  instance_id     = oci_core_instance.dev.id
  volume_id       = var.data_volume_id
  device          = local.data_device
}
