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
