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
after the rows are gone. Files that are copied to another region are erased there too. Without an
evidence store, nothing is erased.

Each owner is then emailed a certificate (customer-experience spec, #719). Mail that is down keeps
the address for the next run, for 30 days at most.

The run also deletes the accounts of people who asked for it, and of those an erasure leaves with no
organization: in the sign-in service, then their row (account-deletion spec, #778).

The last line is the run's outcome, `{"event": "erasure.run", "status": "finished" | "failed"}`,
which the alarm counts (infra, modules/ecs/runner.tf); a refusal or an error exits non-zero.
"""

import argparse
import json
import os
import sys
import uuid
from collections import Counter
from collections.abc import Iterator, Sequence
from contextlib import contextmanager

from sqlalchemy import Connection, Engine

from atesta_api.modules.connections.api import (
    CredentialStore,
    credential_store_from_env,
    stored_keys,
)
from atesta_api.modules.evidence.api import EvidenceStore, FilesErased, erasure_stores
from atesta_api.modules.identity.api import (
    AccountEnd,
    ErasureRefusedError,
    ErasureRun,
    accounts_to_delete,
    certificate_sent,
    due_erasure_requests,
    expire_certificates,
    finish_account_deletion,
    pending_certificates,
    run_erasure_request,
    settle_erasure_files,
    sign_in_accounts_from_env,
)
from atesta_api.modules.notifications.api import (
    MailSendError,
    forget_person,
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


def _delete_accounts(engine: Engine) -> bool:
    """The accounts people deleted, and those of the people an erasure left with no organization.
    False when one failed: it is tried again on the next run."""
    with _as_owner(engine) as conn:
        found = accounts_to_delete(conn)
    if not found:
        return True
    accounts = sign_in_accounts_from_env()
    ends: Counter[AccountEnd] = Counter()
    failed = 0
    gone: list[str] = []
    for user_id in found:  # one that fails never holds back the next
        try:
            with _as_owner(engine) as conn:
                end = finish_account_deletion(conn, user_id, accounts)
                if end != AccountEnd.KEPT:
                    forget_person(conn, user_id)
            ends[end] += 1
            if end != AccountEnd.KEPT:
                gone.append(str(user_id))
        except Exception as error:  # without the message: it may name the account
            print(f"error: account: {type(error).__name__}", file=sys.stderr)
            failed += 1
    counts = {end.value: ends[end] for end in AccountEnd}
    # Ids that name nobody any more: after a restore, they say whom to delete again (restore.md).
    _emit(event="erasure.accounts", **counts, failed=failed, accounts=gone)
    return not failed


def _erase_files(
    stores: Sequence[EvidenceStore], organization: uuid.UUID, *, execute: bool
) -> tuple[FilesErased, int]:
    """From every place they are in, and how many of the erased were only copies."""
    each = [store.erase(organization, execute=execute) for store in stores]
    left = [files.left for files in each if files.left is not None]
    files = FilesErased(each[0].erased, sum(left) if len(left) == len(each) else None)
    return files, sum(copy.erased for copy in each[1:])


def _erase(
    engine: Engine, stores: Sequence[EvidenceStore], request: uuid.UUID, *, execute: bool
) -> bool:
    """One request: its rows, then its files. False when files are left or may be."""
    keys = credential_store_from_env(os.environ)
    with _as_owner(engine) as conn:
        run = _erase_rows(conn, keys, request, execute=execute)
    files, copies = _erase_files(stores, run.organization_id, execute=execute)
    event = "erasure.dry_run"
    if execute:
        with _as_owner(engine) as conn:
            done = settle_erasure_files(
                conn, request, erased=files.erased, left=files.left, copies=copies
            )
        waiting = "erasure.to_confirm" if files.left == 0 else "erasure.files_left"
        event = "erasure.executed" if done else waiting
    _emit(
        event=event,
        request=str(run.request_id),
        organization=str(run.organization_id),
        receipt=None if run.receipt_id is None else str(run.receipt_id),
        rows=run.rows,
        files_erased=files.erased,
        copies_erased=copies,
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
        stores = erasure_stores(os.environ)
        if not stores:
            raise ErasureRefusedError("no evidence store: the organization's files would be left")
        if args.pending:
            with _as_owner(engine) as conn:
                requests = due_erasure_requests(conn)
        else:
            requests = [args.request]
        for request in requests:  # one that fails never holds back the next
            try:
                if not _erase(engine, stores, request, execute=args.execute):
                    code = max(code, 1)
            except ErasureRefusedError as refused:
                print(f"refused: {refused}", file=sys.stderr)
                code = 2
            except Exception as error:  # without the message: it may hold data
                print(f"error: {request}: {type(error).__name__}", file=sys.stderr)
                code = max(code, 1)
        for step in (_delete_accounts, _certify) if args.execute else ():
            if not step(engine):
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
