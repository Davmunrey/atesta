# What stays in AWS when production runs on OVHcloud (eu-hosting spec, ADR-022): sign-in (Cognito),
# email (SES) and the alarm that speaks when a server goes silent. Names, addresses and sign-in data
# only, never an organization's content. The regions are those of infra/envs/prod: eu-south-2, and
# eu-west-3 for Cognito's own email (ADR-007 amendment 1). Nothing is applied until the owner decides.

terraform {
  required_version = ">= 1.13.12"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.75.0"
    }
  }
  # bucket comes from -backend-config: a bucket in this AWS account.
  backend "s3" {
    key          = "ovh-identity/terraform.tfstate"
    region       = "eu-south-2"
    encrypt      = true
    use_lockfile = true
  }
  # The state holds access keys. Same passphrase and reasons as infra/ovh/versions.tf.
  encryption {
    key_provider "pbkdf2" "state" {
      passphrase               = var.state_passphrase
      encrypted_metadata_alias = "atesta-ovh"
    }
    method "aes_gcm" "state" {
      keys = key_provider.pbkdf2.state
    }
    state {
      method   = method.aes_gcm.state
      enforced = true
    }
    plan {
      method   = method.aes_gcm.state
      enforced = true
    }
  }
}

variable "state_passphrase" {
  description = "Encrypts the state and plan files. TF_VAR_state_passphrase, never a file."
  type        = string
  sensitive   = true
  validation {
    condition     = length(var.state_passphrase) >= 40
    error_message = "Use at least 40 random characters."
  }
}

variable "environment" {
  description = "prod or staging, each with its own state: people, keys and email of one are never the other's."
  type        = string
  default     = "prod"
  validation {
    condition     = contains(["prod", "staging"], var.environment)
    error_message = "Use prod or staging."
  }
}

locals {
  name = "atesta-${var.environment}"
  # Staging is deleted after each use, so its silence tells nothing, and a health check costs money.
  watched = var.environment == "prod"
}

variable "app_host" {
  description = "Host of the console, for example app.example.com."
  type        = string
}

variable "admin_host" {
  description = "Host of the operator portal, for example admin.example.com."
  type        = string
}

variable "mail_domain" {
  description = "Sending domain, for example mail.example.com."
  type        = string
}

variable "cognito_from" {
  description = "From address of sign-in email, inside mail_domain."
  type        = string
}

variable "notifications_from" {
  description = "From address of notification email, inside mail_domain."
  type        = string
}

variable "alert_email" {
  description = "Who the alarms write to. In an untracked tfvars file, never in git."
  type        = string
  sensitive   = true
}

variable "server_addresses" {
  description = "Public addresses of the servers, by name (output `addresses` of infra/ovh)."
  type        = object({ app = string, jobs = string })
}

variable "staff_passkeys" {
  description = "Offer passkeys to staff; set only after the deploy runbook's passkey step."
  type        = bool
  default     = false
}

provider "aws" {
  region = "eu-south-2"
  default_tags {
    tags = { project = "atesta", env = var.environment, managed_by = "opentofu" }
  }
}

provider "aws" {
  alias  = "paris"
  region = "eu-west-3"
  default_tags {
    tags = { project = "atesta", env = var.environment, managed_by = "opentofu" }
  }
}

# Route 53 publishes the result of its health checks in this region only. What it holds is the public
# host name of the console.
provider "aws" {
  alias  = "virginia"
  region = "us-east-1"
  default_tags {
    tags = { project = "atesta", env = var.environment, managed_by = "opentofu" }
  }
}

module "ses_cognito" {
  source    = "../../modules/ses"
  providers = { aws = aws.paris }
  name      = "${local.name}-cognito"
  domain    = var.mail_domain
}

module "ses_notifications" {
  source          = "../../modules/ses"
  name            = "${local.name}-notifications"
  domain          = var.mail_domain
  mail_from_label = "bounce-notifications"
}

