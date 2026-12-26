# Evidence, connectors' keys and backups. OVHcloud regions have no bucket policy, so each process gets its own user
# with its own policy: an explicit allow for what it does, and an explicit deny of what it must
# never do (OVHcloud, "Object Storage - Identity and access management").
#
# Object Lock (#263, #690): every version is retained 365 days in governance mode, and only the
# erasure user may lift it. Staging holds made-up data only and retains it one day.

resource "ovh_cloud_storage_object_bucket" "evidence" {
  service_name = var.project_id
  region       = var.storage_region
  name         = "${local.name}-evidence"
  versioning   = { status = "ENABLED" }
  encryption   = { algorithm = "AES256" }
  object_lock  = { status = "ENABLED", mode = "GOVERNANCE", retention_days = local.prod ? 365 : 1 }
  lifecycle {
    prevent_destroy = local.prod
  }
}

# The same files in another region. The provider copies each new version with its lock, but never a
# final delete, so the erasure task deletes from both. Nobody writes here.
resource "ovh_cloud_storage_object_bucket" "evidence_copy" {
  service_name = var.project_id
  region       = var.backup_region
  name         = "${local.name}-evidence-copy"
  versioning   = { status = "ENABLED" }
  encryption   = { algorithm = "AES256" }
  object_lock  = { status = "ENABLED", mode = "GOVERNANCE", retention_days = local.prod ? 365 : 1 }
  lifecycle {
    prevent_destroy = local.prod
  }
}

resource "ovh_cloud_storage_object_bucket_replication" "evidence" {
  service_name = var.project_id
  bucket_id    = ovh_cloud_storage_object_bucket.evidence.id
  rules = [{
    id                        = "every-file"
    status                    = "ENABLED"
    priority                  = 1
    delete_marker_replication = "DISABLED"
    destination = {
      name          = ovh_cloud_storage_object_bucket.evidence_copy.name
      region        = ovh_cloud_storage_object_bucket.evidence_copy.region
      storage_class = "STANDARD_IA"
    }
  }]
}

# The connectors' keys, sealed by the API for the scan launcher (connector-definitions spec). No versions
# and no lock, unlike the others: a key that is replaced or deleted is gone. No copy either, because
# a customer can always make another key.
resource "ovh_cloud_storage_object_bucket" "connector_keys" {
  service_name = var.project_id
  region       = var.storage_region
  name         = "${local.name}-connector-keys"
  encryption   = { algorithm = "AES256" }
  lifecycle {
    prevent_destroy = local.prod
  }
}

# Point-in-time copies of the database, encrypted by the backup tool before they leave the server.
# Whoever takes the server cannot delete the last 35 days.
resource "ovh_cloud_storage_object_bucket" "backups" {
  service_name = var.project_id
  region       = var.backup_region
  name         = "${local.name}-backups"
  versioning   = { status = "ENABLED" }
  encryption   = { algorithm = "AES256" }
  object_lock  = { status = "ENABLED", mode = "GOVERNANCE", retention_days = local.prod ? 35 : 1 }
  lifecycle {
    prevent_destroy = local.prod
  }
}

# The backup tool deletes a copy after 5 weeks, which here only hides it: a version is left. Seven days
# later the youngest it can have deleted (29 days) is past its lock, and it goes for good. So what an
# organization erases leaves the copies in about 6 weeks, or 7 if a weekly copy is missed. Customers read 8.
resource "ovh_cloud_storage_object_bucket_lifecycle" "backups" {
  service_name = var.project_id
  bucket_id    = ovh_cloud_storage_object_bucket.backups.id
  rules = [{
    id                                = "forget-deleted-copies"
    status                            = "ENABLED"
    noncurrent_version_expiration     = { noncurrent_days = 7 }
    expiration                        = { expired_object_delete_marker = true }
    abort_incomplete_multipart_upload = { days_after_initiation = 7 }
  }]
}

