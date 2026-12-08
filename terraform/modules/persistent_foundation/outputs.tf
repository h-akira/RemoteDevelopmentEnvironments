output "compartment_ocid" {
  value = oci_identity_compartment.dev.id
}

output "data_volume_id" {
  value = oci_core_volume.shared.id
}

output "availability_domain" {
  value = oci_core_volume.shared.availability_domain
}

output "source_namespace" {
  value = oci_objectstorage_bucket.source.namespace
}

output "source_bucket" {
  value = oci_objectstorage_bucket.source.name
}
