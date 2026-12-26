# Prod environment (hosted-environment spec): the same platform module as dev with prod sizes,
# in its own account and state bucket. Cognito sends email through SES in eu-west-3, the one EU
# exception in ADR-007 amendment 1. Nothing is applied until the owner decides.

terraform {
  required_version = "= 1.13.12"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.75.0"
    }
  }
  # Partial config: pass -backend-config="bucket=<state bucket>" at init.
  backend "s3" {
    key          = "prod/terraform.tfstate"
    region       = "eu-south-2"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = "eu-south-2"
  default_tags {
    tags = { project = "atesta", env = "prod", managed_by = "opentofu" }
  }
}

provider "aws" {
  alias  = "paris"
  region = "eu-west-3"
  default_tags {
    tags = { project = "atesta", env = "prod", managed_by = "opentofu" }
  }
}

# Only the check from outside (modules/uptime): Route 53 metrics exist in this region alone.
provider "aws" {
  alias  = "virginia"
  region = "us-east-1"
  default_tags {
    tags = { project = "atesta", env = "prod", managed_by = "opentofu" }
  }
}

variable "state_bucket" {
  type = string
}

variable "budget_email" {
  description = "Address for budget alerts. Set in an untracked tfvars file, never in git."
  type        = string
  sensitive   = true
}

variable "app_url" {
  description = "Public origin of the app, for example https://app.example.com (owner's domain)."
  type        = string
}

variable "cognito_mail_domain" {
  description = "Domain Cognito sends from, verified in SES eu-west-3."
  type        = string
}

variable "cognito_from" {
  description = "From address for Cognito email, for example Atesta <no-reply@example.com>."
  type        = string
}

module "ses_cognito" {
  source    = "../../modules/ses"
  providers = { aws = aws.paris }
  name      = "atesta-prod-cognito"
  domain    = var.cognito_mail_domain
}

module "cognito" {
  source                = "../../modules/cognito"
  name                  = "atesta-prod"
  domain_prefix         = "atesta-prod"
  callback_urls         = ["${var.app_url}/auth/callback"]
  logout_urls           = ["${var.app_url}/"]
  email_sending_account = "DEVELOPER"
  ses_source_arn        = module.ses_cognito.identity_arn
  from_email_address    = var.cognito_from
}

# Operator portal staff (ADR-017): its own pool, email through the same SES identity in Paris as
# the customer pool (ADR-007 amendment 1; no new exception).
variable "admin_url" {
  description = "Public origin of the operator portal, for example https://admin.example.com."
  type        = string
}

variable "staff_passkeys" {
  description = "Offer passkeys to staff; set only after the deploy runbook's passkey step."
  type        = bool
  default     = false
}

module "staff_cognito" {
  source                = "../../modules/staff-cognito"
  name                  = "atesta-prod-staff"
  domain_prefix         = "atesta-prod-staff"
  callback_urls         = ["${var.admin_url}/auth/callback"]
  logout_urls           = ["${var.admin_url}/"]
  passkeys              = var.staff_passkeys
  email_sending_account = "DEVELOPER"
  ses_source_arn        = module.ses_cognito.identity_arn
  from_email_address    = var.cognito_from
}

module "github_oidc" {
  source            = "../../modules/github-oidc"
  name              = "atesta-prod"
  repository        = "Davmunrey/grulla"
  state_bucket      = var.state_bucket
  apply_environment = "prod"
}

output "cognito_user_pool_id" {
  value = module.cognito.user_pool_id
}

output "cognito_app_client_id" {
  value = module.cognito.app_client_id
}

output "cognito_domain" {
  value = module.cognito.domain
}

output "staff_cognito" {
  value = {
    user_pool_id  = module.staff_cognito.user_pool_id
    app_client_id = module.staff_cognito.app_client_id
    domain        = module.staff_cognito.domain
  }
}

# Hosted environment (hosted-environment spec): prod sizes. Nothing is applied until the owner
# decides. images, edge and mail_domain stay null until images are pushed and the owner has a
# domain and certificates (docs/runbooks/deploy.md); until then only the base layer is planned.
variable "images" {
  type    = object({ api = string, worker = string, scan = string, egress = string, operator = string })
  default = null
}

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

variable "mail_domain" {
  type    = string
  default = null
}

variable "mail_enabled" {
  type    = bool
  default = false
}

variable "scan_organizations" {
  description = "Customers whose scan roles to create: organization id => connectors. Set in the untracked tfvars."
  type        = map(set(string))
  default     = {}
}

module "platform" {
  source                = "../../modules/platform"
  name                  = "atesta-prod"
  multi_az              = true
  backup_retention_days = 35
  nat_per_az            = false # one way out to start with: review it before the first deploy (#791, runbook 5b)
  dns_firewall_action   = "ALERT"
  api_count             = 2
  worker_count          = 1
  images                = var.images
  edge                  = var.edge
  app_environment       = var.app_environment
  mail_domain           = var.mail_domain
  mail_enabled          = var.mail_enabled
  alert_email           = var.budget_email
  scan_organizations    = var.scan_organizations
  staff_pool = {
    user_pool_id  = module.staff_cognito.user_pool_id
    user_pool_arn = module.staff_cognito.user_pool_arn
    app_client_id = module.staff_cognito.app_client_id
    domain        = module.staff_cognito.domain
  }
}

# Asks from outside that the service answers (issue 784). No customer data: ADR-007 holds.
module "uptime" {
  source      = "../../modules/uptime"
  count       = var.images == null || var.edge == null ? 0 : 1
  providers   = { aws = aws.virginia }
  name        = "atesta-prod"
  hostname    = var.edge.aliases[0]
  alert_email = var.budget_email
}

output "platform" {
  value = {
    database_endpoint = module.platform.database_endpoint
    ecr_repositories  = module.platform.ecr_repositories
    api_load_balancer = module.platform.api_load_balancer
    web               = module.platform.web
    admin_web         = module.platform.admin_web
    mail_dns_records  = module.platform.mail_dns_records
    cognito_dns       = module.ses_cognito.dns_records
  }
}

output "deploy" {
  value = module.platform.deploy
}
