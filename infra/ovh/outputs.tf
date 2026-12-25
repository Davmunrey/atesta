output "environment" {
  value = var.environment
}

output "addresses" {
  description = "Public addresses: DNS points at app; jobs only goes out."
  value       = { for k, port in openstack_networking_port_v2.public : k => [for ip in port.all_fixed_ips : ip if !strcontains(ip, ":")][0] }
}

output "buckets" {
  value = { for k, bucket in {
    evidence       = ovh_cloud_storage_object_bucket.evidence
    evidence_copy  = ovh_cloud_storage_object_bucket.evidence_copy
    connector_keys = ovh_cloud_storage_object_bucket.connector_keys
    backups        = ovh_cloud_storage_object_bucket.backups
  } : k => { name = bucket.name, endpoint = "https://s3.${lower(bucket.region)}.io.cloud.ovh.net", region = lower(bucket.region) } }
}

output "s3_keys" {
  description = "One key pair per process, to copy into the servers' secrets."
  sensitive   = true
  value       = { for k, c in ovh_cloud_project_user_s3_credential.s3 : k => { id = c.access_key_id, secret = c.secret_access_key } }
}
