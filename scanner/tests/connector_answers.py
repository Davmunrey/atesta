"""What each vendor would answer, twice: an account in order and one that is not.

Hand-written from the vendors' documented fields, no real account. Every definition needs an
entry here (test_connector_definitions). `None` in `bad` means the answer does not change.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

NOW = datetime(2026, 12, 25, 12, tzinfo=UTC)
RECENT = (NOW - timedelta(days=3)).isoformat().replace("+00:00", "Z")
OLD = (NOW - timedelta(days=200)).isoformat().replace("+00:00", "Z")
MILLIS = 1000
HEADERS = "headers"  # what a vendor says in every answer's headers, beside its paths


def as_sent(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.MockTransport:
    """A vendor's answer as it travels: httpx.Response(json=...) comes already read."""

    def answer(request: httpx.Request) -> httpx.Response:
        made = handler(request)
        if not made.is_stream_consumed:
            return made
        return httpx.Response(
            made.status_code, headers=made.headers, stream=httpx.ByteStream(made.content)
        )

    return httpx.MockTransport(answer)


def ms(days: int) -> int:
    return int((NOW - timedelta(days=days)).timestamp()) * MILLIS


def sentry(good: bool) -> dict[str, Any]:
    return {
        "/api/0/organizations/acme/": {
            "id": "7",
            "access": ["org:read", "member:read"],
            "require2FA": good,
        },
        "/api/0/organizations/acme/members/": [
            {
                "id": "1",
                "email": "a@fixture.example",
                "orgRole": "owner" if good else "member",
                "pending": False,
                "expired": False,
                "user": {"has2fa": good},
            },
            {
                "id": "2",
                "email": "b@fixture.example",
                "orgRole": "member",
                "pending": True,
                "expired": not good,
                "user": None,
            },
        ],
    }


def launchdarkly(good: bool) -> dict[str, Any]:
    return {
        "/api/v2/caller-identity": {"accountId": "acc-1"},
        "/api/v2/members": {
            "items": [
                {
                    "_id": str(n),
                    "email": f"{n}@fixture.example",
                    "role": "admin" if not good or n == 0 else "reader",
                    "_pendingInvite": False,
                    "_lastSeen": ms(3 if good else 200),
                }
                for n in range(6)
            ]
        },
    }


def meraki(good: bool) -> dict[str, Any]:
    root = "/api/v1/organizations/123"
    return {
        root: {"id": "123"},
        f"{root}/loginSecurity": {
            "enforceTwoFactorAuth": good,
            "enforceAccountLockout": good,
            "enforceIdleTimeout": good,
        },
        f"{root}/admins": [
            {
                "id": str(n),
                "email": f"{n}@fixture.example",
                "accountStatus": "ok",
                "authenticationMethod": "Email",
                "twoFactorAuthEnabled": good,
                "orgAccess": "full" if not good or n == 0 else "read-only",
            }
            for n in range(5)
        ],
    }


def hetzner(good: bool) -> dict[str, Any]:
    return {
        "/v1/servers": {
            "servers": [
                {
                    "id": 42,
                    "name": "web",
                    "backup_window": "22-02" if good else None,
                    "protection": {"delete": good},
                    "public_net": {"firewalls": [{"id": 1, "status": "applied"}] if good else []},
                }
            ]
        }
    }


def tailscale(good: bool) -> dict[str, Any]:
    root = "/api/v2/tailnet/T123"
    return {
        "/api/v2/oauth/token": {
            "access_token": "short-lived",
            "scope": "devices:core:read users:read feature_settings:read",
        },
        f"{root}/settings": {"devicesApprovalOn": good},
        f"{root}/users": {
            "users": [
                {
                    "id": "u1",
                    "loginName": "a@fixture.example",
                    "type": "member",
                    "status": "active",
                    "role": "owner" if good else "member",
                    "lastSeen": RECENT if good else OLD,
                }
            ]
        },
        f"{root}/devices": {
            "devices": [
                {
                    "nodeId": "n1",
                    "name": "laptop.tail.example",
                    "isExternal": False,
                    "keyExpiryDisabled": not good,
                    "updateAvailable": not good,
                }
            ]
        },
    }


def fastly(good: bool) -> dict[str, Any]:
    return {
        "/tokens/self": {"scope": "global:read"},
        "/customer/abc": {"id": "abc", "force_2fa": good},
        "/customer/abc/users": [
            {
                "id": "u1",
                "login": "a@fixture.example",
                "role": "superuser" if good else "user",
                "two_factor_auth_enabled": good,
            }
        ],
    }


