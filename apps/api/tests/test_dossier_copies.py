"""Verifiable copies without a database: the key, and the closed list of fields (#726, ADR-021)."""

import base64
import json
import typing
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from atesta_api.modules.compliance.copy_keys import CopyKeys, SigningKey
from atesta_api.modules.compliance.dossier import Dossier
from atesta_api.modules.compliance.dossier_copies import SHOWN
from copy_support import OTHER, SECRET, unb64, verify
from cryptography.exceptions import InvalidSignature
from pydantic import BaseModel


def _jwk(key: SigningKey) -> dict[str, str]:
    return {"kty": "EC", "crv": "P-256", "x": key.public.x, "y": key.public.y}


def _env(secret: bytes | None = None, *retired: dict[str, str]) -> dict[str, str]:
    env = {"ATESTA_DOSSIER_RETIRED_KEYS": json.dumps({"keys": retired})} if retired else {}
    return env | ({"ATESTA_DOSSIER_KEY": base64.b64encode(secret).decode()} if secret else {})


def test_a_signature_holds_for_its_bytes_and_for_no_other() -> None:
    key = SigningKey(SECRET)
    payload, protected, signature = key.sign('{"a":"ñ"}'.encode())
    assert unb64(payload).decode() == '{"a":"ñ"}'
    header = json.loads(unb64(protected))
    assert header == {"alg": "ES256", "kid": key.public.kid, "typ": "dossier-copy"}
    verify(_jwk(key), protected, payload, signature)
    changed = base64.urlsafe_b64encode(b'{"a":"n"}').rstrip(b"=").decode()
    with pytest.raises(InvalidSignature):
        verify(_jwk(key), protected, changed, signature)
    with pytest.raises(InvalidSignature):
        verify(_jwk(SigningKey(OTHER)), protected, payload, signature)


def test_a_retired_public_key_stays_published_even_when_nothing_is_signed_any_more() -> None:
    old, new = SigningKey(SECRET), SigningKey(OTHER)
    assert CopyKeys.from_env(_env(OTHER, _jwk(old), _jwk(new))).public == [new.public, old.public]
    stopped = CopyKeys.from_env(_env(None, _jwk(old)))
    assert (stopped.signing, stopped.public) == (None, [old.public])


@pytest.mark.parametrize("secret", [None, OTHER])
def test_a_private_key_among_the_retired_ones_stops_the_start(secret: bytes | None) -> None:
    leaked = {**_jwk(SigningKey(SECRET)), "d": "a-private-value"}
    with pytest.raises(ValueError, match="must be public") as refused:
        CopyKeys.from_env(_env(secret, leaked))
    assert "a-private-value" not in str(refused.value)


@pytest.mark.parametrize(
    "change", [{"crv": "P-384"}, {"kty": "RSA"}, {"x": "short"}, {"x": "A" * 43}]
)
def test_a_malformed_retired_key_stops_the_start(change: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        CopyKeys.from_env(_env(OTHER, {**_jwk(SigningKey(SECRET)), **change}))


def test_the_key_comes_from_the_environment_or_there_is_none() -> None:
    assert CopyKeys.from_env({}) == CopyKeys()
    assert CopyKeys.from_env(_env(SECRET)).signing is not None
    with pytest.raises(ValueError):
        CopyKeys.from_env(_env(b"short"))


def _models(annotation: Any) -> Iterator[type[BaseModel]]:
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        yield annotation
    for part in typing.get_args(annotation):
        yield from _models(part)


def unknown(fields: Any, model: type[BaseModel], path: str) -> Iterator[str]:
    """Pydantic drops a misspelt name in silence, and the page would then show a gap."""
    if fields is True:
        return
    for name, nested in fields.items():
        if name in ("__all__", 0):
            yield from unknown(nested, model, path)
        elif name not in model.model_fields:
            yield f"{path}.{name}"
        elif nested is not True:
            (inner,) = set(_models(model.model_fields[name].annotation))
            yield from unknown(nested, inner, f"{path}.{name}")


@pytest.mark.parametrize("contents", ["complete", "applicability"])
def test_every_listed_field_exists(contents: Any) -> None:
    assert list(unknown(SHOWN[contents], Dossier, "dossier")) == []
    assert list(unknown({"summary": {"nope": True}}, Dossier, "dossier")) == [
        "dossier.summary.nope"
    ]


@pytest.mark.parametrize("contents", ["complete", "applicability"])
def test_the_copy_that_the_page_must_always_open_is_genuine(contents: str) -> None:
    """The web tests open the same file: the page and a standard library agree on it."""
    saved = Path(__file__).parents[2] / "web/tests/fixtures/verifiable-copy.json"
    fixture = json.loads(saved.read_text(encoding="utf-8"))
    copy = fixture[contents]
    verify(fixture["keys"][0], copy["protected"], copy["payload"], copy["signature"])
    assert json.loads(unb64(copy["payload"]))["format"] == 1
