mock_provider "oci" {
  override_during = plan
}

variables {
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

run "allows_only_host_ssh_from_home_ipv4" {
  command = plan

  override_resource {
    target          = oci_core_security_list.ssh
    values          = { id = "ocid1.securitylist.oc1.iad.ssh" }
    override_during = plan
  }

  assert {
    condition     = oci_core_instance.dev.display_name == "vm-rde-main" && oci_core_vcn.dev.display_name == "vcn-rde-main" && oci_core_subnet.dev.display_name == "subnet-rde-public" && oci_core_route_table.dev.display_name == "rt-rde-public" && oci_core_security_list.ssh.display_name == "seclist-rde-vm" && oci_core_internet_gateway.dev.display_name == "igw-rde-main" && oci_core_volume_attachment.shared.display_name == "volume-attachment-rde-data"
    error_message = "Compute and network resources must follow the RDE naming convention."
  }

  assert {
    condition     = length(oci_core_security_list.ssh.ingress_security_rules) == 1
    error_message = "Only one inbound rule is allowed."
  }

  assert {
    condition = alltrue([
      for rule in oci_core_security_list.ssh.ingress_security_rules : (
        rule.source == "203.0.113.42/32" && rule.protocol == "6" &&
        one(rule.tcp_options).min == 22 && one(rule.tcp_options).max == 22
      )
    ])
    error_message = "Only TCP 22 from the configured IPv4 is allowed."
  }

  assert {
    condition     = length(oci_core_subnet.dev.security_list_ids) == 1 && contains(oci_core_subnet.dev.security_list_ids, oci_core_security_list.ssh.id)
    error_message = "The public subnet must use only the configured security list."
  }
}

run "attaches_shared_volume_and_installs_ssh_key" {
  command = plan

  override_resource {
    target          = oci_core_instance.dev
    values          = { id = "ocid1.instance.oc1.iad.dev" }
    override_during = plan
  }

  assert {
    condition     = oci_core_volume_attachment.shared.instance_id == oci_core_instance.dev.id && oci_core_volume_attachment.shared.volume_id == var.data_volume_id && oci_core_volume_attachment.shared.device == "/dev/oracleoci/oraclevdb"
    error_message = "The selected volume must attach to the SSH host at the configured device."
  }

  assert {
    condition     = one(local.cloud_config.users).name == "dev-admin" && one(one(local.cloud_config.users).ssh_authorized_keys) == var.ssh_public_key && length(oci_core_instance.dev.metadata.user_data) <= 16384
    error_message = "The selected public key must be installed for dev-admin within the OCI metadata limit."
  }
}

run "records_initialization_opt_in_in_instance_metadata" {
  command = plan

  variables {
    initialize_data_volume = true
  }

  assert {
    condition     = oci_core_instance.dev.metadata.common_dev_initialize == "true" && !strcontains(jsonencode(local.cloud_config), "INITIALIZE_DATA_VOLUME=true")
    error_message = "Changing initialization opt-in must not require changing launch-only cloud-init user data."
  }

  assert {
    condition     = length(oci_core_instance.dev.launch_options) == 0
    error_message = "The OCI platform image must supply the shape-compatible launch options."
  }
}

run "rejects_open_ssh_cidr" {
  command = plan

  variables {
    ssh_source_cidr = "0.0.0.0/0"
  }

  expect_failures = [var.ssh_source_cidr]
}

run "delivers_sources_through_object_storage" {
  command = plan

  assert {
    condition = alltrue([
      for name in ["host/install.sh", "host/dev_operator/__main__.py", "container/Dockerfile", "container/.dockerignore", "container/dotfiles/zsh/dot.zshrc"] :
      oci_objectstorage_object.source[name].content == file("../../../${name}") && oci_objectstorage_object.source[name].bucket == "bucket-rde-source"
    ])
    error_message = "Every host and container file must be uploaded under its repository path."
  }

  assert {
    condition     = !anytrue([for name in keys(oci_objectstorage_object.source) : strcontains(name, "__pycache__")])
    error_message = "Generated files must not be uploaded."
  }

  assert {
    condition     = toset([for item in local.cloud_config.write_files : item.path]) == toset(["/etc/common-dev/authorized_keys", "/etc/common-dev/volume.env", "/etc/common-dev/source.env", "/usr/local/lib/common-dev/fetch.py", "/usr/local/lib/common-dev/update.sh"])
    error_message = "Only the bootstrap may be embedded in user_data, because changing it replaces the VM."
  }
}

run "installs_multiple_keys_for_host_and_containers" {
  command = plan

  variables {
    ssh_public_key = null
    ssh_public_keys = [
      "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFG8UFKdEWd7v3jcJpFOKIXCze8cJdIwkJJG01sfH6Rw pc",
      "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAABAgMEBQYHCAkKCwwNDg8QERITFBUWFxgZGhscHR4f phone",
    ]
  }

  assert {
    condition = one(local.cloud_config.users).ssh_authorized_keys == tolist([
      "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFG8UFKdEWd7v3jcJpFOKIXCze8cJdIwkJJG01sfH6Rw pc",
      "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAABAgMEBQYHCAkKCwwNDg8QERITFBUWFxgZGhscHR4f phone",
    ])
    error_message = "Both public keys must be installed for the host administrator."
  }

  assert {
    condition     = one([for item in local.cloud_config.write_files : item.content if item.path == "/etc/common-dev/authorized_keys"]) == "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFG8UFKdEWd7v3jcJpFOKIXCze8cJdIwkJJG01sfH6Rw pc\nssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAABAgMEBQYHCAkKCwwNDg8QERITFBUWFxgZGhscHR4f phone\n"
    error_message = "Containers must receive both keys as separate authorized_keys lines."
  }
}

run "preserves_the_legacy_key_when_adding_keys" {
  command = plan

  variables {
    ssh_public_keys = [
      "  ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFG8UFKdEWd7v3jcJpFOKIXCze8cJdIwkJJG01sfH6Rw test  ",
      "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAABAgMEBQYHCAkKCwwNDg8QERITFBUWFxgZGhscHR4f phone",
    ]
  }

  assert {
    condition     = length(local.authorized_keys) == 2 && local.authorized_keys[0] == var.ssh_public_key
    error_message = "Keep the legacy key first and omit identical entries after trimming whitespace."
  }
}

run "rejects_missing_keys" {
  command = plan

  variables {
    ssh_public_key = null
  }

  expect_failures = [oci_core_instance.dev]
}

run "rejects_multiple_lines_in_one_key" {
  command = plan

  variables {
    ssh_public_keys = ["ssh-ed25519 AAAA first\nssh-ed25519 AAAA second"]
  }

  expect_failures = [var.ssh_public_keys]
}
