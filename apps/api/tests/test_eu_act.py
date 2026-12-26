"""The Official Journal reader keeps wording verbatim; only whitespace is normalized."""

import importlib
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # apps/api, as test_changes does
articles: Any = importlib.import_module("devtools.eu_act").articles

DOC = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><body>
<p class="oj-ti-section-1">CAPÍTULO IV</p>
<p class="oj-ti-art">Artículo 21</p>
<p class="oj-sti-art">Medidas sintéticas</p>
<p class="oj-normal">1.   Primer   apartado, tal cual;</p>
<table><tr><td><p class="oj-normal">a)</p></td>
<td><p class="oj-normal">la letra a;</p></td></tr></table>
<p class="oj-ti-art">Artículo 22</p>
<p class="oj-sti-art">Otro</p>
<p class="oj-normal">Texto.</p>
<p class="oj-ti-grseq-1">ANEXO I</p>
<p class="oj-normal">Esto no pertenece a ningún artículo.</p>
</body></html>"""


def test_articles_keep_wording_points_and_order() -> None:
    found = articles(DOC.encode())
    assert [(a.number, a.title) for a in found] == [("21", "Medidas sintéticas"), ("22", "Otro")]
    assert found[0].heading == "Artículo 21"
    assert found[0].paragraphs == ["1. Primer apartado, tal cual;", "a) la letra a;"]
    assert found[1].paragraphs == ["Texto."]  # the annex text after the heading is not kept


annex_points: Any = importlib.import_module("devtools.eu_act").annex_points

ANNEX = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml">
<body>
<p class="oj-ti-art">Artículo 2</p>
<p class="oj-normal">No es del anexo.</p>
<div id="anx_1">
<div class="eli-container">
<p class="oj-doc-ti">ANEXO</p>
<p class="oj-ti-grseq-1">1.   Política sintética</p>
<p class="oj-ti-grseq-1">1.1.   Primera sección</p>
<table>
<col/>
<col/>
<col/>
<tbody>
<tr>
<td/>
<td>
<p class="oj-normal">1.1.1.</p>
</td>
<td>
<span>La política   deberá:</span>
<table>
<col/>
<col/>
<tbody>
<tr>
<td>
<p class="oj-normal">a)</p>
</td>
<td>
<p class="oj-normal">la letra a, con:</p>
<table>
<col/>
<col/>
<tbody>
<tr>
<td>
<p class="oj-normal">i)</p>
</td>
<td>
<p class="oj-normal">un inciso;</p>
</td>
</tr>
</tbody>
</table>
</td>
</tr>
</tbody>
</table>
<table>
<col/>
<col/>
<tbody>
<tr>
<td>
<p class="oj-normal">b)</p>
</td>
<td>
<p class="oj-normal">la letra b.</p>
</td>
</tr>
</tbody>
</table>
Texto final suelto.</td>
</tr>
</tbody>
</table>
<p class="oj-ti-grseq-1">1.2.   Sección sin puntos numerados</p>
<p class="oj-normal">Las entidades llevarán un registro que incluya:</p>
<table>
<col/>
<col/>
<tbody>
<tr>
<td>
<p class="oj-normal">a)</p>
</td>
<td>
<p class="oj-normal">contactos.</p>
</td>
</tr>
</tbody>
</table>
<p class="oj-ti-grseq-1">2.   Otra política</p>
<p class="oj-ti-grseq-1">2.1.   Sección</p>
<table>
<col/>
<col/>
<col/>
<tbody>
<tr>
<td/>
<td>
<p class="oj-normal">2.1.1.</p>
</td>
<td>
<p class="oj-normal">Un punto.</p>
</td>
</tr>
</tbody>
</table>
</div>
</div>
</body>
</html>"""


