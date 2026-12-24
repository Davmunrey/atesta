"""Where email goes and who it comes from (notifications spec; issue 386).

Configured once per process: the worker from its environment, tests with a MemoryMailer. With
no configuration every delivery ends `suppressed` and nothing is sent.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from atesta_api.modules.notifications.mail import FileMailer, Mailer, SesMailer
from atesta_api.modules.notifications.tokens import UnsubscribeTokens


@dataclass(frozen=True, slots=True)
class MailConfig:
    mailer: Mailer
    sender_address: str  # ATESTA_MAIL_FROM; the display name is "Atesta · <organization>"
    web_base_url: str
    tokens: UnsubscribeTokens | None  # without a key, optional email is not sent


_config: MailConfig | None = None


def configure_mail(config: MailConfig | None) -> None:
    global _config  # noqa: PLW0603 - one process-wide setting, set at start-up
    _config = config


def mail_config() -> MailConfig | None:
    return _config


_SES = (
    "ATESTA_SES_CONFIGURATION_SET",
    "ATESTA_MAIL_FROM",
    "ATESTA_WEB_BASE_URL",
    "ATESTA_NOTIFICATIONS_KEY",
    "AWS_DEFAULT_REGION",
)


def mail_config_from_env(env: Mapping[str, str] = os.environ) -> MailConfig | None:
    """SES when ATESTA_SES_CONFIGURATION_SET is set; .eml files under ATESTA_MAIL_DIR in local
    development; None when neither is. SES with a setting missing raises, so a hosted worker
    stops at start-up instead of recording every notice as suppressed."""
    directory, sender, web = (
        env.get("ATESTA_MAIL_DIR"),
        env.get("ATESTA_MAIL_FROM"),
        env.get("ATESTA_WEB_BASE_URL"),
    )
    mailer: Mailer
    if configuration_set := env.get("ATESTA_SES_CONFIGURATION_SET"):
        if directory:
            raise ValueError("set ATESTA_MAIL_DIR or ATESTA_SES_CONFIGURATION_SET, not both")
        if missing := [name for name in _SES if not env.get(name)]:
            raise ValueError(f"sending through SES needs {', '.join(missing)}")
        mailer = SesMailer.in_region(env["AWS_DEFAULT_REGION"], configuration_set)
    elif directory and sender and web:
        mailer = FileMailer(Path(directory))
    else:
        return None
    return MailConfig(
        mailer=mailer,
        sender_address=env["ATESTA_MAIL_FROM"],
        web_base_url=env["ATESTA_WEB_BASE_URL"].rstrip("/"),
        tokens=UnsubscribeTokens.from_env(env),
    )
