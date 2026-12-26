"""The documents link to files that exist and cite only requirements that docs/prd.md defines
(#682)."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SKIPPED = {".git", ".claude", "node_modules", ".venv", "out", ".next"}
REQUIREMENT = re.compile(r"\b(?:FR|NFR|MF|AI)-\d{2}\b(?!/)")


def _documents() -> list[Path]:
    kept = []
    for folder in (ROOT, *(p for p in ROOT.iterdir() if p.is_dir() and p.name not in SKIPPED)):
        found = folder.glob("*.md") if folder == ROOT else folder.rglob("*.md")
        kept += [p for p in found if not SKIPPED & set(p.relative_to(ROOT).parts)]
    return sorted(kept)


def dead_links(page: Path, text: str) -> list[str]:
    prose = re.sub(r"```.*?```|`[^`\n]*`", "", text, flags=re.S)
    targets = re.findall(r"\]\(([^)\s]+)\)", prose)
    local = [t.split("#")[0] for t in targets if not re.match(r"[a-z]+:|#", t)]
    return [t for t in local if not (page.parent / t).exists()]


def undefined(text: str, defined: set[str]) -> set[str]:
    return set(REQUIREMENT.findall(text)) - defined


def _defined() -> set[str]:
    prd = (ROOT / "docs/prd.md").read_text()
    return set(re.findall(r"^\| ((?:FR|NFR|MF|AI)-\d{2}) \|", prd, re.M))


def test_every_relative_link_leads_to_a_file() -> None:
    pages = _documents()
    assert len(pages) > 100
    dead = {str(p.relative_to(ROOT)): dead_links(p, p.read_text()) for p in pages}
    assert {page: links for page, links in dead.items() if links} == {}


def test_every_requirement_cited_is_defined() -> None:
    defined = _defined()
    assert len(defined) == 22 + 7 + 12 + 10
    cited = {str(p.relative_to(ROOT)): undefined(p.read_text(), defined) for p in _documents()}
    assert {page: ids for page, ids in cited.items() if ids} == {}


def test_the_checks_catch_what_they_are_for() -> None:
    assert dead_links(ROOT / "README.md", "[x](docs/none.md) [y](docs/prd.md#a)") == [
        "docs/none.md"
    ]
    assert undefined("FR-01 and FR-99", _defined()) == {"FR-99"}


def test_no_file_names_the_repository_by_its_old_name() -> None:
    """GitHub redirects old links, but not the name AWS trusts for deploys."""
    old = "Davmunrey/" + "atesta"
    found = subprocess.run(  # noqa: S603 - fixed arguments
        ["git", "grep", "-il", old],  # noqa: S607 - git from PATH, as in CI
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert (found.returncode, found.stdout) == (1, "")  # 1: git looked and found nothing