def test_annex_points_keep_numbers_letters_and_loose_text() -> None:
    headings, points = annex_points(ANNEX.encode())
    assert headings == {
        "1": "1. Política sintética",
        "1.1": "1.1. Primera sección",
        "1.2": "1.2. Sección sin puntos numerados",
        "2": "2. Otra política",
        "2.1": "2.1. Sección",
    }
    assert [(p.number, p.section) for p in points] == [
        ("1.1.1", "1.1"),
        ("1.2", "1.2"),
        ("2.1.1", "2.1"),
    ]
    assert points[0].paragraphs == [
        "La política deberá:",
        "a) la letra a, con:\n  i) un inciso;",
        "b) la letra b.",
        "Texto final suelto.",
    ]
    assert points[1].paragraphs == [
        "Las entidades llevarán un registro que incluya:",
        "a) contactos.",
    ]
    assert points[2].paragraphs == ["Un punto."]


NESTED = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><body>
<div id="art_3">
<p class="oj-ti-art">Artículo 3</p>
<div class="eli-title"><p class="oj-sti-art">Puntos anidados</p></div>
<table><tbody><tr>
<td><p class="oj-normal">a)</p></td>
<td><p class="oj-normal">la letra a, con:</p>
<table><tbody><tr><td><p class="oj-normal">i)</p></td>
<td><p class="oj-normal">un inciso;</p></td></tr></tbody></table>
<table><tbody><tr><td><p class="oj-normal">ii)</p></td>
<td><p class="oj-normal">otro inciso;</p></td></tr></tbody></table>
<p class="oj-normal">Cierre de la letra a.</p></td>
</tr></tbody></table>
</div>
<div class="oj-final"><p class="oj-normal">Hecho en Bruselas.</p></div>
<div id="anx_I">
<p class="oj-doc-ti">ANEXO I</p>
<p class="oj-doc-ti">Plantilla sintética</p>
<p class="oj-ti-grseq-1">Parte 1</p>
<p class="oj-normal">Se rellenará así:</p>
<div class="oj-enumeration-spacing"><p style="display: inline;">1.   </p>
<span>Para cada función:</span>
<table><tbody><tr><td><p class="oj-normal">a)</p></td>
<td><p class="oj-normal">su nombre.</p></td></tr></tbody></table></div>
<table class="oj-table"><tbody>
<tr class="oj-table"><td><p class="oj-tbl-hdr">Código</p></td>
<td><p class="oj-tbl-hdr">Instrucción</p></td><td><p class="oj-tbl-hdr">Opción</p></td></tr>
<tr class="oj-table"><td><p class="oj-tbl-txt">B_01</p></td>
<td><p class="oj-tbl-txt">Una de estas:</p>
<table><tbody><tr><td><p class="oj-normal">1.</p></td>
<td><p class="oj-normal">primera;</p></td></tr></tbody></table></td>
<td><p class="oj-tbl-txt">Obligatorio</p></td></tr>
<tr class="oj-table"><td colspan="3"><p class="oj-tbl-txt">Bloque final</p></td></tr>
<tr class="oj-table"><td><p class="oj-tbl-txt">B_02</p></td>
<td><p class="oj-normal"> </p></td><td><p class="oj-tbl-txt">Opcional</p></td></tr>
<tr class="oj-table"><td rowspan="2"><p class="oj-tbl-txt">B_03</p></td>
<td><p class="oj-tbl-txt">Alta</p></td><td><p class="oj-tbl-txt">1</p></td></tr>
<tr class="oj-table"><td><p class="oj-tbl-txt">Baja</p></td>
<td><p class="oj-tbl-txt">2</p></td></tr>
</tbody></table>
<p class="oj-note">(1) Nota al pie.</p>
</div>
</body></html>"""


def test_a_nested_point_is_read_once_and_in_order() -> None:
    (article,) = articles(NESTED.encode())
    assert article.title == "Puntos anidados"
    assert article.paragraphs == [  # and neither the signature nor the annex
        "a) la letra a, con:",
        "i) un inciso;",
        "ii) otro inciso;",
        "Cierre de la letra a.",
    ]


annexes: Any = importlib.import_module("devtools.eu_act").annexes


def test_an_annex_keeps_its_sections_and_names_each_cell_by_its_column() -> None:
    (annex,) = annexes(NESTED.encode())
    assert (annex.number, annex.title) == ("I", "Plantilla sintética")
    assert [(s.title, s.paragraphs) for s in annex.sections] == [
        (
            "Parte 1",
            [
                "Se rellenará así:",
                "1. Para cada función:",
                "a) su nombre.",
                "B_01\nInstrucción: Una de estas:\n1. primera;\nOpción: Obligatorio",
            ],
        ),
        (
            "Bloque final",
            [
                "B_02\nOpción: Opcional",
                "B_03\nInstrucción: Alta\nOpción: 1",
                "B_03\nInstrucción: Baja\nOpción: 2",
            ],
        ),
    ]


consolidated_articles: Any = importlib.import_module("devtools.eu_act").consolidated_articles

CONSOLIDATED = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><body>
<div class="eli-subdivision" id="art_4">
<p class="title-article-norm">►M1 Artículo 4 bis ◄</p>
<div class="eli-title"><p class="stitle-article-norm">►C1 Título sintético ◄</p></div>
<p class="modref">▼M1</p>
<div class="norm"><span class="no-parag">►M1 1.  </span><div class="norm inline-element">
<p class="norm">►C1 Primer   apartado, ◄ con:</p>
<div class="grid-container"><div class="grid-list-column-1"><span>a) </span></div>
<div class="grid-list-column-2"><p class="norm">la letra a;</p></div></div>
</div></div>
<p class="norm">Párrafo sin número.</p>
</div></body></html>"""


