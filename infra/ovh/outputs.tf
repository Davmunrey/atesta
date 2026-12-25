output "addresses" {
  description = "Public addresses: DNS points at app; jobs only goes out."
  value       = { for k, port in openstack_networking_port_v2.public : k => [for ip in port.all_fixed_ips : ip if !strcontains(ip, ":")][0] }
}

output "buckets" {
  value = {
    evidence = { name = ovh_cloud_storage_object_bucket.evidence.name, endpoint = "https://s3.${lower(var.storage_region)}.io.cloud.ovh.net", region = lower(var.storage_region) }
    backups  = { name = ovh_cloud_storage_object_bucket.backups.name, endpoint = "https://s3.${lower(var.backup_region)}.io.cloud.ovh.net", region = lower(var.backup_region) }
  }
}

output "s3_keys" {
  description = "One key pair per process, to copy into the servers' secrets."
  sensitive   = true
  value       = { for k, c in ovh_cloud_project_user_s3_credential.s3 : k => { id = c.access_key_id, secret = c.secret_access_key } }
}
