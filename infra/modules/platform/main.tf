# One Atesta environment (hosted-environment spec): everything below Cognito and the GitHub roles.
# envs/dev and envs/prod differ only in the sizes passed here, so prod cannot drift from what dev
# exercises. Nothing is applied until the owner decides; a plan shows what an apply would create.

terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.75.0"
    }
  }
}

variable "name" {
  description = "Environment prefix: atesta-dev or atesta-prod."
  type        = string
}

variable "multi_az" {
  type = bool
}

variable "backup_retention_days" {
  type = number
}

variable "nat_per_az" {
  type = bool
}

variable "dns_firewall_action" {
  description = "What the DNS firewall does with a name outside its allowlist: ALERT or BLOCK (deploy runbook, 7b)."
  type        = string
}

variable "api_count" {
  type = number
}

variable "worker_count" {
  type = number
}

variable "awake" {
  description = "False puts the environment to sleep: no containers, no NAT gateways and no interface endpoints; the data, the keys and the load balancer stay. Dev only (issue 781)."
  type        = bool
  default     = true
}

variable "alert_email" {
  description = "Address the alerts topic emails; the env passes its budget address."
  type        = string
  sensitive   = true
}

variable "scan_organizations" {
  description = "Customers whose scan roles the owner applies: organization id => connectors (m365, google_workspace, application)."
  type        = map(set(string))
  default     = {}
}

module "kms" {
  source = "../kms"
  name   = var.name
}

module "network" {
  source       = "../network"
  name         = var.name
  logs_key_arn = module.kms.logs_key_arn
  nat_per_az   = var.nat_per_az
  ways_out     = var.awake && var.images != null && var.edge != null

  dns_firewall_action = var.dns_firewall_action
}

module "evidence" {
  source      = "../s3-evidence"
  name        = var.name
  bucket_name = "${var.name}-evidence-${data.aws_caller_identity.current.account_id}"
  kms_key_arn = module.kms.evidence_key_arn
}

# Malware scan results (evidence-malware-scanning spec): GuardDuty publishes each result of the
# evidence bucket's plan to the default event bus; this rule puts them on an encrypted queue the
# worker drains every minute. A message the worker cannot place (its upload has not committed)
# comes back after the visibility timeout and, after 10 receives, waits 14 days in the
# dead-letter queue.
resource "aws_sqs_queue" "file_scans_dead" {
  name                      = "${var.name}-file-scans-dead"
  kms_master_key_id         = module.kms.queues_key_arn
  message_retention_seconds = 1209600
}

resource "aws_sqs_queue" "file_scans" {
  name                       = "${var.name}-file-scans"
  kms_master_key_id          = module.kms.queues_key_arn
  visibility_timeout_seconds = 300
  # 14 days, the most SQS keeps: a result that expires leaves its file unreadable for good, and the
  # worker may be stopped for days (dev asleep, runbook 7c).
  message_retention_seconds = 1209600
  redrive_policy            = jsonencode({ deadLetterTargetArn = aws_sqs_queue.file_scans_dead.arn, maxReceiveCount = 10 })
}

resource "aws_cloudwatch_event_rule" "file_scans" {
  name        = "${var.name}-file-scans"
  description = "GuardDuty malware scan results of the evidence bucket, to the worker's queue"
  event_pattern = jsonencode({
    source        = ["aws.guardduty"]
    "detail-type" = ["GuardDuty Malware Protection Object Scan Result"]
    resources     = [module.evidence.malware_protection_plan_arn]
  })
}

resource "aws_cloudwatch_event_target" "file_scans" {
  rule = aws_cloudwatch_event_rule.file_scans.name
  arn  = aws_sqs_queue.file_scans.arn
}

# Only this rule may send (AWS, "Using resource-based policies for Amazon EventBridge", SQS).
data "aws_iam_policy_document" "file_scans_queue" {
  statement {
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.file_scans.arn]
    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com"]
    }
    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_cloudwatch_event_rule.file_scans.arn]
    }
  }
}

resource "aws_sqs_queue_policy" "file_scans" {
  queue_url = aws_sqs_queue.file_scans.id
  policy    = data.aws_iam_policy_document.file_scans_queue.json
}

# The API, worker and migration tasks share this group: the only clients of the database.
resource "aws_security_group" "app" {
  name        = "${var.name}-app"
  description = "Application tasks: the only clients of the database"
  vpc_id      = module.network.vpc_id
}