def test_a_consolidated_act_keeps_numbers_and_points_and_drops_its_marks() -> None:
    (article,) = consolidated_articles(CONSOLIDATED.encode())
    assert (article.number, article.title) == ("4 bis", "Título sintético")
    assert article.paragraphs == [
        "1. Primer apartado, con:",
        "a) la letra a;",
        "Párrafo sin número.",
    ]


SPANNED = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><body><div id="anx_I">
<p class="oj-doc-ti">ANEXO I</p>
<table class="oj-table"><tbody>
<tr><td><p class="oj-tbl-hdr">A</p></td><td colspan="2"><p class="oj-tbl-hdr">B</p></td>
<td><p class="oj-tbl-hdr">C</p></td></tr>
<tr><td><p class="oj-tbl-txt">a</p></td><td><p class="oj-tbl-txt">b1</p></td>
<td><p class="oj-tbl-txt">b2</p></td><td><p class="oj-tbl-txt">c</p></td></tr>
<tr><td><p class="oj-tbl-txt">d</p></td><td colspan="2"><p class="oj-tbl-txt">e</p></td>
<td><p class="oj-tbl-txt">f</p></td></tr>
</tbody></table></div></body></html>"""


def test_a_cell_that_spans_columns_keeps_the_next_ones_under_their_own_name() -> None:
    (annex,) = annexes(SPANNED.encode())
    assert [p for s in annex.sections for p in s.paragraphs] == [
        "a\nB: b1\nB: b2\nC: c",
        "d\nB: e\nC: f",
    ]


def test_a_cell_that_spans_columns_and_rows_is_read_once_in_each_row() -> None:
    block = SPANNED.replace(
        '<td colspan="2"><p class="oj-tbl-txt">e</p></td>',
        '<td colspan="2" rowspan="2"><p class="oj-tbl-txt">e</p></td>',
    ).replace(
        "</tbody>",
        '<tr><td><p class="oj-tbl-txt">g</p></td><td><p class="oj-tbl-txt">h</p></td></tr></tbody>',
    )
    (annex,) = annexes(block.encode())
    assert [p for s in annex.sections for p in s.paragraphs][1:] == [
        "d\nB: e\nC: f",
        "g\nB: e\nC: h",
    ]
