"""Signing and posting one webhook notice (api-integrators spec, part B; ADR-018), against real
sockets and TLS on this machine."""

import datetime as dt
import socket
import ssl
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from ipaddress import IPv4Address
from pathlib import Path
from typing import Any

import pytest
from atesta_api.modules.notifications import webhook_send
from atesta_api.modules.notifications.webhook_send import (
    WebhookKeys,
    WebhookOutcome,
    WebhookRequest,
    checked_url,
    public_address,
    send_webhook,
    signed_request,
)
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

HOST = "hooks.example.com"
KEYS = WebhookKeys(bytes(range(32)))
ENDPOINT = uuid.UUID("11111111-1111-4111-8111-111111111111")


def test_the_signature_is_the_one_standard_webhooks_describes() -> None:
    """Checked with the receiver's side written out: base64 key after whsec_, id.timestamp.body."""
    import base64
    import hashlib
    import hmac

    message = uuid.uuid4()
    now = dt.datetime(2026, 12, 24, 12, 0, tzinfo=dt.UTC)
    sent = signed_request(
        KEYS, ENDPOINT, (2, 1), url="https://x.example", message_id=message, body=b"{}", now=now
    )
    signatures = sent.headers["webhook-signature"].split(" ")
    assert len(signatures) == 2 and signatures[0] != signatures[1]
    for version, signature in zip((2, 1), signatures, strict=True):
        secret = KEYS.secret(ENDPOINT, version)
        key = base64.b64decode(secret.removeprefix("whsec_"))
        assert len(key) == 32
        content = f"{message}.{int(now.timestamp())}.{{}}".encode()
        expected = base64.b64encode(hmac.new(key, content, hashlib.sha256).digest()).decode()
        assert signature == f"v1,{expected}"
    assert sent.headers["webhook-id"] == str(message)


def test_each_address_and_each_master_key_has_its_own_secret() -> None:
    other = WebhookKeys(bytes(32))
    found = {
        KEYS.secret(ENDPOINT, 1),
        KEYS.secret(ENDPOINT, 2),
        KEYS.secret(uuid.uuid4(), 1),
        other.secret(ENDPOINT, 1),
    }
    assert len(found) == 4
    with pytest.raises(ValueError, match="32 bytes"):
        WebhookKeys(b"short")
    assert WebhookKeys.from_env({}) is None


@pytest.mark.parametrize(
    "url",
    [
        "https://hooks.example.com",
        "https://a-b.example.co:443/x/y?z=1",
        "https://HOOKS.Example.com",
    ],
)
def test_a_public_https_address_is_accepted_as_typed(url: str) -> None:
    assert checked_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "http://hooks.example.com",
        "https://localhost",
        "https://127.0.0.1",
        "https://2130706433",
        "https://0x7f.1",
        "https://127.1",
        "https://[::1]/",
        "https://user:pw@hooks.example.com",
        "https://hooks.example.com:8443",
        "https://hooks.example.com:x",
        "https://hooks.example.com/#a",
        "https://hooks.example.com/a b",
        "https://hooks.example.com\\@evil.example",
        "https://hooks.example.com/\r\nHost: x",
        "https://-a.example.com",
        "https://hooks.éxample.com",
        "https://hooks.example.com.",
        "https:///x",
    ],
)
def test_any_other_address_is_refused(url: str) -> None:
    with pytest.raises(ValueError):
        checked_url(url)


@pytest.mark.parametrize(
    "answers",
    [
        ["127.0.0.1"],
        ["10.0.0.5"],
        ["172.16.0.1"],
        ["192.168.1.1"],
        ["169.254.169.254"],
        ["169.254.170.2"],
        ["100.64.0.1"],
        ["0.0.0.0"],  # noqa: S104 - an address to refuse, not to bind
        ["224.0.0.1"],
        ["::1"],
        ["fe80::1"],
        ["fd00:ec2::254"],
        ["::ffff:10.0.0.5"],
        ["64:ff9b::a00:5"],
        ["2002:a00:5::1"],
        ["93.184.215.14", "10.0.0.5"],  # one bad answer refuses all
        [],
    ],
)
def test_a_name_that_leads_inside_is_never_contacted(
    monkeypatch: pytest.MonkeyPatch, answers: list[str]
) -> None:
    monkeypatch.setattr(webhook_send, "_resolve", lambda _: answers)
    monkeypatch.setattr(webhook_send, "_connect", lambda _: pytest.fail("connected"))
    outcome = send_webhook(WebhookRequest(f"https://{HOST}/", b"{}", {}))
    assert outcome == WebhookOutcome(None, "address")


def test_a_public_answer_is_used_ipv4_first(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        webhook_send, "_resolve", lambda _: ["2606:2800:21f:cb07::1", "93.184.215.14"]
    )
    assert public_address(HOST) == "93.184.215.14"


def _certificate(folder: Path, name: str) -> Path:
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, name)])
    now = dt.datetime.now(dt.UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    path = folder / f"{name}.pem"
    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        + certificate.public_bytes(serialization.Encoding.PEM)
    )
    return path


