"""What each vendor would answer, twice: an account in order and one that is not.

Hand-written from the vendors' documented fields, no real account. Every definition needs an
entry here (test_connector_definitions). `None` in `bad` means the answer does not change.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

NOW = datetime(2026, 12, 25, 12, tzinfo=UTC)
RECENT = (NOW - timedelta(days=3)).isoformat().replace("+00:00", "Z")
OLD = (NOW - timedelta(days=200)).isoformat().replace("+00:00", "Z")
MILLIS = 1000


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
            "scopes": ["teammates.read", "user.settings.enforced_tls.read", "user.username.read"]
        },
        "/v3/user/username": {"username": "acme", "user_id": 1},
        "/v3/user/settings/enforced_tls": {"require_tls": good},
        "/v3/teammates": {
            "result": [{"username": "a", "user_type": "owner" if good else "teammate"}]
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
}
ANSWERS = {
    f.__name__: f
    for f in (
        *(sentry, launchdarkly, meraki, hetzner, tailscale, fastly, buildkite),
        *(datadog, cloudflare, gitlab, auth0, digitalocean, sendgrid),
    )
}