def buildkite(good: bool) -> dict[str, Any]:
    return {
        "/v2/access-token": {"scopes": ["read_organizations"]},
        "/v2/organizations/acme": {"id": "org-1"},
        "/v2/organizations/acme/members": [
            {
                "id": "m1",
                "email": "a@fixture.example",
                "role": "admin" if good else "member",
                "sso_mode": "required" if good else "optional",
            }
        ],
    }


def datadog(good: bool) -> dict[str, Any]:
    return {
        "/api/v2/current_user": {"data": {"relationships": {"org": {"data": {"id": "org-1"}}}}},
        "/api/v2/users": {
            "data": [
                {
                    "id": "u1",
                    "attributes": {
                        "email": "a@fixture.example",
                        "disabled": False,
                        "service_account": False,
                        "status": "Active",
                        "mfa_enabled": good,
                        "last_login_time": RECENT if good else OLD,
                    },
                }
            ]
        },
    }


def cloudflare(good: bool) -> dict[str, Any]:
    root = "/client/v4/accounts/" + "a" * 32
    return {
        root: {"result": {"id": "a" * 32, "settings": {"enforce_twofactor": good}}},
        f"{root}/members": {
            "result": [
                {
                    "id": "m1",
                    "status": "accepted",
                    "roles": [{"id": "r1", "name": "Administrator"}],
                    "user": {
                        "email": "a@fixture.example",
                        "two_factor_authentication_enabled": good,
                    },
                }
            ]
        },
    }


def gitlab(good: bool) -> dict[str, Any]:
    return {
        "/api/v4/personal_access_tokens/self": {"scopes": ["read_api"]},
        "/api/v4/groups/acme%2Fplatform": {
            "id": 9,
            "require_two_factor_authentication": good,
        },
        "/api/v4/groups/acme%2Fplatform/projects": [
            {
                "id": 5,
                "path_with_namespace": "acme/platform/web",
                "only_allow_merge_if_pipeline_succeeds": good,
            }
        ],
        "/api/v4/projects/5/protected_branches": [{"id": 1, "allow_force_push": not good}],
    }


def auth0(good: bool) -> dict[str, Any]:
    root = "/api/v2"
    return {
        "/oauth/token": {
            "access_token": "short-lived",
            "scope": "read:attack_protection read:guardian_factors read:log_streams",
        },
        f"{root}/attack-protection/brute-force-protection": {
            "enabled": good,
            "shields": ["block", "user_notification"],
        },
        f"{root}/attack-protection/breached-password-detection": {"enabled": good},
        f"{root}/attack-protection/suspicious-ip-throttling": {"enabled": good},
        f"{root}/guardian/factors": [
            {"name": "sms", "enabled": True},
            {"name": "otp", "enabled": good},
        ],
        f"{root}/log-streams": [{"id": "l1", "status": "active" if good else "paused"}],
    }


def digitalocean(good: bool) -> dict[str, Any]:
    return {
        "/v2/account": {"account": {"team": {"uuid": "team-1"}}},
        "/v2/droplets": {
            "droplets": [{"id": 3, "name": "web", "features": ["backups"] if good else []}]
        },
    }


def sendgrid(good: bool) -> dict[str, Any]:
    return {
        "/v3/scopes": {
            "scopes": [
                *("teammates.read", "user.settings.enforced_tls.read", "user.username.read"),
                *("2fa_required", "sender_verification_eligible"),  # SendGrid adds them itself
            ]
        },
        "/v3/user/username": {"username": "acme", "user_id": 1},
        "/v3/user/settings/enforced_tls": {"require_tls": good},
        "/v3/teammates": {
            "result": [
                {
                    "username": "a",
                    "email": "a@fixture.example",
                    "user_type": "owner" if good else "teammate",
                }
            ]
        },
    }


