"""deploy.sh and restore.sh of the servers on OVHcloud, with stand-ins for docker, curl and the
database (eu-hosting spec). A real deployment was rehearsed by hand: docs/runbooks/deploy-ovh.md."""

import os
import subprocess
from pathlib import Path

import pytest

FILES = Path(__file__).parents[1] / "ovh" / "files"
GOOD, BAD = "a" * 64, "b" * 64
DOCKER = """#!/bin/sh
echo "$@" >>{log}
case "$*" in
  *"config --services"*) printf 'web\\napi\\n' ;;
  *"--format"*) echo running ;;
  *"up -d"*) [ -z "$STUCK" ] ;;
esac
"""
CURL = """#!/bin/sh
[ -z "$BROKEN" ] || { echo 502; exit; }
case "$*" in
  *https://example.com/) echo "${SITE:-200}" ;;
  *app.example*staff*) echo 404 ;; *"/app") echo 200 ;; *) echo 401 ;;
esac
"""


def images(digest: str) -> str:
    names = ("WEB", "API", "OPERATOR")
    hosts = "ATESTA_WEB_HOST=app.example.com\nATESTA_ADMIN_HOST=admin.example.com\n"
    hosts += "ATESTA_SITE_HOST=example.com\n"
    return hosts + "".join(f"ATESTA_{n}_IMAGE=registry.example/x@sha256:{digest}\n" for n in names)


class Server:
    def __init__(self, root: Path) -> None:
        self.etc, self.log, self.root = root / "etc", root / "log", root
        self.bin = root / "bin"
        for folder in (self.etc, self.bin, root / "opt"):
            folder.mkdir()
        self.log.touch()
        self.stand_in("docker", DOCKER.format(log=self.log))
        self.stand_in("curl", CURL)
        self.stand_in("sleep", "#!/bin/sh\n")

    def stand_in(self, name: str, text: str) -> None:
        (self.bin / name).write_text(text)
        (self.bin / name).chmod(0o755)

    def run(self, script: str, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        text = (FILES / script).read_text().replace("/etc/atesta", str(self.etc))
        text = text.replace("/opt/atesta", str(self.root / "opt"))
        text = text.replace("/etc/pgbackrest", str(self.etc))
        path = {"PATH": f"{self.bin}:{os.environ['PATH']}"}
        return subprocess.run(  # noqa: S603 - the repository's own script, with stand-ins
            ["bash", "-c", text, script, *args],  # noqa: S607
            capture_output=True,
            text=True,
            check=False,
            stdin=subprocess.DEVNULL,
            env={**path, **env},
        )

    def deploy(self, digest: str, **env: str) -> subprocess.CompletedProcess[str]:
        new = self.root / "new.env"
        new.write_text(images(digest))
        return self.run("deploy.sh", str(new), **env)

    def current(self) -> str:
        return (self.etc / "images.env").read_text()


@pytest.fixture
def server(tmp_path: Path) -> Server:
    return Server(tmp_path)


def test_going_back_by_hand_returns_to_the_version_before_and_migrates_nothing(
    server: Server,
) -> None:
    assert server.deploy(GOOD).returncode == 0
    assert server.deploy(BAD).returncode == 0
    assert server.log.read_text().count("run --rm migrate") == 2
    back = server.run("deploy.sh", "--back")
    assert back.returncode == 0, back.stderr
    assert server.current() == images(GOOD)
    assert (server.etc / "images.env.before").read_text() == images(BAD)
    assert server.log.read_text().count("run --rm catalog") == 2
    assert server.log.read_text().count("run --rm migrate") == 2  # it does not know the new schema


def test_a_version_that_does_not_answer_goes_back_by_itself(server: Server) -> None:
    assert server.deploy(GOOD).returncode == 0
    broken = server.deploy(BAD, BROKEN="1")
    assert broken.returncode == 1
    assert server.current() == images(GOOD)


def test_a_version_whose_public_site_does_not_answer_goes_back(server: Server) -> None:
    assert server.deploy(GOOD).returncode == 0
    assert server.deploy(BAD, SITE="404").returncode == 1
    assert server.current() == images(GOOD)


def test_the_launcher_gets_both_of_its_images(server: Server) -> None:
    new = server.root / "new.env"
    both = "".join(f"ATESTA_{n}_IMAGE=r/x@sha256:{GOOD}\n" for n in ("EGRESS", "SCAN"))
    new.write_text(both + f"ATESTA_WORKER_IMAGE=r/x@sha256:{GOOD}\n")
    server.stand_in("systemctl", f'#!/bin/sh\necho systemctl "$@" >>{server.log}\n')
    done = server.run("deploy.sh", str(new))
    assert done.returncode == 0, done.stderr
    assert (server.etc / "launcher.env").read_text() == both
    assert server.log.read_text().endswith("systemctl restart atesta-launcher\n")


def test_an_image_without_its_digest_is_refused(server: Server) -> None:
    new = server.root / "new.env"
    new.write_text("ATESTA_API_IMAGE=registry.example/x:latest\n")
    assert server.run("deploy.sh", str(new)).returncode == 1
    assert server.log.read_text() == ""


@pytest.mark.parametrize(
    ("answer", "asked"), [("echo 0", False), ("echo 1", True), ("exit 2", True)]
)
def test_only_an_empty_database_that_answers_is_replaced_without_asking(
    server: Server, answer: str, asked: bool
) -> None:
    (server.etc / "conf.d").mkdir()
    (server.etc / "conf.d" / "secret.conf").touch()
    server.stand_in("id", "#!/bin/sh\necho 0\n")
    server.stand_in("runuser", f"#!/bin/sh\n{answer}\n")
    server.stand_in("systemctl", f'#!/bin/sh\necho systemctl "$@" >>{server.log}\nexit 1\n')
    server.run(
        "app/restore.sh", "latest"
    )  # it stops at the stand-ins, after or before the question
    assert ("stop postgresql@18-main" in server.log.read_text()) is not asked


def test_it_says_so_when_the_version_before_does_not_start_either(server: Server) -> None:
    assert server.deploy(GOOD).returncode == 0
    failed = server.deploy(BAD, STUCK="1")
    assert failed.returncode == 1
    assert "does not start either" in failed.stderr
    assert "is back" not in failed.stderr
