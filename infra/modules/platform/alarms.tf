# Alarms on what the services depend on (issue 773), to the alerts topic of main.tf.

# RDS grows the disk by itself up to max_allocated_storage; below 2 GB free it has stopped growing,
# or is not growing fast enough, and a full disk stops the database.
resource "aws_cloudwatch_metric_alarm" "database_storage" {
  alarm_name          = "${var.name}-database-storage"
  alarm_description   = "The database has less than 2 GB of free storage."
  namespace           = "AWS/RDS"
  metric_name         = "FreeStorageSpace"
  dimensions          = { DBInstanceIdentifier = var.name }
  statistic           = "Minimum"
  period              = 300
  evaluation_periods  = 3
  comparison_operator = "LessThanThreshold"
  threshold           = 2147483648
  treat_missing_data  = "missing"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

# A scan result the worker could not process ten times: its file stays unreadable until someone looks.
resource "aws_cloudwatch_metric_alarm" "file_scans_dead" {
  alarm_name          = "${var.name}-file-scans-dead"
  alarm_description   = "A file scan result is in the dead-letter queue: its file cannot be opened."
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = aws_sqs_queue.file_scans_dead.name }
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  comparison_operator = "GreaterThanThreshold"
  threshold           = 0
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}
