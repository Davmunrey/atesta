"""Reads an uploaded PDF or Word document in a process of its own (document-reading spec).

The document never opens in the API's process: `document_reader.py` does, with limits, and only its
proposals come back. The file is not stored and nothing of it is logged (rules 2 and 5).
"""

import json
import subprocess
import sys
import threading
from datetime import date
from typing import Literal

from atesta_core.documents import Kind
from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError

MAX_BYTES = 10 * 1024 * 1024
# Together under the 30 seconds that CloudFront waits for an answer (infra/modules/web), so that a
# person reads our message and not a gateway error. The reader also limits its own processor time.
WAIT_SECONDS = 20
QUEUE_SECONDS = 5
MAX_ANSWER_BYTES = 256 * 1024
EXTENSIONS = ("pdf", "docx")

# One at a time in each task: each one may take most of the memory that the API leaves free.
_turn = threading.BoundedSemaphore(1)


class Candidate(BaseModel):
    value: str = Field(max_length=400)
    page: int | None
    quote: str = Field(max_length=200)
    basis: Literal["stated", "calculated"]


class Finding(BaseModel):
    """One value, or several that a person tells apart, or nothing."""

    value: Candidate | None
    options: list[Candidate] = Field(max_length=5)


class FoundTerm(BaseModel):
    term: str
    page: int | None
    quote: str = Field(max_length=200)


class Reading(BaseModel):
    kind: Kind | None
    fields: dict[str, Finding]
    terms: list[FoundTerm]
    ours: bool
    pages: int
    pages_read: int
    truncated: bool  # the end was not read


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


def _refusal(reason: object) -> HTTPException:
    if reason == "protected":
        return _error(422, "documents.protected")
    if reason == "no_text":
        return _error(422, "documents.no_text")
    if reason == "too_heavy":
        return _error(422, "documents.too_heavy")
    return _error(422, "documents.unreadable")


def _extension(filename: str, data: bytes) -> str:
    if not data:
        raise _error(422, "documents.empty")
    if len(data) > MAX_BYTES:
        raise _error(413, "documents.too_large")
    extension = filename.rpartition(".")[2].lower()
    if extension not in EXTENSIONS:
        raise _error(415, "documents.type")
    if extension == "pdf":
        matches = b"%PDF-" in data[:1024]  # some programs write a few bytes before the mark
    else:
        matches = data.startswith((b"PK\x03\x04", b"\xd0\xcf\x11\xe0"))  # or one with a password
    if not matches:
        raise _error(422, "documents.unreadable")
    return extension


def read_document(filename: str, data: bytes, *, us: str, kind: Kind | None = None) -> Reading:
    """What the document says, or an HTTP error with a stable code."""
    header = {"extension": _extension(filename, data), "us": us, "kind": kind}
    if not _turn.acquire(timeout=QUEUE_SECONDS):
        raise _error(503, "documents.busy")
    try:
        done = subprocess.run(  # noqa: S603 - a fixed command; the file goes by standard input
            [sys.executable, "-I", "-m", "atesta_api.platform.document_reader"],
            input=json.dumps(header).encode() + b"\n" + data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={},
            cwd="/",
            timeout=WAIT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise _error(422, "documents.too_heavy") from None
    finally:
        _turn.release()
    if done.returncode != 0 or len(done.stdout) > MAX_ANSWER_BYTES:
        raise _error(422, "documents.too_heavy")  # stopped by its own limits
    try:
        result = json.loads(done.stdout)
        if "refused" in result:
            raise _refusal(result["refused"])
        reading = Reading.model_validate(result)
        for name in ("starts_on", "expires_on", "approved_on"):
            found = reading.fields.get(name)
            for candidate in [*found.options, found.value] if found else []:
                if candidate:
                    date.fromisoformat(candidate.value)
        return reading
    except (ValueError, ValidationError):
        raise _error(422, "documents.unreadable") from None