@pytest.fixture
def receiver(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[..., list[bytes]]]:
    """Start a one-shot TLS receiver on loopback; the name resolves to a public address and only
    the connection is redirected here, so every check of the sender still runs."""
    listeners: list[socket.socket] = []

    def start(answer: Callable[[ssl.SSLSocket], None], name: str = HOST) -> list[bytes]:
        pem = _certificate(tmp_path, name)
        server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server_context.load_cert_chain(pem)
        listener = socket.create_server((str(IPv4Address(0x7F000001)), 0))
        listeners.append(listener)
        received: list[bytes] = []

        def serve() -> None:
            try:
                raw, _ = listener.accept()
                with server_context.wrap_socket(raw, server_side=True) as secured:
                    data = secured.recv(65536)
                    while b"\r\n\r\n" not in data or not data.endswith(b"}"):
                        data += secured.recv(65536)
                    received.append(data)
                    answer(secured)
            except OSError:
                return

        threading.Thread(target=serve, daemon=True).start()
        port = listener.getsockname()[1]
        monkeypatch.setattr(webhook_send, "_resolve", lambda _: ["93.184.215.14"])
        monkeypatch.setattr(
            webhook_send, "_connect", lambda _: socket.create_connection(("127.0.0.1", port), 5)
        )
        monkeypatch.setattr(
            webhook_send, "_tls_context", lambda: ssl.create_default_context(cafile=str(pem))
        )
        return received

    yield start
    for listener in listeners:
        listener.close()


REQUEST = WebhookRequest(f"https://{HOST}/in?key=1", b'{"a":1}', {"webhook-id": "m"})


@pytest.mark.parametrize(
    ("line", "outcome"),
    [
        (b"HTTP/1.1 204 No Content", WebhookOutcome(204, None)),
        (b"HTTP/1.1 410 Gone", WebhookOutcome(410, "http_status")),
        (b"HTTP/1.1 500 Oops", WebhookOutcome(500, "http_status")),
        (
            b"HTTP/1.1 302 Found\r\nLocation: https://169.254.169.254/",
            WebhookOutcome(302, "http_status"),
        ),
        (b"not http at all", WebhookOutcome(None, "connection")),
    ],
)
def test_only_a_2xx_is_success_and_a_redirect_is_not_followed(
    receiver: Callable[..., list[bytes]], line: bytes, outcome: WebhookOutcome
) -> None:
    received = receiver(lambda s: s.sendall(line + b"\r\n\r\n"))
    assert send_webhook(REQUEST) == outcome
    [sent] = received
    head, body = sent.split(b"\r\n\r\n", 1)
    assert head.startswith(b"POST /in?key=1 HTTP/1.1\r\n")
    assert b"Host: hooks.example.com\r\n" in head and body == b'{"a":1}'


def test_a_receiver_that_answers_a_byte_at_a_time_is_cut_at_the_deadline(
    receiver: Callable[..., list[bytes]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(webhook_send, "DEADLINE_SECONDS", 0.6)
    pause = threading.Event()

    def drip(secured: ssl.SSLSocket) -> None:
        for byte in b"HTTP/1.1 200 OK" + b"x" * 200:
            secured.sendall(bytes([byte]))
            pause.wait(0.1)

    receiver(drip)
    started = dt.datetime.now(dt.UTC)
    assert send_webhook(REQUEST) == WebhookOutcome(None, "timeout")
    assert (dt.datetime.now(dt.UTC) - started).total_seconds() < 3


def test_a_certificate_for_another_name_is_refused(receiver: Callable[..., list[bytes]]) -> None:
    received = receiver(lambda s: s.sendall(b"HTTP/1.1 200 OK\r\n\r\n"), name="other.example.com")
    assert send_webhook(REQUEST) == WebhookOutcome(None, "tls")
    assert received == []


def test_the_documented_check_accepts_a_real_notice_and_nothing_else() -> None:
    """The exact code the API reference shows (apps/web/src/lib/webhook-example.ts)."""
    source = Path(__file__).resolve().parents[3] / "apps/web/src/lib/webhook-example.ts"
    code = source.read_text().split("VERIFY_EXAMPLE = `")[1].split("`;")[0]
    shown: dict[str, Any] = {}
    exec(code, shown)  # noqa: S102 - our own documentation, from this repository
    check, keys, endpoint = shown["is_from_atesta"], WebhookKeys(bytes(range(32))), uuid.uuid4()
    body, now = b'{"type":"webhook.test"}', str(int(time.time()))
    signed = f"id-1.{now}.".encode() + body
    both = f"{keys.sign(endpoint, 1, signed)} {keys.sign(endpoint, 2, signed)}"
    headers = {"webhook-id": "id-1", "webhook-timestamp": now, "webhook-signature": both}
    for version in (1, 2):  # during a rotation either secret works
        assert check(keys.secret(endpoint, version), headers, body)
    assert not check(keys.secret(endpoint, 3), headers, body)
    assert not check(keys.secret(endpoint, 1), headers, body + b" ")
    assert not check(keys.secret(endpoint, 1), {**headers, "webhook-timestamp": "1"}, body)
