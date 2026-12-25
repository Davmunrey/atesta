"""Notifications foundation, no database (notifications spec, PR 1; #379).

Unsubscribe tokens, message composition and the mailers.
"""

import base64
import email
import uuid
from datetime import date, timedelta
from email.header import decode_header, make_header
from email.headerregistry import Address
from email.utils import parseaddr
from pathlib import Path
from typing import Any

import boto3  # type: ignore[import-untyped]  # boto3 ships no type stubs
import pytest
from atesta_api.modules.notifications.api import (
    CRITICAL,
    OPTIONAL,
    FileMailer,
    Kind,
    MailSendError,
    MemoryMailer,
    Message,
    SesMailer,
    TokenError,
    UnsubscribeLinks,
    UnsubscribeTokens,
    compose,
    mail_config_from_env,
)
from botocore.exceptions import (  # type: ignore[import-untyped]
    ClientError,
    ConnectionClosedError,
    EndpointConnectionError,
    ReadTimeoutError,
)
from botocore.validate import ParamValidator  # type: ignore[import-untyped]

KEY = bytes(range(32))
ORG, USER = uuid.uuid4(), uuid.uuid4()
TODAY = date(2026, 11, 23)
LINKS = UnsubscribeLinks.for_token("https://app.example.com/", "abc")


def tokens(key: bytes = KEY) -> UnsubscribeTokens:
    return UnsubscribeTokens(key)


def test_kinds_split_into_critical_and_optional() -> None:
    assert {Kind.CONNECTION_ALERT, Kind.EVIDENCE_MALWARE, Kind.INCIDENT_CLOCK} == CRITICAL
    assert {
        Kind.CONTROL_WORSENED,
        Kind.SCAN_PROBLEM,
        Kind.AUDITOR_QUESTION,
        Kind.EMPLOYEE_REPORT,
        Kind.LAW_CHANGE,
        Kind.DUE_DIGEST,
        Kind.WEEKLY_SUMMARY,
        Kind.MONTHLY_REPORT,
        Kind.WORK_ASSIGNED,
    } == OPTIONAL


def test_a_token_opens_to_what_it_sealed_and_hides_it() -> None:
    token = tokens().issue(ORG, USER, Kind.DUE_DIGEST, today=TODAY)
    assert str(ORG) not in token and str(USER) not in token and "due_digest" not in token
    opened = tokens().open(token, today=TODAY + timedelta(days=60))
    assert (opened.organization_id, opened.user_id, opened.kind) == (ORG, USER, Kind.DUE_DIGEST)


@pytest.mark.parametrize(
    "bad",
    [
        lambda t: t[:-2] + ("A" if t[-2] != "A" else "B") + t[-1],  # tampered
        lambda t: tokens(bytes(32)).issue(ORG, USER, Kind.DUE_DIGEST, today=TODAY),  # other key
        lambda t: "",
        lambda t: "not-base64!",
    ],
)
def test_a_forged_or_damaged_token_is_refused(bad: object) -> None:
    token = tokens().issue(ORG, USER, Kind.DUE_DIGEST, today=TODAY)
    with pytest.raises(TokenError):
        tokens().open(bad(token), today=TODAY)  # type: ignore[operator]


def test_a_token_expires_after_sixty_days() -> None:
    token = tokens().issue(ORG, USER, Kind.WEEKLY_SUMMARY, today=TODAY)
    with pytest.raises(TokenError):
        tokens().open(token, today=TODAY + timedelta(days=61))


def test_no_token_is_ever_issued_for_a_critical_type() -> None:
    for kind in CRITICAL:
        with pytest.raises(ValueError, match="critical"):
            tokens().issue(ORG, USER, kind, today=TODAY)


def test_the_key_must_be_32_bytes() -> None:
    with pytest.raises(ValueError):
        UnsubscribeTokens(b"short")


def test_an_optional_message_carries_one_click_unsubscribe() -> None:
    message = compose(
        to="ana@example.com",
        sender="Grulla <avisos@example.com>",
        kind=Kind.DUE_DIGEST,
        language="es",
        subject="Vencimientos próximos",
        lines=["Política de copias: revisión el 23 Dec 2026"],
        unsubscribe=LINKS,
    )
    assert message.headers["List-Unsubscribe"] == (
        "<https://app.example.com/api/v1/unsubscribe?token=abc>"
    )
    assert message.headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    # A person's click is a GET to the web page, which asks before acting (never the API).
    assert "https://app.example.com/unsubscribe#token=abc" in message.body  # never sent to a server
    assert "/api/v1/unsubscribe" not in message.body
    assert "Política de copias" in message.body


