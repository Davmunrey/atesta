"""The public web server of production on OVHcloud (infra/ovh/web), run for real over a small site.

The headers and paths come from infra/modules/web, so the two hostings cannot drift apart. Needs
Docker; skipped without it."""

import gzip
import http.client
import json
import os
import random
import re
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
WEB = ROOT / "infra" / "ovh" / "web"
CADDYFILE = (WEB / "Caddyfile").read_text()
DOCKERFILE = (ROOT / "apps" / "Dockerfile.web").read_text()
CLOUDFRONT = (ROOT / "infra" / "modules" / "web" / "main.tf").read_text()
PLATFORM = (ROOT / "infra" / "modules" / "platform" / "main.tf").read_text()
IMAGES = re.findall(r"^FROM (\S+)", DOCKERFILE, re.M)
WEB_CSP = "default-src 'self'; script-src 'self'"
PAGES = ROOT / "apps" / "web" / "src"
SHOWN = [p["path"] for p in json.loads((PAGES / "content" / "pages.json").read_text())]
ADMIN_CSP = "default-src 'self'; script-src 'self' 'sha256-portal'"


class Service(BaseHTTPRequestHandler):
    """Says which service answered and what it received. Its own headers must not win."""

    protocol_version = "HTTP/1.1"

    def _answer(self) -> None:
        if "/hangs-up" in self.path:  # as a service that stops in the middle of an answer
            self.send_response(200)
            self.send_header("Content-Length", "100")
            self.end_headers()
            self.wfile.write(b"half")
            self.close_connection = True
            return
        length = int(self.headers.get("Content-Length", 0))
        body = json.dumps(
            {
                "service": self.server.server_port,
                "method": self.command,
                "path": self.path,
                "host": self.headers["Host"],
                "cookie": self.headers["Cookie"],
                "forwarded": self.headers["X-Forwarded-For"],
                "length": len(self.rfile.read(length)),
            }
        ).encode()
        self.send_response(404 if self.path.endswith("missing") else 200)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", "default-src *")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Set-Cookie", "session=1")
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_DELETE = _answer  # noqa: N815 - the names http.server calls

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass


def free_port() -> int:
    """Below the ports that the system lends to connections: none takes it before Caddy does."""
    for port in random.sample(range(20000, 32000), 50):
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise RuntimeError("no free port")


class Web:
    def __init__(self, port: int, container: str) -> None:
        self.port, self.container = port, container

    def ask(
        self,
        path: str,
        *,
        host: str = "app.test",
        method: str = "GET",
        body: bytes | None = None,
        sender: str = "127.0.0.1",
        **headers: str,
    ) -> tuple[http.client.HTTPResponse, bytes]:
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.port, timeout=10, source_address=(sender, 0)
        )
        connection.request(method, path, body, {"Host": f"{host}:{self.port}", **headers})
        answer = connection.getresponse()
        return answer, answer.read()

    def logs(self) -> str:
        done = subprocess.run(  # noqa: S603
            ["docker", "logs", self.container],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
        )
        return done.stdout + done.stderr


