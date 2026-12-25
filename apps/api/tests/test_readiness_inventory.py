"""docs/status/dashboard-readiness.md names real specs and tests and counts the packs as they are
(#539). PRODUCT.md sends every agent there before it describes the product."""

import re
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[3]
INVENTORY = (ROOT / "docs/status/dashboard-readiness.md").read_text()
CAPABILITIES = INVENTORY.split("## What can be used now")[1].split("## Framework packs")[0]
PACKS = INVENTORY.split("## Framework packs")[1].split("## Not built")[0]
FRAMEWORKS = ROOT / "catalog/frameworks"
CONTROLS = ROOT / "catalog/controls"


def _load(path: Path) -> Any:
    return yaml.safe_load(path.read_text())


def test_every_named_spec_and_test_exists() -> None:
    names = set(re.findall(r"`([\w./-]+\.(?:md|py|tsx?))`", CAPABILITIES))
    assert len(names) > 40
    places = {".md": "docs/specs", ".py": "apps/api/tests/db"}
    missing = [
        name
        for name in names
        if not (ROOT / name).exists()
        and not ("/" not in name and (ROOT / places.get(Path(name).suffix, "") / name).is_file())
    ]
    assert missing == []


def test_the_pack_table_counts_what_the_catalog_holds() -> None:
    rows = re.findall(
        r"^\| [^|]+ \| `([^`]+)` \| (\d+)[^|]*\| (\d+)(?: \((\d+)\))? \|", PACKS, re.M
    )
    told = {version: (int(r), int(m), int(ok or 0)) for version, r, m, ok in rows}
    held = {}
    for pack in FRAMEWORKS.glob("*/pack.yaml"):
        if pack.parent.name == "_template":
            continue
        mappings = _load(pack.with_name("mappings.yaml"))["mappings"] or []
        held[_load(pack)["version"]] = (
            len(_load(pack.with_name("requirements.yaml"))["requirements"] or []),
            len(mappings),
            sum(1 for m in mappings if m.get("reviewed_by")),
        )
    assert told == held


def test_the_control_counts_match_the_catalog() -> None:
    controls = [_load(p) for p in CONTROLS.glob("*.yaml") if p.name != "_template.yaml"]
    manual = sum(1 for c in controls if c.get("manual"))
    connectors = [_load(p) for p in CONTROLS.parent.joinpath("connectors").glob("*.yaml")]
    listed = [c.get("checks") or c["reads"] for c in connectors]  # a cloud lists its `reads`
    named = {check["control"] for checks in listed for check in checks}
    checked = sum(1 for c in controls if c.get("prowler_checks") or c["id"] in named)
    words = " ".join(PACKS.split())
    assert f"{len(controls)} in `catalog/controls/`: {manual} documentary" in words
    assert f"{len(controls) - manual} technical, {checked} of them with a pinned" in words