def test_a_critical_message_has_no_unsubscribe_and_says_why() -> None:
    for language in ("en", "es"):
        message = compose(
            to="ana@example.com",
            sender="Grulla <avisos@example.com>",
            kind=Kind.CONNECTION_ALERT,
            language=language,
            subject="x",
            lines=["y"],
            unsubscribe=None,
        )
        assert "List-Unsubscribe" not in message.headers
        assert "unsubscribe" not in message.body.lower()
    with pytest.raises(ValueError):
        compose(
            to="a@example.com",
            sender="s@example.com",
            kind=Kind.DUE_DIGEST,
            language="es",
            subject="x",
            lines=[],
            unsubscribe=None,  # an optional type must offer the way out
        )


def test_the_body_is_plain_text_so_a_title_cannot_inject_markup() -> None:
    message = compose(
        to="ana@example.com",
        sender="s@example.com",
        kind=Kind.SCAN_PROBLEM,
        language="en",
        subject="Scan failed",
        lines=['<a href="https://evil.example">Policy</a>'],
        unsubscribe=LINKS,
    )
    raw = message.as_bytes()
    parsed = email.message_from_bytes(raw)
    assert parsed.get_content_type() == "text/plain"
    assert parsed["To"] == "ana@example.com" and parsed["Subject"] == "Scan failed"


def test_a_header_injection_in_the_subject_is_refused() -> None:
    with pytest.raises(ValueError):
        compose(
            to="ana@example.com",
            sender="s@example.com",
            kind=Kind.SCAN_PROBLEM,
            language="en",
            subject="Hello\r\nBcc: victim@example.com",
            lines=[],
            unsubscribe=LINKS,
        )


def test_the_file_mailer_writes_one_eml_per_message(tmp_path: Path) -> None:
    mailer = FileMailer(tmp_path)
    message = compose(
        to="ana@example.com",
        sender="s@example.com",
        kind=Kind.WEEKLY_SUMMARY,
        language="es",
        subject="Resumen semanal",
        lines=["Hola"],
        unsubscribe=LINKS,
    )
    message_id = mailer.send(message)
    files = list(tmp_path.glob("*.eml"))
    assert len(files) == 1 and message_id in files[0].name
    assert email.message_from_bytes(files[0].read_bytes())["Subject"] == "Resumen semanal"


def test_the_memory_mailer_keeps_what_it_sent() -> None:
    mailer = MemoryMailer()
    message = compose(
        to="ana@example.com",
        sender="s@example.com",
        kind=Kind.INCIDENT_CLOCK,
        language="en",
        subject="Clock",
        lines=["Due"],
        unsubscribe=None,
    )
    assert mailer.send(message) and mailer.sent == [message]