@pytest.fixture(scope="module")
def web(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Web]:
    ready = shutil.which("docker") and subprocess.run(  # noqa: S603
        ["docker", "info"],  # noqa: S607
        capture_output=True,
        check=False,
    )
    if not ready or ready.returncode != 0:
        pytest.skip("Docker is not running")
    # Caddy with the module that counts requests. A machine that builds it elsewhere names it here.
    image = os.environ.get("ATESTA_WEB_SERVER_IMAGE", "")
    if not image:
        build = ["docker", "build", "-q", "--target", "server", "-f", "apps/Dockerfile.web", "."]
        built = subprocess.run(build, cwd=ROOT, capture_output=True, text=True, check=True)  # noqa: S603
        image = built.stdout.strip()
    root = tmp_path_factory.mktemp("web")
    for folder, files in {
        "web": {
            "index.html": "home",
            "app.html": "console",
            "app/org.html": "organization",
            "404.html": "nothing here",
            "_next/static/a.js": "x" * 5000,
            ".well-known/security.txt": "Contact: ñ",
            "invite.html": "invite",
            "verify.html": "verify",
            "sitemap.xml": "map",
        },
        "operator-web": {"index.html": "portal", "404.html": "portal: nothing here"},
    }.items():
        for name, text in files.items():
            path = root / folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
    services = [ThreadingHTTPServer(("127.0.0.1", 0), Service) for _ in range(2)]
    for service in services:
        threading.Thread(target=service.serve_forever, daemon=True).start()
    settings = CADDYFILE
    port = free_port()
    # Without certificates: plain HTTP at a port, where the settings say a name on its own.
    site = "{$ATESTA_SITE_HOST}"
    for old, new in {
        f"\nwww.{site} {{": f"\nhttp://www.site.test:{port} {{",
        f"https://{site}": site,
        "https://{$ATESTA_WEB_HOST}": "{$ATESTA_WEB_HOST}",
    }.items():
        assert settings.count(old) == 1, old
        settings = settings.replace(old, new)
    for old, new in {
        '"WEB_POLICY"': f'"{WEB_CSP}"',
        '"OPERATOR_POLICY"': f'"{ADMIN_CSP}"',
        "api:8000": f"127.0.0.1:{services[0].server_port}",
        "operator:8001": f"127.0.0.1:{services[1].server_port}",
    }.items():
        assert old in settings
        settings = settings.replace(old, new)
    (root / "Caddyfile").write_text(settings)
    name = f"atesta-web-test-{port}"
    run = ["docker", "run", "-d", "--name", name, "--network", "host"]
    run += ["-e", f"ATESTA_WEB_HOST=http://app.test:{port}"]
    run += ["-e", f"ATESTA_SITE_HOST=http://site.test:{port}"]
    run += ["-e", f"ATESTA_ADMIN_HOST=http://admin.test:{port}"]
    [start] = re.findall(r"^CMD (.*)$", DOCKERFILE, re.M)
    kept = tmp_path_factory.mktemp("kept")
    old = kept / "web" / "_next" / "static" / "old.js"  # left there by the version before
    old.parent.mkdir(parents=True)
    old.write_text("from the version before")
    (root / "operator-web" / "_next" / "static").mkdir(parents=True)
    run += [
        "-v",
        f"{kept}:/kept",
        "-v",
        f"{root}:/srv:ro",
        "-v",
        f"{root}/Caddyfile:/etc/caddy/Caddyfile:ro",
    ]
    run += [image, *json.loads(start)]
    # nosemgrep: dangerous-subprocess-use-tainted-env-args
    subprocess.run(run, check=True, capture_output=True)  # noqa: S603
    try:
        for _ in range(100):
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.1)
        yield Web(port, name)
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, check=False)  # noqa: S603, S607
        for service in services:
            service.shutdown()


def expected_headers(csp: str, subdomains: str = "; includeSubDomains") -> dict[str, str]:
    """Read from the CloudFront module: the same values, whichever hosting serves the page."""
    age = re.findall(r"access_control_max_age_sec = (\d+)", CLOUDFRONT)[0]
    return {
        "Content-Security-Policy": csp,
        "Strict-Transport-Security": f"max-age={age}{subdomains}",
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": re.findall(r'frame_option = "(\w+)"', CLOUDFRONT)[0],
        "Referrer-Policy": "same-origin",
    }


@pytest.mark.parametrize(
    "path", ["/", "/app", "/nowhere", "/api/v1/me", "/api/missing", "/_next/static/a.js"]
)
def test_every_answer_has_the_headers_cloudfront_adds(web: Web, path: str) -> None:
    hosts = {"app.test": WEB_CSP, "site.test": WEB_CSP, "www.site.test": WEB_CSP}
    for host, csp in (hosts | {"admin.test": ADMIN_CSP}).items():
        answer, _ = web.ask(path, host=host)
        # The site is usually the bare domain: it says nothing about names that others may serve.
        subdomains = "" if "site.test" in host else "; includeSubDomains"
        for name, value in expected_headers(csp, subdomains).items():
            assert answer.headers.get_all(name) == [value], (host, path, name)
        assert answer.headers["Server"] is None or "Caddy" not in answer.headers["Server"]


def test_addresses_with_a_token_send_no_referrer(web: Web) -> None:
    listed = re.search(r"no_referrer_paths\s*=\s*\[(.*?)\]", PLATFORM)
    assert listed
    for pattern in re.findall(r'"(/[^"]+)"', listed[1]):
        answer, _ = web.ask(pattern.replace("*", "?token=secret-in-the-address"))
        assert answer.headers.get_all("Referrer-Policy") == ["no-referrer"], pattern
    assert web.ask("/app")[0].headers["Referrer-Policy"] == "same-origin"


