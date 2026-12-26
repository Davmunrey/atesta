"""The product is in English (english-only spec, #731). Spanish lives as data in the files below."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCES = (
    "apps/*/src/**/*",
    "apps/*/messages/*",
    "apps/web/scripts/**/*",
    "apps/api/devtools/**/*",
    "packages/*/src/**/*",
    "integrations/**/*",
    "infra/**/*",
)
KINDS = {".py", ".ts", ".tsx", ".js", ".mjs", ".json", ".yaml", ".toml", ".css", ".tf", ".sh"}
GENERATED = {"node_modules", ".next", "out", ".venv", "__pycache__", ".terraform", "versions"}
# What an organization sends out in Spanish, and what reads a customer's Spanish.
SPANISH = {
    "apps/web/messages/outgoing-es.json",
    "apps/web/src/content/client-answers-es.json",
    "apps/api/src/atesta_api/messages/spanish.json",
    "apps/api/src/atesta_api/platform/document_words.toml",
    "apps/web/src/lib/assistant/normalize.ts",
    "apps/web/src/content/assistant-synonyms.json",
    "packages/core/src/atesta_core/ai_text.py",
    "packages/core/src/atesta_core/documents.py",
    "packages/core/src/atesta_core/client_questions.py",
    "packages/core/src/atesta_core/questionnaire_sheet.py",
    "packages/core/src/atesta_core/search_terms.py",
    "apps/api/devtools/ens_boe.py",  # reads the official text
    # The workbook Spanish ENS specialists fill in, about texts that exist only in Spanish.
    "apps/api/devtools/review_pack_labels.yaml",
}
# Words no English sentence or line of code holds, and Spain's punctuation.
WORDS = re.compile(
    r"[¿¡]|\b(?:añadir|aún|cada|cómo|con el|con la|de la|de los|del|desde|está|están|guardar|hasta"
    r"|las|los|más|medidas|ningún|ninguna|para el|para la|pero|porque|qué|según|también|tus|una"
    r"|una vez|ya no)\b",
    re.IGNORECASE,
)
# Python's statement, a law's own name, an official level, or a quoted column of a customer's file.
KEPT = re.compile(r"^\s*(?:#.*|del [\w\[\].\"(), ]+(?:#.*)?)$|</?del>|\.policy-changes del\b")


def spanish_lines(text: str) -> list[str]:
    """The lines with Spanish in them, but the values of keys that hold a Spanish text as data."""
    lines = []
    data = None  # the indent of a `*_es` key whose value goes on below it
    for line in text.splitlines():
        indent = len(line) - len(line.lstrip())
        if data is not None and (not line.strip() or indent > data):
            continue
        data = indent if re.match(r'\s*(?:- )?"?(?:\w+_)?es"?:', line) else None
        if data is None and not KEPT.search(line) and WORDS.search(line):
            lines.append(line.strip())
    return lines


def _files() -> list[Path]:
    found = {p for pattern in SOURCES for p in ROOT.glob(pattern) if p.suffix in KINDS}
    return sorted(p for p in found if not GENERATED & set(p.parts))


def test_the_product_s_own_text_is_in_english() -> None:
    files = _files()
    assert len(files) > 400
    names = {str(p.relative_to(ROOT)): p for p in files}
    assert set(names) >= SPANISH, "a file listed here is gone"
    left = {n: spanish_lines(p.read_text()) for n, p in names.items() if n not in SPANISH}
    assert {n: lines[:3] for n, lines in left.items() if lines} == {}


def test_the_check_finds_spanish_and_leaves_code_and_data_alone() -> None:
    assert spanish_lines('title: "Añadir una medida"\n  "help": "¿Qué falta?"') != []
    assert spanish_lines("    del values[key]\n<del>{text}</del>\nconst para = 1") == []
    assert spanish_lines("title_es: Medidas\nbody_es: |-\n  Las medidas.\n\n  Más.\nbody: x") == []