locals {
  evidence = "arn:aws:s3:::${ovh_cloud_storage_object_bucket.evidence.name}"
  copy     = "arn:aws:s3:::${ovh_cloud_storage_object_bucket.evidence_copy.name}"
  keys     = "arn:aws:s3:::${ovh_cloud_storage_object_bucket.connector_keys.name}"
  backups  = "arn:aws:s3:::${ovh_cloud_storage_object_bucket.backups.name}"
  unlock   = ["s3:BypassGovernanceRetention", "s3:PutObjectRetention", "s3:PutObjectLegalHold", "s3:PutBucketObjectLockConfiguration"]

  # The API may not list: keys carry document names (rule 2).
  s3_users = {
    api = [
      { Sid = "Files", Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = ["${local.evidence}/*"] },
      { Sid = "Never", Effect = "Deny", Action = concat(local.unlock, ["s3:DeleteObject", "s3:ListBucket"]), Resource = [local.evidence, "${local.evidence}/*"] },
      { Sid = "Keys", Effect = "Allow", Action = ["s3:PutObject", "s3:DeleteObject"], Resource = ["${local.keys}/*"] },
      { Sid = "NeverReadKeys", Effect = "Deny", Action = ["s3:GetObject", "s3:ListBucket"], Resource = [local.keys, "${local.keys}/*"] },
    ]
    worker = [
      { Sid = "Files", Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = ["${local.evidence}/*"] },
      { Sid = "List", Effect = "Allow", Action = ["s3:ListBucket"], Resource = [local.evidence] },
      { Sid = "Never", Effect = "Deny", Action = concat(local.unlock, ["s3:DeleteObject"]), Resource = [local.evidence, "${local.evidence}/*"] },
      # Sealed: only the launcher opens them. The list tells a key that is gone from a refusal.
      { Sid = "SealedKeys", Effect = "Allow", Action = ["s3:GetObject", "s3:ListBucket"], Resource = [local.keys, "${local.keys}/*"] },
      { Sid = "NeverChangeKeys", Effect = "Deny", Action = ["s3:PutObject", "s3:DeleteObject"], Resource = ["${local.keys}/*"] },
    ]
    erasure = [
      { Sid = "List", Effect = "Allow", Action = ["s3:ListBucket", "s3:ListBucketVersions"], Resource = [local.evidence, local.copy] },
      { Sid = "Erase", Effect = "Allow", Action = ["s3:DeleteObject", "s3:BypassGovernanceRetention"], Resource = ["${local.evidence}/*", "${local.copy}/*"] },
      { Sid = "Never", Effect = "Deny", Action = ["s3:GetObject", "s3:PutObject"], Resource = ["${local.evidence}/*", "${local.copy}/*"] },
      { Sid = "EraseKeys", Effect = "Allow", Action = ["s3:DeleteObject"], Resource = ["${local.keys}/*"] },
      { Sid = "NeverReadKeys", Effect = "Deny", Action = ["s3:GetObject", "s3:PutObject"], Resource = ["${local.keys}/*"] },
    ]
    backup = [
      { Sid = "Copies", Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"], Resource = ["${local.backups}/*"] },
      { Sid = "List", Effect = "Allow", Action = ["s3:ListBucket"], Resource = [local.backups] },
      { Sid = "Never", Effect = "Deny", Action = local.unlock, Resource = [local.backups, "${local.backups}/*"] },
    ]
  }
}

resource "ovh_cloud_project_user" "s3" {
  for_each     = local.s3_users
  service_name = var.project_id
  description  = "${local.name}-${each.key}"
  role_names   = ["objectstore_operator"]
}

resource "ovh_cloud_project_user_s3_policy" "s3" {
  for_each     = local.s3_users
  service_name = var.project_id
  user_id      = ovh_cloud_project_user.s3[each.key].id
  policy       = jsonencode({ Statement = each.value })
}

resource "ovh_cloud_project_user_s3_credential" "s3" {
  for_each     = local.s3_users
  service_name = var.project_id
  user_id      = ovh_cloud_project_user.s3[each.key].id
}