@pytest.mark.parametrize(
    ("path", "status", "body"),
    [
        ("/", 200, "home"),
        ("/app", 200, "console"),
        ("/app/org?org=1", 200, "organization"),
        ("/app.html", 200, "console"),
        ("/nowhere", 404, "nothing here"),
        ("/app/", 404, "nothing here"),
        ("/../../etc/passwd", 404, "nothing here"),
        ("/%2e%2e/%2e%2e/etc/caddy/Caddyfile", 404, "nothing here"),
    ],
)
def test_pages_answer_at_their_clean_addresses(web: Web, path: str, status: int, body: str) -> None:
    answer, got = web.ask(path)
    assert (answer.status, got.decode()) == (status, body)


def test_each_host_reaches_its_own_service_only(web: Web) -> None:
    console = json.loads(web.ask("/api/v1/me?x=1", Cookie="s=1")[1])
    portal = json.loads(web.ask("/auth/login", host="admin.test")[1])
    assert console["service"] != portal["service"]
    assert (console["path"], console["cookie"]) == ("/api/v1/me?x=1", "s=1")
    assert web.ask("/", host="admin.test")[1] == b"portal"
    assert web.ask("/", host="other.test")[1] == b""


def goes_to(web: Web, path: str, host: str = "site.test") -> str | None:
    answer, _ = web.ask(path, host=host)
    return answer.headers["Location"] if answer.status in (301, 302, 307, 308) else None


def test_the_public_site_has_its_own_address(web: Web) -> None:
    for path, body in (("/", b"home"), ("/verify", b"verify"), ("/sitemap.xml", b"map")):
        answer, got = web.ask(path, host="site.test")
        assert (answer.status, got) == (200, body), path
    assert web.ask("/_next/static/a.js", host="site.test")[0].status == 200
    assert web.ask("/nowhere", host="site.test")[0].status == 404
    www = goes_to(web, "/verify?a=1", host="www.site.test")
    assert www == f"http://site.test:{web.port}/verify?a=1"


def test_what_is_private_goes_from_the_public_site_to_the_console(web: Web) -> None:
    """Every page that the site map does not list, so that a new one is not forgotten."""
    app = PAGES / "app"
    found = {
        "/" + "/".join(p for p in page.parent.relative_to(app).parts if not p.startswith("("))
        for page in app.rglob("page.tsx")
    }
    private = {path for path in found - set(SHOWN) if "[" not in path}
    assert {"/app", "/signin", "/invite", "/trust"} <= private
    for path in [*private, "/auth/login"]:
        console = f"http://app.test:{web.port}{path}?token=t&x=%2F"
        assert goes_to(web, f"{path}?token=t&x=%2F") == console
    for path in SHOWN:
        assert goes_to(web, path) is None, path


def test_the_public_site_only_reads_what_its_pages_need(web: Web) -> None:
    calls = "".join(p.read_text() for p in (PAGES / "lib" / "api").glob("*.ts"))
    for path in ("/api/v1/status", "/api/v1/dossier-copy-keys"):
        assert f'api.GET("{path}")' in calls
        answer, body = web.ask(path, host="site.test")
        assert (answer.status, json.loads(body)["path"]) == (200, path)
        assert web.ask(path, host="site.test", method="POST")[0].status == 404
    for path in ("/api/v1/me", "/api/v1/status/x", "/api/v1/status/../me", "/api"):
        assert web.ask(path, host="site.test")[0].status == 404, path


def test_the_service_keeps_its_status_body_and_cookies(web: Web) -> None:
    answer, body = web.ask("/api/missing", method="DELETE")
    assert answer.status == 404 and json.loads(body)["method"] == "DELETE"
    assert answer.headers["Set-Cookie"] == "session=1"
    assert answer.headers["Cache-Control"] == "no-store"
    file = b"x" * (25 * 1024 * 1024)
    assert json.loads(web.ask("/api/v1/file", method="POST", body=file)[1])["length"] == len(file)


def test_pages_take_no_writes(web: Web) -> None:
    assert web.ask("/app", method="POST", body=b"x")[0].status == 405


def test_only_files_named_by_their_content_are_kept_by_the_browser(web: Web) -> None:
    assert "immutable" in web.ask("/_next/static/a.js")[0].headers["Cache-Control"]
    for path in ("/", "/app", "/nowhere"):
        assert web.ask(path)[0].headers["Cache-Control"] == "no-cache"


def test_text_is_utf_8_and_compressed_and_the_service_is_not(web: Web) -> None:
    answer, _ = web.ask("/.well-known/security.txt")
    assert answer.headers["Content-Type"].replace(" ", "").lower() == "text/plain;charset=utf-8"
    packed = {"Accept-Encoding": "gzip"}
    answer, body = web.ask("/_next/static/a.js", **packed)
    assert answer.headers["Content-Encoding"] == "gzip" and len(gzip.decompress(body)) == 5000
    assert web.ask("/api/v1/me", **packed)[0].headers["Content-Encoding"] is None


