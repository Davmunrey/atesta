# Plans with invented providers: no account, no network. `tofu test` in CI.
mock_provider "ovh" {}
mock_provider "openstack" {
  mock_resource "openstack_networking_port_v2" {
    defaults = { all_fixed_ips = ["203.0.113.10"] }
  }
}

variables {
  state_passphrase = "a-passphrase-for-tests-only-0123456789abcdef"
  project_id       = "00000000000000000000000000000000"
  admin_cidrs      = ["198.51.100.7/32"]
  ssh_public_key   = "ssh-ed25519 AAAA test"
}

run "plans_with_the_defaults" {
  command = plan
  assert {
    condition     = length(openstack_compute_instance_v2.this) == 2
    error_message = "Two servers: app and jobs."
  }
  assert {
    condition = alltrue([for rule in values(openstack_networking_secgroup_rule_v2.ssh) :
    rule.remote_ip_prefix == "198.51.100.7/32"])
    error_message = "SSH only from the admins."
  }
}

run "refuses_ssh_from_everywhere" {
  command = plan
  variables { admin_cidrs = ["0.0.0.0/0"] }
  expect_failures = [var.admin_cidrs]
}

run "refuses_a_region_outside_the_certificate" {
  command = plan
  variables { compute_region = "EU-SOUTH-MIL" }
  expect_failures = [var.compute_region]
}

run "refuses_backups_beside_the_servers" {
  command = plan
  variables { backup_region = "GRA" }
  expect_failures = [var.backup_region]
}

run "refuses_a_disk_in_clear" {
  command = plan
  variables { volume_type = "high-speed" }
  expect_failures = [var.volume_type]
}

run "staging_can_be_without_servers_and_keeps_its_buckets" {
  command = plan
  variables {
    environment = "staging"
    servers     = false
  }
  assert {
    condition = (length(openstack_compute_instance_v2.this) + length(openstack_blockstorage_volume_v3.database)
    + length(openstack_networking_port_v2.public)) == 0
    error_message = "What costs by the hour must go."
  }
  assert {
    condition     = ovh_cloud_storage_object_bucket.evidence.name == "atesta-staging-evidence"
    error_message = "Staging has names of its own."
  }
}

run "production_always_has_its_servers" {
  command = plan
  variables { servers = false }
  expect_failures = [var.servers]
}

run "every_file_is_copied_to_another_region_and_erased_from_both" {
  command = apply
  variables { environment = "staging" } # what a test applies it must be able to delete
  override_resource {
    target = ovh_cloud_storage_object_bucket.evidence
    values = { id = "GRA_atesta-prod-evidence" }
  }
  assert {
    condition = alltrue([
      for rule in ovh_cloud_storage_object_bucket_replication.evidence.rules :
      rule.status == "ENABLED" && rule.filter == null && rule.destination.region != var.storage_region
      && rule.destination.name == ovh_cloud_storage_object_bucket.evidence_copy.name
    ])
    error_message = "Every file goes to the copy, in another region."
  }
  assert {
    condition     = ovh_cloud_storage_object_bucket.evidence_copy.object_lock == ovh_cloud_storage_object_bucket.evidence.object_lock
    error_message = "The copy is locked as long as the original."
  }
  assert {
    condition = [
      for name, user in local.s3_users : name
      if anytrue([for s in user : s.Effect == "Allow" && contains(s.Resource, "${local.copy}/*")])
    ] == ["erasure"]
    error_message = "Only the erasure task touches the copy."
  }
}

run "a_connectors_key_is_read_by_the_worker_only_and_nothing_keeps_a_deleted_one" {
  command = plan
  assert {
    condition = (ovh_cloud_storage_object_bucket.connector_keys.versioning == null
    && ovh_cloud_storage_object_bucket.connector_keys.object_lock == null)
    error_message = "A version or a lock would keep a key that was deleted."
  }
  assert {
    condition = jsonencode({ for name, user in local.s3_users : name => sort(flatten([
      for s in user : s.Action if s.Effect == "Allow" && contains(s.Resource, "${local.keys}/*")
      ])) }) == jsonencode({
      api     = ["s3:DeleteObject", "s3:PutObject"]
      worker  = ["s3:GetObject", "s3:ListBucket"]
      erasure = ["s3:DeleteObject"]
      backup  = []
    })
    error_message = "The API writes and deletes, the worker carries what it cannot open, the erasure deletes."
  }
}
