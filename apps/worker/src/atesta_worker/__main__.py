"""`atesta-worker`: run the job worker against ATESTA_DATABASE_URL as atesta_app."""

import os

import httpx
from atesta_api.modules.notifications.api import (
    WebhookKeys,
    chat_config_from_env,
    configure_chat,
    configure_mail,
    configure_webhooks,
    mail_config_from_env,
)
from atesta_api.platform.db import make_engine
from atesta_api.platform.guard import assert_safe_runtime_role

from atesta_worker import antivirus, context, file_scans, lanes
from atesta_worker.app import build_app
from atesta_worker.logs import configure_logging
from atesta_worker.scans import config_from_env, configure_scans


def main() -> None:
    scans = lanes.scans_at_once(os.environ)  # a wrong value stops the start, not a job
    configure_logging()  # INFO events such as scan.finished reach stdout (issue 452)
    url = os.environ["ATESTA_DATABASE_URL"]
    sslmode = os.environ.get("ATESTA_DB_SSLMODE", "verify-full")
    engine = make_engine(url, sslmode=sslmode)
    assert_safe_runtime_role(engine, require_tls=sslmode != "disable")
    context.configure(engine)
    configure_scans(config_from_env(os.environ))
    configure_mail(mail_config_from_env(os.environ))  # none configured: nothing is sent
    # No key: no webhook is queued or sent.
    configure_webhooks(WebhookKeys.from_env(), os.environ.get("ATESTA_WEB_BASE_URL", ""))
    file_scans.configure(file_scans.config_from_env(os.environ))  # none: the poll does nothing
    antivirus.configure(antivirus.config_from_env(os.environ))  # none where GuardDuty scans
    with httpx.Client() as client:
        configure_chat(chat_config_from_env(client))  # no key: nothing goes to Slack or Teams
        lanes.run(build_app(url, sslmode), scans)


if __name__ == "__main__":
    main()