module "database" {
  source                = "../rds"
  name                  = var.name
  vpc_id                = module.network.vpc_id
  private_subnet_ids    = module.network.private_subnet_ids
  app_security_group_id = aws_security_group.app.id
  kms_key_arn           = module.kms.database_key_arn
  secrets_key_arn       = module.kms.secrets_key_arn
  logs_key_arn          = module.kms.logs_key_arn
  multi_az              = var.multi_az
  backup_retention_days = var.backup_retention_days
}

module "ecr" {
  source      = "../ecr"
  name        = var.name
  kms_key_arn = module.kms.secrets_key_arn
}

# Services come up once images are pushed (pinned by digest) and the edge certificates exist;
# until then images and edge stay null and only the base layer is planned.
variable "images" {
  type    = object({ api = string, worker = string, scan = string, egress = string, operator = string })
  default = null
}

# Public edge: hostnames and certificates the owner creates (docs/runbooks/deploy.md). The API
# certificate is in eu-south-2 for the load balancer; the web one is in us-east-1 for CloudFront.
variable "edge" {
  type = object({
    aliases                       = list(string)
    admin_aliases                 = list(string) # the operator portal's host (ADR-017)
    web_certificate_arn           = string
    admin_certificate_arn         = string # us-east-1, for admin_aliases
    api_origin_domain             = string
    api_certificate_arn           = string
    content_security_policy       = string
    admin_content_security_policy = string # from apps/operator-web/csp-policy.json
  })
  default = null
}

variable "app_environment" {
  description = "Plain settings (ATESTA_ENV, Cognito ids, web origin). Never secrets."
  type        = map(string)
  default     = {}
}

variable "staff_pool" {
  description = "The staff Cognito pool (modules/staff-cognito) the operator service trusts."
  type        = object({ user_pool_id = string, user_pool_arn = string, app_client_id = string, domain = string })
}

resource "aws_secretsmanager_secret" "session_key" {
  name        = "atesta/${var.name}/api/session-key"
  description = "ATESTA_SESSION_KEY (base64, 32 bytes), set by hand"
  kms_key_id  = module.kms.secrets_key_arn
}

# Seals the unsubscribe links (notifications spec, PR 4): the worker issues them, the API opens
# them. The services read it only once mail_enabled is set, so write its value first (runbook).
resource "aws_secretsmanager_secret" "notifications_key" {
  name        = "atesta/${var.name}/notifications-key"
  description = "ATESTA_NOTIFICATIONS_KEY (base64, 32 bytes), set by hand; differs from the session keys"
  kms_key_id  = module.kms.secrets_key_arn
}

# The operator service's session key (ADR-017): ATESTA_OPERATOR_SESSION_KEY, never the console's.
resource "aws_secretsmanager_secret" "operator_session_key" {
  name        = "atesta/${var.name}/operator/session-key"
  description = "ATESTA_OPERATOR_SESSION_KEY (base64, 32 bytes), set by hand; differs from the API's"
  kms_key_id  = module.kms.secrets_key_arn
}

# The header value only the admin distribution sends to the load balancer (ADR-017,
# "Reaching the target group"): letters and digits, set by hand before edge (deploy runbook).
# Reading it puts it in the state, which is private and encrypted; it routes, it grants no data.
resource "aws_secretsmanager_secret" "operator_origin_header" {
  name        = "atesta/${var.name}/operator/origin-header"
  description = "X-Atesta-Operator-Origin value, set by hand; rotate by setting a new value and applying"
  kms_key_id  = module.kms.secrets_key_arn
}

data "aws_secretsmanager_secret_version" "operator_origin_header" {
  count     = var.edge == null ? 0 : 1
  secret_id = aws_secretsmanager_secret.operator_origin_header.id
}

# The platform's M365 scanner credential (issue 453): {AZURE_CLIENT_ID, M365_CERTIFICATE_CONTENT}
# as JSON, the same keys as a local credential file, set by hand (deploy runbook). Only the
# scan-m365 role of each customer reads it.
resource "aws_secretsmanager_secret" "m365_scanner" {
  name        = "atesta/${var.name}/m365/scanner"
  description = "Atesta Scanner app credential (JSON), set by hand"
  kms_key_id  = module.kms.secrets_key_arn
}

# Operational alerts (issue 453): the scan failure-rate alarm emails the owner. Encrypted with
# the queues key, whose policy lets CloudWatch publish. Email subscriptions wait for a confirmation
# click before they deliver.
resource "aws_sns_topic" "alerts" {
  name              = "${var.name}-alerts"
  kms_master_key_id = module.kms.queues_key_arn
}

