"""Where a customer's read-only key goes (connector-definitions spec, The credential; ADR-023).

Write-only by design: nothing here reads a key back, and outside development the API could not. The
scanner container of that organization is the only reader. A key is named after its organization
and connection, and the database refuses any other reference. Errors carry codes, never a key.
"""

import json
import os
import re
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol

import boto3  # type: ignore[import-untyped]  # boto3 ships no type stubs
from botocore.exceptions import (  # type: ignore[import-untyped]  # botocore ships no stubs
    BotoCoreError,
    ClientError,
)

from atesta_api.modules.connections.sealing import public_key, seal
from atesta_api.platform.devenv import require_dev
from atesta_api.platform.object_storage import s3_client

_ENVIRONMENT = re.compile(r"[a-z0-9-]{1,40}")
_LOCAL = re.compile(r"local:(connector-[0-9a-f-]{36})")
_SEALED = re.compile(r"sealed:(connector/[0-9a-f-]{36}/[0-9a-f-]{36})")


class CredentialStoreError(RuntimeError):
    """The store did not do what was asked; the message is a code, never a value."""


class CredentialStore(Protocol):
    def put(
        self,
        organization_id: uuid.UUID,
        connection_id: uuid.UUID,
        provider: str,
        credential: Mapping[str, str],
    ) -> str:
        """Store or replace the key and return its reference."""
        ...

    def delete(self, ref: str) -> None:
        """Delete the key for good. One that is already gone is done."""
        ...

    def discard(self, organization_id: uuid.UUID, connection_id: uuid.UUID) -> None:
        """Delete the key of a connection that was never saved, whether or not `put` answered."""
        ...


class LocalCredentialWriter:
    """Development only: 0600 files where the local runner reads them."""

    def __init__(self, root: Path) -> None:
        require_dev("LocalCredentialWriter")
        resolved = root.resolve()
        if any((parent / ".git").exists() for parent in (resolved, *resolved.parents)):
            raise ValueError("local credentials must live outside the repository")
        resolved.mkdir(parents=True, exist_ok=True)
        self._root = resolved

    def put(
        self,
        organization_id: uuid.UUID,
        connection_id: uuid.UUID,
        provider: str,
        credential: Mapping[str, str],
    ) -> str:
        name = f"connector-{connection_id}"
        temporary = self._root / f"{name}.{uuid.uuid4().hex}.part"
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as handle:
            json.dump(dict(credential), handle)
        temporary.replace(self._root / f"{name}.json")
        return f"local:{name}"

    def delete(self, ref: str) -> None:
        match = _LOCAL.fullmatch(ref)
        if match is None:
            raise CredentialStoreError("not_a_connector_reference")
        (self._root / f"{match.group(1)}.json").unlink(missing_ok=True)

    def discard(self, organization_id: uuid.UUID, connection_id: uuid.UUID) -> None:
        self.delete(f"local:connector-{connection_id}")


class SecretsManagerWriter:
    """AWS: one secret per connection, under the prefix its scan role may read."""

    def __init__(self, client: Any, environment: str, key_id: str) -> None:
        if not _ENVIRONMENT.fullmatch(environment):
            raise ValueError("the credential store needs the environment's name")
        self._client, self._environment, self._key = client, environment, key_id

    def _name(self, organization_id: uuid.UUID, connection_id: uuid.UUID) -> str:
        return f"atesta/{self._environment}/connector/{organization_id}/{connection_id}"

    def put(
        self,
        organization_id: uuid.UUID,
        connection_id: uuid.UUID,
        provider: str,
        credential: Mapping[str, str],
    ) -> str:
        name = self._name(organization_id, connection_id)
        value = json.dumps(dict(credential))
        try:
            try:
                answer = self._client.create_secret(
                    Name=name, SecretString=value, KmsKeyId=self._key
                )
            except ClientError as error:
                if _code(error) != "ResourceExistsException":
                    raise
                answer = self._client.put_secret_value(SecretId=name, SecretString=value)
        except ClientError as error:
            raise CredentialStoreError(_code(error)) from None
        except BotoCoreError as error:
            raise CredentialStoreError(type(error).__name__) from None
        return f"aws-sm:{answer['ARN']}"

    def delete(self, ref: str) -> None:
        name = f":secret:atesta/{self._environment}/connector/"
        if not ref.startswith("aws-sm:arn:") or name not in ref:
            raise CredentialStoreError("not_a_connector_reference")
        self._delete(ref.removeprefix("aws-sm:"))

    def discard(self, organization_id: uuid.UUID, connection_id: uuid.UUID) -> None:
        self._delete(self._name(organization_id, connection_id))

    def _delete(self, secret: str) -> None:
        try:
            self._client.delete_secret(SecretId=secret, ForceDeleteWithoutRecovery=True)
        except ClientError as error:
            if _code(error) != "ResourceNotFoundException":
                raise CredentialStoreError(_code(error)) from None
        except BotoCoreError as error:
            raise CredentialStoreError(type(error).__name__) from None


class SealedWriter:
    """Outside AWS (eu-hosting spec): one object per connection, sealed for the scan launcher. The
    bucket keeps no versions and no lock, so what is replaced or deleted is gone."""

    def __init__(self, client: Any, bucket: str, public: str) -> None:
        self._client, self._bucket, self._public = client, bucket, public_key(public)

    def put(
        self,
        organization_id: uuid.UUID,
        connection_id: uuid.UUID,
        provider: str,
        credential: Mapping[str, str],
    ) -> str:
        name = f"connector/{organization_id}/{connection_id}"
        owner = f"{organization_id}/{connection_id}/{provider}"
        body = seal(self._public, owner, json.dumps(dict(credential)).encode())
        self._call("put_object", Key=name, Body=body)
        return f"sealed:{name}"

    def delete(self, ref: str) -> None:
        match = _SEALED.fullmatch(ref)
        if match is None:
            raise CredentialStoreError("not_a_connector_reference")
        self._call("delete_object", Key=match.group(1))  # one that is already gone is no error

    def discard(self, organization_id: uuid.UUID, connection_id: uuid.UUID) -> None:
        self.delete(f"sealed:connector/{organization_id}/{connection_id}")

    def _call(self, operation: str, **arguments: object) -> None:
        try:
            getattr(self._client, operation)(Bucket=self._bucket, **arguments)
        except ClientError as error:
            raise CredentialStoreError(_code(error)) from None
        except BotoCoreError as error:
            raise CredentialStoreError(type(error).__name__) from None


def _code(error: ClientError) -> str:
    return str(error.response.get("Error", {}).get("Code", "")) or "refused"


def credential_store_from_env(env: Mapping[str, str]) -> CredentialStore | None:
    """The store ATESTA_CREDENTIAL_STORE names; None when unset, and no key can be connected."""
    kind = env.get("ATESTA_CREDENTIAL_STORE")
    if kind is None:
        return None
    if kind == "local":
        return LocalCredentialWriter(Path(env["ATESTA_SCAN_CREDENTIALS_DIR"]))
    if kind == "aws":
        return SecretsManagerWriter(
            boto3.client("secretsmanager", region_name=env.get("AWS_DEFAULT_REGION")),
            env["ATESTA_CREDENTIAL_ENVIRONMENT"],
            env["ATESTA_CREDENTIAL_KEY_ID"],
        )
    if kind == "sealed":
        return SealedWriter(
            s3_client(env), env["ATESTA_CREDENTIAL_BUCKET"], env["ATESTA_CREDENTIAL_PUBLIC_KEY"]
        )
    raise ValueError("ATESTA_CREDENTIAL_STORE must be 'local', 'aws' or 'sealed'")
