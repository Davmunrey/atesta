"""Check that every evidence file is also in the copy in another region (eu-hosting spec).

    python -m atesta_api.ops.evidence_copy

The provider copies each new version by itself and tells nobody when it stops. This counts, by key,
the versions older than a day that the copy lacks. It runs with the erasure task's storage key, the
only one that may list both places, and it reads no file. The one line it prints carries counts,
never a key, which holds a file's name (rule 2):

    {"event": "evidence_copy.checked", "status": "complete" | "missing" | "failed", ...}

The server's watch tells a person about anything but `complete`.
"""

import json
import os
import sys
from datetime import UTC, datetime, timedelta

from atesta_api.modules.evidence.api import S3EvidenceStore, erasure_stores

SETTLED = timedelta(days=1)  # younger ones may still be on their way


def main() -> None:
    result: dict[str, object]
    try:
        original, copy = (s for s in erasure_stores(os.environ) if isinstance(s, S3EvidenceStore))
        files = original.versions(before=datetime.now(UTC) - SETTLED)
        missing = 0
        if lacking := files - copy.versions():  # an erasure under way deletes from both meanwhile
            missing = (lacking & original.versions()).total()
        result = {
            "status": "missing" if missing else "complete",
            "files": files.total(),
            "missing": missing,
        }
    except Exception as error:  # without the message: it may hold a key
        result = {"status": "failed", "error": type(error).__name__}
    print(json.dumps({"event": "evidence_copy.checked", **result}), flush=True)
    sys.exit(result["status"] != "complete")


if __name__ == "__main__":
    main()
