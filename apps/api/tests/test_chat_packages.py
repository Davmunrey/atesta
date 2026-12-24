"""What is uploaded to Slack and Teams (chat-notices spec, Installable packages; ADR-020): the
permissions, the addresses and the files. Microsoft's schema is checked when the package is built
(`integrations/build.py --check`), against the copy they publish that day."""

import importlib
import json
import struct
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest
from atesta_api.main import create_app
from atesta_api.modules.notifications.chat_desk import INCIDENT
from atesta_api.modules.notifications.chat_slack import RETURN_PATH, SCOPES

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
packages: Any = importlib.import_module("integrations.build")
WEB, APP = "https://app.example.com", "5c9d1b0a-0000-4000-8000-00000000a7e5"
PATHS = create_app().openapi()["paths"]


def test_slack_is_asked_only_for_what_the_app_uses() -> None:
    manifest = packages.slack_manifest(WEB)
    assert manifest["oauth_config"] == {
        "redirect_urls": [f"{WEB}{RETURN_PATH}"],
        "scopes": {"bot": list(SCOPES)},
    }
    settings = manifest["settings"]
    address = settings["interactivity"]["request_url"].removeprefix(WEB)
    assert "post" in PATHS[address]
    events = settings["event_subscriptions"]
    assert events["bot_events"] == ["app_home_opened"]  # nothing people write is received
    (command,) = manifest["features"]["slash_commands"]
    for url in (events["request_url"], command["url"]):
        assert "post" in PATHS[url.removeprefix(WEB)]
    (shortcut,) = manifest["features"]["shortcuts"]
    assert (shortcut["type"], shortcut["callback_id"]) == ("message", INCIDENT)
    assert settings["token_rotation_enabled"] is False  # a stored token does not change
    shown = manifest["display_information"]
    assert len(shown["description"]) <= 140 and 174 <= len(shown["long_description"]) <= 4000


def test_teams_is_asked_for_no_permission() -> None:
    manifest = packages.teams_manifest(WEB, APP)
    assert not {"authorization", "permissions", "webApplicationInfo", "devicePermissions"} & set(
        manifest
    )
    (bot,) = manifest["bots"]
    assert (bot["botId"], bot["supportsFiles"], bot["scopes"]) == (
        APP,
        False,
        ["team", "personal"],
    )
    (extension,) = manifest["composeExtensions"]
    (command,) = extension["commands"]
    assert (command["type"], command["context"]) == ("action", ["message"])
    texts = json.loads((ROOT / "integrations/teams/en.json").read_text(encoding="utf-8"))
    for source in (
        {f"{k}.{n}": v for k in ("name", "description") for n, v in manifest[k].items()},
        texts,
    ):
        limits = {"name.short": 30, "name.full": 100, "description.short": 80}
        assert all(len(source[k]) <= most for k, most in limits.items())
        assert len(source["description.full"]) <= 4000


def test_the_package_has_every_file_the_manifest_names(tmp_path: Path) -> None:
    slack, teams = packages.build(WEB, APP, tmp_path)
    assert "{" not in "".join(json.loads(slack.read_text())["oauth_config"]["redirect_urls"])
    with zipfile.ZipFile(teams) as package:
        assert set(package.namelist()) == {"manifest.json", "color.png", "outline.png", "en.json"}
        assert "{base_url}" not in package.read("manifest.json").decode()
        sizes = {
            name: struct.unpack(">II", package.read(name)[16:24])
            for name in ("color.png", "outline.png")
        }
    assert sizes == {"color.png": (192, 192), "outline.png": (32, 32)}


@pytest.mark.parametrize(
    ("base", "app"),
    [("http://app.example.com", APP), (f"{WEB}/", APP), (WEB, "atesta"), (WEB, APP.upper())],
)
def test_a_wrong_address_or_id_builds_nothing(tmp_path: Path, base: str, app: str) -> None:
    with pytest.raises(ValueError, match="--"):
        packages.build(base, app, tmp_path / "out")
    assert not (tmp_path / "out").exists()