resource "aws_sns_topic_subscription" "alerts" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# Evidence file uploads (#222): the services find the evidence bucket through these settings.
# Later arguments win in merge(), so a hand-set value cannot point the API at another bucket.
locals {
  mail_on   = var.mail_domain != null && var.mail_enabled
  mail_from = local.mail_on ? "notifications@${var.mail_domain}" : null
  mail_environment = !local.mail_on ? {} : {
    ATESTA_MAIL_FROM             = local.mail_from
    ATESTA_SES_CONFIGURATION_SET = module.ses_notifications[0].configuration_set
  }
  mail_secrets = !local.mail_on ? {} : {
    ATESTA_NOTIFICATIONS_KEY = aws_secretsmanager_secret.notifications_key.arn
  }
  app_environment = merge(var.app_environment, local.mail_environment, {
    ATESTA_EVIDENCE_STORE      = "s3"
    ATESTA_EVIDENCE_BUCKET     = module.evidence.bucket_name
    ATESTA_FILE_SCAN_QUEUE_URL = aws_sqs_queue.file_scans.url
    AWS_DEFAULT_REGION         = data.aws_region.current.region
    # Where the API writes a customer's read-only key and the erasure task deletes it (issue 743).
    ATESTA_CREDENTIAL_STORE       = "aws"
    ATESTA_CREDENTIAL_ENVIRONMENT = var.name
    ATESTA_CREDENTIAL_KEY_ID      = module.kms.secrets_key_arn
  })
  # The operator's own settings (apps/operator, settings.py). The customer pool's ids go along
  # only so its startup can refuse them as the staff pool; nothing else of the API's.
  operator_environment = merge(
    { for k, v in var.app_environment : k => v if contains(["ATESTA_ENV", "ATESTA_DB_SSLMODE", "ATESTA_COGNITO_USER_POOL_ID", "ATESTA_COGNITO_APP_CLIENT_ID"], k) },
    {
      ATESTA_STAFF_COGNITO_REGION        = data.aws_region.current.region
      ATESTA_STAFF_COGNITO_USER_POOL_ID  = var.staff_pool.user_pool_id
      ATESTA_STAFF_COGNITO_APP_CLIENT_ID = var.staff_pool.app_client_id
      ATESTA_STAFF_COGNITO_DOMAIN        = var.staff_pool.domain
      ATESTA_OPERATOR_WEB_ORIGIN         = try("https://${var.edge.admin_aliases[0]}", "")
      AWS_DEFAULT_REGION                 = data.aws_region.current.region
    },
  )
}

module "ecs" {
  source                = "../ecs"
  count                 = var.images == null || var.edge == null ? 0 : 1
  name                  = var.name
  vpc_id                = module.network.vpc_id
  public_subnet_ids     = module.network.public_subnet_ids
  private_subnet_ids    = module.network.private_subnet_ids
  app_security_group_id = aws_security_group.app.id
  db_security_group_id  = module.database.security_group_id
  logs_key_arn          = module.kms.logs_key_arn
  secrets_key_arn       = module.kms.secrets_key_arn
  evidence_bucket_arn   = module.evidence.bucket_arn
  evidence_key_arn      = module.kms.evidence_key_arn
  file_scan_queue_arn   = aws_sqs_queue.file_scans.arn
  queues_key_arn        = module.kms.queues_key_arn
  m365_secret_arn       = aws_secretsmanager_secret.m365_scanner.arn
  mail = !local.mail_on ? null : {
    identity_arn          = module.ses_notifications[0].identity_arn
    configuration_set_arn = module.ses_notifications[0].configuration_set_arn
    from                  = local.mail_from
  }
  alert_topic_arn = aws_sns_topic.alerts.arn
  awake           = var.awake
  egress_count    = var.nat_per_az ? 2 : 1
  certificate_arn = var.edge.api_certificate_arn
  images          = var.images
  environment     = local.app_environment
  operator = {
    staff_pool_arn = var.staff_pool.user_pool_arn
    environment    = local.operator_environment
  }
  operator_origin_header = data.aws_secretsmanager_secret_version.operator_origin_header[0].secret_string
  api_count              = var.api_count
  worker_count           = var.worker_count
  secrets = {
    api = merge(local.mail_secrets, {
      ATESTA_DATABASE_URL = module.database.app_url_secret_arn
      ATESTA_SESSION_KEY  = aws_secretsmanager_secret.session_key.arn
    })
    worker  = merge(local.mail_secrets, { ATESTA_DATABASE_URL = module.database.app_url_secret_arn })
    migrate = { ATESTA_MIGRATION_DATABASE_URL = module.database.migration_url_secret_arn }
    bootstrap = {
      ATESTA_MASTER_PASSWORD        = "${module.database.master_secret_arn}:password::"
      ATESTA_DATABASE_URL           = module.database.app_url_secret_arn
      ATESTA_MIGRATION_DATABASE_URL = module.database.migration_url_secret_arn
      ATESTA_OPERATOR_DATABASE_URL  = module.database.operator_url_secret_arn
    }
    operator = {
      ATESTA_OPERATOR_DATABASE_URL = module.database.operator_url_secret_arn
      ATESTA_OPERATOR_SESSION_KEY  = aws_secretsmanager_secret.operator_session_key.arn
    }
  }
  decrypt_key_arns = [module.kms.database_key_arn]

