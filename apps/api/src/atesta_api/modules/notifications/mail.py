"""Plain-text messages and the mailers (notifications spec, PR 1).

Plain text only: a title the customer typed cannot inject markup. Optional types carry RFC 8058
one-click unsubscribe headers. Nothing here logs an address, a subject or a body (rule 2).
"""

import uuid
from dataclasses import dataclass, field
from email.header import Header
from email.message import EmailMessage
from email.policy import default as default_policy
from email.utils import parseaddr
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlencode

import boto3  # type: ignore[import-untyped]  # boto3 ships no type stubs
from botocore.config import Config  # type: ignore[import-untyped]  # nor does botocore
from botocore.exceptions import (  # type: ignore[import-untyped]  # untyped as above
    BotoCoreError,
    ClientError,
    ConnectionClosedError,
    ReadTimeoutError,
)

from atesta_api.modules.notifications.kinds import OPTIONAL, SERVICE, Kind
from atesta_api.platform.i18n import Locale, message

# RFC 5322's limit. At the default 78, Python folds a long List-Unsubscribe URL into RFC 2047
# encoded words, which no mail provider can follow.
_POLICY = default_policy.clone(max_line_length=998)


@dataclass(frozen=True, slots=True)
class Message:
    to: str
    sender: str
    subject: str
    body: str
    headers: dict[str, str] = field(default_factory=dict)

    def as_bytes(self) -> bytes:
        mail = EmailMessage(policy=_POLICY)
        mail["From"], mail["To"], mail["Subject"] = self.sender, self.to, self.subject
        for name, value in self.headers.items():
            mail[name] = value
        mail.set_content(self.body, subtype="plain", charset="utf-8")
        return mail.as_bytes()


@dataclass(frozen=True, slots=True)
class UnsubscribeLinks:
    """Where one token leads: the API for RFC 8058 one-click, the web page for a person."""

    one_click: str  # List-Unsubscribe: POST only, from the mail provider
    page: str  # the link in the body: a GET that explains and asks before acting

    @classmethod
    def for_token(cls, web_base_url: str, token: str) -> "UnsubscribeLinks":
        base = web_base_url.rstrip("/")
        query = urlencode({"token": token})
        # The page reads its token from the fragment, which browsers never send to a server.
        return cls(
            one_click=f"{base}/api/v1/unsubscribe?{query}", page=f"{base}/unsubscribe#{query}"
        )


def _one_line(value: str, what: str) -> str:
    if any(c in value for c in "\r\n\x00"):
        raise ValueError(f"{what} must be a single line")
    return value


