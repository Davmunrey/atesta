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

The last line is the run's outcome, `{"event": "erasure.run", "status": "finished" | "failed"}`,
which the alarm counts (infra, modules/ecs/runner.tf); a refusal or an error exits non-zero.
"""

import argparse
import json
import os
import sys
import uuid

from sqlalchemy import Engine

from atesta_api.modules.evidence.api import EvidenceStore, store_from_env
from atesta_api.modules.identity.api import (
    ErasureRefusedError,
    due_erasure_requests,
    run_erasure_request,
    settle_erasure_files,
)
from atesta_api.ops import owner_engine


def _emit(**event: object) -> None:
    print(json.dumps(event), flush=True)


def _erase(engine: Engine, store: EvidenceStore, request: uuid.UUID, *, execute: bool) -> bool:
    """One request: its rows, then its files. False when files are left or may be."""
    with engine.begin() as conn:
        conn.exec_driver_sql("SET LOCAL ROLE atesta_owner")
        run = run_erasure_request(conn, request, execute=execute)
    files = store.erase(run.organization_id, execute=execute)
    event = "erasure.dry_run"
    if execute:
        with engine.begin() as conn:
            conn.exec_driver_sql("SET LOCAL ROLE atesta_owner")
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
            with engine.begin() as conn:
                conn.exec_driver_sql("SET LOCAL ROLE atesta_owner")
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