def slack(good: bool) -> dict[str, Any]:
    def user(n: int, **more: Any) -> dict[str, Any]:
        return {
            "id": f"U{n}",
            "name": f"u{n}",
            "profile": {"email": f"{n}@fixture.example"},
            "is_bot": False,
            "has_2fa": good,
            **more,
        }

    return {
        HEADERS: {"x-oauth-scopes": "identify,users:read"},
        "/api/auth.test": {"ok": True, "team_id": "T1"},
        "/api/users.list": {
            "ok": True,
            "members": [
                {"id": "USLACKBOT", "name": "slackbot", "is_bot": False},
                {"id": "B1", "name": "bot", "is_bot": True},
                *(user(n, deleted=False, is_admin=n == 0 or not good) for n in range(6)),
                user(9, deleted=True, has_2fa=False),
            ],
            "response_metadata": {"next_cursor": ""},
        },
    }


def zoom(good: bool) -> dict[str, Any]:
    return {
        "/oauth/token": {
            "access_token": "short-lived",
            "scope": "account:read:settings:admin user:read:list_users:admin",
        },
        "/v2/accounts/me/settings": {
            "security": {
                "sign_in_with_two_factor_auth": "all" if good else "group",
                "sign_again_period_for_inactivity_on_web": 30 if good else 0,
                "password_requirement": {"minimum_password_length": 12 if good else 8},
            }
        },
        "/v2/users": {
            "users": [
                {"id": "1", "email": "a@fixture.example", "last_login_time": RECENT},
                {"id": "2", "email": "b@fixture.example", "last_login_time": RECENT},
            ]
            if good
            else [{"id": "1", "email": "a@fixture.example"}],
            "next_page_token": "",
        },
    }


def mongodbatlas(good: bool) -> dict[str, Any]:
    root, project = "/api/atlas/v2", "/api/atlas/v2/groups/p1"
    org = f"{root}/orgs/{'a' * 24}"
    return {
        root: {"apiKey": {"roles": [{"orgId": "a" * 24, "roleName": "ORG_READ_ONLY"}]}},
        org: {"id": "a" * 24, "name": "acme"},
        f"{org}/settings": {"multiFactorAuthRequired": good, "apiAccessListRequired": good},
        f"{org}/users": {
            "results": [
                {
                    "id": "u1",
                    "username": "a@fixture.example",
                    "lastAuth": RECENT if good else OLD,
                    "roles": [{"orgId": "a" * 24, "roleName": "ORG_MEMBER"}],
                }
            ]
        },
        f"{org}/groups": {"results": [{"id": "p1", "name": "production"}]},
        f"{project}/accessList": {
            "results": [
                {"groupId": "p1", "awsSecurityGroup": "sg-1"},
                {"groupId": "p1", "cidrBlock": "203.0.113.0/24" if good else "0.0.0.0/0"},
            ]
        },
        f"{project}/clusters": {
            "results": [
                {
                    "id": "c1",
                    "name": "main",
                    "paused": False,
                    "backupEnabled": good,
                    "terminationProtectionEnabled": good,
                }
            ]
        },
    }


def linode(good: bool) -> dict[str, Any]:
    database = {
        "id": 5,
        "label": "db",
        "allow_list": ["203.0.113.0/24"] if good else ["0.0.0.0/0"],
    }
    return {
        HEADERS: {
            "x-oauth-scopes": "account:read_only databases:read_only firewall:read_only"
            " linodes:read_only"
        },
        "/v4/account": {"euuid": "E-1"},
        "/v4/account/users": {
            "data": [
                {
                    "username": f"u{n}",
                    "email": f"{n}@fixture.example",
                    "tfa_enabled": good,
                    "restricted": good and n > 0,
                    "last_login": {"login_datetime": RECENT[:19]} if good else None,
                }
                for n in range(6)
            ]
        },
        "/v4/linode/instances": {
            "data": [
                {
                    "id": 1,
                    "label": "web",
                    "lke_cluster_id": None,
                    "backups": {"enabled": good},
                    "disk_encryption": "enabled" if good else "disabled",
                },
                {"id": 2, "label": "node", "lke_cluster_id": 7, "backups": {"enabled": False}},
            ]
        },
        "/v4/networking/firewalls": {
            "data": [
                {
                    "id": 3,
                    "label": "edge",
                    "status": "enabled",
                    "rules": {"inbound_policy": "DROP" if good else "ACCEPT"},
                }
            ]
        },
        "/v4/databases/mysql/instances": {"data": [database]},
        "/v4/databases/postgresql/instances": {"data": [database]},
    }


MIST_ORG = "11111111-0000-4000-8000-000000000001"


