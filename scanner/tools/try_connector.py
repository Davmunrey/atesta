"""Run one connector against a real account, from the operator's own computer.

    uv run python scanner/tools/try_connector.py github \\
        --account organization=<name> --account app_id=<number> \\
        --secret private_key=<path to the .pem file>

It runs the scanner image as production does, and prints the verdict and how many resources passed
and failed each check: never a resource's name or a key. The key is read from its file and reaches
the container on stdin only. What the run wrote is deleted unless --keep is given. The steps, and
how to revoke the key afterwards, are in docs/runbooks/real-account.md.
"""

import argparse
import json
import shutil
import subprocess
import tempfile
import uuid
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from atesta_core.connectors.definition import Definition, check_credential, check_values
from atesta_core.ocsf import OcsfError, parse_findings
from atesta_scanner.definitions import read_definitions
from atesta_scanner.exits import ExitCode
from atesta_scanner.run import CONNECTOR_FILE, EMPTY_FILE, VERIFICATION_FILE

CATALOG = Path(__file__).resolve().parents[2] / "catalog" / "connectors"
TIMEOUT_SECONDS = 1800
NOT_STARTED = (125, 126, 127)  # docker's own codes: the container never ran
WORDS = {"pass": "passed", "fail": "failed", "manual": "to check by hand"}
# As the local runner has it (scanner-connectors spec, Runners).
HARDENING = (
    *("--user", "10001", "--read-only", "--tmpfs", "/work", "--tmpfs", "/home/scanner"),
    *("--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--cpus", "2", "--memory", "4g"),
)


def _pairs(values: Sequence[str]) -> dict[str, str]:
    pairs = [value.partition("=") for value in values]
    if not all(name and sign for name, sign, _ in pairs):
        raise SystemExit("write each value as name=value")
    return {name: value for name, _, value in pairs}


def _secret(path: Path) -> str:
    """The key in the file. Errors name the file, never what it holds."""
    found = path.expanduser().resolve()
    if any((parent / ".git").exists() for parent in found.parents):
        raise SystemExit("keep the key outside any repository")
    try:
        return found.read_text()
    except (OSError, UnicodeDecodeError):
        raise SystemExit(f"cannot read {path}") from None


def _values(definition: Definition, account: dict[str, str], secret: dict[str, str]) -> None:
    wrong = [
        *check_values(definition.account, account),
        *check_credential(definition, secret),
    ]
    if wrong:
        raise SystemExit(f"missing or malformed: {', '.join(sorted(wrong))}")


def _show(definition: Definition, out: Path, code: int) -> bool:
    """What a person needs to know, and nothing that names a resource."""
    print(f"exit code: {code}")
    if code in NOT_STARTED:
        print("docker did not start the image: build it first, and check that Docker is running")
        return False
    verification = out / VERIFICATION_FILE
    if not verification.exists():
        print("verdict: none, the run stopped before it")
        return False
    result = json.loads(verification.read_text())
    print(f"verdict: {result['verdict']}")
    for name in ("missing", "extra", "limits"):
        if result.get(name):
            print(f"{name}: {', '.join(map(str, result[name]))}")
    output = out / CONNECTOR_FILE
    if code != ExitCode.DONE or not output.exists():
        return False
    try:
        findings = parse_findings(output.read_bytes())
    except OcsfError as error:
        print(f"output: {error}")
        return False
    listed = out / EMPTY_FILE
    empty = json.loads(listed.read_text()) if listed.exists() else []
    counts = Counter((finding.check_id, finding.status) for finding in findings)
    for check in definition.check_ids:
        found = {status: n for (name, status), n in counts.items() if name == check}
        told = ", ".join(f"{found[s]} {word}" for s, word in WORDS.items() if s in found)
        print(f"{check}: {told or ('nothing to check' if check in empty else 'no result')}")
    return bool(result["verdict"] == "ok")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one connector against a real account.")
    parser.add_argument("connector")
    parser.add_argument("--account", action="append", default=[], metavar="NAME=VALUE")
    parser.add_argument("--secret", action="append", default=[], metavar="NAME=FILE")
    parser.add_argument("--image", default="atesta-scanner")
    parser.add_argument("--docker", default="docker")
    parser.add_argument("--work", type=Path, help="an empty folder for what the run writes")
    parser.add_argument("--keep", action="store_true", help="do not delete what the run wrote")
    args = parser.parse_args(argv)
    definition = read_definitions(CATALOG).get(args.connector)
    if definition is None:
        raise SystemExit("no such connector")
    account = _pairs(args.account)
    secret = {name: _secret(Path(path)) for name, path in _pairs(args.secret).items()}
    _values(definition, account, secret)
    work = args.work or Path(tempfile.mkdtemp(prefix="atesta-try-"))
    out, job = work / "out", work / "job.json"
    out.mkdir(parents=True)
    out.chmod(0o777)  # the container's user 10001 writes here
    job.write_text(
        json.dumps(
            {
                "organization_id": str(uuid.uuid4()),
                "scan_id": str(uuid.uuid4()),
                "attempt": 1,
                "provider": definition.key,
                "tenant": "",
                "excluded": [],
                "allowlist_version": definition.version,
                "account": account,
                "credential_ref": "local:try",
            }
        )
    )
    try:
        done = subprocess.run(  # noqa: S603 - fixed argv, no shell, the operator's own machine
            [
                *(args.docker, "run", "-i", "--rm", *HARDENING),
                *("-v", f"{job.resolve()}:/job/job.json:ro", "-v", f"{out.resolve()}:/output:rw"),
                *(args.image, "scan"),
            ],
            input=json.dumps(secret).encode(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=TIMEOUT_SECONDS,
            check=False,
        )
        good = _show(definition, out, done.returncode)
    finally:
        if args.keep:
            print(f"kept: {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())
