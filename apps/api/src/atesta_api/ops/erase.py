"""Erase organizations whose erasure was requested and approved (operator-portal spec, "Erasure").

    python -m atesta_api.ops.erase --request <id>           # dry run: what would be deleted
    python -m atesta_api.ops.erase --request <id> --execute
    python -m atesta_api.ops.erase --pending --execute      # the scheduled runner (#502)

There is one erasure implementation, `identity.api.run_erasure_request`. It refuses a request that
is unknown, not approved, cancelled, already executed, or whose closure date has not passed, so
nothing is erased without a second admin's approval (or a sole admin's after 72 hours) and the
30-day closure. Each request erases its rows in one transaction and then its stored files,
whose lock it lifts (owner, 2026-12-25, #690). While a file is left, the receipt says how
many, the run counts as failed so that the alarm says so, and the next run tries again. The request
is executed when a run a day later still finds nothing, because a scan under way can write a file
after the rows are gone. Without an evidence store, nothing is erased.

Each owner is then emailed a certificate (customer-experience spec, #719). Mail that is down keeps
the address for the next run, for 30 days at most.

The last line is the run's outcome, `{"event": "erasure.run", "status": "finished" | "failed"}`,
which the alarm counts (infra, modules/ecs/runner.tf); a refusal or an error exits non-zero.
"""

import argparse
import json
import os
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Connection, Engine

from atesta_api.modules.connections.api import (
    CredentialStore,
    credential_store_from_env,
    stored_keys,
)
from atesta_api.modules.evidence.api import EvidenceStore, store_from_env
from atesta_api.modules.identity.api import (
    ErasureRefusedError,
    ErasureRun,
    certificate_sent,
    due_erasure_requests,
    expire_certificates,
    pending_certificates,
    run_erasure_request,
    settle_erasure_files,
)
from atesta_api.modules.notifications.api import (
    MailSendError,
    mail_config_from_env,
    send_certificate,
)
from atesta_api.ops import owner_engine


def _emit(**event: object) -> None:
    print(json.dumps(event), flush=True)


@contextmanager
def _as_owner(engine: Engine) -> Iterator[Connection]:
    with engine.begin() as conn:
        conn.exec_driver_sql("SET LOCAL ROLE atesta_owner")
        yield conn


def _certify(engine: Engine) -> bool:
    """Email the owners of finished erasures. False when mail refused one for good, or when an
    address was dropped unsent; mail that is only down, or not set up, waits for the next run."""
    config = mail_config_from_env(os.environ, members=False)
    with _as_owner(engine) as conn:
        expired = expire_certificates(conn)
        pending = pending_certificates(conn)
    sent = waiting = refused = 0
    for certificate in pending:
        for recipient in certificate.recipients:
            if config is None:
                waiting += 1
                continue
            try:
                send_certificate(config, certificate, recipient)
            except MailSendError as problem:  # its code only: SES names the address (rule 2)
                waiting += 1
                refused += not problem.retry
                continue
            with _as_owner(engine) as conn:
                certificate_sent(conn, certificate.request_id, recipient)
            sent += 1
    if sent or waiting or expired:
        _emit(event="erasure.certificates", sent=sent, waiting=waiting, expired=expired)
    return not refused and not expired


def _erase_rows(
    conn: Connection, keys: CredentialStore | None, request: uuid.UUID, *, execute: bool
) -> ErasureRun:
    """The rows, and with them the read-only keys only they name (connector-definitions spec): if
    a key cannot be deleted, the transaction keeps its row and the next run tries again."""
    run = run_erasure_request(conn, request, execute=False)
    refs = stored_keys(conn, run.organization_id)
    if refs and keys is None:
        raise ErasureRefusedError("no credential store: the organization's keys would be left")
    if execute:
        run = run_erasure_request(conn, request, execute=True)
        for ref in refs:
            if keys is not None:
                keys.delete(ref)
    return run


def _erase(engine: Engine, store: EvidenceStore, request: uuid.UUID, *, execute: bool) -> bool:
    """One request: its rows, then its files. False when files are left or may be."""
    keys = credential_store_from_env(os.environ)
    with _as_owner(engine) as conn:
        run = _erase_rows(conn, keys, request, execute=execute)
    files = store.erase(run.organization_id, execute=execute)
    event = "erasure.dry_run"
    if execute:
        with _as_owner(engine) as conn:
            done = settle_erasure_files(conn, request, erased=files.erased, left=files.left)
        waiting = "erasure.to_confirm" if files.left == 0 else "erasure.files_left"
        event = "erasure.executed" if done else waiting
    _emit(
        event=event,
        request=str(run.request_id),
        organization=str(run.organization_id),
        receipt=None if run.receipt_id is None else str(run.receipt_id),
        rows=run.rows,
        files_erased=files.erased,
        files_left=files.left,
    )
    return files.left == 0 or (not execute and files.left is not None)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--request", type=uuid.UUID, help="one erasure request id")
    which.add_argument("--pending", action="store_true", help="every approved, due request")
    parser.add_argument("--execute", action="store_true", help="delete; without it, a dry run")
    args = parser.parse_args()
    engine = owner_engine()
    code = 0
    try:
        store = store_from_env(os.environ)
        if store is None:
            raise ErasureRefusedError("no evidence store: the organization's files would be left")
        if args.pending:
            with _as_owner(engine) as conn:
                requests = due_erasure_requests(conn)
        else:
            requests = [args.request]
        for request in requests:  # one that fails never holds back the next
            try:
                if not _erase(engine, store, request, execute=args.execute):
                    code = max(code, 1)
            except ErasureRefusedError as refused:
                print(f"refused: {refused}", file=sys.stderr)
                code = 2
            except Exception as error:  # without the message: it may hold data
                print(f"error: {request}: {type(error).__name__}", file=sys.stderr)
                code = max(code, 1)
        if args.execute and not _certify(engine):
            code = max(code, 1)
    except ErasureRefusedError as refused:
        print(f"refused: {refused}", file=sys.stderr)
        code = 2
    except Exception as error:  # the run's outcome is still logged, without the message
        print(f"error: {type(error).__name__}", file=sys.stderr)
        code = 1
    finally:
        engine.dispose()
    _emit(event="erasure.run", status="finished" if code == 0 else "failed")
    sys.exit(code)


if __name__ == "__main__":
    main()
