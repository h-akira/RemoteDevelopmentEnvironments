locals {
  repository_root = "${path.module}/../../.."
  source_files = toset([
    for filename in fileset(local.repository_root, "{host,container}/**") : filename
    if !strcontains(filename, "__pycache__/") && !endswith(filename, ".DS_Store")
  ])

  authorized_keys = distinct([
    for key in concat([var.ssh_public_key], var.ssh_public_keys) : trimspace(key)
    if key != null
  ])

  # Changing anything below replaces the VM. Put everything else in host/ or container/.
  cloud_config = {
    disable_root = true
    ssh_pwauth   = false
    users = [{
      name                = "dev-admin"
      shell               = "/bin/bash"
      lock_passwd         = true
      sudo                = "ALL=(ALL) NOPASSWD:ALL"
      ssh_authorized_keys = local.authorized_keys
    }]
    write_files = concat([
      {
        path        = "/etc/common-dev/authorized_keys"
        permissions = "0644"
        content     = "${join("\n", local.authorized_keys)}\n"
      },
      {
        path        = "/etc/common-dev/volume.env"
        permissions = "0644"
        content     = "DEV_DATA_DEVICE=${local.data_device}\nINITIALIZE_DATA_VOLUME=false\n"
      },
      {
        path        = "/etc/common-dev/source.env"
        permissions = "0644"
        content     = "SOURCE_NAMESPACE=${var.source_namespace}\nSOURCE_BUCKET=${var.source_bucket}\n"
      }
      ], [for filename in ["fetch.py", "update.sh"] : {
        path        = "/usr/local/lib/common-dev/${filename}"
        permissions = "0644"
        content     = file("${path.module}/bootstrap/${filename}")
    }])
    runcmd = [["/bin/bash", "/usr/local/lib/common-dev/update.sh"]]
  }

  user_data = base64gzip("#cloud-config\n${yamlencode(local.cloud_config)}")
}