module "cognito" {
  source                = "../../modules/cognito"
  name                  = local.name
  domain_prefix         = local.name
  callback_urls         = ["https://${var.app_host}/auth/callback"]
  logout_urls           = ["https://${var.app_host}/"]
  email_sending_account = "DEVELOPER"
  ses_source_arn        = module.ses_cognito.identity_arn
  from_email_address    = var.cognito_from
}

module "staff_cognito" {
  source                = "../../modules/staff-cognito"
  name                  = "${local.name}-staff"
  domain_prefix         = "${local.name}-staff"
  callback_urls         = ["https://${var.admin_host}/auth/callback"]
  logout_urls           = ["https://${var.admin_host}/"]
  passkeys              = var.staff_passkeys
  email_sending_account = "DEVELOPER"
  ses_source_arn        = module.ses_cognito.identity_arn
  from_email_address    = var.cognito_from
}

# One key per process, for its one call. A key taken from a server is useless anywhere else: every
# request must come from that server's address.
locals {
  send_mail = {
    Action    = ["ses:SendEmail"]
    Resource  = [module.ses_notifications.identity_arn, module.ses_notifications.configuration_set_arn]
    Condition = { StringEquals = { "ses:FromAddress" = [var.notifications_from] } }
  }
  keys = { for name, key in local.every_key : name => key if name != "watch" || local.watched }
  every_key = {
    worker = {
      servers = [var.server_addresses.jobs]
      allow   = [local.send_mail]
    }
    erasure = { # deletes the sign-in account of whoever asked for it (account-deletion spec)
      servers = [var.server_addresses.jobs]
      allow   = [local.send_mail, { Action = ["cognito-idp:AdminDeleteUser"], Resource = [module.cognito.user_pool_arn], Condition = {} }]
    }
    operator = {
      servers = [var.server_addresses.app]
      allow = [{
        Action    = ["cognito-idp:GetUserPoolMfaConfig"]
        Resource  = [module.staff_cognito.user_pool_arn]
        Condition = {}
      }]
    }
    watch = {
      servers = [var.server_addresses.app, var.server_addresses.jobs]
      allow = [
        { Action = ["sns:Publish"], Resource = aws_sns_topic.alerts[*].arn, Condition = {} },
        { Action = ["cloudwatch:PutMetricData"], Resource = ["*"], Condition = { StringEquals = { "cloudwatch:namespace" = ["Atesta/ovh"] } } },
      ]
    }
  }
}

resource "aws_iam_user" "server" {
  for_each = local.keys
  name     = "${local.name}-ovh-${each.key}"
}

resource "aws_iam_user_policy" "server" {
  for_each = local.keys
  name     = "one-call"
  user     = aws_iam_user.server[each.key].name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      [for s in each.value.allow : merge({ Effect = "Allow", Action = s.Action, Resource = s.Resource }, length(s.Condition) == 0 ? {} : { Condition = s.Condition })],
      [{
        Sid       = "OnlyFromTheServer"
        Effect    = "Deny"
        Action    = ["*"]
        Resource  = ["*"]
        Condition = { NotIpAddress = { "aws:SourceIp" = [for address in each.value.servers : "${address}/32"] } }
      }],
    )
  })
}

resource "aws_iam_access_key" "server" {
  for_each = local.keys
  user     = aws_iam_user.server[each.key].name
}

resource "aws_sns_topic" "alerts" {
  count = local.watched ? 1 : 0
  name  = "${local.name}-ovh-alerts"
}