def mist(good: bool) -> dict[str, Any]:
    policy = {"enabled": True, "min_length": 12, "requires_two_factor_auth": True}
    return {
        "/api/v1/self": {"privileges": [{"scope": "org", "org_id": MIST_ORG, "role": "read"}]},
        f"/api/v1/orgs/{MIST_ORG}": {"id": MIST_ORG},
        f"/api/v1/orgs/{MIST_ORG}/setting": (
            {"password_policy": policy, "ui_idle_timeout": 30} if good else {}
        ),
    }


def netbird(good: bool) -> dict[str, Any]:
    def user(n: int) -> dict[str, Any]:
        return {
            "id": f"u{n}",
            "email": f"{n}@fixture.example",
            "role": "admin" if n == 0 or not good else "user",
            "status": "active",
            "is_blocked": False,
            "last_login": RECENT if good else OLD,
        }

    return {
        "/api/users/current": {"id": "s1", "role": "auditor", "is_service_user": True},
        "/api/accounts": [
            {
                "id": "acc1",
                "domain": "acme.example",
                "settings": {
                    "peer_login_expiration_enabled": good,
                    "extra": {"peer_approval_enabled": good},
                },
            }
        ],
        "/api/users": [user(n) for n in range(6)],
        "/api/setup-keys": [
            {
                "id": "k1",
                "name": "servers",
                "valid": True,
                "type": "reusable",
                "usage_limit": 5 if good else 0,
            }
        ],
    }


def gitguardian(good: bool) -> dict[str, Any]:
    return {
        "/v1/api_tokens/self": {
            "workspace_id": 7,
            "scopes": ["incidents:read", "members:read"],
        },
        "/v1/members": [
            {
                "id": n,
                "email": f"{n}@fixture.example",
                "active": True,
                "access_level": "manager" if n == 0 or not good else "member",
                "last_login": RECENT if good else None,
            }
            for n in range(6)
        ],
        "/v1/incidents/secrets": [
            {
                "id": 1,
                "incident_name": "Generic password",
                "status": "RESOLVED" if good else "TRIGGERED",
                "validity": "valid",
            }
        ],
    }


def posthog(good: bool) -> dict[str, Any]:
    return {
        "/api/personal_api_keys/@current/": {
            "scopes": ["organization:read", "organization_member:read"]
        },
        "/api/organizations/@current/": {"id": "o1", "name": "acme", "enforce_2fa": good or None},
        "/api/organizations/@current/members/": {
            "results": [
                {
                    "id": f"m{n}",
                    "user": {"email": f"{n}@fixture.example"},
                    "level": 15 if n == 0 or not good else 1,
                    "is_2fa_enabled": good,
                }
                for n in range(6)
            ]
        },
    }


def ninjaone(good: bool) -> dict[str, Any]:
    # `after` pages end at a short one; the queries' cursor keeps its name.
    return {
        "/ws/oauth/token": {"access_token": "short-lived", "scope": "monitoring"},
        "/v2/users": [
            {
                "id": 1,
                "invitationStatus": "REGISTERED",
                "email": "a@fixture.example",
                "enabled": True,
                "administrator": good,
                "mfaConfigured": good,
            }
        ],
        "/v2/organizations": [
            {"id": 1, "name": "acme", "nodeApprovalMode": "MANUAL" if good else "AUTOMATIC"}
        ],
        "/v2/devices": [
            {
                "id": 7,
                "systemName": "laptop",
                "approvalStatus": "APPROVED",
                "lastContact": ms(3 if good else 200) / MILLIS,
            }
        ],
        "/v2/queries/device-health": {
            "cursor": {"name": "c1", "offset": 0, "count": 1},
            "results": [
                {
                    "deviceId": 7,
                    "activeThreatsCount": 0 if good else 1,
                    "failedOSPatchesCount": 0 if good else 2,
                    "criticalVulnerabilityCount": 0 if good else 3,
                }
            ],
        },
    }


