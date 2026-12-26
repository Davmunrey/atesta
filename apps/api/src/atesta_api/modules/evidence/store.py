"""Where uploaded evidence files live (evidence-file-uploads spec).

The API is the only writer. A key is built by the server under `<organization_id>/evidence/`
and is never echoed in an error: it carries a file name (rule 2).
"""

import base64
import re
import shutil
import uuid
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, BinaryIO, Protocol

from botocore.exceptions import (  # type: ignore[import-untyped]  # botocore ships no stubs
    BotoCoreError,
    ClientError,
)

from atesta_api.platform.devenv import require_dev
from atesta_api.platform.object_storage import s3_client

_CHUNK = 1024 * 1024
_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]+")


def storage_key_for(organization_id: uuid.UUID, evidence_id: uuid.UUID, filename: str) -> str:
    """Server-built S3 key under the tenant prefix (ADR-004). Never accept a client key."""
    name = _UNSAFE.sub("_", filename).strip("._") or "file"
    return f"{organization_id}/evidence/{evidence_id}/{name[:120]}"


class StoreUnavailableError(Exception):
    """The store did not accept the write or could not answer the read."""


class ObjectRefusedError(StoreUnavailableError):
    """The store refuses this one object. In the bucket it is missing, or its clean tag is: the API
    may not list, so S3 answers 403 for both."""


class ObjectMissingError(Exception):
    """No object under the key: for a recorded file, an integrity failure."""


@dataclass(frozen=True, slots=True)
class FilesErased:
    """Stored versions under an organization's prefix: a replaced file counts once per version."""

    erased: int
    left: int | None  # None: the store stopped answering, so what is left is not known


class EvidenceStore(Protocol):
    # True when a malware scanner reports on every new object (evidence-malware-scanning spec).
    scanned: bool
    # True when that scanner is ours and an upload has to queue its scan (eu-hosting spec).
    scan_queued: bool

    def write(self, key: str, body: BinaryIO, *, sha256: str, media_type: str, size: int) -> None:
        """Store the whole body under the key. A repeated key is a new version."""

    def read(self, key: str, max_bytes: int, version: str | None = None) -> bytes:
        """At most max_bytes of the object (of that version, when given), so a swapped-in huge
        object cannot fill memory."""

    def read_latest(self, key: str, max_bytes: int) -> tuple[bytes, str | None]:
        """The newest version's bytes, at most max_bytes, and which version they are."""

    def erase(self, organization_id: uuid.UUID, *, execute: bool) -> FilesErased:
        """Delete every stored version of an erased organization, scan outputs included, lifting
        its lock (owner, 2026-12-25, #690). A version the store does not delete is counted as left.
        It never raises for an outage: what was erased before it still counts. Without execute,
        only count."""


class LocalEvidenceStore:
    """A directory laid out like the bucket, for local development and tests. No scanner, and
    one version per key: a given version is ignored."""

    scanned = False
    scan_queued = False

    def __init__(self, root: Path) -> None:
        require_dev("LocalEvidenceStore")
        root.mkdir(parents=True, exist_ok=True)
        self.root = root.resolve()

    def _path(self, key: str) -> Path:
        parts = key.split("/")
        if not key or any(p in ("", ".", "..") or "\\" in p or "\x00" in p for p in parts):
            raise ValueError("unsafe evidence key")
        path = self.root.joinpath(*parts)
        if not path.resolve().is_relative_to(self.root):  # a symlink must not lead outside
            raise ValueError("unsafe evidence key")
        return path

    def write(self, key: str, body: BinaryIO, *, sha256: str, media_type: str, size: int) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as handle:
            shutil.copyfileobj(body, handle, _CHUNK)

    def read(self, key: str, max_bytes: int, version: str | None = None) -> bytes:
        try:
            with self._path(key).open("rb") as handle:
                return handle.read(max_bytes)
        except FileNotFoundError:
            raise ObjectMissingError from None

    def read_latest(self, key: str, max_bytes: int) -> tuple[bytes, str | None]:
        return self.read(key, max_bytes), None

    def erase(self, organization_id: uuid.UUID, *, execute: bool) -> FilesErased:
        folder = self._path(str(organization_id))
        found = sum(1 for p in folder.rglob("*") if p.is_file() or p.is_symlink())
        if not execute:
            return FilesErased(0, found)
        if folder.exists():
            shutil.rmtree(folder)
        return FilesErased(found, 0)


