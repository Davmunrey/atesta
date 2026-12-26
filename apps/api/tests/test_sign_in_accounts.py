"""The one call to Cognito that deletes an account (account-deletion spec, #778), against botocore's
own model of the service."""

import boto3  # type: ignore[import-untyped]  # boto3 ships no type stubs
import pytest
from atesta_api.modules.identity.accounts import (
    CognitoAccounts,
    NoAccounts,
    sign_in_accounts_from_env,
)
from botocore.exceptions import ClientError  # type: ignore[import-untyped]
from botocore.stub import Stubber  # type: ignore[import-untyped]

POOL = {
    "ATESTA_COGNITO_REGION": "eu-south-2",
    "ATESTA_COGNITO_USER_POOL_ID": "eu-south-2_TEST",
    "ATESTA_COGNITO_APP_CLIENT_ID": "client",
    "ATESTA_COGNITO_DOMAIN": "auth.example.com",
}


def _client() -> object:
    return boto3.client(
        "cognito-idp",
        region_name="eu-south-2",
        aws_access_key_id="test",
        aws_secret_access_key="test",
    )


def test_it_deletes_the_account_and_one_already_gone_is_done() -> None:
    client = _client()
    asked = {"UserPoolId": "eu-south-2_TEST", "Username": "a-subject"}
    with Stubber(client) as stub:
        stub.add_response("admin_delete_user", {}, asked)
        stub.add_client_error("admin_delete_user", "UserNotFoundException", expected_params=asked)
        stub.add_client_error("admin_delete_user", "TooManyRequestsException")
        accounts = CognitoAccounts(client, "eu-south-2_TEST")
        accounts.delete("a-subject")
        accounts.delete("a-subject")
        with pytest.raises(ClientError):
            accounts.delete("a-subject")
        stub.assert_no_pending_responses()


def test_only_a_developer_machine_goes_without_the_service(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in POOL:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ATESTA_ENV", "local")
    assert isinstance(sign_in_accounts_from_env(), NoAccounts)
    monkeypatch.setenv("ATESTA_ENV", "prod")
    with pytest.raises(KeyError):  # the run fails and says so, instead of skipping the account
        sign_in_accounts_from_env()
    for name, value in POOL.items():
        monkeypatch.setenv(name, value)
    for env in ("prod", "dev"):  # the hosted development environment has a real pool
        monkeypatch.setenv("ATESTA_ENV", env)
        assert isinstance(sign_in_accounts_from_env(), CognitoAccounts)