class FakeSes:
    """The one SES v2 call the mailer makes, checked against botocore's own service model."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.client = boto3.client(
            "sesv2",
            region_name="eu-south-2",
            aws_access_key_id="x",
            aws_secret_access_key="x",  # noqa: S106 - not a credential
        )

    def send_email(self, **call: Any) -> dict[str, str]:
        shape = self.client.meta.service_model.operation_model("SendEmail").input_shape
        report = ParamValidator().validate(call, shape)
        assert not report.has_errors(), report.generate_report()
        self.calls.append(call)
        return {"MessageId": "ses-1"}


def ses_message(name: str = "Clínica Núñez") -> Message:
    token = tokens().issue(ORG, USER, Kind.DUE_DIGEST, today=TODAY)
    return compose(
        to="ana@example.com",
        sender=str(Address(display_name=f"Grulla · {name}", addr_spec="avisos@example.com")),
        kind=Kind.DUE_DIGEST,
        language="es",
        subject="Esto vence en los próximos días",
        lines=["Política de copias"],
        unsubscribe=UnsubscribeLinks.for_token("https://app.example.com", token),
    )


def test_ses_sends_plain_text_with_the_configuration_set_and_the_unsubscribe_headers() -> None:
    ses, message = FakeSes(), ses_message()
    assert SesMailer(ses, "atesta-dev-notifications").send(message) == "ses-1"
    [call] = ses.calls
    assert call["ConfigurationSetName"] == "atesta-dev-notifications"
    assert call["Destination"] == {"ToAddresses": ["ana@example.com"]}
    simple = call["Content"]["Simple"]
    assert simple["Subject"] == {"Data": message.subject, "Charset": "UTF-8"}
    assert simple["Body"] == {"Text": {"Data": message.body, "Charset": "UTF-8"}}  # never HTML
    assert {h["Name"]: h["Value"] for h in simple["Headers"]} == message.headers


@pytest.mark.parametrize(
    "name", ["Clínica Núñez", 'Uno, "Dos" <x@evil.example>', "Ñ" * 200, "a" * 200]
)
def test_ses_gets_an_ascii_sender_that_decodes_to_the_organization_name(name: str) -> None:
    ses = FakeSes()
    SesMailer(ses, "set").send(ses_message(name))
    sender = ses.calls[0]["FromEmailAddress"]
    assert sender.isascii() and "\n" not in sender and "\r" not in sender
    encoded, address = parseaddr(sender)
    assert address == "avisos@example.com" and len(sender) <= 320  # SES's limit
    shown = str(make_header(decode_header(encoded)))
    full = f"Grulla · {name}"
    assert shown == full or (len(name) > 100 and full.startswith(shown.removesuffix("…")))
    assert all(len(word) <= 75 for word in encoded.split())  # RFC 2047, section 2


def refusal(code: str, status: int) -> ClientError:
    detail = {"Code": code, "Message": "ana@example.com is not verified"}
    return ClientError(
        {"Error": detail, "ResponseMetadata": {"HTTPStatusCode": status}}, "SendEmail"
    )


@pytest.mark.parametrize(
    ("raised", "code", "retry"),
    [
        (refusal("MessageRejected", 400), "MessageRejected", False),
        (refusal("AccessDeniedException", 403), "AccessDeniedException", False),
        (refusal("TooManyRequestsException", 429), "TooManyRequestsException", True),
        (refusal("InternalFailure", 500), "InternalFailure", True),
        (EndpointConnectionError(endpoint_url="https://x"), "EndpointConnectionError", True),
        # SES may have accepted the message: sending again could deliver it twice.
        (ReadTimeoutError(endpoint_url="https://x"), "ReadTimeoutError", False),
        (ConnectionClosedError(endpoint_url="https://x"), "ConnectionClosedError", False),
    ],
)
def test_a_ses_error_carries_its_code_not_the_address_and_says_whether_to_retry(
    raised: Exception, code: str, retry: bool
) -> None:
    class Fails:
        def send_email(self, **_: Any) -> None:
            raise raised

    with pytest.raises(MailSendError) as caught:
        SesMailer(Fails(), "set").send(ses_message())
    assert (str(caught.value), caught.value.retry) == (code, retry)
    assert caught.value.__cause__ is None and caught.value.__suppress_context__


def test_a_long_unsubscribe_url_is_written_as_is_to_the_local_file() -> None:
    message = ses_message()
    raw = message.as_bytes()
    assert f"List-Unsubscribe: {message.headers['List-Unsubscribe']}".encode() in raw


SES_ENV = {
    "ATESTA_SES_CONFIGURATION_SET": "atesta-dev-notifications",
    "ATESTA_MAIL_FROM": "avisos@example.com",
    "ATESTA_WEB_BASE_URL": "https://app.example.com/",
    "ATESTA_NOTIFICATIONS_KEY": base64.b64encode(KEY).decode(),
    "AWS_DEFAULT_REGION": "eu-south-2",
}


def test_the_ses_configuration_set_selects_ses_and_the_key_enables_optional_email() -> None:
    config = mail_config_from_env(SES_ENV)
    assert config is not None and isinstance(config.mailer, SesMailer)
    assert config.tokens is not None


@pytest.mark.parametrize(
    "missing", ["ATESTA_MAIL_FROM", "ATESTA_WEB_BASE_URL", "ATESTA_NOTIFICATIONS_KEY"]
)
def test_half_configured_ses_stops_the_worker_instead_of_losing_notices(missing: str) -> None:
    env = {k: v for k, v in SES_ENV.items() if k != missing}
    with pytest.raises(ValueError, match=missing):
        mail_config_from_env(env)


def test_ses_and_the_local_directory_cannot_both_be_set(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="ATESTA_MAIL_DIR"):
        mail_config_from_env({**SES_ENV, "ATESTA_MAIL_DIR": str(tmp_path)})
