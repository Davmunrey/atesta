"""Static checks of the OpenTofu code (infra-dev spec): no AWS credentials needed.

Each assertion pins a setting the identity spec requires; several cannot change after the pool
exists (username attributes, case sensitivity), so a drift must fail before any apply.
"""

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import hcl2
import pytest
import yaml
from atesta_api.main import create_app

INFRA = Path(__file__).resolve().parents[1]


def _clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            _clean(k): _clean(v)
            for k, v in value.items()
            if k not in ("__is_block__", "__comments__")
        }
    if isinstance(value, list):
        return [_clean(v) for v in value]
    if isinstance(value, str) and len(value) >= 2 and value[0] == value[-1] == '"':
        return value[1:-1]
    return value


def load(path: str) -> dict[str, Any]:
    with (INFRA / path).open() as handle:
        parsed: dict[str, Any] = _clean(hcl2.load(handle))
    return parsed


def resources(path: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for block in load(path).get("resource", []):
        for kind, named in block.items():
            for name, body in named.items():
                out[f"{kind}.{name}"] = body
    return out


COGNITO = resources("modules/cognito/main.tf")
POOL = COGNITO["aws_cognito_user_pool.this"]
CLIENT = COGNITO["aws_cognito_user_pool_client.web"]


def test_pool_enforces_mfa_and_immutable_username_settings() -> None:
    assert (POOL["user_pool_tier"], POOL["deletion_protection"], POOL["mfa_configuration"]) == (
        "ESSENTIALS",
        "ACTIVE",
        "ON",
    )
    assert POOL["software_token_mfa_configuration"] == [{"enabled": True}]
    assert "sms_configuration" not in POOL and "sms_authentication_message" not in POOL
    assert POOL["username_attributes"] == ["email"]
    assert POOL["username_configuration"] == [{"case_sensitive": False}]
    assert POOL["auto_verified_attributes"] == ["email"]
    assert POOL["user_attribute_update_settings"] == [
        {"attributes_require_verification_before_update": ["email"]}
    ]


def test_pool_recovery_password_and_email_schema() -> None:
    mechanisms = POOL["account_recovery_setting"][0]["recovery_mechanism"]
    assert [m["name"] for m in mechanisms] == ["verified_email"]
    assert POOL["password_policy"][0]["minimum_length"] == 12
    assert POOL["admin_create_user_config"] == [{"allow_admin_create_user_only": False}]
    email = next(s for s in POOL["schema"] if s["name"] == "email")
    assert email["required"] is True  # every client may write a required attribute at sign-up


def test_managed_login_v2_with_branding() -> None:
    assert COGNITO["aws_cognito_user_pool_domain.this"]["managed_login_version"] == 2
    for branding in (
        COGNITO["aws_cognito_managed_login_branding.web"],
        STAFF["aws_cognito_managed_login_branding.operator"],
    ):
        # Grulla's look in both pools (#666). Cognito refuses its own values next to settings.
        assert "use_cognito_provided_values" not in branding
        assert "branding/managed-login.json" in branding["settings"]
        assets = {(a["category"], a["color_mode"]): a["bytes"] for a in branding["asset"]}
        assert set(assets) == {
            ("FORM_LOGO", "LIGHT"),
            ("FORM_LOGO", "DARK"),
            ("FAVICON_SVG", "DYNAMIC"),
        }
        for source in assets.values():
            name = re.search(r"branding/([\w.-]+)", source)
            assert name and (INFRA / "branding" / name[1]).is_file(), source


def _colours(node: Any, mode: str = "") -> list[tuple[str, str]]:
    if isinstance(node, dict):
        return [c for k, v in node.items() for c in _colours(v, k if k.endswith("Mode") else mode)]
    return [(mode, node)] if isinstance(node, str) and re.fullmatch(r"[0-9a-f]{8}", node) else []


def _contrast(one: str, other: str) -> float:
    def luminance(colour: str) -> float:
        parts = [int(colour[i : i + 2], 16) / 255 for i in (0, 2, 4)]
        linear = [p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    high, low = sorted((luminance(one), luminance(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_the_sign_in_page_uses_the_design_tokens_and_reads_in_both_modes() -> None:
    settings = json.loads((INFRA / "branding/managed-login.json").read_text())
    css = (INFRA.parent / "packages/ui/src/styles/tokens.css").read_text()
    light, dark = css.split("prefers-color-scheme: dark", 1)
    dark = dark.split("}", 1)[0]
    tokens = {
        mode: set(re.findall(r"--color-[\w-]+: #([0-9a-f]{6});", part))
        for mode, part in (("lightMode", light), ("darkMode", dark))
    }
    colours = _colours(settings)
    assert len(colours) > 60
    for mode, colour in colours:
        assert colour.endswith("ff") and colour[:6] in tokens[mode], (mode, colour)
    parts, classes = settings["components"], settings["componentClasses"]
    for mode in tokens:
        ground = parts["form"][mode]["backgroundColor"]
        text = [*parts["pageText"][mode].values(), classes["inputLabel"][mode]["textColor"]]
        text += [state["textColor"] for state in classes["link"][mode].values()]
        pairs = [(colour, ground) for colour in text]
        for button in ("primaryButton", "secondaryButton"):
            pairs += [(s["textColor"], s["backgroundColor"]) for s in parts[button][mode].values()]
        assert min(_contrast(*pair) for pair in pairs) >= 4.5, mode


def test_app_client_is_public_pkce_without_admin_scope() -> None:
    assert CLIENT["generate_secret"] is False
    assert CLIENT["allowed_oauth_flows"] == ["code"]
    assert CLIENT["allowed_oauth_scopes"] == ["openid", "email"]
    assert CLIENT["explicit_auth_flows"] == ["ALLOW_REFRESH_TOKEN_AUTH"]
    assert CLIENT["write_attributes"] and "email" not in CLIENT["write_attributes"]
    assert (CLIENT["access_token_validity"], CLIENT["id_token_validity"]) == (30, 30)
    assert CLIENT["refresh_token_validity"] == 12
    assert CLIENT["token_validity_units"] == [
        {"access_token": "minutes", "id_token": "minutes", "refresh_token": "hours"}
    ]


def test_email_template_has_one_code_placeholder() -> None:
    text = json.loads((INFRA / "i18n/cognito.en.json").read_text())
    assert text["verification_message"].count("{####}") == 1
    template = POOL["verification_message_template"][0]
    assert template["email_message"] == "${local.text.verification_message}"


def test_dev_state_and_versions_are_pinned() -> None:
    dev = load("envs/dev/main.tf")["terraform"][0]
    backend = dev["backend"][0]["s3"]
    assert (backend["use_lockfile"], backend["encrypt"], backend["region"]) == (
        True,
        True,
        "eu-south-2",
    )
    assert dev["required_version"] == f"= {(INFRA / '.opentofu-version').read_text().strip()}"
    assert dev["required_providers"][0]["aws"]["version"] == "= 6.75.0"


def test_github_roles_are_scoped_to_pull_requests_and_the_protected_environment() -> None:
    oidc = load("modules/github-oidc/main.tf")
    trust = next(
        d
        for d in oidc["data"]
        if "aws_iam_policy_document" in d and "trust" in d["aws_iam_policy_document"]
    )
    subjects = trust["aws_iam_policy_document"]["trust"]["for_each"]
    assert subjects == {
        "plan": "repo:${var.repository}:pull_request",
        "apply": "repo:${var.repository}:environment:${var.apply_environment}",
    }
    condition = trust["aws_iam_policy_document"]["trust"]["statement"][0]["condition"]
    assert {c["test"] for c in condition} == {"StringEquals"}  # no wildcard subjects


# Hosted environment (hosted-environment spec): security settings of the base modules.

KMS = resources("modules/kms/main.tf")
EVIDENCE = resources("modules/s3-evidence/main.tf")
NETWORK = resources("modules/network/main.tf")


def test_every_key_rotates_and_waits_before_deletion() -> None:
    keys = {name: body for name, body in KMS.items() if name.startswith("aws_kms_key.")}
    assert set(keys) == {
        "aws_kms_key.database",
        "aws_kms_key.evidence",
        "aws_kms_key.secrets",
        "aws_kms_key.logs",
        "aws_kms_key.queues",
    }
    for name, key in keys.items():
        assert key["enable_key_rotation"] is True, name
        assert key["deletion_window_in_days"] == 30, name


def test_the_evidence_bucket_is_private_encrypted_versioned_and_tls_only() -> None:
    block = EVIDENCE["aws_s3_bucket_public_access_block.this"]
    assert all(
        block[k] is True
        for k in (
            "block_public_acls",
            "block_public_policy",
            "ignore_public_acls",
            "restrict_public_buckets",
        )
    )
    assert (
        EVIDENCE["aws_s3_bucket_versioning.this"]["versioning_configuration"][0]["status"]
        == "Enabled"
    )
    sse = EVIDENCE["aws_s3_bucket_server_side_encryption_configuration.this"]["rule"][0]
    assert sse["apply_server_side_encryption_by_default"][0]["sse_algorithm"] == "aws:kms"
    assert (
        EVIDENCE["aws_s3_bucket_ownership_controls.this"]["rule"][0]["object_ownership"]
        == "BucketOwnerEnforced"
    )
    policy = load("modules/s3-evidence/main.tf")["data"]
    document = next(
        b["aws_iam_policy_document"]["bucket"] for b in policy if "aws_iam_policy_document" in b
    )
    statement = next(s for s in document["statement"] if s.get("sid") == "DenyInsecureTransport")
    assert (
        statement["effect"] == "Deny"
        and statement["condition"][0]["variable"] == "aws:SecureTransport"
    )


def test_the_evidence_bucket_locks_every_version_for_a_year_in_governance_mode() -> None:
    """#263, owner 2026-11-23: Object Lock in governance mode, 365 days by default."""
    assert EVIDENCE["aws_s3_bucket.this"]["object_lock_enabled"] is True
    lock = EVIDENCE["aws_s3_bucket_object_lock_configuration.this"]
    retention = lock["rule"][0]["default_retention"][0]
    assert (retention["mode"], retention["days"]) == ("GOVERNANCE", 365)
    assert "${aws_s3_bucket_versioning.this}" in lock.get("depends_on", [])


def test_only_the_erasure_task_may_bypass_the_evidence_lock() -> None:
    """An explicit deny in the bucket policy beats any allow, the deploy role's s3:* included.

    The erasure task alone is left out: it deletes a closed organization's files (owner,
    2026-12-25, #690; hosted-environment spec, Evidence bucket).
    """
    data = load("modules/s3-evidence/main.tf")["data"]
    document = next(
        b["aws_iam_policy_document"]["bucket"] for b in data if "aws_iam_policy_document" in b
    )
    deny = next(s for s in document["statement"] if s.get("sid") == "DenyGovernanceBypass")
    assert deny["effect"] == "Deny"
    assert deny["actions"] == ["s3:BypassGovernanceRetention"]
    assert deny["principals"][0] == {"type": "*", "identifiers": ["*"]}
    assert deny["condition"] == [
        {
            "test": "ArnNotEquals",
            "variable": "aws:PrincipalArn",
            "values": ["${local.erasure_role}"],
        }
    ]
    locals_ = next(b for b in load("modules/s3-evidence/main.tf")["locals"] if "erasure_role" in b)
    assert locals_["erasure_role"].endswith(":role/${var.name}-erasure")
    policy = EVIDENCE["aws_s3_bucket_policy.this"]
    assert policy["policy"] == "${data.aws_iam_policy_document.bucket.json}"


def test_private_subnets_take_no_public_addresses_and_flow_logs_are_on() -> None:
    for kind in ("public", "private"):
        assert NETWORK[f"aws_subnet.{kind}"]["map_public_ip_on_launch"] is False
    table = NETWORK["aws_route_table.private"]
    assert "route" not in table  # only the one below, through NAT
    private_routes = table["dynamic"][0]["route"]["content"][0]
    assert "nat_gateway_id" in private_routes and "gateway_id" not in private_routes
    assert NETWORK["aws_flow_log.this"]["traffic_type"] == "ALL"
    assert "kms_key_id" in NETWORK["aws_cloudwatch_log_group.flow"]


RDS = resources("modules/rds/main.tf")
RDS_VARS = {k: v for b in load("modules/rds/main.tf")["variable"] for k, v in b.items()}


def test_the_database_is_postgres_18_encrypted_private_and_protected() -> None:
    db = RDS["aws_db_instance.this"]
    assert (db["engine"], db["engine_version"]) == ("postgres", "18")
    assert db["storage_encrypted"] is True and db["kms_key_id"] == "${var.kms_key_arn}"
    assert db["publicly_accessible"] is False
    assert db["deletion_protection"] is True and db["skip_final_snapshot"] is False
    assert db["manage_master_user_password"] is True  # master secret lives in Secrets Manager
    assert db["master_user_secret_kms_key_id"] == "${var.kms_key_arn}"
    assert "password" not in db
    assert db["iam_database_authentication_enabled"] is False
    assert db["multi_az"] == "${var.multi_az}"
    assert db["backup_retention_period"] == "${var.backup_retention_days}"
    assert db["copy_tags_to_snapshot"] is True and db["auto_minor_version_upgrade"] is True


def test_backups_are_14_days_in_dev_and_at_most_35() -> None:
    retention = RDS_VARS["backup_retention_days"]
    assert retention["default"] == 14
    rule = retention["validation"][0]["condition"]
    assert "var.backup_retention_days >= 14" in rule and "var.backup_retention_days <= 35" in rule


def test_the_database_requires_tls_and_logs_without_statements() -> None:
    params = {p["name"]: p["value"] for p in RDS["aws_db_parameter_group.this"]["parameter"]}
    assert params["rds.force_ssl"] == "1"
    assert params["log_statement"] == "none"  # statements may carry customer data (rule 2)
    assert params["log_min_duration_statement"] == "-1"
    # PostgreSQL 18 made log_connections a list; RDS documents this list as the old "1" (#299).
    assert params["log_connections"] == "receipt,authentication,authorization"
    assert RDS["aws_cloudwatch_log_group.postgres"]["kms_key_id"] == "${var.logs_key_arn}"
    assert "retention_in_days" in RDS["aws_cloudwatch_log_group.postgres"]


def test_rds_ci_and_compose_run_the_same_postgres_major() -> None:
    """Engine major, parameter group family and the CI/compose image move together (#299)."""
    db = RDS["aws_db_instance.this"]
    group = RDS["aws_db_parameter_group.this"]
    compose = yaml.safe_load((INFRA.parent / "compose.yaml").read_text())
    image = compose["services"]["postgres"]["image"]
    tag = image.split("@", 1)[0].split(":", 1)[1]
    assert image.startswith("postgres:") and "@sha256:" in image
    assert db["engine_version"] == tag.split(".")[0] == "18"
    assert group["family"] == f"postgres{db['engine_version']}"
    assert group["name"] == f"${{var.name}}-pg{db['engine_version']}"


def test_only_the_application_security_group_reaches_the_database() -> None:
    rule = RDS["aws_vpc_security_group_ingress_rule.from_app"]
    assert (rule["from_port"], rule["to_port"], rule["ip_protocol"]) == (5432, 5432, "tcp")
    assert "cidr_ipv4" not in rule and "referenced_security_group_id" in rule
    ingress = [k for k in RDS if k.startswith("aws_vpc_security_group_ingress_rule.")]
    assert ingress == ["aws_vpc_security_group_ingress_rule.from_app"]
    assert RDS["aws_db_subnet_group.this"]["subnet_ids"] == "${var.private_subnet_ids}"


def test_role_connection_secrets_are_encrypted_and_hold_no_value_in_code() -> None:
    secrets = {k: v for k, v in RDS.items() if k.startswith("aws_secretsmanager_secret.")}
    assert set(secrets) == {
        "aws_secretsmanager_secret.app_url",
        "aws_secretsmanager_secret.migration_url",
        "aws_secretsmanager_secret.operator_url",  # ADR-017: the operator service's own login
    }
    for name, secret in secrets.items():
        assert secret["kms_key_id"] == "${var.secrets_key_arn}", name
    assert not [k for k in RDS if k.startswith("aws_secretsmanager_secret_version.")]


SES = resources("modules/ses/main.tf")


def test_ses_identity_signs_with_dkim_and_uses_its_own_mail_from() -> None:
    identity = SES["aws_sesv2_email_identity.this"]
    assert identity["dkim_signing_attributes"] == [{"next_signing_key_length": "RSA_2048_BIT"}]
    assert (
        identity["configuration_set_name"]
        == "${aws_sesv2_configuration_set.this.configuration_set_name}"
    )
    mail_from = SES["aws_sesv2_email_identity_mail_from_attributes.this"]
    assert mail_from["behavior_on_mx_failure"] == "REJECT_MESSAGE"


def test_ses_requires_tls_and_suppresses_bounces_and_complaints() -> None:
    config = SES["aws_sesv2_configuration_set.this"]
    assert config["delivery_options"] == [{"tls_policy": "REQUIRE"}]
    assert sorted(config["suppression_options"][0]["suppressed_reasons"]) == [
        "BOUNCE",
        "COMPLAINT",
    ]
    assert config["reputation_options"] == [{"reputation_metrics_enabled": True}]


ECS_FILE = load("modules/ecs/main.tf")
ECS = resources("modules/ecs/main.tf")
CONTAINERS = ECS_FILE["locals"][0]["containers"]
ECS_VARS = {k: v for b in ECS_FILE["variable"] for k, v in b.items()}
ECS_POLICIES = {
    name: body
    for block in ECS_FILE["data"]
    for kind, named in block.items()
    if kind == "aws_iam_policy_document"
    for name, body in named.items()
}


def test_every_container_is_locked_down_and_logs_to_its_own_group() -> None:
    locked = ECS_FILE["locals"][0]["locked"]
    assert locked["readonlyRootFilesystem"] is True and locked["privileged"] is False
    assert locked["user"] == "10001"
    assert locked["linuxParameters"]["capabilities"]["drop"] == ["ALL"]
    assert set(CONTAINERS) == {
        "api",
        "worker",
        "migrate",
        "erasure",
        "bootstrap",
        "scan",
        "egress",
        "operator",
    }
    for name, container in CONTAINERS.items():
        assert container.startswith("${merge(local.locked, {"), name
        assert 'logDriver = "awslogs"' in container, name
        group = "migrate" if name == "bootstrap" else name  # one-off tasks share a group
        assert f'aws_cloudwatch_log_group.this["{group}"].name' in container, name


def test_secrets_come_only_from_secrets_manager_never_from_plain_environment() -> None:
    for name in ("api", "worker", "migrate", "bootstrap"):
        assert f"secrets = [for k, arn in var.secrets.{name} :" in CONTAINERS[name], name
    assert (
        "secrets" not in CONTAINERS["scan"]
    )  # the wrapper reads its credential with the task role
    rule = ECS_VARS["environment"]["validation"][0]["condition"]
    assert "DATABASE_URL|_KEY|SECRET|PASSWORD|TOKEN" in rule
    exec_policy = ECS_POLICIES["execution"]["statement"]
    read = next(s for s in exec_policy if "secretsmanager:GetSecretValue" in s["actions"])
    assert read["resources"] == "${local.secret_arns}"  # listed ARNs only, JSON-key suffix removed


def test_images_are_pinned_by_digest_and_registries_are_immutable() -> None:
    rule = ECS_VARS["images"]["validation"][0]["condition"]
    assert "@sha256:[0-9a-f]{64}$" in rule
    repos = resources("modules/ecr/main.tf")["aws_ecr_repository.this"]
    assert repos["for_each"] == '${toset(["api", "worker", "scan", "egress", "operator"])}'
    assert repos["image_tag_mutability"] == "IMMUTABLE"
    assert repos["image_scanning_configuration"] == [{"scan_on_push": True}]
    assert repos["encryption_configuration"][0]["encryption_type"] == "KMS"


def test_services_run_on_fargate_in_private_subnets_and_roll_back() -> None:
    for name in ("worker",):
        service = ECS[f"aws_ecs_service.{name}"]
        assert service["launch_type"] == "FARGATE", name
        network = service["network_configuration"][0]
        assert network["assign_public_ip"] is False, name
        assert network["subnets"] == "${var.private_subnet_ids}", name
        breaker = service["deployment_circuit_breaker"][0]
        assert breaker == {"enable": True, "rollback": True}, name
    task = ECS["aws_ecs_task_definition.this"]
    assert task["network_mode"] == "awsvpc" and task["requires_compatibilities"] == ["FARGATE"]


def test_one_scan_task_definition_with_no_baked_role_and_no_way_out_but_the_proxy() -> None:
    """Issue 454: the proxy, the VPC endpoints and S3's gateway; never 0.0.0.0/0."""
    scan = ECS["aws_ecs_task_definition.scan"]
    assert "task_role_arn" not in scan  # ADR-004: the worker passes the per-org role per run
    assert (scan["cpu"], scan["memory"]) == ("2048", "4096")  # scanner-connectors D13
    rules = {
        k.removeprefix("aws_vpc_security_group_egress_rule."): v
        for k, v in ECS.items()
        if k.startswith("aws_vpc_security_group_egress_rule.scan")
    }
    assert set(rules) == {"scan_proxy", "scan_endpoints", "scan_s3"}
    assert all(r["security_group_id"] == "${aws_security_group.scan.id}" for r in rules.values())
    assert not [r for r in rules.values() if "cidr_ipv4" in r or "cidr_ipv6" in r]
    proxy, endpoints, s3 = rules["scan_proxy"], rules["scan_endpoints"], rules["scan_s3"]
    assert proxy["referenced_security_group_id"] == "${aws_security_group.egress.id}"
    assert (proxy["from_port"], proxy["to_port"]) == (3128, 3128)
    assert endpoints["referenced_security_group_id"] == "${var.endpoints_security_group_id}"
    assert s3["prefix_list_id"] == "${var.s3_prefix_list_id}"
    for rule in (endpoints, s3):
        assert (rule["from_port"], rule["to_port"]) == (443, 443)
    assert not [k for k in ECS if k.startswith("aws_vpc_security_group_ingress_rule.scan")]


def test_the_worker_may_only_start_scans_with_bounded_roles() -> None:
    statements = {s["sid"]: s for s in ECS_POLICIES["worker"]["statement"]}
    assert statements["RunScans"]["actions"] == ["ecs:RunTask"]
    assert statements["RunScans"]["resources"] == ["${local.scan_family_arn}:*"]
    passable = statements["PassScanRoles"]["resources"]
    assert "${aws_iam_role.scan_execution.arn}" in passable
    assert "arn:aws:iam::${local.account}:role/atesta-scan/${var.name}/*" in passable
    boundary = ECS_POLICIES["scan_boundary"]["statement"]
    assert all("*" not in s["actions"] for s in boundary)
    assert all(s["resources"] != ["*"] for s in boundary)


def test_every_log_group_is_encrypted_and_expires() -> None:
    group = ECS["aws_cloudwatch_log_group.this"]
    assert group["kms_key_id"] == "${var.logs_key_arn}"
    assert group["retention_in_days"] == "${var.log_retention_days}"


EDGE = resources("modules/ecs/api.tf")
WEB_FILE = load("modules/web/main.tf")
WEB = resources("modules/web/main.tf")
WEB_VARS = {k: v for b in WEB_FILE["variable"] for k, v in b.items()}


def test_the_api_service_runs_privately_behind_its_load_balancer() -> None:
    service = EDGE["aws_ecs_service.api"]
    assert service["launch_type"] == "FARGATE"
    network = service["network_configuration"][0]
    assert network["assign_public_ip"] is False
    assert network["subnets"] == "${var.private_subnet_ids}"
    assert service["deployment_circuit_breaker"][0] == {"enable": True, "rollback": True}
    assert service["load_balancer"][0]["container_port"] == 8000
    assert EDGE["aws_lb_target_group.api"]["health_check"][0]["path"] == "/health"


def test_the_load_balancer_takes_only_cloudfront_over_tls_1_3() -> None:
    alb = EDGE["aws_lb.api"]
    assert alb["drop_invalid_header_fields"] is True
    assert alb["access_logs"] == [{"bucket": "${aws_s3_bucket.alb_logs.id}", "enabled": True}]
    sse = EDGE["aws_s3_bucket_server_side_encryption_configuration.alb_logs"]["rule"][0]
    assert sse["apply_server_side_encryption_by_default"][0]["sse_algorithm"] == "AES256"
    listeners = [k for k in EDGE if k.startswith("aws_lb_listener.")]
    assert listeners == ["aws_lb_listener.https"]
    assert (
        EDGE["aws_lb_listener.https"]["ssl_policy"] == "ELBSecurityPolicy-TLS13-1-2-Res-PQ-2025-09"
    )
    ingress = {
        k: v for k, v in EDGE.items() if k.startswith("aws_vpc_security_group_ingress_rule.")
    }
    alb_in = ingress["aws_vpc_security_group_ingress_rule.alb_from_cloudfront"]
    assert alb_in["prefix_list_id"] == "${data.aws_ec2_managed_prefix_list.cloudfront.id}"
    assert all("cidr_ipv4" not in rule for rule in ingress.values())


def test_the_site_bucket_is_private_and_read_only_through_this_distribution() -> None:
    block = WEB["aws_s3_bucket_public_access_block.site"]
    assert all(block[k] is True for k in ("block_public_acls", "block_public_policy"))
    assert all(block[k] is True for k in ("ignore_public_acls", "restrict_public_buckets"))
    oac = WEB["aws_cloudfront_origin_access_control.site"]
    assert (oac["signing_behavior"], oac["signing_protocol"]) == ("always", "sigv4")
    policy = next(
        b["aws_iam_policy_document"]["site"]
        for b in WEB_FILE["data"]
        if "aws_iam_policy_document" in b
    )
    read = next(s for s in policy["statement"] if s["sid"] == "CloudFrontReads")
    assert read["actions"] == ["s3:GetObject"]
    assert read["condition"][0]["values"] == ["${aws_cloudfront_distribution.this.arn}"]


def test_security_headers_follow_the_web_shell_spec() -> None:
    for name, referrer in (("default", "same-origin"), ("no_referrer", "no-referrer")):
        headers = WEB[f"aws_cloudfront_response_headers_policy.{name}"]["security_headers_config"][
            0
        ]
        csp = headers["content_security_policy"][0]
        assert csp["content_security_policy"] == "${var.content_security_policy}", name
        hsts = headers["strict_transport_security"][0]
        assert hsts["access_control_max_age_sec"] >= 31536000 and hsts["include_subdomains"] is True
        assert headers["content_type_options"][0]["override"] is True, name
        assert headers["frame_options"][0]["frame_option"] == "DENY", name
        assert headers["referrer_policy"][0]["referrer_policy"] == referrer, name
    limit = WEB_VARS["content_security_policy"]["validation"][0]["condition"]
    assert "length(var.content_security_policy) <= 1783" in limit  # scripts/csp.ts limit


def test_the_distribution_routes_api_and_private_pages_and_forces_https() -> None:
    dist = WEB["aws_cloudfront_distribution.this"]
    default = dist["default_cache_behavior"][0]
    assert default["viewer_protocol_policy"] == "redirect-to-https"
    behaviors = {b["path_pattern"]: b for b in dist["ordered_cache_behavior"]}
    assert set(behaviors) == {"/api/*", "/auth/*"}  # before the token paths: they come first
    assert "custom_error_response" not in dist  # would rewrite the API's own error responses
    for path in ("/api/*", "/auth/*"):
        assert behaviors[path]["target_origin_id"] == "api", path
        assert behaviors[path]["viewer_protocol_policy"] == "https-only", path
        assert behaviors[path]["cache_policy_id"] == (
            "${data.aws_cloudfront_cache_policy.disabled.id}"
        ), path
    private = dist["dynamic"][0]["ordered_cache_behavior"]
    assert private["for_each"] == "${var.no_referrer_paths}"  # tokens in the URL
    policy = private["content"][0]["response_headers_policy_id"]
    assert policy == "${aws_cloudfront_response_headers_policy.no_referrer.id}"
    platform = {k: v for m in load("modules/platform/main.tf")["module"] for k, v in m.items()}
    console = platform["web"]
    assert console["no_referrer_paths"] == [
        "/invite*",
        "/training*",
        "/report*",
        "/unsubscribe*",
        "/supplier-questionnaire*",
        "/evidence*",
    ]
    assert "origin_header_name" not in console  # the console never reaches the operator
    assert dist["viewer_certificate"][0]["minimum_protocol_version"] == "TLSv1.2_2021"
    assert dist["viewer_certificate"][0]["ssl_support_method"] == "sni-only"
    api = next(o for o in dist["origin"] if o["origin_id"] == "api")
    origin = api["custom_origin_config"][0]
    assert origin["origin_protocol_policy"] == "https-only"
    assert origin["origin_ssl_protocols"] == ["TLSv1.2"]


def _modules(env: str) -> dict[str, Any]:
    return {k: v for m in load(f"envs/{env}/main.tf")["module"] for k, v in m.items()}


def test_prod_uses_the_same_platform_as_dev_with_prod_sizes() -> None:
    dev, prod = _modules("dev")["platform"], _modules("prod")["platform"]
    assert dev["source"] == prod["source"] == "../../modules/platform"
    assert (dev["multi_az"], dev["backup_retention_days"], dev["nat_per_az"]) == (False, 14, False)
    assert (prod["multi_az"], prod["backup_retention_days"], prod["nat_per_az"]) == (
        True,
        35,
        False,
    )
    assert prod["api_count"] >= 2
    platform = {k: v for m in load("modules/platform/main.tf")["module"] for k, v in m.items()}
    assert platform["database"]["kms_key_arn"] == "${module.kms.database_key_arn}"
    assert platform["ses_notifications"]["count"] == "${var.mail_domain == null ? 0 : 1}"
    assert "providers" not in platform["ses_notifications"]  # eu-south-2


def test_prod_has_its_own_state_and_apply_environment() -> None:
    prod = load("envs/prod/main.tf")
    assert prod["terraform"][0]["backend"][0]["s3"]["key"] == "prod/terraform.tfstate"
    assert _modules("prod")["github_oidc"]["apply_environment"] == "prod"


def test_cognito_email_in_prod_uses_ses_in_paris_and_nothing_else_leaves_spain() -> None:
    prod = load("envs/prod/main.tf")
    aliases = {
        p["aws"]["alias"]: p["aws"]["region"] for p in prod["provider"] if "alias" in p["aws"]
    }
    # Paris is ADR-007 amendment 1's only exception for customer data. Virginia has none: only the
    # check from outside, whose contents test_only_the_check_from_outside_... lists.
    assert aliases == {"paris": "eu-west-3", "virginia": "us-east-1"}
    modules = _modules("prod")
    assert modules["ses_cognito"]["providers"] == {"aws": "${aws.paris}"}
    assert modules["uptime"]["providers"] == {"aws": "${aws.virginia}"}
    assert [k for k, v in modules.items() if "providers" in v] == ["ses_cognito", "uptime"]
    assert modules["cognito"]["email_sending_account"] == "DEVELOPER"
    assert modules["cognito"]["ses_source_arn"] == "${module.ses_cognito.identity_arn}"


def test_the_apply_role_manages_only_what_the_platform_uses() -> None:
    oidc = load("modules/github-oidc/main.tf")
    apply = next(
        d["aws_iam_policy_document"]["apply"]
        for d in oidc["data"]
        if "apply" in d.get("aws_iam_policy_document", {})
    )
    actions = [a for s in apply["statement"] for a in s["actions"]]
    assert "*" not in actions and "*:*" not in actions
    iam = next(s for s in apply["statement"] if s.get("sid") == "OwnIam")
    assert all(
        ":role/${var.name}-" in r
        or "atesta-scan" in r
        or "policy/${var.name}-" in r
        or "oidc-provider" in r
        for r in iam["resources"]
    )
    roles = resources("modules/github-oidc/main.tf")["aws_iam_role.github"]
    assert roles["name"] == "${var.name}-${each.key}"
    assert _modules("prod")["github_oidc"]["name"] == "atesta-prod"


def test_the_bootstrap_task_gets_the_master_password_only_as_a_secret() -> None:
    platform = {k: v for m in load("modules/platform/main.tf")["module"] for k, v in m.items()}
    bootstrap = platform["ecs"]["secrets"]["bootstrap"]
    assert bootstrap["ATESTA_MASTER_PASSWORD"] == "${module.database.master_secret_arn}:password::"
    assert platform["ecs"]["decrypt_key_arns"] == ["${module.kms.database_key_arn}"]
    assert "db_bootstrap" in CONTAINERS["bootstrap"]


def _alerts(env: str) -> tuple[str, list[str]]:
    budget = resources(f"envs/{env}/budgets.tf")["aws_budgets_budget.monthly"]
    thresholds = budget["dynamic"][0]["notification"]["for_each"]
    return budget["limit_amount"], thresholds


def test_budget_alerts_are_150_250_400_in_dev_and_250_350_450_in_prod() -> None:
    assert _alerts("dev") == ("400", '${toset(["150", "250", "400"])}')
    assert _alerts("prod") == ("450", '${toset(["250", "350", "450"])}')


# --- evidence file uploads (evidence-file-uploads spec, #222) -------------------------------


def test_the_api_may_only_put_uploaded_evidence_and_read_it_once_scanned_clean() -> None:
    """evidence-malware-scanning spec: the read is bound to GuardDuty's tag on that version."""
    statements = {s["sid"]: s for s in ECS_POLICIES["api"]["statement"]}
    assert set(statements) == {
        "EvidenceUploads",
        "EvidenceReadsWhenClean",
        "EvidenceKey",
        "WriteConnectorKeys",
        "EncryptConnectorKeys",
    }
    uploads, reads = statements["EvidenceUploads"], statements["EvidenceReadsWhenClean"]
    assert uploads["actions"] == ["s3:PutObject"]  # no delete, no list, no tagging
    assert reads["actions"] == ["s3:GetObject", "s3:GetObjectVersion"]
    for statement in (uploads, reads):  # not scan outputs
        assert statement["resources"] == ["${var.evidence_bucket_arn}/*/evidence/*"]
    assert "condition" not in uploads
    assert reads["condition"] == [
        {
            "test": "StringEquals",
            "variable": "s3:ExistingObjectTag/GuardDutyMalwareScanStatus",
            "values": ["NO_THREATS_FOUND"],
        }
    ]
    key = statements["EvidenceKey"]
    assert key["actions"] == ["kms:Decrypt", "kms:GenerateDataKey"]
    assert key["resources"] == ["${var.evidence_key_arn}"]
    attached = ECS["aws_iam_role_policy.api"]
    assert attached["role"] == "${aws_iam_role.api.id}"
    assert attached["policy"] == "${data.aws_iam_policy_document.api.json}"


def test_the_api_writes_a_customers_key_and_can_never_read_one() -> None:
    """connector-definitions spec, The credential (issue 743)."""
    statements = {s["sid"]: s for s in ECS_POLICIES["api"]["statement"]}
    write, encrypt = statements["WriteConnectorKeys"], statements["EncryptConnectorKeys"]
    assert write["actions"] == [
        "secretsmanager:CreateSecret",
        "secretsmanager:PutSecretValue",
        "secretsmanager:DeleteSecret",
    ]
    assert write["resources"] == ["${local.connector_secrets}"]
    assert ECS_LOCALS["connector_secrets"].endswith(":secret:atesta/${var.name}/connector/*")
    # The key opens nothing but these secrets, and only through Secrets Manager.
    assert encrypt["resources"] == ["${var.secrets_key_arn}"]
    assert {c["variable"]: c["values"] for c in encrypt["condition"]} == {
        "kms:ViaService": ["secretsmanager.${local.region}.amazonaws.com"],
        "kms:EncryptionContext:SecretARN": ["${local.connector_secrets}"],
    }
    # Whoever holds a role of the services: only the execution role reads, and only listed secrets.
    for name, document in {**ECS_POLICIES, **RUNNER_POLICIES}.items():
        reads = [a for s in document["statement"] for a in s["actions"] if "GetSecretValue" in a]
        assert not reads or name in ("execution", "scan_boundary"), name


def test_the_services_name_where_a_key_is_kept() -> None:
    (environment,) = [
        block["app_environment"]
        for block in load("modules/platform/main.tf")["locals"]
        if "app_environment" in block
    ]
    assert 'ATESTA_CREDENTIAL_STORE = "aws"' in environment
    assert "ATESTA_CREDENTIAL_ENVIRONMENT = var.name" in environment
    assert "ATESTA_CREDENTIAL_KEY_ID = module.kms.secrets_key_arn" in environment


def test_the_platform_points_the_services_at_the_evidence_bucket() -> None:
    platform = {k: v for m in load("modules/platform/main.tf")["module"] for k, v in m.items()}
    ecs = platform["ecs"]
    assert ecs["evidence_key_arn"] == "${module.kms.evidence_key_arn}"
    assert ecs["environment"] == "${local.app_environment}"
    (environment,) = [
        block["app_environment"]
        for block in load("modules/platform/main.tf")["locals"]
        if "app_environment" in block
    ]
    assert 'ATESTA_EVIDENCE_STORE = "s3"' in environment
    assert "ATESTA_EVIDENCE_BUCKET = module.evidence.bucket_name" in environment
    assert "AWS_DEFAULT_REGION" in environment  # boto3 takes its region from this variable
    # Later arguments win in merge(): a hand-set value cannot point the API at another bucket.
    assert environment.startswith("${merge(var.app_environment, local.mail_environment, {")


# --- malware scanning (evidence-malware-scanning spec, #430) ---------------------------------

EVIDENCE_FILE = load("modules/s3-evidence/main.tf")
EVIDENCE_DOCS = {
    name: body
    for block in EVIDENCE_FILE["data"]
    for kind, named in block.items()
    if kind == "aws_iam_policy_document"
    for name, body in named.items()
}
PLATFORM_FILE = load("modules/platform/main.tf")
PLATFORM = resources("modules/platform/main.tf")
PLATFORM_DOCS = {
    name: body
    for block in PLATFORM_FILE.get("data", [])
    for kind, named in block.items()
    if kind == "aws_iam_policy_document"
    for name, body in named.items()
}


def test_guardduty_scans_the_whole_evidence_bucket_and_tags_each_result() -> None:
    """Prefixes are literal (at most 5) and keys start with the organization id (spec D2)."""
    plan = EVIDENCE["aws_guardduty_malware_protection_plan.evidence"]
    assert plan["role"] == "${aws_iam_role.malware_scan.arn}"
    bucket = plan["protected_resource"][0]["s3_bucket"][0]
    assert bucket == {"bucket_name": "${aws_s3_bucket.this.id}"}
    assert plan["actions"][0]["tagging"][0]["status"] == "ENABLED"
    assert "${aws_iam_role_policy.malware_scan}" in plan["depends_on"]


def test_the_scan_role_follows_the_aws_template_for_this_bucket_only() -> None:
    trust = EVIDENCE_DOCS["malware_scan_trust"]["statement"][0]
    assert trust["actions"] == ["sts:AssumeRole"]
    assert trust["principals"][0]["identifiers"] == [
        "malware-protection-plan.guardduty.amazonaws.com"
    ]
    statements = {s["sid"]: s for s in EVIDENCE_DOCS["malware_scan"]["statement"]}
    assert set(statements) == {
        "AllowManagedRuleToSendS3EventsToGuardDuty",
        "AllowGuardDutyToMonitorEventBridgeManagedRule",
        "AllowPostScanTag",
        "AllowEnableS3EventBridgeEvents",
        "AllowPutValidationObject",
        "AllowCheckBucketOwnership",
        "AllowMalwareScan",
        "AllowDecryptForMalwareScan",
    }
    for statement in statements.values():
        assert "*" not in statement["resources"] and "*" not in statement["actions"]
    objects = "${aws_s3_bucket.this.arn}/*"
    assert statements["AllowMalwareScan"]["resources"] == [objects]
    assert statements["AllowPostScanTag"]["resources"] == [objects]
    assert statements["AllowPutValidationObject"]["resources"] == [
        "${aws_s3_bucket.this.arn}/malware-protection-resource-validation-object"
    ]
    kms = statements["AllowDecryptForMalwareScan"]
    assert kms["resources"] == ["${var.kms_key_arn}"]
    assert kms["condition"][0]["variable"] == "kms:ViaService"
    rule = statements["AllowManagedRuleToSendS3EventsToGuardDuty"]
    assert rule["condition"][0]["values"] == ["malware-protection-plan.guardduty.amazonaws.com"]


def test_only_the_scan_role_may_write_the_scan_tag() -> None:
    bucket = {s["sid"]: s for s in EVIDENCE_DOCS["bucket"]["statement"]}
    deny = bucket["DenyScanTagWritesButGuardDuty"]
    assert deny["effect"] == "Deny"
    assert deny["actions"] == ["s3:PutObject", "s3:PutObjectTagging", "s3:PutObjectVersionTagging"]
    assert deny["principals"][0] == {"type": "*", "identifiers": ["*"]}
    conditions = {c["variable"]: c for c in deny["condition"]}
    assert conditions["s3:RequestObjectTagKeys"]["test"] == "ForAnyValue:StringEquals"
    assert conditions["s3:RequestObjectTagKeys"]["values"] == ["GuardDutyMalwareScanStatus"]
    assert conditions["aws:PrincipalArn"]["test"] == "ArnNotEquals"
    assert conditions["aws:PrincipalArn"]["values"] == ["${aws_iam_role.malware_scan.arn}"]


def test_the_queue_key_lets_eventbridge_encrypt_messages() -> None:
    kms = {
        name: body
        for block in load("modules/kms/main.tf")["data"]
        for kind, named in block.items()
        if kind == "aws_iam_policy_document"
        for name, body in named.items()
    }
    statement = next(s for s in kms["queues"]["statement"] if s.get("sid") == "EventBridgeUse")
    assert statement["actions"] == ["kms:Decrypt", "kms:GenerateDataKey"]
    assert statement["principals"][0]["identifiers"] == ["events.amazonaws.com"]
    assert KMS["aws_kms_key.queues"]["policy"] == "${data.aws_iam_policy_document.queues.json}"


def test_scan_results_reach_an_encrypted_queue_with_a_dead_letter_queue() -> None:
    rule = PLATFORM["aws_cloudwatch_event_rule.file_scans"]
    pattern = rule["event_pattern"]
    assert '"aws.guardduty"' in pattern
    assert '"GuardDuty Malware Protection Object Scan Result"' in pattern
    assert "module.evidence.malware_protection_plan_arn" in pattern
    target = PLATFORM["aws_cloudwatch_event_target.file_scans"]
    assert target["arn"] == "${aws_sqs_queue.file_scans.arn}"
    queue, dead = PLATFORM["aws_sqs_queue.file_scans"], PLATFORM["aws_sqs_queue.file_scans_dead"]
    for q in (queue, dead):
        assert q["kms_master_key_id"] == "${module.kms.queues_key_arn}"
    assert dead["message_retention_seconds"] == 1209600  # 14 days
    assert "maxReceiveCount = 10" in queue["redrive_policy"]
    allow = PLATFORM_DOCS["file_scans_queue"]["statement"][0]
    assert allow["actions"] == ["sqs:SendMessage"]
    assert allow["principals"][0]["identifiers"] == ["events.amazonaws.com"]
    assert allow["condition"][0]["test"] == "ArnEquals"
    assert allow["condition"][0]["values"] == ["${aws_cloudwatch_event_rule.file_scans.arn}"]


def test_the_worker_may_only_drain_the_scan_queue() -> None:
    statements = {s["sid"]: s for s in ECS_POLICIES["worker"]["statement"]}
    drain = statements["DrainFileScans"]
    assert drain["actions"] == [
        "sqs:ReceiveMessage",
        "sqs:DeleteMessage",
        "sqs:ChangeMessageVisibility",
    ]
    assert drain["resources"] == ["${var.file_scan_queue_arn}"]
    assert statements["FileScanKey"]["actions"] == ["kms:Decrypt"]
    assert statements["FileScanKey"]["resources"] == ["${var.queues_key_arn}"]
    platform = {k: v for m in PLATFORM_FILE["module"] for k, v in m.items()}
    assert platform["ecs"]["file_scan_queue_arn"] == "${aws_sqs_queue.file_scans.arn}"
    (environment,) = [
        b["app_environment"] for b in PLATFORM_FILE["locals"] if "app_environment" in b
    ]
    assert "ATESTA_FILE_SCAN_QUEUE_URL = aws_sqs_queue.file_scans.url" in environment


def test_the_apply_role_manages_only_malware_plans_and_its_own_queues_and_rules() -> None:
    oidc = load("modules/github-oidc/main.tf")
    apply = next(
        d["aws_iam_policy_document"]["apply"]
        for d in oidc["data"]
        if "apply" in d.get("aws_iam_policy_document", {})
    )
    statements = {s.get("sid"): s for s in apply["statement"]}
    plans = statements["MalwareProtectionPlans"]
    assert all(a.startswith("guardduty:") for a in plans["actions"])
    assert "guardduty:*" not in plans["actions"]
    assert statements["OwnQueues"]["resources"] == ["arn:aws:sqs:*:${local.account}:${var.name}-*"]
    assert statements["OwnRules"]["resources"] == [
        "arn:aws:events:*:${local.account}:rule/${var.name}-*"
    ]


# --- scan roles per customer, scan storage and the failure-rate alert (#453) ---------------

SCAN_ORG_FILE = load("modules/scan-org/main.tf")
SCAN_ORG = resources("modules/scan-org/main.tf")
SCAN_ORG_LOCALS = SCAN_ORG_FILE["locals"][0]
SCAN_ORG_VARS = {k: v for b in SCAN_ORG_FILE["variable"] for k, v in b.items()}
SCAN_ORG_DOCS = {
    name: body
    for block in SCAN_ORG_FILE["data"]
    for kind, named in block.items()
    if kind == "aws_iam_policy_document"
    for name, body in named.items()
}
ECS_LOCALS = ECS_FILE["locals"][0]


def test_scan_roles_are_per_org_bounded_and_trust_only_this_accounts_ecs_tasks() -> None:
    role = SCAN_ORG["aws_iam_role.this"]
    assert role["for_each"] == "${local.roles}"
    assert role["name"] == "${each.key}-${var.organization_id}"
    assert role["path"] == "/atesta-scan/${var.name}/"  # what the worker may pass
    assert role["permissions_boundary"] == "${var.boundary_arn}"
    (trust,) = SCAN_ORG_DOCS["trust"]["statement"]
    assert trust["actions"] == ["sts:AssumeRole"]
    assert trust["principals"] == [{"type": "Service", "identifiers": ["ecs-tasks.amazonaws.com"]}]
    conditions = {c["variable"]: c for c in trust["condition"]}
    assert conditions["aws:SourceAccount"]["values"] == ["${local.account}"]
    assert conditions["aws:SourceArn"]["test"] == "ArnLike"
    assert conditions["aws:SourceArn"]["values"] == [
        "arn:aws:ecs:${local.region}:${local.account}:*"
    ]
    assert "[0-9a-f]{8}-" in SCAN_ORG_VARS["organization_id"]["validation"][0]["condition"]
    allowed = SCAN_ORG_VARS["connectors"]["validation"][0]["condition"]
    assert 'contains(["m365", "google_workspace", "application"], c)' in allowed


def test_each_scan_role_reads_only_its_own_credentials() -> None:
    """D7: only the verify role holds the verifier key; M365 uses the platform's one app."""
    kinds = SCAN_ORG_LOCALS["kinds"]
    assert kinds == {
        "scan-m365": {"connector": "m365", "secrets": ["${var.m365_secret_arn}"]},
        "verify-gws": {
            "connector": "google_workspace",
            "secrets": ["${local.google}", "${local.google_verifier}"],
        },
        "scan-gws": {"connector": "google_workspace", "secrets": ["${local.google}"]},
        "scan-connector": {"connector": "application", "secrets": ["${local.application}"]},
    }
    # One role for every key this organization typed, and none of another's (issue 743).
    assert SCAN_ORG_LOCALS["application"].endswith(
        ":secret:atesta/${var.name}/connector/${var.organization_id}/*"
    )
    # Secrets Manager appends exactly six characters to a name; nothing else may follow.
    assert SCAN_ORG_LOCALS["google"].endswith(
        ":secret:atesta/${var.name}/google/${var.organization_id}-??????"
    )
    assert SCAN_ORG_LOCALS["google_verifier"].endswith(
        ":secret:atesta/${var.name}/google-verifier/${var.organization_id}-??????"
    )
    assert "if contains(var.connectors, role.connector)" in SCAN_ORG_LOCALS["roles"]


def test_each_scan_role_writes_outputs_and_reads_its_job_under_its_own_org_only() -> None:
    assert (
        SCAN_ORG_LOCALS["prefix"]
        == "${var.evidence_bucket_arn}/${var.organization_id}/scans/*/attempt-*"
    )
    document = SCAN_ORG_DOCS["this"]
    assert document["for_each"] == "${local.roles}"
    statements = {s["sid"]: s for s in document["statement"]}
    assert set(statements) == {"Credential", "Outputs", "Job", "SecretsKey", "EvidenceKey"}
    assert statements["Credential"]["actions"] == ["secretsmanager:GetSecretValue"]
    assert statements["Credential"]["resources"] == "${each.value}"
    assert statements["Outputs"]["actions"] == ["s3:PutObject"]
    assert statements["Outputs"]["resources"] == ["${local.prefix}/out/*"]
    assert statements["Job"]["actions"] == ["s3:GetObject"]
    assert statements["Job"]["resources"] == ["${local.prefix}/job.json"]
    for sid, key, service, actions in (
        ("SecretsKey", "secrets", "secretsmanager", ["kms:Decrypt"]),
        ("EvidenceKey", "evidence", "s3", ["kms:Decrypt", "kms:GenerateDataKey"]),
    ):
        assert statements[sid]["actions"] == actions, sid
        assert statements[sid]["resources"] == [f"${{var.{key}_key_arn}}"], sid
        (via,) = statements[sid]["condition"]
        assert (via["variable"], via["values"]) == (
            "kms:ViaService",
            [f"{service}.${{local.region}}.amazonaws.com"],
        ), sid
    policy = SCAN_ORG["aws_iam_role_policy.this"]
    assert policy["policy"] == "${data.aws_iam_policy_document.this[each.key].json}"


def test_the_owner_lists_customers_and_the_platform_creates_their_roles() -> None:
    platform = {k: v for m in PLATFORM_FILE["module"] for k, v in m.items()}
    scan_org = platform["scan_org"]
    assert scan_org["source"] == "../scan-org"
    assert scan_org["for_each"] == (
        "${var.images == null || var.edge == null ? {} : var.scan_organizations}"
    )
    assert scan_org["boundary_arn"] == "${module.ecs[0].scan_boundary_arn}"
    assert scan_org["m365_secret_arn"] == "${aws_secretsmanager_secret.m365_scanner.arn}"
    for env in ("dev", "prod"):
        assert _modules(env)["platform"]["scan_organizations"] == "${var.scan_organizations}"
        variables = {k: v for b in load(f"envs/{env}/main.tf")["variable"] for k, v in b.items()}
        assert variables["scan_organizations"]["default"] == {}


def test_the_m365_scanner_credential_is_a_hand_set_secret_under_the_scan_boundary() -> None:
    secret = PLATFORM["aws_secretsmanager_secret.m365_scanner"]
    assert secret["name"] == "atesta/${var.name}/m365/scanner"  # inside the boundary's prefix
    assert secret["kms_key_id"] == "${module.kms.secrets_key_arn}"
    assert not [k for k in PLATFORM if k.startswith("aws_secretsmanager_secret_version.")]


def test_the_scan_boundary_adds_the_evidence_key_and_only_decrypts_secrets() -> None:
    statements = {s["sid"]: s for s in ECS_POLICIES["scan_boundary"]["statement"]}
    assert set(statements) == {
        "ConnectorSecrets",
        "ScanOutputs",
        "ScanJobs",
        "SecretsKey",
        "EvidenceKey",
    }
    assert statements["SecretsKey"]["actions"] == ["kms:Decrypt"]
    assert statements["SecretsKey"]["resources"] == ["${var.secrets_key_arn}"]
    assert statements["EvidenceKey"]["actions"] == ["kms:Decrypt", "kms:GenerateDataKey"]
    assert statements["EvidenceKey"]["resources"] == ["${var.evidence_key_arn}"]


def test_scan_writers_write_once_and_scan_roles_never_delete_or_write_jobs() -> None:
    """AWS, "Enforce conditional writes on Amazon S3 buckets": a Null condition on the key."""
    locals_ = next(b for b in EVIDENCE_FILE["locals"] if "scan_roles" in b)
    assert locals_["scan_roles"].endswith(":role/atesta-scan/${var.name}/*")
    assert locals_["worker_role"].endswith(":role/${var.name}-worker")
    statements = {s.get("sid"): s for s in EVIDENCE_DOCS["bucket"]["statement"]}

    def who(statement: dict[str, Any]) -> list[str]:
        (match,) = [c for c in statement["condition"] if c["variable"] == "aws:PrincipalArn"]
        assert match["test"] == "ArnLike"
        values: list[str] = match["values"]
        return values

    once = statements["DenyScanWritesWithoutIfNoneMatch"]
    assert (once["effect"], once["actions"]) == ("Deny", ["s3:PutObject"])
    assert once["resources"] == ["${aws_s3_bucket.this.arn}/*/scans/*"]
    assert {"test": "Null", "variable": "s3:if-none-match", "values": ["true"]} in once["condition"]
    assert who(once) == ["${local.scan_roles}", "${local.worker_role}"]
    jobs = statements["DenyScanRolesJobWrites"]
    assert (jobs["effect"], jobs["actions"]) == ("Deny", ["s3:PutObject"])
    assert jobs["resources"] == ["${aws_s3_bucket.this.arn}/*/job.json"]
    assert who(jobs) == ["${local.scan_roles}"]
    metadata = statements["DenyScanRolesDeletesAndMetadata"]
    assert metadata["effect"] == "Deny"
    assert {"s3:DeleteObject", "s3:DeleteObjectVersion", "s3:PutObjectAcl"} <= set(
        metadata["actions"]
    )
    assert {"s3:PutObjectRetention", "s3:PutObjectLegalHold", "s3:PutObjectTagging"} <= set(
        metadata["actions"]
    )
    assert who(metadata) == ["${local.scan_roles}"]


def test_the_worker_writes_jobs_and_reads_and_lists_only_scan_prefixes() -> None:
    """Evidence keys carry document names, so the worker never lists the whole bucket."""
    statements = {s["sid"]: s for s in ECS_POLICIES["worker"]["statement"]}
    bucket = "${var.evidence_bucket_arn}"
    assert statements["WriteScanJobs"]["actions"] == ["s3:PutObject"]
    assert statements["WriteScanJobs"]["resources"] == [f"{bucket}/*/scans/*/attempt-*/job.json"]
    assert statements["ReadScanOutputs"]["actions"] == ["s3:GetObject"]
    assert statements["ReadScanOutputs"]["resources"] == [f"{bucket}/*/scans/*"]
    listing = statements["ListScanOutputs"]
    assert (listing["actions"], listing["resources"]) == (["s3:ListBucket"], [bucket])
    assert listing["condition"] == [
        {"test": "StringLike", "variable": "s3:prefix", "values": ["*/scans/*"]}
    ]
    key = statements["ScanStoreKey"]
    assert key["actions"] == ["kms:Decrypt", "kms:GenerateDataKey"]
    assert key["resources"] == ["${var.evidence_key_arn}"]
    s3_actions = {a for s in statements.values() for a in s["actions"] if a.startswith("s3:")}
    assert s3_actions == {"s3:PutObject", "s3:GetObject", "s3:ListBucket"}


def test_the_worker_alone_gets_every_fargate_runner_setting() -> None:
    from atesta_worker.scans import _FARGATE  # noqa: PLC0415 - the worker's own required list

    runner = ECS_LOCALS["scan_runner"]
    image_env = (INFRA.parent / "apps" / "Dockerfile").read_text()
    assert "ATESTA_SCANNER_EXPECTED=/app/scanner/expected" in image_env
    assert set(_FARGATE) - {"ATESTA_SCANNER_EXPECTED"} <= set(runner)
    assert runner["ATESTA_SCAN_RUNNER"] == "fargate"
    assert runner["ATESTA_SCAN_TASK_DEFINITION"] == "${var.name}-scan"
    assert runner["ATESTA_SCAN_ROLE_PREFIX"] == (
        "arn:aws:iam::${local.account}:role/atesta-scan/${var.name}/"
    )
    assert runner["ATESTA_M365_CREDENTIAL_REF"] == "aws-sm:${var.m365_secret_arn}"
    assert "merge(var.environment, local.scan_runner)" in CONTAINERS["worker"]
    for name in ("api", "migrate", "bootstrap"):
        assert "scan_runner" not in CONTAINERS[name], name


def test_the_scan_task_reads_its_job_from_s3_by_its_own_settings() -> None:
    environment = ECS_LOCALS["scan_environment"]
    assert {k: environment[k] for k in ("ATESTA_SCAN_SOURCE", "ATESTA_SCAN_BUCKET")} == {
        "ATESTA_SCAN_SOURCE": "s3",
        "ATESTA_SCAN_BUCKET": "${local.evidence_bucket}",
    }
    assert environment["AWS_DEFAULT_REGION"] == "${local.region}"
    assert not {k for k in environment if "SECRET" in k or "TOKEN" in k}
    assert "for k, v in local.scan_environment" in CONTAINERS["scan"]


def test_the_failure_rate_alarm_counts_scan_finished_events_and_emails_the_owner() -> None:
    """Spec: more than 5% failed over 24 h, at least 20 scans, from scan.finished events."""
    filters = ECS["aws_cloudwatch_log_metric_filter.scans"]
    assert filters["log_group_name"] == '${aws_cloudwatch_log_group.this["worker"].name}'
    assert filters["for_each"] == {
        "ScansFinished": '{ $.event = \\"scan.finished\\" }',
        "ScansFailed": '{ ($.event = \\"scan.finished\\") && ($.status = \\"failed\\") }',
    }
    alarm = ECS["aws_cloudwatch_metric_alarm.scan_failure_rate"]
    assert (alarm["comparison_operator"], alarm["threshold"]) == ("GreaterThanThreshold", 5)
    assert alarm["evaluation_periods"] == 1
    assert alarm["alarm_actions"] == ["${var.alert_topic_arn}"]
    queries = {q["id"]: q for q in alarm["metric_query"]}
    assert queries["rate"]["expression"] == (
        "IF(FILL(finished, 0) >= 20, 100 * FILL(failed, 0) / FILL(finished, 0), 0)"
    )
    for name, metric in (("finished", "ScansFinished"), ("failed", "ScansFailed")):
        (spec,) = queries[name]["metric"]
        assert (spec["metric_name"], spec["period"], spec["stat"]) == (metric, 86400, "Sum")
    topic = PLATFORM["aws_sns_topic.alerts"]
    assert topic["kms_master_key_id"] == "${module.kms.queues_key_arn}"
    subscription = PLATFORM["aws_sns_topic_subscription.alerts"]
    assert (subscription["protocol"], subscription["endpoint"]) == ("email", "${var.alert_email}")
    for env in ("dev", "prod"):
        assert _modules(env)["platform"]["alert_email"] == "${var.budget_email}"
    kms = {
        n: b
        for block in load("modules/kms/main.tf")["data"]
        for k, named in block.items()
        if k == "aws_iam_policy_document"
        for n, b in named.items()
    }
    alarms = next(s for s in kms["queues"]["statement"] if s.get("sid") == "CloudWatchAlarmsUse")
    assert alarms["principals"][0]["identifiers"] == ["cloudwatch.amazonaws.com"]
    assert alarms["actions"] == ["kms:Decrypt", "kms:GenerateDataKey*"]


# --- scan egress: Envoy proxy and VPC endpoints (#454) ---------------------------------------

WORKFLOWS = INFRA.parent / ".github" / "workflows"


def test_the_proxy_takes_connects_from_scan_tasks_only_and_sends_https_out() -> None:
    inbound = ECS["aws_vpc_security_group_ingress_rule.egress_from_scans"]
    assert inbound["security_group_id"] == "${aws_security_group.egress.id}"
    assert inbound["referenced_security_group_id"] == "${aws_security_group.scan.id}"
    assert (inbound["from_port"], inbound["to_port"]) == (3128, 3128)
    ingress = [k for k in ECS if k.startswith("aws_vpc_security_group_ingress_rule.egress")]
    assert ingress == ["aws_vpc_security_group_ingress_rule.egress_from_scans"]
    out = ECS["aws_vpc_security_group_egress_rule.egress_https"]
    assert out["security_group_id"] == "${aws_security_group.egress.id}"
    assert (out["cidr_ipv4"], out["from_port"], out["to_port"]) == ("0.0.0.0/0", 443, 443)


def test_the_proxy_runs_privately_with_no_task_role_behind_a_private_dns_name() -> None:
    task = ECS["aws_ecs_task_definition.egress"]
    assert "task_role_arn" not in task  # Envoy calls no AWS API
    assert task["execution_role_arn"] == "${aws_iam_role.scan_execution.arn}"  # pull, logs
    assert (task["cpu"], task["memory"]) == ("256", "512")
    service = ECS["aws_ecs_service.egress"]
    assert service["desired_count"] == "${var.awake ? var.egress_count : 0}"
    network = service["network_configuration"][0]
    assert network["assign_public_ip"] is False
    assert network["subnets"] == "${var.private_subnet_ids}"
    assert network["security_groups"] == ["${aws_security_group.egress.id}"]
    assert service["service_registries"][0]["registry_arn"] == (
        "${aws_service_discovery_service.egress.arn}"
    )
    assert service["deployment_circuit_breaker"][0] == {"enable": True, "rollback": True}
    namespace = ECS["aws_service_discovery_private_dns_namespace.this"]
    assert (namespace["name"], namespace["vpc"]) == ("${var.name}.internal", "${var.vpc_id}")
    discovery = ECS["aws_service_discovery_service.egress"]["dns_config"][0]
    assert discovery["dns_records"] == [{"type": "A", "ttl": 10}]
    assert '"egress"' in str(ECS["aws_cloudwatch_log_group.this"]["for_each"])
    assert "var.images.egress" in CONTAINERS["egress"]
    assert "containerPort = 3128" in CONTAINERS["egress"]
    assert "secrets" not in CONTAINERS["egress"] and "environment" not in CONTAINERS["egress"]
    platform = {k: v for m in PLATFORM_FILE["module"] for k, v in m.items()}
    assert platform["ecs"]["egress_count"] == "${var.nat_per_az ? 2 : 1}"


def test_the_scan_task_goes_through_the_proxy_except_to_aws() -> None:
    environment = ECS_LOCALS["scan_environment"]
    assert environment["HTTPS_PROXY"] == (
        "http://${aws_service_discovery_service.egress.name}."
        "${aws_service_discovery_private_dns_namespace.this.name}:3128"
    )
    assert environment["NO_PROXY"] == "amazonaws.com,169.254.170.2"
    assert "HTTP_PROXY" not in environment  # the credentials endpoint is plain HTTP


def test_interface_endpoints_carry_image_pulls_logs_and_secrets() -> None:
    """AWS, "Amazon ECR interface VPC endpoints": Fargate 1.4.0+ pulls through the task's ENI."""
    endpoint = NETWORK["aws_vpc_endpoint.interface"]
    services = 'toset(["ecr.api", "ecr.dkr", "logs", "secretsmanager"])'
    assert endpoint["for_each"] == f"${{var.ways_out ? {services} : toset([])}}"
    assert endpoint["vpc_endpoint_type"] == "Interface"
    assert endpoint["private_dns_enabled"] is True
    assert endpoint["subnet_ids"] == "${local.endpoint_subnets}"
    assert endpoint["security_group_ids"] == ["${aws_security_group.endpoints.id}"]
    network_file = load("modules/network/main.tf")
    (subnets,) = [b["endpoint_subnets"] for b in network_file["locals"] if "endpoint_subnets" in b]
    assert subnets == "${var.nat_per_az ? aws_subnet.private[*].id : [aws_subnet.private[0].id]}"
    inbound = NETWORK["aws_vpc_security_group_ingress_rule.endpoints_https"]
    assert (inbound["cidr_ipv4"], inbound["from_port"], inbound["to_port"]) == (
        "${var.cidr}",
        443,
        443,
    )
    outputs = {k: v for b in network_file["output"] for k, v in b.items()}
    assert outputs["s3_prefix_list_id"]["value"] == "${aws_vpc_endpoint.s3.prefix_list_id}"
    assert outputs["endpoints_security_group_id"]["value"] == "${aws_security_group.endpoints.id}"


def test_every_image_variable_includes_the_egress_proxy_and_the_operator() -> None:
    expected = (
        "${object({api = string, worker = string, scan = string, egress = string,"
        " operator = string})}"
    )
    assert ECS_VARS["images"]["type"] == expected
    for path in ("modules/platform/main.tf", "envs/dev/main.tf", "envs/prod/main.tf"):
        variables = {k: v for b in load(path)["variable"] for k, v in b.items()}
        assert variables["images"]["type"] == expected, path


def test_ci_validates_the_allowlist_and_tests_it_as_ecs_runs_it() -> None:
    ci = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())
    steps = [s.get("run", "") for s in ci["jobs"]["images"]["steps"]]
    (proxy,) = [r for r in steps if "infra/egress/Dockerfile" in r]
    assert "--mode validate" in proxy
    assert "--read-only" in proxy and "--user 10001" in proxy and "--cap-drop ALL" in proxy
    assert 'test "$allowed" = 200' in proxy
    assert 'test "$denied" = 403' in proxy and 'test "$plain" = 403' in proxy


def test_the_deploy_builds_and_pins_the_egress_image() -> None:
    deploy = (WORKFLOWS / "deploy.yml").read_text()
    assert "docker build -f infra/egress/Dockerfile" in deploy
    assert '--arg egress "$(digest "$egress:$tag")"' in deploy
    assert "egress: $egress" in deploy


# --- operator portal (operator-portal spec, build step 6; ADR-017) ---------------------------

STAFF = resources("modules/staff-cognito/main.tf")
STAFF_POOL = STAFF["aws_cognito_user_pool.this"]
STAFF_CLIENT = STAFF["aws_cognito_user_pool_client.operator"]


def test_the_staff_pool_requires_mfa_never_by_sms_and_admits_no_self_sign_up() -> None:
    assert (STAFF_POOL["mfa_configuration"], STAFF_POOL["deletion_protection"]) == ("ON", "ACTIVE")
    assert STAFF_POOL["software_token_mfa_configuration"] == [{"enabled": True}]
    for sms in ("sms_configuration", "sms_authentication_message", "sms_verification_message"):
        assert sms not in STAFF_POOL, sms
    assert "email_mfa_configuration" not in STAFF_POOL  # TOTP or a passkey, never a mailed code
    admin_only = STAFF_POOL["admin_create_user_config"][0]
    assert admin_only["allow_admin_create_user_only"] is True
    recovery = STAFF_POOL["account_recovery_setting"][0]["recovery_mechanism"]
    assert [m["name"] for m in recovery] == ["admin_only"]
    assert STAFF_POOL["username_attributes"] == ["email"]
    assert STAFF_POOL["username_configuration"] == [{"case_sensitive": False}]


def test_staff_passkeys_require_user_verification_and_never_stand_alone() -> None:
    assert STAFF_POOL["user_pool_tier"] == "ESSENTIALS"  # passkeys need more than Lite
    assert STAFF_POOL["web_authn_configuration"] == [{"user_verification": "required"}]
    factors = STAFF_POOL["sign_in_policy"][0]["allowed_first_auth_factors"]
    # WEB_AUTHN needs another first factor (AWS); never an emailed or texted code.
    assert factors == '${var.passkeys ? ["PASSWORD", "WEB_AUTHN"] : ["PASSWORD"]}'
    flows = STAFF_CLIENT["explicit_auth_flows"]
    assert flows == (
        '${var.passkeys ? ["ALLOW_REFRESH_TOKEN_AUTH", "ALLOW_USER_AUTH"]'
        ' : ["ALLOW_REFRESH_TOKEN_AUTH"]}'
    )
    staff_vars = {
        k: v for b in load("modules/staff-cognito/main.tf")["variable"] for k, v in b.items()
    }
    assert staff_vars["passkeys"]["default"] is False  # on only after the runbook's step


def test_the_staff_invitation_has_username_and_code_once() -> None:
    text = json.loads((INFRA / "i18n/cognito.en.json").read_text())
    for placeholder in ("{username}", "{####}"):
        assert text["staff_invite_message"].count(placeholder) == 1, placeholder
    template = STAFF_POOL["admin_create_user_config"][0]["invite_message_template"][0]
    assert template["email_message"] == "${local.text.staff_invite_message}"


def test_the_portal_client_is_public_pkce_with_short_tokens() -> None:
    assert STAFF_CLIENT["generate_secret"] is False
    assert STAFF_CLIENT["allowed_oauth_flows"] == ["code"]
    assert STAFF_CLIENT["allowed_oauth_scopes"] == ["openid", "email"]
    assert STAFF_CLIENT["write_attributes"] and "email" not in STAFF_CLIENT["write_attributes"]
    assert STAFF_CLIENT["enable_token_revocation"] is True
    assert (STAFF_CLIENT["access_token_validity"], STAFF_CLIENT["id_token_validity"]) == (15, 15)
    assert STAFF_CLIENT["refresh_token_validity"] == 8  # hours: the session's total limit
    assert [k for k in STAFF if k.startswith("aws_cognito_user_pool_client.")] == [
        "aws_cognito_user_pool_client.operator"
    ]


def test_each_environment_has_a_staff_pool_apart_from_the_customer_pool() -> None:
    for env in ("dev", "prod"):
        modules = _modules(env)
        staff, customer = modules["staff_cognito"], modules["cognito"]
        assert staff["source"] == "../../modules/staff-cognito", env
        assert staff["name"] == f"atesta-{env}-staff" != customer["name"], env
        assert staff["domain_prefix"] != customer["domain_prefix"], env
        assert staff["passkeys"] == "${var.staff_passkeys}", env
    prod = _modules("prod")["staff_cognito"]
    assert prod["callback_urls"] == ["${var.admin_url}/auth/callback"]
    assert prod["email_sending_account"] == "DEVELOPER"  # ADR-007 amendment 1, as the customers'
    assert prod["ses_source_arn"] == "${module.ses_cognito.identity_arn}"


def test_the_operator_has_its_own_database_secret_and_session_key() -> None:
    operator = RDS["aws_secretsmanager_secret.operator_url"]
    assert operator["name"] == "atesta/${var.name}/db/operator-url"
    assert operator["kms_key_id"] == "${var.secrets_key_arn}"
    assert "aws_secretsmanager_secret_version.operator_url" not in RDS  # value set by hand
    key = PLATFORM["aws_secretsmanager_secret.operator_session_key"]
    assert key["name"] == "atesta/${var.name}/operator/session-key"
    session_key = PLATFORM["aws_secretsmanager_secret.session_key"]
    assert key["name"] != session_key["name"]
    platform = {k: v for m in PLATFORM_FILE["module"] for k, v in m.items()}
    secrets = platform["ecs"]["secrets"]
    url = "${module.database.operator_url_secret_arn}"
    assert secrets["bootstrap"]["ATESTA_OPERATOR_DATABASE_URL"] == url  # LOGIN from its URL
    for task in ("api", "worker", "migrate"):  # the customer side never holds it
        assert "operator_url_secret_arn" not in str(secrets[task]), task


OPERATOR = resources("modules/ecs/operator.tf")
OPERATOR_FILE = load("modules/ecs/operator.tf")
OPERATOR_POLICIES = {
    name: body
    for block in OPERATOR_FILE["data"]
    for kind, named in block.items()
    if kind == "aws_iam_policy_document"
    for name, body in named.items()
}


def test_the_operator_task_role_may_only_read_the_staff_pool_mfa_settings() -> None:
    (statement,) = OPERATOR_POLICIES["operator"]["statement"]
    assert statement["actions"] == ["cognito-idp:GetUserPoolMfaConfig"]
    assert statement["resources"] == ["${var.operator.staff_pool_arn}"]
    task = OPERATOR["aws_ecs_task_definition.operator"]
    assert task["task_role_arn"] == "${aws_iam_role.operator.arn}"
    assert task["execution_role_arn"] == "${aws_iam_role.operator_execution.arn}"
    attached = [k for k in OPERATOR if k.startswith("aws_iam_role_policy_attachment.")]
    assert attached == ["aws_iam_role_policy_attachment.operator_execution_managed"]


def test_only_the_operator_execution_role_reads_the_operator_secrets() -> None:
    read = OPERATOR_POLICIES["operator_execution"]["statement"][0]
    assert read["resources"] == "${local.operator_secret_arns}"
    assert "var.secrets.operator" in OPERATOR_FILE["locals"][0]["operator_secret_arns"]
    shared = ECS_FILE["locals"][0]["secret_arns"]
    assert "var.secrets.operator" not in shared  # the API, worker and migrate role never can
    container = CONTAINERS["operator"]
    assert "secrets = [for k, arn in var.secrets.operator :" in container
    assert "var.environment" not in container  # never the API's settings
    platform = {k: v for m in PLATFORM_FILE["module"] for k, v in m.items()}
    operator_secrets = platform["ecs"]["secrets"]["operator"]
    assert set(operator_secrets) == {"ATESTA_OPERATOR_DATABASE_URL", "ATESTA_OPERATOR_SESSION_KEY"}
    session_key = "${aws_secretsmanager_secret.session_key.arn}"
    assert session_key not in operator_secrets.values()  # the console's key stays the API's
    rule = OPERATOR_FILE["variable"][0]["operator"]["validation"][0]["condition"]
    assert "DATABASE_URL|_KEY|SECRET|PASSWORD|TOKEN" in rule


def test_the_operator_runs_privately_and_takes_traffic_only_from_the_load_balancer() -> None:
    service = OPERATOR["aws_ecs_service.operator"]
    network = service["network_configuration"][0]
    assert network["assign_public_ip"] is False
    assert network["subnets"] == "${var.private_subnet_ids}"
    assert network["security_groups"] == ["${aws_security_group.operator.id}"]
    assert service["deployment_circuit_breaker"][0] == {"enable": True, "rollback": True}
    assert service["load_balancer"][0]["container_port"] == 8001
    ingress = {k: v for k, v in OPERATOR.items() if k.startswith("aws_vpc_security_group_ingress")}
    assert set(ingress) == {
        "aws_vpc_security_group_ingress_rule.operator_from_alb",
        "aws_vpc_security_group_ingress_rule.db_from_operator",
    }
    from_alb = ingress["aws_vpc_security_group_ingress_rule.operator_from_alb"]
    assert from_alb["referenced_security_group_id"] == "${aws_security_group.alb.id}"
    assert all("cidr_ipv4" not in rule for rule in ingress.values())
    assert OPERATOR["aws_lb_target_group.operator"]["health_check"][0]["path"] == "/health"


def test_only_the_admin_distributions_header_reaches_the_operator() -> None:
    rule = OPERATOR["aws_lb_listener_rule.operator"]
    header = rule["condition"][0]["http_header"][0]
    assert header == {
        "http_header_name": "${local.operator_header}",
        "values": ["${var.operator_origin_header}"],
    }
    assert rule["action"][0]["target_group_arn"] == "${aws_lb_target_group.operator.arn}"
    variable = OPERATOR_FILE["variable"][1]["operator_origin_header"]
    assert variable["sensitive"] is True
    secret = PLATFORM["aws_secretsmanager_secret.operator_origin_header"]
    assert secret["name"] == "atesta/${var.name}/operator/origin-header"
    assert "aws_secretsmanager_secret_version.operator_origin_header" not in PLATFORM  # by hand
    # The API's default action is unchanged: no header, no operator.
    assert EDGE["aws_lb_listener.https"]["default_action"][0]["target_group_arn"] == (
        "${aws_lb_target_group.api.arn}"
    )


def test_the_deploy_builds_and_pins_the_operator_image() -> None:
    deploy = (WORKFLOWS / "deploy.yml").read_text()
    assert "for target in api worker operator; do" in deploy
    assert "operator: $operator" in deploy
    assert ".edge.admin_aliases[0]" in deploy


def test_the_portal_has_its_own_distribution_with_the_operator_header() -> None:
    platform = {k: v for m in PLATFORM_FILE["module"] for k, v in m.items()}
    admin, console = platform["admin_web"], platform["web"]
    assert admin["source"] == console["source"] == "../web"
    assert admin["name"] == "${var.name}-admin"  # its own bucket, functions and policies
    assert admin["aliases"] == "${var.edge.admin_aliases}"
    assert admin["certificate_arn"] == "${var.edge.admin_certificate_arn}"
    assert admin["content_security_policy"] == "${var.edge.admin_content_security_policy}"
    assert "no_referrer_paths" not in admin  # the console's token paths are not the portal's
    header = OPERATOR_FILE["locals"][0]["operator_header"]
    assert admin["origin_header_name"] == header  # the header the listener rule matches
    value = "${data.aws_secretsmanager_secret_version.operator_origin_header[0].secret_string}"
    assert admin["origin_header_value"] == value
    origin = next(
        o for o in WEB["aws_cloudfront_distribution.this"]["origin"] if o["origin_id"] == "api"
    )
    custom = origin["dynamic"][0]["custom_header"]
    assert custom["for_each"] == (
        "${var.origin_header_name == null ? [] : [var.origin_header_name]}"
    )
    assert custom["content"][0]["value"] == "${var.origin_header_value}"
    assert WEB_VARS["origin_header_value"]["sensitive"] is True


def test_the_deploy_builds_uploads_and_smoke_checks_the_portal() -> None:
    deploy = yaml.safe_load((WORKFLOWS / "deploy.yml").read_text())
    steps = {s.get("name", ""): s for s in deploy["jobs"]["deploy"]["steps"]}
    names = list(steps)
    assert steps["Build the operator portal"]["working-directory"] == "apps/operator-web"
    assert names.index("Build the operator portal") < names.index("Variables")
    assert "apps/operator-web/csp-policy.json" in steps["Variables"]["run"]
    assert ".edge.admin_content_security_policy = $admin_csp[0].policy" in steps["Variables"]["run"]
    upload = steps["Upload the operator portal"]["run"]
    assert names.index("Apply") < names.index("Upload the operator portal") < names.index("Smoke")
    assert "jq -er .admin_bucket" in upload and "--delete" in upload
    assert upload.index("aws s3 sync") < upload.index("create-invalidation")
    smoke = steps["Smoke"]["run"]
    assert '"https://$admin/api/v1/staff"' in smoke and 'test "$status" = "401"' in smoke
    assert '"https://$host/api/v1/staff"' in smoke and 'test "$status" = "404"' in smoke


RUNNER = resources("modules/ecs/runner.tf")
RUNNER_FILE = load("modules/ecs/runner.tf")
RUNNER_POLICIES = {
    name: body
    for block in RUNNER_FILE["data"]
    for kind, named in block.items()
    if kind == "aws_iam_policy_document"
    for name, body in named.items()
}


def test_the_erasure_runner_runs_the_pending_requests_with_the_migration_credential() -> None:
    runner = CONTAINERS["erasure"]
    command = '["python", "-m", "atesta_api.ops.erase", "--pending", "--execute"]'
    assert command in runner
    assert "image = var.images.api" in runner
    assert "secrets = [for k, arn in var.secrets.migrate :" in runner
    task = ECS["aws_ecs_task_definition.this"]["for_each"]
    assert task["erasure"] == "${aws_iam_role.erasure.arn}"
    assert "for k, v in var.environment" in runner  # the evidence store's settings
    platform = {k: v for m in PLATFORM_FILE["module"] for k, v in m.items()}
    migration = "module.database.migration_url_secret_arn"
    holders = [k for k, v in platform["ecs"]["secrets"].items() if migration in str(v)]
    assert sorted(holders) == ["bootstrap", "migrate"]  # and the runner, through migrate
    for name, container in CONTAINERS.items():
        if "var.secrets.migrate" in container:
            assert name in ("migrate", "erasure"), name


def test_the_erasure_task_deletes_evidence_versions_and_nothing_else_does() -> None:
    assert RUNNER["aws_iam_role.erasure"]["name"] == "${var.name}-erasure"  # the bucket policy's
    assert RUNNER["aws_iam_role_policy.erasure"]["role"] == "${aws_iam_role.erasure.id}"
    statements = {s["sid"]: s for s in RUNNER_POLICIES["erasure"]["statement"]}
    assert set(statements) == {
        "ListVersions",
        "EraseVersions",
        "EraseConnectorKeys",
        "DeleteCustomerAccounts",
    }
    keys = statements["EraseConnectorKeys"]  # a closed customer's, deleted and never read (743)
    assert keys["actions"] == ["secretsmanager:DeleteSecret"]
    assert keys["resources"] == ["${local.connector_secrets}"]
    # The certificate of an erasure (issue 719): the worker's own statement, under another name.
    [mail] = RUNNER_POLICIES["erasure"]["dynamic"]
    [allowed] = mail["statement"]["content"]
    assert allowed["actions"] == ["ses:SendEmail"]
    assert allowed["condition"][0]["values"] == ["${statement.value.from}"]
    assert statements["ListVersions"]["actions"] == ["s3:ListBucketVersions"]
    assert statements["ListVersions"]["resources"] == ["${var.evidence_bucket_arn}"]
    erase = statements["EraseVersions"]
    assert erase["actions"] == [
        "s3:DeleteObject",
        "s3:DeleteObjectVersion",
        "s3:BypassGovernanceRetention",
    ]
    assert erase["resources"] == ["${var.evidence_bucket_arn}/*"]
    others = {**ECS_POLICIES, **{f"scan-{k}": v for k, v in SCAN_ORG_DOCS.items()}}
    for name, document in others.items():
        for statement in document["statement"]:
            allowed = [a for a in statement["actions"] if a in ("s3:*", "*")]
            allowed += [a for a in statement["actions"] if a.startswith(("s3:Delete", "s3:Bypass"))]
            assert not allowed, name


def test_only_the_erasure_task_deletes_sign_in_accounts_and_only_the_customers() -> None:
    documents = {
        **ECS_POLICIES,
        **OPERATOR_POLICIES,
        **{f"runner-{name}": body for name, body in RUNNER_POLICIES.items()},
    }
    holders = {
        name: statement["resources"]
        for name, document in documents.items()
        for statement in document["statement"]
        if any("AdminDeleteUser" in a or a == "cognito-idp:*" for a in statement["actions"])
    }
    pool = 'userpool/${var.environment["ATESTA_COGNITO_USER_POOL_ID"]}'
    assert list(holders) == ["runner-erasure"]
    assert [r.split(":")[-1] for r in holders["runner-erasure"]] == [pool]


def test_eventbridge_scheduler_starts_only_the_runner_on_this_cluster() -> None:
    schedule = RUNNER["aws_scheduler_schedule.erasure"]
    assert schedule["schedule_expression"] == "rate(6 hours)"
    target = schedule["target"][0]
    assert target["arn"] == "${aws_ecs_cluster.this.arn}"
    ecs = target["ecs_parameters"][0]
    assert ecs["task_definition_arn"] == '${aws_ecs_task_definition.this["erasure"].arn}'
    assert ecs["launch_type"] == "FARGATE"
    assert ecs["network_configuration"][0]["assign_public_ip"] is False
    assert ecs["network_configuration"][0]["subnets"] == "${var.private_subnet_ids}"
    statements = {s["sid"]: s for s in RUNNER_POLICIES["erasure_scheduler"]["statement"]}
    assert statements["RunErasure"]["actions"] == ["ecs:RunTask"]
    assert statements["RunErasure"]["resources"] == ["${local.erasure_family_arn}:*"]
    assert statements["PassTaskRoles"]["resources"] == [
        "${aws_iam_role.execution.arn}",
        "${aws_iam_role.erasure.arn}",
    ]
    trust = RUNNER_POLICIES["scheduler_trust"]["statement"][0]
    assert trust["principals"][0]["identifiers"] == ["scheduler.amazonaws.com"]
    assert {c["variable"] for c in trust["condition"]} == {"aws:SourceAccount", "aws:SourceArn"}
    oidc = load("modules/github-oidc/main.tf")
    apply = next(
        d["aws_iam_policy_document"]["apply"]
        for d in oidc["data"]
        if "apply" in d.get("aws_iam_policy_document", {})
    )
    own = next(s for s in apply["statement"] if s.get("sid") == "OwnSchedules")
    assert own["resources"] == [
        "arn:aws:scheduler:*:${local.account}:schedule/default/${var.name}-*"
    ]


def test_a_failed_or_silent_erasure_run_alarms() -> None:
    filters = RUNNER["aws_cloudwatch_log_metric_filter.erasure"]
    assert filters["log_group_name"] == '${aws_cloudwatch_log_group.this["erasure"].name}'
    patterns = filters["for_each"]
    assert set(patterns) == {"ErasureRunsFinished", "ErasureRunsFailed"}
    for name, status in (("ErasureRunsFinished", "finished"), ("ErasureRunsFailed", "failed")):
        assert "erasure.run" in patterns[name] and status in patterns[name], name
    alarm = RUNNER["aws_cloudwatch_metric_alarm.erasure_runner"]
    assert alarm["alarm_actions"] == ["${var.alert_topic_arn}"]
    assert alarm["treat_missing_data"] == "breaching"  # a task that never ran logs nothing
    expression = alarm["metric_query"][0]["expression"]
    assert expression == "IF(FILL(failed, 0) > 0 OR FILL(finished, 0) < 1, 1, 0)"
    periods = [q["metric"][0]["period"] for q in alarm["metric_query"][1:]]
    assert periods == [86400, 86400]


def test_operator_5xx_or_no_healthy_task_alarms() -> None:
    alarm = RUNNER["aws_cloudwatch_metric_alarm.operator"]
    assert alarm["alarm_actions"] == ["${var.alert_topic_arn}"]
    metrics = {q["id"]: q["metric"][0] for q in alarm["metric_query"][1:]}
    assert metrics["errors"]["metric_name"] == "HTTPCode_Target_5XX_Count"
    assert metrics["healthy"]["metric_name"] == "HealthyHostCount"
    for metric in metrics.values():
        target_group = metric["dimensions"]["TargetGroup"]
        assert target_group == "${aws_lb_target_group.operator.arn_suffix}"


def test_customer_api_5xx_or_no_healthy_task_alarms() -> None:
    alarm = resources("modules/ecs/api_alarm.tf")["aws_cloudwatch_metric_alarm.api"]
    assert alarm["alarm_actions"] == ["${var.alert_topic_arn}"]
    assert alarm["treat_missing_data"] == "breaching"  # a load balancer that reports nothing
    problem, *rest = alarm["metric_query"]
    assert problem["expression"] == (
        "IF(FILL(errors, 0) + FILL(unanswered, 0) >= 5 OR FILL(healthy, 0) < 1, 1, 0)"
    )
    metrics = {q["id"]: q["metric"][0] for q in rest}
    # What the load balancer answers by itself (a timeout) has no target group.
    unanswered = metrics.pop("unanswered")
    assert unanswered["metric_name"] == "HTTPCode_ELB_5XX_Count"
    assert unanswered["dimensions"] == {"LoadBalancer": "${aws_lb.api.arn_suffix}"}
    assert metrics["errors"]["metric_name"] == "HTTPCode_Target_5XX_Count"
    assert metrics["healthy"]["metric_name"] == "HealthyHostCount"
    for metric in metrics.values():
        assert metric["dimensions"]["TargetGroup"] == "${aws_lb_target_group.api.arn_suffix}"


def test_only_the_check_from_outside_lives_in_virginia_and_it_asks_a_public_route() -> None:
    uptime = resources("modules/uptime/main.tf")
    assert set(uptime) == {
        "aws_route53_health_check.service",
        "aws_sns_topic.uptime",
        "aws_sns_topic_subscription.uptime",
        "aws_cloudwatch_metric_alarm.uptime",
    }
    check = uptime["aws_route53_health_check.service"]
    assert (check["type"], check["resource_path"], check["enable_sni"]) == (
        "HTTPS",
        "/api/v1/status",  # public, and it reads the database
        True,
    )
    assert "/api/v1/status" in create_app().openapi()["paths"]
    alarm = uptime["aws_cloudwatch_metric_alarm.uptime"]
    assert alarm["metric_name"] == "HealthCheckStatus"
    assert alarm["treat_missing_data"] == "breaching"
    assert alarm["alarm_actions"] == alarm["ok_actions"] == ["${aws_sns_topic.uptime.arn}"]


def test_the_check_from_outside_stays_out_of_the_customers_answer_times() -> None:
    rule = EDGE["aws_lb_listener_rule.status"]
    check = resources("modules/uptime/main.tf")["aws_route53_health_check.service"]
    assert rule["condition"][0]["path_pattern"][0]["values"] == [check["resource_path"]]
    assert rule["action"][0]["target_group_arn"] == "${aws_lb_target_group.status.arn}"
    # The operator's header decides first.
    assert rule["priority"] > OPERATOR["aws_lb_listener_rule.operator"]["priority"]
    groups = [b["target_group_arn"] for b in EDGE["aws_ecs_service.api"]["load_balancer"]]
    assert groups == ["${aws_lb_target_group.api.arn}", "${aws_lb_target_group.status.arn}"]


def test_slow_answers_alarm_at_the_limit_of_nfr_07() -> None:
    slow = resources("modules/ecs/api_alarm.tf")["aws_cloudwatch_metric_alarm.api_slow"]
    assert (slow["metric_name"], slow["extended_statistic"], slow["threshold"]) == (
        "TargetResponseTime",
        "p95",
        1.5,
    )
    assert slow["alarm_actions"] == ["${var.alert_topic_arn}"]


def test_a_page_that_broke_in_a_browser_alarms() -> None:
    api = resources("modules/ecs/api_alarm.tf")
    counted = api["aws_cloudwatch_log_metric_filter.page_faults"]
    assert counted["log_group_name"] == '${aws_cloudwatch_log_group.this["api"].name}'
    assert "$.event" in counted["pattern"] and "page.fault" in counted["pattern"]
    [metric] = counted["metric_transformation"]
    alarm = api["aws_cloudwatch_metric_alarm.page_faults"]
    assert (alarm["namespace"], alarm["metric_name"]) == (metric["namespace"], metric["name"])
    assert alarm["alarm_actions"] == ["${var.alert_topic_arn}"]


def test_a_database_running_out_of_space_and_a_dead_scan_result_alarm() -> None:
    alarms = resources("modules/platform/alarms.tf")
    storage = alarms["aws_cloudwatch_metric_alarm.database_storage"]
    assert (storage["metric_name"], storage["threshold"]) == ("FreeStorageSpace", 2 * 1024**3)
    assert storage["comparison_operator"] == "LessThanThreshold"
    # The instance's identifier is the module's name (modules/rds).
    assert storage["dimensions"] == {"DBInstanceIdentifier": "${var.name}"}
    assert RDS["aws_db_instance.this"]["identifier"] == "${var.name}"
    dead = alarms["aws_cloudwatch_metric_alarm.file_scans_dead"]
    assert dead["dimensions"] == {"QueueName": "${aws_sqs_queue.file_scans_dead.name}"}
    assert (dead["comparison_operator"], dead["threshold"]) == ("GreaterThanThreshold", 0)
    for alarm in (storage, dead):
        assert alarm["alarm_actions"] == ["${aws_sns_topic.alerts.arn}"]


# --- notification email (notifications spec PR 4, #223) ----------------------------------------


def test_only_the_worker_sends_and_only_as_the_notices_address() -> None:
    [send] = ECS_POLICIES["worker"]["dynamic"]
    assert send["statement"]["for_each"] == "${var.mail == null ? [] : [var.mail]}"
    [content] = send["statement"]["content"]
    assert content["actions"] == ["ses:SendEmail"]
    assert content["resources"] == [
        "${statement.value.identity_arn}",
        "${statement.value.configuration_set_arn}",
    ]
    assert content["condition"] == [
        {
            "test": "StringEquals",
            "variable": "ses:FromAddress",
            "values": ["${statement.value.from}"],
        }
    ]
    for name, policy in {**ECS_POLICIES, **OPERATOR_POLICIES}.items():
        if name != "worker":
            assert "ses:" not in json.dumps(policy), name


def test_mail_settings_and_the_unsubscribe_key_arrive_only_once_mail_is_enabled() -> None:
    (values,) = [b for b in PLATFORM_FILE["locals"] if "mail_environment" in b]
    unset = "${!local.mail_on ? {} : {"
    assert values["mail_environment"].startswith(unset)
    assert "ATESTA_SES_CONFIGURATION_SET" in values["mail_environment"]
    assert "ATESTA_MAIL_FROM" in values["mail_environment"]
    assert values["mail_on"] == "${var.mail_domain != null && var.mail_enabled}"
    # A listed secret without a value stops the task, so the key is listed only once mail is on.
    assert values["mail_secrets"].startswith(unset)
    assert "aws_secretsmanager_secret.notifications_key.arn" in values["mail_secrets"]
    platform = {k: v for m in PLATFORM_FILE["module"] for k, v in m.items()}
    for service in ("api", "worker"):
        assert "local.mail_secrets" in platform["ecs"]["secrets"][service], service
    assert "local.mail_environment" in values["app_environment"]
    key = PLATFORM["aws_secretsmanager_secret.notifications_key"]
    assert key["kms_key_id"] == "${module.kms.secrets_key_arn}"


def test_the_two_mail_identities_never_share_a_mail_from_domain() -> None:
    """One MX record per MAIL FROM domain (AWS): a shared label would break one region."""
    variables = {k: v for b in load("modules/ses/main.tf")["variable"] for k, v in b.items()}
    platform = {k: v for m in PLATFORM_FILE["module"] for k, v in m.items()}
    assert "mail_from_label" not in _modules("prod")["ses_cognito"]
    label = platform["ses_notifications"]["mail_from_label"]
    assert label != variables["mail_from_label"]["default"]
    assert _modules("dev")["platform"]["mail_enabled"] == "${var.mail_enabled}"


# DNS firewall (scanner-connectors spec, issue 458): security groups do not filter Amazon DNS.

DNS = resources("modules/network/dns.tf")


def _allowed_domains() -> list[str]:
    (block,) = load("modules/network/dns.tf")["locals"]
    assert "../../egress/dns.json" in block["dns_allowlist"]
    assert "local.dns_platform" in block["dns_allowlist"]
    reached: list[str] = json.loads((INFRA / "egress/dns.json").read_text())
    return sorted({*block["dns_platform"], *reached})


def test_every_provider_host_the_proxy_reaches_is_on_the_dns_allowlist() -> None:
    """A host added to envoy.yaml alone would stop resolving once the final rule blocks."""
    envoy = (INFRA / "egress/envoy.yaml").read_text()
    hosts = set(re.findall(r"socket_address: \{ address: ([a-z0-9.-]+), port_value: 443", envoy))
    assert "graph.microsoft.com" in hosts
    platform = [
        "*.amazonaws.com",
        "*.auth.${data.aws_region.current.region}.amazoncognito.com",
        "egress.${var.name}.internal",
        "www.googleapis.com",  # Google's sign-in keys: the API reads them, no scan task does
    ]
    domains = _allowed_domains()
    wide = [name[1:] for name in domains if name.startswith("*.")]
    assert set(platform) <= set(domains)
    # Every fixed host, by its own name or under a listed domain; test_egress.py has the families.
    assert not [h for h in hosts if h not in domains and not h.endswith(tuple(wide))]
    # And nothing the proxy does not reach.
    families = {
        "*.auth0.com",
        "*.backblazeb2.com",
        "*.jamfcloud.com",
        "*.okta-emea.com",
        "*.okta.com",
        "*.oktapreview.com",
        "*.vault.azure.net",
    }
    assert set(domains) - hosts - set(platform) == families


def test_dns_answers_the_allowlist_first_and_everything_else_meets_the_final_rule() -> None:
    allow = DNS["aws_route53_resolver_firewall_rule.allow"]
    rest = DNS["aws_route53_resolver_firewall_rule.rest"]
    group = "${aws_route53_resolver_firewall_rule_group.this.id}"
    assert allow["firewall_rule_group_id"] == rest["firewall_rule_group_id"] == group
    assert allow["priority"] < rest["priority"]  # the lowest number is evaluated first
    assert allow["action"] == "ALLOW"
    # Microsoft and Google answer with CNAME chains; only the name asked for is ours to list.
    assert allow["firewall_domain_redirection_action"] == "TRUST_REDIRECTION_DOMAIN"
    assert (
        DNS["aws_route53_resolver_firewall_domain_list.allow"]["domains"]
        == "${local.dns_allowlist}"
    )
    assert DNS["aws_route53_resolver_firewall_domain_list.rest"]["domains"] == ["*"]
    assert rest["action"] == "${var.dns_firewall_action}"
    assert rest["block_response"] == '${var.dns_firewall_action == "BLOCK" ? "NODATA" : null}'
    association = DNS["aws_route53_resolver_firewall_rule_group_association.this"]
    assert association["vpc_id"] == "${aws_vpc.this.id}"


def test_the_final_dns_rule_alerts_until_the_owner_switches_it() -> None:
    variable = {k: v for b in load("modules/network/dns.tf")["variable"] for k, v in b.items()}
    action = variable["dns_firewall_action"]
    assert action["default"] == "ALERT"
    assert action["validation"][0]["condition"] == (
        '${contains(["ALERT", "BLOCK"], var.dns_firewall_action)}'
    )
    platform = {k: v for m in PLATFORM_FILE["module"] for k, v in m.items()}
    assert platform["network"]["dns_firewall_action"] == "${var.dns_firewall_action}"
    for env in ("dev", "prod"):
        assert _modules(env)["platform"]["dns_firewall_action"] == "ALERT", env
    # While it only alerts, a firewall outage must not stop DNS; once it blocks, it fails closed.
    config = DNS["aws_route53_resolver_firewall_config.this"]
    assert (
        config["firewall_fail_open"]
        == '${var.dns_firewall_action == "BLOCK" ? "DISABLED" : "ENABLED"}'
    )


def test_dns_queries_are_logged_encrypted() -> None:
    log = DNS["aws_cloudwatch_log_group.dns"]
    assert log["kms_key_id"] == "${var.logs_key_arn}"
    assert log["retention_in_days"] == "${var.log_retention_days}"
    config = DNS["aws_route53_resolver_query_log_config.this"]
    assert config["destination_arn"] == "${aws_cloudwatch_log_group.dns.arn}"
    association = DNS["aws_route53_resolver_query_log_config_association.this"]
    assert association["resource_id"] == "${aws_vpc.this.id}"


# The IAM prefix behind each resource type, longest match first.
SERVICES = {
    "aws_budgets_": "budgets",
    "aws_cloudfront_": "cloudfront",
    "aws_cloudwatch_event_": "events",
    "aws_cloudwatch_log_": "logs",
    "aws_cloudwatch_dashboard": "cloudwatch",
    "aws_cloudwatch_metric_alarm": "cloudwatch",
    "aws_cognito_": "cognito-idp",
    "aws_db_": "rds",
    "aws_ecr_": "ecr",
    "aws_ecs_": "ecs",
    "aws_eip": "ec2",
    "aws_flow_log": "ec2",
    "aws_guardduty_": "guardduty",
    "aws_iam_": "iam",
    "aws_internet_gateway": "ec2",
    "aws_kms_": "kms",
    "aws_lb": "elasticloadbalancing",
    "aws_nat_gateway": "ec2",
    "aws_route53_health_check": "route53",
    "aws_route53_resolver_": "route53resolver",
    "aws_route_table": "ec2",
    "aws_s3_": "s3",
    "aws_scheduler_": "scheduler",
    "aws_secretsmanager_": "secretsmanager",
    "aws_security_group": "ec2",
    "aws_service_discovery_": "servicediscovery",
    "aws_sesv2_": "ses",
    "aws_sns_": "sns",
    "aws_sqs_": "sqs",
    "aws_subnet": "ec2",
    "aws_vpc": "ec2",
}


def _apply_statements() -> dict[str, dict[str, Any]]:
    (document,) = [
        d["aws_iam_policy_document"]["apply"]
        for d in load("modules/github-oidc/main.tf")["data"]
        if "apply" in d.get("aws_iam_policy_document", {})
    ]
    return {s["sid"]: s for s in document["statement"]}


def test_the_apply_role_reaches_every_service_the_modules_create() -> None:
    granted = {a.split(":")[0] for s in _apply_statements().values() for a in s["actions"]}
    files = [p for d in ("modules", "envs") for p in sorted((INFRA / d).rglob("*.tf"))]
    kinds = {
        name.split(".")[0]
        for path in files
        if ".terraform" not in path.parts
        for name in resources(str(path.relative_to(INFRA)))
        if name.startswith("aws_")
    }
    assert "aws_sns_topic" in kinds
    for kind in sorted(kinds):
        matches = [prefix for prefix in SERVICES if kind.startswith(prefix)]
        assert matches, f"{kind}: map it to its IAM prefix, and grant that to the apply role"
        assert SERVICES[max(matches, key=len)] in granted, kind


def test_the_apply_role_changes_health_checks_and_never_the_hosted_zones_with_them() -> None:
    statements = _apply_statements()
    assert statements["CreateHealthChecks"]["actions"] == ["route53:CreateHealthCheck"]
    assert statements["HealthChecks"]["resources"] == ["arn:aws:route53:::healthcheck/*"]
    # Tags on "*" would reach the hosted zones too.
    wide = {a for s in statements.values() if s["resources"] == ["*"] for a in s["actions"]}
    assert "route53:ChangeTagsForResource" not in wide


def test_the_apply_role_manages_dns_names_and_topics_no_wider_than_needed() -> None:
    statements = _apply_statements()
    assert statements["OwnTopics"]["resources"] == ["arn:aws:sns:*:${local.account}:${var.name}-*"]
    dns = statements["PrivateDns"]["actions"]
    # AWS Cloud Map API permissions reference: what CreatePrivateDnsNamespace needs.
    assert {
        "route53:CreateHostedZone",
        "route53:GetHostedZone",
        "route53:ListHostedZonesByName",
    } == {a for a in dns if a.startswith("route53:")}
    # Never resolver endpoints or forwarding rules, which would carry DNS around the firewall.
    assert "route53resolver:*" not in dns
    assert not any("Endpoint" in a or "ResolverRule" in a for a in dns)
    linked = statements["ServiceLinkedRoles"]["condition"][0]["values"]
    assert "route53resolver.amazonaws.com" in linked  # query logging


# --- nothing is paid for before it is used (issue 781) ------------------------------------------


def test_the_ways_out_exist_only_while_the_services_do() -> None:
    platform = {k: v for m in PLATFORM_FILE["module"] for k, v in m.items()}
    assert platform["network"]["ways_out"] == (
        "${var.awake && var.images != null && var.edge != null}"
    )
    (count,) = [b["nat_count"] for b in load("modules/network/main.tf")["locals"] if "zones" in b]
    assert count == "${!var.ways_out ? 0 : var.nat_per_az ? 2 : 1}"
    for name in ("aws_eip.nat", "aws_nat_gateway.this"):
        assert NETWORK[name]["count"] == "${local.nat_count}"
    # The migration pulls its image through the endpoints, so they come before it.
    deploy = (WORKFLOWS / "deploy.yml").read_text()
    network = deploy.index("-target=module.platform.module.network")
    assert network < deploy.index("aws ecs run-task")


def test_only_dev_sleeps_and_asleep_it_runs_no_task() -> None:
    assert _modules("dev")["platform"]["awake"] == "${var.awake}"
    assert "awake" not in _modules("prod")["platform"]
    assert "awake" not in {k for b in load("envs/prod/main.tf")["variable"] for k in b}
    for services in (ECS, EDGE, OPERATOR):
        for name, service in services.items():
            if name.startswith("aws_ecs_service."):
                assert service["desired_count"].startswith("${var.awake ? "), name
                assert service["desired_count"].endswith(" : 0}"), name
    assert RUNNER["aws_scheduler_schedule.erasure"]["state"] == (
        '${var.awake ? "ENABLED" : "DISABLED"}'
    )
    api = resources("modules/ecs/api_alarm.tf")
    alarms = {k: v for r in (ECS, RUNNER, api) for k, v in r.items() if "metric_alarm" in k}
    assert len(alarms) == 6
    assert all(alarm["actions_enabled"] == "${var.awake}" for alarm in alarms.values())


def test_a_scan_result_waits_as_long_as_sqs_allows() -> None:
    assert PLATFORM["aws_sqs_queue.file_scans"]["message_retention_seconds"] == 1209600


def test_the_deploy_that_wakes_dev_waits_for_it_and_rearms_its_alarms() -> None:
    (job,) = yaml.safe_load((WORKFLOWS / "deploy.yml").read_text())["jobs"].values()
    names = [s.get("name") for s in job["steps"]]
    order = ["Alarms that were off", "Apply", "Services are up", "Smoke", "Rearm the alarms"]
    assert [n for n in names if n in order] == order


def test_flow_logs_cost_less_and_lose_neither_traffic_key_nor_retention() -> None:
    group = NETWORK["aws_cloudwatch_log_group.flow"]
    assert group["log_group_class"] == "INFREQUENT_ACCESS"
    assert group["kms_key_id"] == "${var.logs_key_arn}"
    assert group["retention_in_days"] == "${var.log_retention_days}"
    assert NETWORK["aws_flow_log.this"]["traffic_type"] == "ALL"


def test_only_replaced_site_files_expire() -> None:
    (rule,) = WEB["aws_s3_bucket_lifecycle_configuration.site"]["rule"]
    assert rule["noncurrent_version_expiration"] == [{"noncurrent_days": 90}]
    assert rule["expiration"] == [{"expired_object_delete_marker": True}]  # never the site itself


def test_the_worker_has_the_memory_an_ingest_needs() -> None:
    task = ECS["aws_ecs_task_definition.this"]
    assert task["cpu"] == "256"
    assert task["memory"] == '${each.key == "worker" ? "1024" : "512"}'


def test_a_deploy_that_puts_dev_to_sleep_skips_only_what_needs_it_awake() -> None:
    (job,) = yaml.safe_load((WORKFLOWS / "deploy.yml").read_text())["jobs"].values()
    awake = "steps.settings.outputs.awake == 'true'"
    assert [s["name"] for s in job["steps"] if s.get("if") == awake] == [
        "Run migrations",
        "Services are up",
        "Smoke",
        "Rearm the alarms",
    ]


@pytest.mark.parametrize(
    ("env", "awake", "accepted"),
    [
        ("dev", "", True),
        ("dev", '"awake": false,', True),
        ("dev", '"awake": true,', True),
        ("dev", '"awake": "true",', False),
        ("dev", '"awake": null,', False),
        ("prod", "", True),
        ("prod", '"awake": false,', False),
    ],
)
def test_a_deploy_refuses_awake_where_it_could_skip_the_migrations(
    tmp_path: Path, env: str, awake: str, accepted: bool
) -> None:
    (job,) = yaml.safe_load((WORKFLOWS / "deploy.yml").read_text())["jobs"].values()
    (step,) = [s for s in job["steps"] if s.get("id") == "settings"]
    edge = '"edge": {"aliases": ["a"], "admin_aliases": ["b"], "api_origin_domain": "c"}'
    out = tmp_path / "out"
    done = subprocess.run(  # noqa: S603  the step of our own workflow
        ["/bin/bash", "-eo", "pipefail", "-c", step["run"]],
        cwd=tmp_path,
        env={
            "PATH": os.environ["PATH"],
            "TOFU": "echo",
            "DEPLOY_ENV": env,
            "TFVARS_JSON": "{" + awake + edge + "}",
            "GITHUB_OUTPUT": str(out),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert (done.returncode == 0) is accepted, done.stdout + done.stderr
    if accepted:
        assert out.read_text() == f"awake={'false' if 'false' in awake else 'true'}\n"
