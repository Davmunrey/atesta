"""Build what each platform asks for (docs/runbooks/chat-apps.md).

uv run python integrations/build.py --base-url https://app.example.com --teams-app-id <GUID>

--check also validates the Teams manifest against the schema that Microsoft publishes (it needs
network access).

It writes slack-manifest.json, to paste in Slack, and atesta-teams.zip, to upload to Teams. Nothing
in them is secret.
"""

import argparse
import json
import re
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
GUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
ORIGIN = re.compile(r"https://[a-z0-9.-]+")


def _filled(path: Path, values: dict[str, str]) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    for name, value in values.items():
        text = text.replace(f"{{{name}}}", value)
    manifest: dict[str, Any] = json.loads(text)
    return manifest


def _json(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def slack_manifest(base_url: str) -> dict[str, Any]:
    return _filled(HERE / "slack/manifest.json", {"base_url": base_url})


def teams_manifest(base_url: str, app_id: str) -> dict[str, Any]:
    return _filled(HERE / "teams/manifest.json", {"base_url": base_url, "app_id": app_id})


def build(base_url: str, app_id: str, out: Path) -> list[Path]:
    if not ORIGIN.fullmatch(base_url):
        raise ValueError("--base-url is https:// and a host, with no path")
    if not GUID.fullmatch(app_id):
        raise ValueError("--teams-app-id is a lowercase GUID")
    out.mkdir(parents=True, exist_ok=True)
    slack, teams = out / "slack-manifest.json", out / "atesta-teams.zip"
    slack.write_text(_json(slack_manifest(base_url)), encoding="utf-8")
    with zipfile.ZipFile(teams, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("manifest.json", _json(teams_manifest(base_url, app_id)))
        for name in ("color.png", "outline.png", "en.json"):
            package.write(HERE / "teams" / name, name)
    return [slack, teams]


def check(manifest: dict[str, Any]) -> list[str]:
    """What Microsoft's schema for this version says is wrong."""
    from jsonschema import Draft4Validator

    with urllib.request.urlopen(manifest["$schema"], timeout=30) as answer:  # noqa: S310  # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected - https, from this repository's manifest
        schema = json.load(answer)
    return [f"{list(e.path)}: {e.message}" for e in Draft4Validator(schema).iter_errors(manifest)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--teams-app-id", required=True)
    parser.add_argument("--out", type=Path, default=Path("dist"))
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    for path in build(options.base_url, options.teams_app_id, options.out):
        print(path)
    if options.check:
        wrong = check(teams_manifest(options.base_url, options.teams_app_id))
        if wrong:
            raise SystemExit("\n".join(wrong))
        print("the Teams manifest follows Microsoft's schema")


if __name__ == "__main__":
    main()
