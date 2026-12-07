variable "region" {
  type = string
}

variable "tenancy_ocid" {
  type = string

  validation {
    condition     = startswith(var.tenancy_ocid, "ocid1.tenancy.")
    error_message = "tenancy_ocid must be the OCID of the root compartment."
  }
}

variable "availability_domain" {
  type = string
}

variable "data_volume_size_gb" {
  type = number

  validation {
    condition     = var.data_volume_size_gb >= 50 && floor(var.data_volume_size_gb) == var.data_volume_size_gb
    error_message = "data_volume_size_gb must be a whole number of at least 50."
  }
}

variable "backup_retention_days" {
  type = number

  validation {
    condition     = var.backup_retention_days >= 1 && floor(var.backup_retention_days) == var.backup_retention_days
    error_message = "backup_retention_days must be a positive whole number."
  }
}