class S3EvidenceStore:
    """The evidence bucket (hosted-environment spec, `s3-evidence`).

    The SHA-256 goes with the write, so S3 refuses bytes that changed on the way; Object Lock
    also requires a checksum on every upload. Encryption and retention are the bucket's defaults.
    Every file is scanned: in AWS by GuardDuty Malware Protection, which watches the bucket; with
    `scan_queued`, by our own antivirus, from a job the upload queues (eu-hosting spec).
    """

    scanned = True

    def __init__(self, bucket: str, client: Any, *, scan_queued: bool = False) -> None:
        self._bucket = bucket
        self._client = client
        self.scan_queued = scan_queued

    def write(self, key: str, body: BinaryIO, *, sha256: str, media_type: str, size: int) -> None:
        try:
            self._client.put_object(
                Bucket=self._bucket,
                Key=key,
                Body=body,
                ContentType=media_type,
                ContentLength=size,
                ChecksumSHA256=base64.b64encode(bytes.fromhex(sha256)).decode(),
            )
        except (BotoCoreError, ClientError) as error:
            raise StoreUnavailableError(type(error).__name__) from None

    def read(self, key: str, max_bytes: int, version: str | None = None) -> bytes:
        return self._get(key, max_bytes, {} if version is None else {"VersionId": version})[0]

    def read_latest(self, key: str, max_bytes: int) -> tuple[bytes, str | None]:
        return self._get(key, max_bytes, {})

    def _get(self, key: str, max_bytes: int, which: dict[str, str]) -> tuple[bytes, str | None]:
        try:
            response = self._client.get_object(Bucket=self._bucket, Key=key, **which)
            data: bytes = response["Body"].read(max_bytes)
        except ClientError as error:
            reason = error.response.get("Error", {}).get("Code")
            if reason in ("NoSuchKey", "NoSuchVersion"):
                raise ObjectMissingError from None
            if reason == "AccessDenied":
                raise ObjectRefusedError(reason) from None
            raise StoreUnavailableError(type(error).__name__) from None
        except BotoCoreError as error:
            raise StoreUnavailableError(type(error).__name__) from None
        return data, response.get("VersionId")

    def versions(self, before: datetime | None = None) -> Counter[str]:
        """How many versions older than `before` each key has in the whole bucket."""
        found: Counter[str] = Counter()
        for page in self._client.get_paginator("list_object_versions").paginate(
            Bucket=self._bucket
        ):
            found.update(
                v["Key"]
                for v in page.get("Versions", [])
                if before is None or v["LastModified"] < before
            )
        return found

    def _versions(self, organization_id: uuid.UUID) -> Iterator[list[dict[str, str]]]:
        """Pages of every version and delete marker under the prefix, a page at most 1,000."""
        pages = self._client.get_paginator("list_object_versions").paginate(
            Bucket=self._bucket, Prefix=f"{organization_id}/"
        )
        for page in pages:
            found = [*page.get("Versions", []), *page.get("DeleteMarkers", [])]
            yield [{"Key": v["Key"], "VersionId": v["VersionId"]} for v in found]

    def erase(self, organization_id: uuid.UUID, *, execute: bool) -> FilesErased:
        erased = left = 0
        try:
            for versions in self._versions(organization_id):
                kept = len(versions)
                if execute and versions:
                    # Only the erasure task's role may lift the lock (infra, s3-evidence).
                    answer = self._client.delete_objects(
                        Bucket=self._bucket,
                        Delete={"Objects": versions, "Quiet": True},
                        BypassGovernanceRetention=True,
                    )
                    kept = len(answer.get("Errors", []))
                erased += len(versions) - kept
                left += kept
        except (BotoCoreError, ClientError):
            return FilesErased(erased, None)
        return FilesErased(erased, left)


def erasure_stores(env: Mapping[str, str]) -> list[EvidenceStore]:
    """Every place an erased organization's files are in: the store, and its copy in another region
    (eu-hosting spec). Outside AWS the copy must be named, or its files would stay unnoticed."""
    store = store_from_env(env)
    if store is None:
        return []
    copy = env.get("ATESTA_EVIDENCE_COPY_BUCKET")
    if copy is None:
        if isinstance(store, S3EvidenceStore) and "ATESTA_S3_ENDPOINT" in env:
            raise ValueError("ATESTA_EVIDENCE_COPY_BUCKET is not set: the copies would be left")
        return [store]
    if copy == env["ATESTA_EVIDENCE_BUCKET"]:
        raise ValueError("ATESTA_EVIDENCE_COPY_BUCKET is the store itself")
    there = {
        **env,
        "ATESTA_S3_ENDPOINT": env["ATESTA_EVIDENCE_COPY_ENDPOINT"],
        "ATESTA_S3_REGION": env["ATESTA_EVIDENCE_COPY_REGION"],
    }
    return [store, S3EvidenceStore(copy, s3_client(there))]


def store_from_env(env: Mapping[str, str]) -> EvidenceStore | None:
    """The store named by ATESTA_EVIDENCE_STORE; None (uploads disabled) when it is unset."""
    kind = env.get("ATESTA_EVIDENCE_STORE")
    if kind is None:
        return None
    if kind == "local":
        return LocalEvidenceStore(Path(env["ATESTA_EVIDENCE_STORE_DIR"]))
    if kind == "s3":
        bucket = env["ATESTA_EVIDENCE_BUCKET"]
        scanner = env.get("ATESTA_EVIDENCE_SCANNER", "guardduty")
        if scanner not in ("guardduty", "clamd"):
            raise ValueError("ATESTA_EVIDENCE_SCANNER must be 'guardduty' or 'clamd'")
        return S3EvidenceStore(bucket, s3_client(env), scan_queued=scanner == "clamd")
    raise ValueError("ATESTA_EVIDENCE_STORE must be 'local' or 's3'")