def jamf(good: bool) -> dict[str, Any]:
    mac = {
        "id": "1",
        "general": {
            "name": "mac",
            "remoteManagement": {"managed": True},
            "lastContact": RECENT if good else OLD,
        },
        "diskEncryption": {
            "bootPartitionEncryptionDetails": {
                "partitionFileVault2State": "ENCRYPTED" if good else "UNKNOWN"
            }
        },
        "security": {
            "firewallEnabled": good,
            "sipStatus": "ENABLED" if good else "DISABLED",
            "gatekeeperStatus": "APP_STORE",
            "autoLoginDisabled": good,
        },
    }
    unmanaged = {"id": "2", "general": {"name": "old", "remoteManagement": {"managed": False}}}
    return {
        "/api/v1/oauth/token": {"access_token": "short-lived"},
        "/api/v1/auth": {
            "account": {"privilegesBySite": {"-1": ["Read Computers", "Read SSO Settings"]}}
        },
        "/api/v3/sso": {"ssoEnabled": good},
        "/api/v4/computers-inventory": {"totalCount": 2, "results": [mac, unmanaged]},
    }


def knowbe4(good: bool) -> dict[str, Any]:
    when = RECENT if good else OLD
    return {
        "/v1/account": {"name": "Acme", "type": "paid"},
        "/v1/users": [
            {"id": 1, "email": "a@fixture.example", "last_sign_in": when if good else None}
        ],
        "/v1/training/campaigns": [
            {"campaign_id": 1, "start_date": when if good else "2024-01-01T00:00:00.000Z"}
        ],
        "/v1/phishing/campaigns": [
            {"campaign_id": 1, "last_run": when},
            {"campaign_id": 2, "last_run": None},  # planned, not run yet
        ],
    }


def backblaze(good: bool) -> dict[str, Any]:
    root = "/b2api/v4"
    reads = ["listBuckets", "readBucketEncryption", "readBucketRetentions", "listKeys"]
    storage = {"apiUrl": "https://api003.backblazeb2.com", "allowed": {"capabilities": reads}}
    mode = {"mode": "SSE-B2", "algorithm": "AES256"} if good else {"mode": None}
    return {
        f"{root}/b2_authorize_account": {
            "accountId": "12f6",
            "authorizationToken": "short-lived",
            "apiInfo": {"storageApi": storage},
        },
        f"{root}/b2_list_buckets": {
            "buckets": [
                {
                    "bucketId": "b1",
                    "bucketName": "backups",
                    "bucketType": "allPrivate" if good else "allPublic",
                    "defaultServerSideEncryption": {
                        "isClientAuthorizedToRead": True,
                        "value": mode,
                    },
                    "fileLockConfiguration": {
                        "isClientAuthorizedToRead": True,
                        "value": {"isFileLockEnabled": good},
                    },
                }
            ]
        },
        f"{root}/b2_list_keys": {
            "keys": [
                {
                    "applicationKeyId": "k1",
                    "keyName": "atesta",
                    "capabilities": reads if good else [*reads, "writeKeys"],
                    "expirationTimestamp": ms(-300) if good else None,
                }
            ],
            "nextApplicationKeyId": None,
        },
    }


ACCOUNTS: dict[str, dict[str, str]] = {
    "sentry": {"region": "de", "organization": "acme"},
    "launchdarkly": {},
    "meraki": {"organization": "123"},
    "hetzner": {"project": "Producción web"},
    "tailscale": {"tailnet": "T123"},
    "fastly": {"customer": "abc"},
    "buildkite": {"organization": "acme"},
    "datadog": {"site": "datadoghq.eu"},
    "cloudflare": {"account": "a" * 32},
    "gitlab": {"group": "acme/platform"},
    "auth0": {"tenant": "acme", "region": "eu.auth0.com"},
    "digitalocean": {},
    "sendgrid": {"host": "api.eu.sendgrid.com"},
    "slack": {},
    "zoom": {"account_id": "acme-account-1"},
    "mongodbatlas": {"organization": "a" * 24},
    "linode": {},
    "mist": {"host": "api.eu.mist.com", "organization": MIST_ORG},
    "netbird": {},
    "gitguardian": {"host": "api.eu1.gitguardian.com"},
    "posthog": {"region": "eu"},
    "ninjaone": {"host": "eu.ninjarmm.com", "client_id": "atesta-client"},
    "jamf": {"server": "acme"},
    "knowbe4": {"host": "eu.api.knowbe4.com"},
    "backblaze": {},
}
ANSWERS = {
    f.__name__: f
    for f in (
        *(sentry, launchdarkly, meraki, hetzner, tailscale, fastly, buildkite),
        *(datadog, cloudflare, gitlab, auth0, digitalocean, sendgrid),
        *(slack, zoom, mongodbatlas, linode, mist, netbird, gitguardian, posthog),
        *(ninjaone, jamf, knowbe4, backblaze),
    )
}