resource "aws_sns_topic_subscription" "alerts" {
  count     = local.watched ? 1 : 0
  topic_arn = aws_sns_topic.alerts[0].arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# watch.py leaves a mark every 5 minutes. No mark in 15: the server, its network or watch.py is down.
resource "aws_cloudwatch_metric_alarm" "silent" {
  for_each            = toset(local.watched ? ["app", "jobs"] : [])
  alarm_name          = "${local.name}-ovh-${each.key}-silent"
  alarm_description   = "The server ${each.key} has said nothing for 15 minutes (docs/runbooks/deploy-ovh.md)."
  namespace           = "Atesta/ovh"
  metric_name         = "Alive"
  dimensions          = { Server = each.key }
  statistic           = "SampleCount"
  period              = 300
  evaluation_periods  = 3
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  treat_missing_data  = "breaching"
  alarm_actions       = aws_sns_topic.alerts[*].arn
  ok_actions          = aws_sns_topic.alerts[*].arn
}

# The console as a visitor reaches it: name, certificate and answer, asked from outside OVHcloud.
resource "aws_route53_health_check" "console" {
  count             = local.watched ? 1 : 0
  type              = "HTTPS"
  fqdn              = var.app_host
  port              = 443
  resource_path     = "/api/v1/status" # public, and it asks the database
  request_interval  = 30
  failure_threshold = 3
  enable_sni        = true
  regions           = ["eu-west-1", "us-east-1", "us-west-2"] # the service asks for three or more
}

resource "aws_sns_topic" "outside" {
  count    = local.watched ? 1 : 0
  provider = aws.virginia
  name     = "${local.name}-ovh-outside"
}

resource "aws_sns_topic_subscription" "outside" {
  count     = local.watched ? 1 : 0
  provider  = aws.virginia
  topic_arn = aws_sns_topic.outside[0].arn
  protocol  = "email"
  endpoint  = var.alert_email
}

resource "aws_cloudwatch_metric_alarm" "outside" {
  count               = local.watched ? 1 : 0
  provider            = aws.virginia
  alarm_name          = "${local.name}-ovh-console-unreachable"
  alarm_description   = "The console does not answer from outside OVHcloud (docs/runbooks/deploy-ovh.md)."
  namespace           = "AWS/Route53"
  metric_name         = "HealthCheckStatus"
  dimensions          = { HealthCheckId = aws_route53_health_check.console[0].id }
  statistic           = "Minimum"
  period              = 60
  evaluation_periods  = 3
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  treat_missing_data  = "breaching"
  alarm_actions       = aws_sns_topic.outside[*].arn
  ok_actions          = aws_sns_topic.outside[*].arn
}

resource "aws_budgets_budget" "monthly" {
  count        = local.watched ? 1 : 0
  name         = "${local.name}-ovh-identity"
  budget_type  = "COST"
  limit_amount = "25"
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.alert_email]
  }
}

output "environment" {
  value = var.environment
}

output "settings" {
  description = "Plain settings for the servers' files (deploy-ovh.md)."
  value = {
    ATESTA_COGNITO_REGION              = "eu-south-2"
    ATESTA_COGNITO_USER_POOL_ID        = module.cognito.user_pool_id
    ATESTA_COGNITO_APP_CLIENT_ID       = module.cognito.app_client_id
    ATESTA_COGNITO_DOMAIN              = module.cognito.domain
    ATESTA_STAFF_COGNITO_REGION        = "eu-south-2"
    ATESTA_STAFF_COGNITO_USER_POOL_ID  = module.staff_cognito.user_pool_id
    ATESTA_STAFF_COGNITO_APP_CLIENT_ID = module.staff_cognito.app_client_id
    ATESTA_STAFF_COGNITO_DOMAIN        = module.staff_cognito.domain
    ATESTA_SES_CONFIGURATION_SET       = module.ses_notifications.configuration_set
    ATESTA_MAIL_FROM                   = var.notifications_from
    ATESTA_ALERT_TOPIC                 = one(aws_sns_topic.alerts[*].arn)
  }
}

output "keys" {
  description = "One key per process, to copy into the servers' files."
  sensitive   = true
  value       = { for k, key in aws_iam_access_key.server : k => { id = key.id, secret = key.secret } }
}

output "dns_records" {
  value = distinct(concat(module.ses_cognito.dns_records, module.ses_notifications.dns_records))
}
