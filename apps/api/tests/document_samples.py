"""Renders the invented documents of `document_corpus/` as real PDF and Word files."""

import io
import zipfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import yaml
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Table

CORPUS = Path(__file__).parent / "document_corpus"
BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=10, leading=14, spaceAfter=6)
HEADING = ParagraphStyle("heading", parent=BODY, fontName="Helvetica-Bold", fontSize=14, leading=18)
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def samples(name: str) -> list[dict[str, Any]]:
    loaded: list[dict[str, Any]] = yaml.safe_load((CORPUS / f"{name}.yaml").read_text("utf-8"))
    return loaded


def _story(sample: dict[str, Any]) -> list[Any]:
    widths = [240, 240] if sample["layout"] == "bilingual" else None
    story: list[Any] = []
    for number, page in enumerate(sample["pages"]):
        if number:
            story.append(PageBreak())
        rows: list[list[Paragraph]] = []
        for line in [*page.splitlines(), ""]:
            cells = [c.strip() for c in line.split("||")]
            if len(cells) > 1:
                rows.append([Paragraph(escape(c), BODY) for c in cells])
                continue
            if rows:
                story.append(Table(rows, colWidths=widths or [480 / len(rows[0])] * len(rows[0])))
                rows = []
            if line.startswith("# "):
                story.append(Paragraph(escape(line[2:]), HEADING))
            elif line.strip():
                story.append(Paragraph(escape(line), BODY))
    return story


def pdf(sample: dict[str, Any], **document: Any) -> bytes:
    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=A4, **document).build(_story(sample))
    return out.getvalue()


def word_part(body: str) -> str:
    return f'<w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>'


def word_file(document: str, **parts: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", document)
        for name, content in parts.items():
            archive.writestr(f"word/{name}.xml", content)
    return out.getvalue()


def docx(sample: dict[str, Any]) -> bytes:
    def paragraph(line: str) -> str:
        text = escape(line.removeprefix("# "))
        return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"

    pages = ["".join(paragraph(x) for x in p.splitlines() if x.strip()) for p in sample["pages"]]
    return word_file(word_part('<w:p><w:r><w:br w:type="page"/></w:r></w:p>'.join(pages)))


def rendered(sample: dict[str, Any]) -> tuple[str, bytes]:
    if sample["layout"] == "docx":
        return f"{sample['id']}.docx", docx(sample)
    return f"{sample['id']}.pdf", pdf(sample)


def scanned_pdf() -> bytes:
    """A page with a drawing and no text, as a scanner leaves it."""
    out = io.BytesIO()
    canvas = Canvas(out, pagesize=A4)
    canvas.rect(100, 100, 300, 500, fill=1)
    canvas.save()
    return out.getvalue()