  endpoints_security_group_id = module.network.endpoints_security_group_id
  s3_prefix_list_id           = module.network.s3_prefix_list_id
}

# One set of scan roles per customer (owner, 2026-11-24): listed in scan_organizations, applied
# by the owner. They need the scan boundary, so they exist only once the services do.
module "scan_org" {
  source              = "../scan-org"
  for_each            = var.images == null || var.edge == null ? {} : var.scan_organizations
  name                = var.name
  organization_id     = each.key
  connectors          = each.value
  boundary_arn        = module.ecs[0].scan_boundary_arn
  evidence_bucket_arn = module.evidence.bucket_arn
  evidence_key_arn    = module.kms.evidence_key_arn
  secrets_key_arn     = module.kms.secrets_key_arn
  m365_secret_arn     = aws_secretsmanager_secret.m365_scanner.arn
}

module "web" {
  source                  = "../web"
  count                   = var.edge == null ? 0 : 1
  name                    = var.name
  aliases                 = var.edge.aliases
  certificate_arn         = var.edge.web_certificate_arn
  api_origin_domain       = var.edge.api_origin_domain
  content_security_policy = var.edge.content_security_policy
  no_referrer_paths       = ["/invite*", "/training*", "/report*", "/unsubscribe*", "/supplier-questionnaire*", "/evidence*"]
}

# The operator portal (ADR-017): its own bucket, distribution and hostname. Its /api and /auth go
# to the same load balancer with the header that routes them to the operator service.
module "admin_web" {
  source                  = "../web"
  count                   = var.edge == null ? 0 : 1
  name                    = "${var.name}-admin"
  aliases                 = var.edge.admin_aliases
  certificate_arn         = var.edge.admin_certificate_arn
  api_origin_domain       = var.edge.api_origin_domain
  content_security_policy = var.edge.admin_content_security_policy
  origin_header_name      = "X-Atesta-Operator-Origin"
  origin_header_value     = data.aws_secretsmanager_secret_version.operator_origin_header[0].secret_string
}

output "api_load_balancer" {
  value = try(module.ecs[0].alb_dns_name, null)
}

output "web" {
  value = try({ bucket = module.web[0].bucket_name, distribution = module.web[0].distribution_id, domain = module.web[0].domain_name }, null)
}

output "admin_web" {
  value = try({ bucket = module.admin_web[0].bucket_name, distribution = module.admin_web[0].distribution_id, domain = module.admin_web[0].domain_name }, null)
}

output "ecr_repositories" {
  value = module.ecr.repository_urls
}

variable "mail_domain" {
  description = "Sending domain for notification email; leave unset until the owner picks one."
  type        = string
  default     = null
}

variable "mail_enabled" {
  description = "Send notification email. Turn on only once the identity is verified and SES granted production access (deploy runbook): a notice SES refuses is not sent later."
  type        = bool
  default     = false
}

module "ses_notifications" {
  source = "../ses"
  count  = var.mail_domain == null ? 0 : 1
  name   = "${var.name}-notifications"
  domain = var.mail_domain

  mail_from_label = "bounce-notifications" # Cognito's identity in eu-west-3 has "bounce"
}

output "database_endpoint" {
  value = module.database.endpoint
}

output "mail_dns_records" {
  value = try(module.ses_notifications[0].dns_records, [])
}

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

# Everything the deploy workflow (.github/workflows/deploy.yml) reads, in one output.
output "deploy" {
  value = {
    cluster            = try(module.ecs[0].cluster_arn, null)
    private_subnets    = module.network.private_subnet_ids
    app_security_group = aws_security_group.app.id
    migrate_family     = "${var.name}-migrate"
    bootstrap_family   = "${var.name}-bootstrap"
    erasure_family     = "${var.name}-erasure"
    repositories       = module.ecr.repository_urls
    web_bucket         = try(module.web[0].bucket_name, null)
    distribution       = try(module.web[0].distribution_id, null)
    hostname           = try(var.edge.aliases[0], null)
    admin_bucket       = try(module.admin_web[0].bucket_name, null)
    admin_distribution = try(module.admin_web[0].distribution_id, null)
    admin_hostname     = try(var.edge.admin_aliases[0], null)
  }
}
