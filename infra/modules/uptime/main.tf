# Asks from outside our region that the service answers (issue 784). Route 53 checkers in several
# regions call the public status route through CloudFront, the load balancer, the API and the
# database: the path a customer takes. The provider passed in must be us-east-1, the only region
# with Route 53 metrics (Route 53 developer guide, "Monitoring health checks using CloudWatch").
#
# Nothing here holds or sees customer data, which is what ADR-007 keeps in the EU: the route is
# public and names no customer, and the topic carries an alarm's name. The topic is unencrypted for
# that reason: CloudWatch cannot publish to one under the AWS managed key, and a key of our own
# would cost more than the check.

terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.75.0"
    }
  }
}

variable "name" {
  type = string
}

variable "hostname" {
  description = "The host customers open, for example app.example.com."
  type        = string
}

variable "alert_email" {
  type      = string
  sensitive = true
}

resource "aws_route53_health_check" "service" {
  type              = "HTTPS"
  fqdn              = var.hostname
  port              = 443
  resource_path     = "/api/v1/status"
  enable_sni        = true
  request_interval  = 30
  failure_threshold = 3
  tags              = { Name = "${var.name}-service" }
}

resource "aws_sns_topic" "uptime" {
  name = "${var.name}-uptime"
}

resource "aws_sns_topic_subscription" "uptime" {
  topic_arn = aws_sns_topic.uptime.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# It also tells when the service is back: whoever is up at night wants to know.
resource "aws_cloudwatch_metric_alarm" "uptime" {
  alarm_name          = "${var.name}-uptime"
  alarm_description   = "The service does not answer from outside: customers cannot use Grulla."
  namespace           = "AWS/Route53"
  metric_name         = "HealthCheckStatus"
  dimensions          = { HealthCheckId = aws_route53_health_check.service.id }
  statistic           = "Minimum"
  period              = 60
  evaluation_periods  = 2
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.uptime.arn]
  ok_actions          = [aws_sns_topic.uptime.arn]
}
