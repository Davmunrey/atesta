# Plans with an invented provider: no account, no network. `tofu test` in CI.
mock_provider "aws" {
  mock_resource "aws_sesv2_email_identity" {
    defaults = {
      arn                     = "arn:aws:ses:eu-south-2:111122223333:identity/mail.example.com"
      dkim_signing_attributes = { tokens = ["a", "b", "c"] }
    }
  }
  mock_resource "aws_sesv2_configuration_set" {
    defaults = { arn = "arn:aws:ses:eu-south-2:111122223333:configuration-set/n" }
  }
  mock_resource "aws_cognito_user_pool" {
    defaults = { arn = "arn:aws:cognito-idp:eu-south-2:111122223333:userpool/eu-south-2_x" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:eu-south-2:111122223333:alerts" }
  }
}
mock_provider "aws" {
  alias = "paris"
  mock_resource "aws_sesv2_email_identity" {
    defaults = {
      arn                     = "arn:aws:ses:eu-west-3:111122223333:identity/mail.example.com"
      dkim_signing_attributes = { tokens = ["d", "e", "f"] }
    }
  }
}
mock_provider "aws" {
  alias = "virginia"
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:us-east-1:111122223333:outside" }
  }
}

variables {
  state_passphrase   = "a-passphrase-for-tests-only-0123456789abcdef"
  app_host           = "app.example.com"
  admin_host         = "admin.example.com"
  mail_domain        = "mail.example.com"
  cognito_from       = "no-reply@mail.example.com"
  notifications_from = "notices@mail.example.com"
  alert_email        = "alerts@example.com"
  server_addresses   = { app = "203.0.113.10", jobs = "203.0.113.20" }
}

run "every_key_works_from_its_server_only" {
  assert {
    condition = alltrue([for policy in values(aws_iam_user_policy.server) : anytrue([
      for s in jsondecode(policy.policy).Statement :
      s.Effect == "Deny" && s.Action == ["*"] && alltrue([for ip in s.Condition.NotIpAddress["aws:SourceIp"] : endswith(ip, "/32")])
    ])])
    error_message = "A key must be refused from any other address."
  }
  assert {
    condition = alltrue([for policy in values(aws_iam_user_policy.server) : alltrue([
      for s in jsondecode(policy.policy).Statement :
      s.Effect == "Deny" || !anytrue([for a in s.Action : strcontains(a, "*")])
    ])])
    error_message = "A key allows named calls only."
  }
  assert {
    condition     = alltrue([for name, policy in aws_iam_user_policy.server : name == "erasure" || !strcontains(policy.policy, "AdminDeleteUser")])
    error_message = "Only the erasure task deletes a sign-in account."
  }
}

run "silence_is_an_alarm" {
  assert {
    condition     = alltrue([for alarm in values(aws_cloudwatch_metric_alarm.silent) : alarm.treat_missing_data == "breaching"])
    error_message = "A server that is off sends nothing."
  }
}

run "staging_has_people_and_keys_of_its_own_and_no_alarms" {
  variables { environment = "staging" }
  assert {
    condition     = sort(keys(aws_iam_access_key.server)) == tolist(["erasure", "operator", "worker"])
    error_message = "No key to speak for a server that is deleted every time."
  }
  assert {
    condition     = length(aws_cloudwatch_metric_alarm.silent) + length(aws_route53_health_check.console) == 0
    error_message = "Nothing that costs while nobody uses it."
  }
  assert {
    condition     = output.settings.ATESTA_ALERT_TOPIC == null
    error_message = "Staging tells nobody."
  }
}