def compose(  # noqa: PLR0913 - one call site per notification type, each field named
    *,
    to: str,
    sender: str,
    kind: Kind,
    locale: Locale,
    subject: str,
    lines: list[str],
    unsubscribe: UnsubscribeLinks | None,
    prepared_with: str = "",
) -> Message:
    """A message in the recipient's language; optional types must offer the way out."""
    if kind in OPTIONAL and unsubscribe is None:
        raise ValueError(f"{kind} is optional and needs an unsubscribe link")
    headers: dict[str, str] = {}
    footer = [message(locale, "notifications.footer.why")]
    if prepared_with:
        who = _one_line(prepared_with, "who prepares the work")
        footer.append(message(locale, "notifications.footer.prepared_with").format(who=who))
    if unsubscribe is not None and kind in OPTIONAL:
        one_click = _one_line(unsubscribe.one_click, "the one-click URL")
        headers["List-Unsubscribe"] = f"<{one_click}>"
        headers["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
        page = _one_line(unsubscribe.page, "the unsubscribe page")
        footer.append(message(locale, "notifications.footer.optional").format(url=page))
    elif kind in SERVICE:
        footer.append(message(locale, "notifications.footer.service"))
    else:
        footer.append(message(locale, "notifications.footer.critical"))
    body = "\n".join([*lines, "", "--", *footer]) + "\n"
    return Message(
        to=_one_line(to, "the recipient"),
        sender=_one_line(sender, "the sender"),
        subject=_one_line(subject, "the subject"),
        body=body,
        headers=headers,
    )


def compose_to_outsider(
    *, to: str, sender: str, subject: str, lines: list[str], why: str
) -> Message:
    """To someone who has no account yet, or no longer: `why` is the only footer, since there is
    nothing they could turn off."""
    return Message(
        to=_one_line(to, "the recipient"),
        sender=_one_line(sender, "the sender"),
        subject=_one_line(subject, "the subject"),
        body="\n".join([*lines, "", "--", why]) + "\n",
    )


class Mailer(Protocol):
    def send(self, message: Message) -> str:
        """Send one message; return the provider's message id."""
        ...


class FileMailer:
    """Local development: one .eml per message under a directory (ATESTA_MAIL_DIR)."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def send(self, message: Message) -> str:
        message_id = uuid.uuid4().hex
        self._directory.mkdir(parents=True, exist_ok=True)
        (self._directory / f"{message_id}.eml").write_bytes(message.as_bytes())
        return message_id


class MailSendError(Exception):
    """The provider refused or could not be reached. Carries its error code only: SES puts the
    address in the message (rule 2). `retry` is true when nothing was accepted and a later
    attempt may succeed; a lost answer is not retried, because SES may have sent the message."""

    def __init__(self, code: str, *, retry: bool = False) -> None:
        super().__init__(code)
        self.code = code
        self.retry = retry


# The whole sender, display name included. SES's limit as reported in review; a candidate until it
# is read in AWS's quotas page or seen in the dev account (notifications spec).
_SENDER_MAX = 320


def _ascii_sender(sender: str) -> str:
    """The sender as SES takes it: a display name beyond ASCII becomes RFC 2047 encoded words,
    and one too long for SES is cut short."""
    name, address = parseaddr(sender)
    if not name or not address:
        raise ValueError("the sender needs a display name and an address")
    shown = name
    while True:
        encoded = Header(shown, "utf-8", maxlinelen=75).encode(linesep="")
        sender = f"{encoded} <{address}>"
        if len(sender) <= _SENDER_MAX:
            return sender
        name = name[:-1]
        shown = f"{name.rstrip()}…"


class SesMailer:
    """Amazon SES v2 in the client's region (notifications spec, PR 4). SES builds the MIME
    message, so the unsubscribe headers travel as they are."""

    def __init__(self, client: Any, configuration_set: str) -> None:
        self._client = client
        self._configuration_set = configuration_set

    @classmethod
    def in_region(cls, region: str, configuration_set: str) -> "SesMailer":
        # One attempt per call: `deliver` already retries.
        options = Config(connect_timeout=5, read_timeout=10, retries={"total_max_attempts": 1})
        return cls(boto3.client("sesv2", region_name=region, config=options), configuration_set)

    def send(self, message: Message) -> str:
        try:
            answer = self._client.send_email(
                FromEmailAddress=_ascii_sender(message.sender),
                Destination={"ToAddresses": [message.to]},
                Content={
                    "Simple": {
                        "Subject": {"Data": message.subject, "Charset": "UTF-8"},
                        "Body": {"Text": {"Data": message.body, "Charset": "UTF-8"}},
                        "Headers": [{"Name": k, "Value": v} for k, v in message.headers.items()],
                    }
                },
                ConfigurationSetName=self._configuration_set,
            )
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code", "Unknown")
            status = error.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 0)
            retry = code == "TooManyRequestsException" or status == 429 or status >= 500
            raise MailSendError(code, retry=retry) from None
        except (ReadTimeoutError, ConnectionClosedError) as error:
            raise MailSendError(type(error).__name__) from None
        except BotoCoreError as error:
            raise MailSendError(type(error).__name__, retry=True) from None
        return str(answer["MessageId"])


class MemoryMailer:
    """Tests: keeps every message it was given."""

    def __init__(self) -> None:
        self.sent: list[Message] = []

    def send(self, message: Message) -> str:
        self.sent.append(message)
        return f"memory-{len(self.sent)}"
