# Two servers. `app` takes the internet's traffic and holds the database; `jobs` runs the worker,
# the scans and the antivirus, holds the connectors' credentials and accepts nothing from the
# internet. They talk over a private network.

data "openstack_networking_network_v2" "public" {
  name     = "Ext-Net"
  external = true
}

resource "openstack_networking_network_v2" "private" {
  name           = local.name
  admin_state_up = true
}

resource "openstack_networking_subnet_v2" "private" {
  name       = local.name
  network_id = openstack_networking_network_v2.private.id
  cidr       = "10.20.0.0/24"
  no_gateway = true
}

resource "openstack_compute_keypair_v2" "admin" {
  name       = "${local.name}-admin"
  public_key = var.ssh_public_key
}

resource "openstack_networking_secgroup_v2" "app" {
  name        = "${local.name}-app"
  description = "HTTP and HTTPS from anywhere, SSH from the admins, the database from jobs"
}

resource "openstack_networking_secgroup_v2" "jobs" {
  name        = "${local.name}-jobs"
  description = "SSH from the admins; nothing else comes in"
}

resource "openstack_networking_secgroup_rule_v2" "web" {
  for_each          = toset(["80", "443"])
  direction         = "ingress"
  ethertype         = "IPv4"
  protocol          = "tcp"
  port_range_min    = tonumber(each.value)
  port_range_max    = tonumber(each.value)
  remote_ip_prefix  = "0.0.0.0/0"
  security_group_id = openstack_networking_secgroup_v2.app.id
}

resource "openstack_networking_secgroup_rule_v2" "database" {
  direction         = "ingress"
  ethertype         = "IPv4"
  protocol          = "tcp"
  port_range_min    = 5432
  port_range_max    = 5432
  remote_ip_prefix  = "10.20.0.20/32"
  security_group_id = openstack_networking_secgroup_v2.app.id
}

resource "openstack_networking_secgroup_rule_v2" "ssh" {
  for_each = {
    for pair in setproduct(["app", "jobs"], var.admin_cidrs) : "${pair[0]} ${pair[1]}" => pair
  }
  direction         = "ingress"
  ethertype         = "IPv4"
  protocol          = "tcp"
  port_range_min    = 22
  port_range_max    = 22
  remote_ip_prefix  = each.value[1]
  security_group_id = each.value[0] == "app" ? openstack_networking_secgroup_v2.app.id : openstack_networking_secgroup_v2.jobs.id
}

locals {
  servers = { for name, server in local.both : name => server if var.servers }
  both = {
    app  = { flavor = local.flavor.app, address = "10.20.0.10", group = openstack_networking_secgroup_v2.app.id }
    jobs = { flavor = local.flavor.jobs, address = "10.20.0.20", group = openstack_networking_secgroup_v2.jobs.id }
  }
}

resource "openstack_networking_port_v2" "public" {
  for_each           = local.servers
  name               = "${local.name}-${each.key}-public"
  network_id         = data.openstack_networking_network_v2.public.id
  security_group_ids = [each.value.group]
}

resource "openstack_networking_port_v2" "private" {
  for_each           = local.servers
  name               = "${local.name}-${each.key}-private"
  network_id         = openstack_networking_network_v2.private.id
  security_group_ids = [each.value.group]
  fixed_ip {
    subnet_id  = openstack_networking_subnet_v2.private.id
    ip_address = each.value.address
  }
}

resource "openstack_compute_instance_v2" "this" {
  for_each    = local.servers
  name        = "${local.name}-${each.key}"
  flavor_name = each.value.flavor
  image_name  = var.image
  key_pair    = openstack_compute_keypair_v2.admin.name

  network {
    port           = openstack_networking_port_v2.public[each.key].id
    access_network = true
  }
  network {
    port = openstack_networking_port_v2.private[each.key].id
  }

  # A new image or key must never replace a running server by itself.
  lifecycle {
    ignore_changes  = [image_name, key_pair]
    prevent_destroy = local.prod
  }
}

resource "openstack_blockstorage_volume_v3" "database" {
  count       = var.servers ? 1 : 0
  name        = "${local.name}-database"
  size        = var.database_gb
  volume_type = var.volume_type
  lifecycle {
    prevent_destroy = local.prod
  }
}

resource "openstack_compute_volume_attach_v2" "database" {
  count       = var.servers ? 1 : 0
  instance_id = openstack_compute_instance_v2.this["app"].id
  volume_id   = openstack_blockstorage_volume_v3.database[0].id
}
