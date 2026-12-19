locals {
  # Changing anything below replaces the VM, so it holds only what the first boot needs. Everything
  # else, including the SSH public keys, comes from the source bucket through Ansible.
  cloud_config = {
    disable_root = true
    ssh_pwauth   = false
    users = [{
      name        = "dev-admin"
      shell       = "/bin/bash"
      lock_passwd = true
      sudo        = "ALL=(ALL) NOPASSWD:ALL"
    }]
    write_files = concat([
      {
        path        = "/etc/common-dev/source.env"
        permissions = "0644"
        content     = "SOURCE_NAMESPACE=${var.source_namespace}\nSOURCE_BUCKET=${var.source_bucket}\n"
      },
      {
        path        = "/usr/local/lib/common-dev/fetch.py"
        permissions = "0644"
        content     = file("${path.module}/bootstrap/fetch.py")
      },
      {
        path        = "/usr/local/sbin/common-dev-apply"
        permissions = "0755"
        content     = file("${path.module}/bootstrap/common-dev-apply")
      },
    ])
    runcmd = [["/usr/local/sbin/common-dev-apply"]]
  }

  user_data = base64gzip("#cloud-config\n${yamlencode(local.cloud_config)}")
}
