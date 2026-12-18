variable "region" {
  type = string
}

variable "compartment_ocid" {
  type = string
}

variable "availability_domain" {
  type = string
}

variable "data_volume_id" {
  type = string
}

variable "source_namespace" {
  type = string
}

variable "source_bucket" {
  type = string
}

variable "ssh_source_cidr" {
  type = string

  validation {
    condition     = can(regex("^[0-9.]+/32$", var.ssh_source_cidr)) && can(cidrhost(var.ssh_source_cidr, 0))
    error_message = "ssh_source_cidr must be an IPv4 address in /32 notation."
  }
}

variable "ssh_public_key" {
  type    = string
  default = null

  validation {
    condition     = var.ssh_public_key == null || can(regex("^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(256|384|521)) [A-Za-z0-9+/=]+( [^\\r\\n]*)?$", trimspace(var.ssh_public_key)))
    error_message = "ssh_public_key must be a single OpenSSH public key."
  }
}

variable "ssh_public_keys" {
  type     = list(string)
  default  = []
  nullable = false

  validation {
    condition = alltrue([
      for key in var.ssh_public_keys :
      can(regex("^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(256|384|521)) [A-Za-z0-9+/=]+( [^\\r\\n]*)?$", trimspace(key)))
    ])
    error_message = "Each entry in ssh_public_keys must be a single OpenSSH public key."
  }
}

variable "initialize_data_volume" {
  type    = bool
  default = false
}

variable "instance_image_id" {
  type = string
}

variable "instance_shape" {
  type = string
}

variable "instance_ocpus" {
  type    = number
  default = null
}

variable "instance_memory_gbs" {
  type    = number
  default = null
}
