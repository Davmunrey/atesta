# DNS firewall (scanner-connectors spec, issue 458). Security groups do not filter Amazon DNS, so
# without this a compromised container could carry data out inside DNS queries. The first rule
# answers the names the platform uses; the final rule meets every other name.

variable "dns_firewall_action" {
  description = "What happens to a name outside the allowlist: ALERT logs it, BLOCK refuses it."
  type        = string
  default     = "ALERT"

  validation {
    condition     = contains(["ALERT", "BLOCK"], var.dns_firewall_action)
    error_message = "Use ALERT or BLOCK."
  }
}

locals {
  # Each entry's source is in the spec. dns.json holds what the scan proxy reaches: egress/build.py
  # writes it with envoy.yaml, from the connector definitions (issue 743).
  dns_platform = [
    "*.amazonaws.com",
    "*.auth.${data.aws_region.current.region}.amazoncognito.com",
    "egress.${var.name}.internal",
    "www.googleapis.com",
  ]
  dns_allowlist = distinct(concat(local.dns_platform, jsondecode(file("${path.module}/../../egress/dns.json"))))
}

resource "aws_route53_resolver_firewall_domain_list" "allow" {
  name    = "${var.name}-allow"
  domains = local.dns_allowlist
}

resource "aws_route53_resolver_firewall_domain_list" "rest" {
  name    = "${var.name}-rest"
  domains = ["*"]
}

resource "aws_route53_resolver_firewall_rule_group" "this" {
  name = var.name
}

# The provider hosts answer with CNAME chains that change without notice: trust the chain that
# starts at a listed name, instead of listing every name in it.
resource "aws_route53_resolver_firewall_rule" "allow" {
  name                               = "allow"
  action                             = "ALLOW"
  priority                           = 100
  firewall_domain_list_id            = aws_route53_resolver_firewall_domain_list.allow.id
  firewall_domain_redirection_action = "TRUST_REDIRECTION_DOMAIN"
  firewall_rule_group_id             = aws_route53_resolver_firewall_rule_group.this.id
}

resource "aws_route53_resolver_firewall_rule" "rest" {
  name                    = "rest"
  action                  = var.dns_firewall_action
  block_response          = var.dns_firewall_action == "BLOCK" ? "NODATA" : null
  priority                = 200
  firewall_domain_list_id = aws_route53_resolver_firewall_domain_list.rest.id
  firewall_rule_group_id  = aws_route53_resolver_firewall_rule_group.this.id
}

resource "aws_route53_resolver_firewall_rule_group_association" "this" {
  name                   = var.name
  firewall_rule_group_id = aws_route53_resolver_firewall_rule_group.this.id
  priority               = 101 # allowed: 100 to 9900; room is left before and after
  vpc_id                 = aws_vpc.this.id
}

# When the firewall itself does not answer: an alert-only rule must not stop DNS, so queries pass;
# a blocking rule fails closed.
resource "aws_route53_resolver_firewall_config" "this" {
  resource_id        = aws_vpc.this.id
  firewall_fail_open = var.dns_firewall_action == "BLOCK" ? "DISABLED" : "ENABLED"
}

# Query log: the names asked for, with the rule that met them. Never any content of a request.
# Resolver adds the log group's resource policy itself when the config is created.
resource "aws_cloudwatch_log_group" "dns" {
  name              = "/${var.name}/dns"
  retention_in_days = var.log_retention_days
  kms_key_id        = var.logs_key_arn
}

resource "aws_route53_resolver_query_log_config" "this" {
  name            = var.name
  destination_arn = aws_cloudwatch_log_group.dns.arn
}

resource "aws_route53_resolver_query_log_config_association" "this" {
  resolver_query_log_config_id = aws_route53_resolver_query_log_config.this.id
  resource_id                  = aws_vpc.this.id
}
