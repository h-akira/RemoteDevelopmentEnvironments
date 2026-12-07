locals {
  host_files = fileset(path.module, "host/**")

  cloud_config = {
    disable_root = true
    ssh_pwauth   = false
    users = [{
      name                = "dev-admin"
      shell               = "/bin/bash"
      lock_passwd         = true
      sudo                = "ALL=(ALL) NOPASSWD:ALL"
      ssh_authorized_keys = [trimspace(var.ssh_public_key)]
    }]
    write_files = concat([
      {
        path        = "/etc/common-dev/authorized_keys"
        permissions = "0644"
        content     = "${trimspace(var.ssh_public_key)}\n"
      },
      {
        path        = "/etc/common-dev/volume.env"
        permissions = "0644"
        content     = "DEV_DATA_DEVICE=${local.data_device}\nINITIALIZE_DATA_VOLUME=false\n"
      }
      ], [for filename in sort(tolist(local.host_files)) : {
        path        = "/opt/common-dev/${trimprefix(filename, "host/")}"
        permissions = "0644"
        content     = file("${path.module}/${filename}")
      } if !strcontains(filename, "/__pycache__/") && !endswith(filename, ".pyc")
    ])
    runcmd = [["/bin/bash", "/opt/common-dev/install.sh"]]
  }

  user_data = base64gzip("#cloud-config\n${yamlencode(local.cloud_config)}")
}
