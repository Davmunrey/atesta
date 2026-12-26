# The customer API answered five or more 5xx in 5 minutes, or has no healthy task (issue 773). Five,
# not one as for the operator portal: a 503 while Cognito or Microsoft is unreachable is an answer
# the API gives on purpose, and one of them is no incident. The load balancer's own 5xx (a dropped
# connection, a timeout) count too: the API never sees those. They have no target group, so the
# operator service's are among them.
resource "aws_cloudwatch_metric_alarm" "api" {
  alarm_name          = "${var.name}-api"
  alarm_description   = "Five or more 5xx in 5 minutes from the customer API or its load balancer, or no API task is healthy."
  comparison_operator = "GreaterThanThreshold"
  threshold           = 0
  evaluation_periods  = 1
  treat_missing_data  = "breaching"
  alarm_actions       = [var.alert_topic_arn]
  actions_enabled     = var.awake
  metric_query {
    id          = "problem"
    expression  = "IF(FILL(errors, 0) + FILL(unanswered, 0) >= 5 OR FILL(healthy, 0) < 1, 1, 0)"
    label       = "API 5xx or no healthy task"
    return_data = true
  }
  metric_query {
    id = "errors"
    metric {
      namespace   = "AWS/ApplicationELB"
      metric_name = "HTTPCode_Target_5XX_Count"
      period      = 300
      stat        = "Sum"
      dimensions  = { TargetGroup = aws_lb_target_group.api.arn_suffix, LoadBalancer = aws_lb.api.arn_suffix }
    }
  }
  metric_query {
    id = "unanswered"
    metric {
      namespace   = "AWS/ApplicationELB"
      metric_name = "HTTPCode_ELB_5XX_Count"
      period      = 300
      stat        = "Sum"
      dimensions  = { LoadBalancer = aws_lb.api.arn_suffix }
    }
  }
  metric_query {
    id = "healthy"
    metric {
      namespace   = "AWS/ApplicationELB"
      metric_name = "HealthyHostCount"
      period      = 300
      stat        = "Minimum"
      dimensions  = { TargetGroup = aws_lb_target_group.api.arn_suffix, LoadBalancer = aws_lb.api.arn_suffix }
    }
  }
}

# NFR-07: 95% of answers under 1.5 s. Measured at the load balancer, so it leaves out the person's
# own network. With few requests one slow answer is the 95th percentile, and "ignore" keeps the
# alarm as it was then.
resource "aws_cloudwatch_metric_alarm" "api_slow" {
  alarm_name                            = "${var.name}-api-slow"
  alarm_description                     = "95% of the API's answers took longer than 1.5 s for 15 minutes."
  namespace                             = "AWS/ApplicationELB"
  metric_name                           = "TargetResponseTime"
  dimensions                            = { TargetGroup = aws_lb_target_group.api.arn_suffix, LoadBalancer = aws_lb.api.arn_suffix }
  extended_statistic                    = "p95"
  period                                = 300
  evaluation_periods                    = 3
  comparison_operator                   = "GreaterThanThreshold"
  threshold                             = 1.5
  treat_missing_data                    = "notBreaching"
  evaluate_low_sample_count_percentiles = "ignore"
  alarm_actions                         = [var.alert_topic_arn]
  actions_enabled                       = var.awake
}

locals {
  api_dimensions = ["TargetGroup", aws_lb_target_group.api.arn_suffix, "LoadBalancer", aws_lb.api.arn_suffix]
  dashboard = [
    ["Answer time of the API (s)", [
      ["AWS/ApplicationELB", "TargetResponseTime", local.api_dimensions, "p50"],
      ["AWS/ApplicationELB", "TargetResponseTime", local.api_dimensions, "p95"],
      ["AWS/ApplicationELB", "TargetResponseTime", local.api_dimensions, "p99"],
    ]],
    ["Requests and failures of the API", [
      ["AWS/ApplicationELB", "RequestCount", local.api_dimensions, "Sum"],
      ["AWS/ApplicationELB", "HTTPCode_Target_5XX_Count", local.api_dimensions, "Sum"],
      ["AWS/ApplicationELB", "HTTPCode_ELB_5XX_Count", ["LoadBalancer", aws_lb.api.arn_suffix], "Sum"],
    ]],
    ["Database CPU (%) and connections", [
      ["AWS/RDS", "CPUUtilization", ["DBInstanceIdentifier", var.name], "Average"],
      ["AWS/RDS", "DatabaseConnections", ["DBInstanceIdentifier", var.name], "Maximum"],
    ]],
    ["Free database storage (bytes)", [
      ["AWS/RDS", "FreeStorageSpace", ["DBInstanceIdentifier", var.name], "Minimum"],
    ]],
  ]
}

resource "aws_cloudwatch_dashboard" "service" {
  dashboard_name = "${var.name}-service"
  dashboard_body = jsonencode({
    widgets = [for n, widget in local.dashboard : {
      type   = "metric"
      x      = n % 2 * 12
      y      = floor(n / 2) * 6
      width  = 12
      height = 6
      properties = {
        title   = widget[0]
        region  = local.region
        view    = "timeSeries"
        period  = 300
        metrics = [for m in widget[1] : concat([m[0], m[1]], m[2], [{ stat = m[3], label = "${m[1]} ${m[3]}" }])]
      }
    }]
  })
}

# A console page that broke in a customer's browser (issue 772; atesta_api, identity/page_faults.py).
resource "aws_cloudwatch_log_metric_filter" "page_faults" {
  name           = "${var.name}-PageFaults"
  log_group_name = aws_cloudwatch_log_group.this["api"].name
  pattern        = "{ $.event = \"page.fault\" }"
  metric_transformation {
    name      = "PageFaults"
    namespace = "Atesta/${var.name}"
    value     = "1"
    unit      = "Count"
  }
}

resource "aws_cloudwatch_metric_alarm" "page_faults" {
  alarm_name          = "${var.name}-page-faults"
  alarm_description   = "A page of the console broke in a customer's browser."
  namespace           = "Atesta/${var.name}"
  metric_name         = "PageFaults"
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 1
  comparison_operator = "GreaterThanThreshold"
  threshold           = 0
  treat_missing_data  = "notBreaching"
  alarm_actions       = [var.alert_topic_arn]
  actions_enabled     = var.awake
  depends_on          = [aws_cloudwatch_log_metric_filter.page_faults]
}
