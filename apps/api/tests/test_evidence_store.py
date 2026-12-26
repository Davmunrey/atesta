"""Evidence stores (evidence-file-uploads spec): local for development, S3 for hosted."""

import base64
import hashlib
import io
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import boto3
import pytest
from atesta_api.modules.evidence.api import (
    FilesErased,
    LocalEvidenceStore,
    ObjectMissingError,
    ObjectRefusedError,
    S3EvidenceStore,
    StoreUnavailableError,
    erasure_stores,
    store_from_env,
)
from botocore.response import StreamingBody
from botocore.stub import Stubber

DATA = b"%PDF-1.7\nsynthetic\n"
DIGEST = hashlib.sha256(DATA).hexdigest()
KEY = "11111111-1111-4111-8111-111111111111/evidence/22222222-2222-4222-8222-222222222222/a.pdf"
BUCKET = "atesta-test-evidence"


@pytest.fixture
def dev(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATESTA_ENV", "test")


# --- local ---------------------------------------------------------------------------------


@pytest.mark.parametrize("env", [None, "prod", "production", "staging", ""])
def test_the_local_store_refuses_to_start_outside_development(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, env: str | None
) -> None:
    if env is None:
        monkeypatch.delenv("ATESTA_ENV", raising=False)
    else:
        monkeypatch.setenv("ATESTA_ENV", env)
    with pytest.raises(RuntimeError, match="ATESTA_ENV"):
        LocalEvidenceStore(tmp_path)


def test_the_local_store_round_trips_and_bounds_its_reads(tmp_path: Path, dev: None) -> None:
    store = LocalEvidenceStore(tmp_path / "evidence")
    store.write(KEY, io.BytesIO(DATA), sha256=DIGEST, media_type="application/pdf", size=len(DATA))
    assert store.read(KEY, max_bytes=1000) == DATA
    assert store.read(KEY, max_bytes=4) == DATA[:4]
    with pytest.raises(ObjectMissingError):
        store.read(KEY.replace("a.pdf", "b.pdf"), max_bytes=10)
    # A second write under the same key is a new version, as in the versioned bucket.
    store.write(KEY, io.BytesIO(b"v2"), sha256="0" * 64, media_type="text/plain", size=2)
    assert store.read(KEY, max_bytes=10) == b"v2"


@pytest.mark.parametrize(
    "key", ["", "/etc/passwd", "../outside", "a/../../b", "a//b", "a/./b", "a\\b", "a/b\x00"]
)
def test_the_local_store_refuses_unsafe_keys(tmp_path: Path, dev: None, key: str) -> None:
    store = LocalEvidenceStore(tmp_path / "evidence")
    with pytest.raises(ValueError, match="unsafe"):
        store.write(key, io.BytesIO(b"x"), sha256=DIGEST, media_type="text/plain", size=1)
    with pytest.raises(ValueError, match="unsafe"):
        store.read(key, max_bytes=1)


def test_the_local_store_does_not_follow_a_symlink_out_of_its_root(
    tmp_path: Path, dev: None
) -> None:
    store = LocalEvidenceStore(tmp_path / "evidence")
    (tmp_path / "outside").mkdir()
    (store.root / "org").symlink_to(tmp_path / "outside")
    with pytest.raises(ValueError, match="unsafe"):
        store.write("org/a.pdf", io.BytesIO(b"x"), sha256=DIGEST, media_type="x/y", size=1)


# --- S3 (botocore stubber: no network) -----------------------------------------------------


@pytest.fixture
def s3() -> Any:
    return boto3.client(
        "s3",
        region_name="eu-south-2",
        aws_access_key_id="test",
        aws_secret_access_key="test",  # noqa: S106 - stubbed client, never sent
    )


def test_the_s3_store_sends_the_checksum_type_and_length(s3: Any) -> None:
    body = io.BytesIO(DATA)
    with Stubber(s3) as stub:
        stub.add_response(
            "put_object",
            {},
            {
                "Bucket": BUCKET,
                "Key": KEY,
                "Body": body,
                "ContentType": "application/pdf",
                "ContentLength": len(DATA),
                "ChecksumSHA256": base64.b64encode(bytes.fromhex(DIGEST)).decode(),
            },
        )
        S3EvidenceStore(BUCKET, s3).write(
            KEY, body, sha256=DIGEST, media_type="application/pdf", size=len(DATA)
        )
        stub.assert_no_pending_responses()


def test_the_s3_store_reads_at_most_the_bytes_asked_for(s3: Any) -> None:
    stored = DATA + b"appended by someone else"
    with Stubber(s3) as stub:
        stub.add_response(
            "get_object",
            {"Body": StreamingBody(io.BytesIO(stored), len(stored))},
            {"Bucket": BUCKET, "Key": KEY},
        )
        assert (
            S3EvidenceStore(BUCKET, s3).read(KEY, max_bytes=len(DATA) + 1)
            == stored[: len(DATA) + 1]
        )


def test_the_s3_store_reads_the_scanned_version_when_one_is_given(s3: Any) -> None:
    """evidence-malware-scanning spec D5: the version GuardDuty read is the one served."""
    with Stubber(s3) as stub:
        stub.add_response(
            "get_object",
            {"Body": StreamingBody(io.BytesIO(DATA), len(DATA))},
            {"Bucket": BUCKET, "Key": KEY, "VersionId": "v-scanned"},
        )
        assert S3EvidenceStore(BUCKET, s3).read(KEY, len(DATA) + 1, version="v-scanned") == DATA
        stub.assert_no_pending_responses()


ORG = uuid.UUID(int=7)


def _page(*versions: str, marker: str | None = None) -> dict[str, Any]:
    page: dict[str, Any] = {"Versions": [{"Key": KEY, "VersionId": v} for v in versions]}
    return {**page, "DeleteMarkers": [{"Key": KEY, "VersionId": marker}]} if marker else page


def test_erasing_an_organization_deletes_every_version_and_counts_what_is_left(s3: Any) -> None:
    """Issue 690: versions and delete markers of its prefix only, lifting their lock."""
    listed = {"Bucket": BUCKET, "Prefix": f"{ORG}/"}
    with Stubber(s3) as stub:
        stub.add_response("list_object_versions", _page("v1", "v2", marker="m1"), listed)
        denied = {"Key": KEY, "VersionId": "v2", "Code": "AccessDenied", "Message": "locked"}
        asked = [{"Key": KEY, "VersionId": v} for v in ("v1", "v2", "m1")]
        stub.add_response(
            "delete_objects",
            {"Errors": [denied]},
            {
                "Bucket": BUCKET,
                "Delete": {"Objects": asked, "Quiet": True},
                "BypassGovernanceRetention": True,
            },
        )
        store = S3EvidenceStore(BUCKET, s3)
        assert store.erase(ORG, execute=True) == FilesErased(erased=2, left=1)
        stub.add_response("list_object_versions", _page("v2"), listed)
        assert store.erase(ORG, execute=False) == FilesErased(erased=0, left=1)  # a dry run
        stub.assert_no_pending_responses()


def test_an_outage_midway_keeps_the_count_of_what_was_erased(s3: Any) -> None:
    """A receipt must not lose the versions deleted before the store stopped answering."""
    store = S3EvidenceStore(BUCKET, s3)
    with Stubber(s3) as stub:
        first = {**_page("v1"), "IsTruncated": True, "NextKeyMarker": KEY, "KeyMarker": ""}
        stub.add_response("list_object_versions", {**first, "NextVersionIdMarker": "v1"})
        stub.add_response("delete_objects", {})
        stub.add_client_error("list_object_versions", service_error_code="InternalError")
        assert store.erase(ORG, execute=True) == FilesErased(erased=1, left=None)
        stub.add_client_error("list_object_versions", service_error_code="AccessDenied")
        assert store.erase(ORG, execute=False) == FilesErased(erased=0, left=None)


def test_an_object_the_bucket_refuses_is_told_apart_from_an_outage(s3: Any) -> None:
    store = S3EvidenceStore(BUCKET, s3)
    with Stubber(s3) as stub:
        stub.add_client_error("get_object", service_error_code="AccessDenied")
        with pytest.raises(ObjectRefusedError):
            store.read(KEY, max_bytes=10)
        stub.add_client_error("get_object", service_error_code="InternalError")
        with pytest.raises(StoreUnavailableError) as outage:
            store.read(KEY, max_bytes=10)
        assert not isinstance(outage.value, ObjectRefusedError)


def test_the_local_store_erases_one_organization_only(tmp_path: Path, dev: None) -> None:
    store = LocalEvidenceStore(tmp_path / "evidence")
    other = uuid.UUID(int=8)
    for org in (ORG, other):
        for name in ("evidence/a.pdf", "scans/s/out/b.json"):
            store.write(f"{org}/{name}", io.BytesIO(DATA), sha256=DIGEST, media_type="x/y", size=1)
    assert store.erase(ORG, execute=False) == FilesErased(erased=0, left=2)
    assert store.erase(ORG, execute=True) == FilesErased(erased=2, left=0)
    assert store.erase(ORG, execute=True) == FilesErased(erased=0, left=0)
    assert store.erase(other, execute=False).left == 2


def test_only_the_s3_store_has_a_scanner(tmp_path: Path, dev: None, s3: Any) -> None:
    """The local store never claims a scan ran (evidence-malware-scanning spec)."""
    assert S3EvidenceStore(BUCKET, s3).scanned is True
    local = LocalEvidenceStore(tmp_path / "evidence")
    assert local.scanned is False
    local.write(KEY, io.BytesIO(DATA), sha256=DIGEST, media_type="application/pdf", size=len(DATA))
    assert local.read(KEY, 100, version="ignored-locally") == DATA


def test_the_s3_store_tells_a_missing_object_from_an_outage(s3: Any) -> None:
    store = S3EvidenceStore(BUCKET, s3)
    with Stubber(s3) as stub:
        stub.add_client_error("get_object", service_error_code="NoSuchKey", http_status_code=404)
        with pytest.raises(ObjectMissingError):
            store.read(KEY, max_bytes=10)
        stub.add_client_error("get_object", service_error_code="SlowDown", http_status_code=503)
        with pytest.raises(StoreUnavailableError):
            store.read(KEY, max_bytes=10)
        stub.add_client_error("put_object", service_error_code="BadDigest", http_status_code=400)
        with pytest.raises(StoreUnavailableError) as failure:
            store.write(KEY, io.BytesIO(DATA), sha256=DIGEST, media_type="x/y", size=len(DATA))
    assert KEY not in str(failure.value)  # keys carry file names: never in errors or logs


# --- configuration -------------------------------------------------------------------------


def test_no_store_is_configured_by_default() -> None:
    assert store_from_env({}) is None


def test_the_local_store_needs_its_directory_and_a_development_environment(
    tmp_path: Path, dev: None
) -> None:
    store = store_from_env(
        {"ATESTA_EVIDENCE_STORE": "local", "ATESTA_EVIDENCE_STORE_DIR": str(tmp_path / "e")}
    )
    assert isinstance(store, LocalEvidenceStore)
    with pytest.raises(KeyError, match="ATESTA_EVIDENCE_STORE_DIR"):
        store_from_env({"ATESTA_EVIDENCE_STORE": "local"})


def test_the_s3_store_needs_its_bucket() -> None:
    env = {"ATESTA_EVIDENCE_STORE": "s3", "AWS_DEFAULT_REGION": "eu-south-2"}
    with pytest.raises(KeyError, match="ATESTA_EVIDENCE_BUCKET"):
        store_from_env(env)
    store = store_from_env({**env, "ATESTA_EVIDENCE_BUCKET": BUCKET})
    assert isinstance(store, S3EvidenceStore)


def test_the_bucket_is_scanned_by_the_cloud_unless_our_own_antivirus_is_named() -> None:
    env = {
        "ATESTA_EVIDENCE_STORE": "s3",
        "ATESTA_EVIDENCE_BUCKET": BUCKET,
        "AWS_DEFAULT_REGION": "eu-south-2",
    }
    cloud = store_from_env(env)
    ours = store_from_env({**env, "ATESTA_EVIDENCE_SCANNER": "clamd"})
    assert cloud is not None and cloud.scanned and not cloud.scan_queued
    assert ours is not None and ours.scanned and ours.scan_queued
    with pytest.raises(ValueError, match="ATESTA_EVIDENCE_SCANNER"):
        store_from_env({**env, "ATESTA_EVIDENCE_SCANNER": "none"})


def test_the_newest_version_comes_with_its_id(s3: Any) -> None:
    with Stubber(s3) as stub:
        answer = {"Body": io.BytesIO(DATA), "VersionId": "v7"}
        stub.add_response("get_object", answer, {"Bucket": BUCKET, "Key": KEY})
        assert S3EvidenceStore(BUCKET, s3).read_latest(KEY, 1000) == (DATA, "v7")


@pytest.mark.parametrize("value", ["S3", "disk", "", "none"])
def test_an_unknown_store_stops_the_start(value: str) -> None:
    with pytest.raises(ValueError, match="ATESTA_EVIDENCE_STORE"):
        store_from_env({"ATESTA_EVIDENCE_STORE": value})


HOSTED = {
    "ATESTA_EVIDENCE_STORE": "s3",
    "ATESTA_EVIDENCE_BUCKET": BUCKET,
    "ATESTA_S3_ENDPOINT": "https://s3.one.example",
    "ATESTA_S3_REGION": "one",
    "ATESTA_S3_ACCESS_KEY_ID": "id",
    "ATESTA_S3_SECRET_ACCESS_KEY": "secret",
}
COPY = {
    "ATESTA_EVIDENCE_COPY_BUCKET": "copy",
    "ATESTA_EVIDENCE_COPY_ENDPOINT": "https://s3.two.example",
    "ATESTA_EVIDENCE_COPY_REGION": "two",
}


def test_an_erasure_reaches_the_copy_in_another_region_or_does_not_start(
    tmp_path: Path, dev: None
) -> None:
    """eu-hosting spec: the provider never repeats a final delete in the copy."""
    here, there = erasure_stores(HOSTED | COPY)
    assert isinstance(here, S3EvidenceStore) and isinstance(there, S3EvidenceStore)
    assert here._client.meta.endpoint_url == HOSTED["ATESTA_S3_ENDPOINT"]
    assert there._client.meta.endpoint_url == COPY["ATESTA_EVIDENCE_COPY_ENDPOINT"]
    assert (here._bucket, there._bucket) == (BUCKET, "copy")
    with pytest.raises(ValueError, match="ATESTA_EVIDENCE_COPY_BUCKET"):
        erasure_stores(HOSTED)
    with pytest.raises(ValueError, match="the store itself"):  # after a failover to the copy
        erasure_stores(HOSTED | COPY | {"ATESTA_EVIDENCE_COPY_BUCKET": BUCKET})
    assert erasure_stores({}) == []
    local = {"ATESTA_EVIDENCE_STORE": "local", "ATESTA_EVIDENCE_STORE_DIR": str(tmp_path / "e")}
    assert len(erasure_stores(local)) == 1


@pytest.mark.parametrize(
    ("copied", "status", "missing"),
    [(["a", "a", "b"], "complete", 0), (["a", "b"], "missing", 1), (None, "failed", None)],
)
def test_the_copy_is_checked_by_version_and_without_naming_a_file(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    s3: Any,
    copied: list[str] | None,
    status: str,
    missing: int | None,
) -> None:
    from atesta_api.ops import evidence_copy

    now = datetime.now(UTC)

    def page(keys: list[str], age: timedelta) -> dict[str, Any]:
        return {"Versions": [{"Key": k, "LastModified": now - age} for k in keys]}

    old, young = page(["a", "a", "b"], timedelta(days=2)), page(["c"], timedelta(hours=1))
    other = boto3.client(
        "s3",
        region_name="x",
        aws_access_key_id="t",
        aws_secret_access_key="t",  # noqa: S106
    )
    with Stubber(s3) as here, Stubber(other) as there:
        here.add_response("list_object_versions", {"Versions": old["Versions"] + young["Versions"]})
        if copied is None:
            there.add_client_error("list_object_versions", service_error_code="AccessDenied")
        else:
            there.add_response("list_object_versions", page(copied, timedelta(days=2)))
        if status == "missing":  # looked at again: an erasure may have deleted it meanwhile
            here.add_response("list_object_versions", old)
        stores = [S3EvidenceStore(BUCKET, s3), S3EvidenceStore("copy", other)]
        monkeypatch.setattr(evidence_copy, "erasure_stores", lambda env: stores)
        with pytest.raises(SystemExit) as exited:
            evidence_copy.main()
    assert exited.value.code == (status != "complete")
    result = json.loads(capsys.readouterr().out)
    assert (result["event"], result["status"]) == ("evidence_copy.checked", status)
    assert result.get("missing") == missing
    assert set(result) <= {"event", "status", "files", "missing", "error"}