def test_the_log_says_which_answers_a_service_gave(web: Web) -> None:
    """What the alert for a slow service counts: not what Caddy answers by itself."""
    for host, path in (("app.test", "asked"), ("site.test", "refused")):
        web.ask(f"/api/v1/{path}-of-a-service", host=host)
    lines = [json.loads(line) for line in web.logs().splitlines() if "-of-a-service" in line]
    assert {(line["request"]["uri"].split("-")[0], "service" in line) for line in lines} == {
        ("/api/v1/asked", True),
        ("/api/v1/refused", False),
    }


def test_the_log_keeps_no_query_and_no_session(web: Web) -> None:
    web.ask("/invite?token=do-not-keep-me", Cookie="s=nor-me", Referer="https://x.test/?t=nor-this")
    time.sleep(0.3)
    logs = web.logs()
    lines = [json.loads(line) for line in logs.splitlines() if '"http.log.access' in line]
    assert any(line["request"]["uri"] == "/invite" for line in lines)
    assert "session=1" not in logs
    for secret in ("do-not-keep-me", "nor-me", "nor-this", "secret-in-the-address"):
        assert secret not in logs


def test_an_answer_cut_short_leaves_no_query_and_no_session_either(web: Web) -> None:
    """The proxy's own error line names the whole request, and it is not an access line."""
    secrets = {"Cookie": "s=nor-the-session", "Referer": "https://x.test/?t=nor-the-page-before"}
    with pytest.raises(http.client.IncompleteRead):
        web.ask("/auth/hangs-up?code=not-the-code", **secrets)
    time.sleep(0.3)
    logs = web.logs()
    assert '"logger":"http.handlers.reverse_proxy"' in logs
    for secret in ("not-the-code", "nor-the-session", "nor-the-page-before"):
        assert secret not in logs


def test_the_image_is_pinned_and_a_build_without_a_policy_stops() -> None:
    builder, runtime = IMAGES
    version = re.fullmatch(r"caddy:([\d.]+)@sha256:[0-9a-f]{64}", runtime)
    assert version and builder.startswith(f"caddy:{version[1]}-builder@sha256:")
    assert re.search(rf"xcaddy build v{version[1]} --with \S+@v[\d.]+$", DOCKERFILE, re.M)
    assert '"WEB_POLICY"' in CADDYFILE and '"OPERATOR_POLICY"' in CADDYFILE
    assert 'test -n "$policy"' in DOCKERFILE


def test_a_console_opened_before_a_deployment_still_finds_its_files(web: Web) -> None:
    for name in ("old.js", "a.js"):
        answer, _ = web.ask(f"/_next/static/{name}")
        assert (answer.status, answer.headers["Cache-Control"]) == (
            200,
            "public, max-age=31536000, immutable",
        )
    assert web.ask("/_next/static/never.js")[0].status == 404


def test_one_address_can_only_ask_so_much_and_nobody_else_notices(web: Web) -> None:
    allowed, chat = map(int, re.findall(r"events (\d+)", CADDYFILE))
    # A made-up origin does not make it another address.
    asked = [
        web.ask("/api/v1/me", sender="127.0.0.2", **{"X-Forwarded-For": f"203.0.113.{n % 250}"})
        for n in range(allowed + 5)
    ]
    assert [answer.status for answer, _ in asked] == [200] * allowed + [429] * 5
    answer, body = asked[-1]
    assert json.loads(body) == {"detail": {"code": "request.too_many"}}
    assert answer.headers["Content-Type"] == "application/json"
    assert 0 < int(answer.headers["Retry-After"]) <= 10
    assert answer.headers["Content-Security-Policy"] == WEB_CSP
    assert web.ask("/app", sender="127.0.0.2")[0].status == 200  # the pages have none
    assert chat > allowed
    assert web.ask("/api/v1/chat/slack/actions", sender="127.0.0.2")[0].status == 200
    assert web.ask("/api/v1/me", host="admin.test", sender="127.0.0.2")[0].status == 200
    assert web.ask("/api/v1/me")[0].status == 200


def test_the_service_learns_the_address_that_really_asked(web: Web) -> None:
    """The API counts the uploads of someone with no session by it (platform/limits.py)."""
    seen = json.loads(web.ask("/api/v1/me", **{"X-Forwarded-For": "203.0.113.9"})[1])
    assert seen["forwarded"] == "127.0.0.1"
