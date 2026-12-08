mock_provider "oci" {
  override_during = plan
}

variables {
  region              = "us-ashburn-1"
  compartment_ocid    = "ocid1.compartment.oc1..child"
  availability_domain = "test:US-ASHBURN-AD-1"
  data_volume_id      = "ocid1.volume.oc1.iad.data"
  source_namespace    = "namespace"
  source_bucket       = "bucket-rde-source"
  ssh_source_cidr     = "203.0.113.42/32"
  ssh_public_key      = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFG8UFKdEWd7v3jcJpFOKIXCze8cJdIwkJJG01sfH6Rw test"
  instance_image_id   = "ocid1.image.oc1.iad.ubuntu"
  instance_shape      = "VM.Standard.A1.Flex"
  instance_ocpus      = 1
  instance_memory_gbs = 6
}

run "exports_host_ssh_address" {
  command = plan

  override_resource {
    target          = module.dev_environment.oci_core_instance.dev
    values          = { public_ip = "198.51.100.23" }
    override_during = plan
  }

  assert {
    condition     = output.public_ipv4 == "198.51.100.23"
    error_message = "The stateless root must export the VM public IPv4 address."
  }
}
