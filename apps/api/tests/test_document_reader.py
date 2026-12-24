"""Reading documents (document-reading spec): the process that opens them, and how often the rules
are right on the invented documents of `document_corpus/`."""

import io
import json
import os
import subprocess
import sys
import time
import tomllib
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from atesta_api.platform import document_reader, documents
from atesta_api.platform.documents import Finding, Reading, read_document
from atesta_core.documents import Words, fold
from document_samples import docx, pdf, rendered, samples, scanned_pdf, word_file, word_part
from fastapi import HTTPException
from pypdf import PdfReader, PdfWriter

US = "Talleres Ficticia, S.L."
SETS = ("tuning", "first_check", "second_check", "third_check", "fourth_check", "fifth_check")


def value(found: Finding) -> str | None:
    return found.value.value if found.value else None


def refused(filename: str, data: bytes) -> str:
    with pytest.raises(HTTPException) as caught:
        read_document(filename, data, us=US)
    detail: Any = caught.value.detail
    return str(detail["code"])


def one(name: str) -> dict[str, Any]:
    return next(s for part in SETS for s in samples(part) if s["id"] == name)


WORDS = Words(
    tomllib.loads(Path(document_reader.__file__).with_name("document_words.toml").read_text())
)


def propose(filename: str, data: bytes, us: str = US) -> Reading:
    """The work of the reader without its process, which coverage cannot see. The tests of the
    process itself, its limits and its refusals go through `read_document`."""
    header = {"extension": filename.rpartition(".")[2], "us": us, "kind": None}
    return Reading.model_validate(document_reader.answer(header, data, WORDS))


def read_sample(name: str) -> Reading:
    return propose(*rendered(one(name)))


# --- how often it is right -------------------------------------------------------------------


def measure(part: str) -> Counter[str]:
    """Each value that a document states: right, wrong, or left for the person."""
    out: Counter[str] = Counter()
    for sample in samples(part):
        expect = sample["expect"]
        reading = propose(*rendered(sample))
        out["kind right" if reading.kind == expect["kind"] else "kind wrong"] += 1
        for name, wanted in expect.items():
            if name in ("kind", "terms"):
                continue
            got = value(reading.fields[name]) if name in reading.fields else None
            if got is None:
                out["blank" if wanted else "rightly blank"] += 1
                continue
            loose = name in ("title", "scope")
            right = wanted is not None and (
                fold(wanted) in fold(got) if loose else fold(wanted) == fold(got)
            )
            out["right" if right else "wrong"] += 1
        found, terms = {t.term for t in reading.terms}, set(expect.get("terms", ()))
        out["terms right"] += len(found & terms)
        out["terms blank"] += len(terms - found)
        out["terms wrong"] += len(found - terms)
    return out


@pytest.mark.parametrize("part", SETS)
def test_the_rules_never_propose_a_wrong_value_and_fill_most_of_them(part: str) -> None:
    """A floor against regressions. What the rules did with documents they had not seen, which
    is lower, is in the spec: these files have been used to correct them since."""
    seen = measure(part)
    assert (seen["wrong"], seen["terms wrong"], seen["kind wrong"]) == (0, 0, 0), seen
    assert seen["right"] >= 0.95 * (seen["right"] + seen["blank"]), seen


def test_every_proposal_says_where_it_comes_from() -> None:
    reading = read_sample("contract-es-hosting")
    starts, expires = reading.fields["starts_on"].value, reading.fields["expires_on"].value
    assert starts and expires
    assert (starts.value, starts.page, starts.basis) == ("2025-03-01", 1, "stated")
    assert "entrará en vigor el 1 de marzo de 2025" in starts.quote
    # The contract says "dos años", not the date: it is offered as a calculation.
    assert (expires.value, expires.basis) == ("2027-02-28", "calculated")
    assert "duración de dos años" in expires.quote
    assert {t.term: t.page for t in reading.terms}["exit"] == 2


def test_two_different_end_dates_are_left_for_the_person() -> None:
    expires = read_sample("contract-two-end-dates").fields["expires_on"]
    assert expires.value is None
    assert [c.value for c in expires.options] == ["2026-03-31", "2027-03-31"]


def test_a_date_that_reads_two_ways_is_left_for_the_person() -> None:
    page = "# Certificate\nThis is to certify that Brightloom Analytics Ltd meets ISO 9001:2015\n"
    sample = {"id": "x", "layout": "lines", "pages": [page + "Issue date: 03/04/2025"]}
    starts = read_document("x.pdf", pdf(sample), us=US).fields["starts_on"]
    assert starts.value is None
    assert {c.value for c in starts.options} == {"2025-04-03", "2025-03-04"}


def test_the_date_of_a_law_is_never_the_date_of_the_document() -> None:
    dates = [
        value(read_sample(name).fields[key])
        for name in ("cert-ens", "contract-es-simple", "h-cert-ens-2")
        for key in ("starts_on", "expires_on")
    ]
    assert "2022-05-03" not in dates and "2016-04-27" not in dates


CERTIFICATE = """# Certificado
Verifica Atlántico, S.L. certifica que la empresa Nube Clara, S.L. cumple la norma ISO/IEC 27001
"""
CONTRACT = """# Contrato de servicios
Proveedor: Nube Clara, S.L.
Fecha de inicio: 15/01/2026
"""


def said(text: str, kind: str = "contract", us: str = US) -> Reading:
    sample = {"id": "x", "layout": "docx", "pages": [text]}
    reading = propose("x.docx", docx(sample), us)
    assert reading.kind == kind
    return reading


def offered(found: Finding) -> set[str]:
    return {c.value for c in found.options}


# Each of these proposed a wrong value until a code review found it (#627, #628).


def test_a_line_of_figures_before_a_label_takes_no_time() -> None:
    said(CONTRACT + "100,00 " * 30 + "mantenimiento producto x")
    started = time.monotonic()
    said(CONTRACT + "1.2 3 12/03/2024\n" * 11_000)
    assert time.monotonic() - started < 8  # it took 25 seconds


def test_a_law_on_the_line_above_does_not_hide_a_date() -> None:
    dates = "según el Real Decreto 311/2022\nFecha de emisión: 13/03/2025\nCaducidad: 13/03/2027"
    fields = said(CERTIFICATE + dates, "certificate").fields
    assert value(fields["starts_on"]) == "2025-03-13"
    assert value(fields["expires_on"]) == "2027-03-13"


def test_the_period_of_something_else_never_replaces_the_dates_of_the_contract() -> None:
    end = "Fecha de fin: 31/12/2028\n"
    price = said(CONTRACT + "Precio promocional del 01/02/2026 al 31/03/2026\n" + end).fields
    assert value(price["starts_on"]) == "2026-01-15"
    assert value(price["expires_on"]) == "2028-12-31"
    other = said(CONTRACT + "Primera fase del 01/02/2026 al 31/03/2026\n" + end).fields
    assert offered(other["starts_on"]) == {"2026-01-15", "2026-02-01"}
    assert offered(other["expires_on"]) == {"2028-12-31", "2026-03-31"}


@pytest.mark.parametrize(
    "clause",
    [
        "El contrato tendrá duración indefinida. Se pagará en un plazo de dos meses.",
        "Conservará los registros durante un periodo de 5 años.",
        "Each party keeps it confidential for a period of 5 years after termination.",
        "Duración de la garantía: 2 años.",
        "Under this Agreement the Supplier warrants the equipment for 12 months.",
        "Tras la terminación del contrato, el deber de secreto se mantendrá durante 5 años.",
        "This agreement renews for 12 months unless either party objects.",
    ],
)
def test_only_the_duration_of_the_contract_gives_its_end(clause: str) -> None:
    assert said(CONTRACT + clause).fields["expires_on"] == Finding(value=None, options=[])


@pytest.mark.parametrize(
    "words, starts, expires",
    [
        (
            "Conforme al Real Decreto 311/2022, de 3 de mayo, válido desde el 10/01/2025 "
            "hasta el 09/01/2027.",
            "2025-01-10",
            "2027-01-09",
        ),
        ("Conforme al Real Decreto 311/2022, con validez hasta el 09/01/2027.", None, "2027-01-09"),
        ("Según la Ley 40/2015, de 1 de octubre de 2015.", None, None),
        ("Issue date:\nExpiry date: 31 December 2027", None, "2027-12-31"),
        ("Fecha de emisión: Fecha de caducidad: 31/12/2027", None, "2027-12-31"),
        ("Validity: 1 March 2025 to 28 February 2028", "2025-03-01", "2028-02-28"),
        ("Validity: from 1 March 2025 to 28 February 2028", "2025-03-01", "2028-02-28"),
        ("Validity period: 13/03/2025 - 28/02/2028", "2025-03-13", "2028-02-28"),
        ("Issue date Expiry date\n01 March 2025 28 February 2028", "2025-03-01", "2028-02-28"),
        ("Valid from Valid until\n01 March 2025 28 February 2028", "2025-03-01", "2028-02-28"),
        ("Emisión Caducidad\n13/03/2025 13/03/2027", "2025-03-13", "2027-03-13"),
        ("Fecha de emisión Fecha de caducidad\n13/03/2025 13/03/2027", "2025-03-13", "2027-03-13"),
        ("Date issued Date expires\n01 March 2025 28 February 2028", "2025-03-01", "2028-02-28"),
        ("Expiry date (3 years from issue): 13 March 2027", None, "2027-03-13"),
        ("Válido hasta (3 años desde la emisión): 13/03/2027", None, "2027-03-13"),
        ("Complies with Regulation (EU) 2016/679, issued on 27 April 2016", None, None),
    ],
)
def test_each_date_of_a_certificate_belongs_to_its_own_label(
    words: str, starts: str | None, expires: str | None
) -> None:
    fields = said("# Certificado ISO 27001\n" + words, "certificate").fields
    assert (offered(fields["starts_on"]), value(fields["starts_on"])) == (set(), starts)
    assert (offered(fields["expires_on"]), value(fields["expires_on"])) == (set(), expires)


@pytest.mark.parametrize(
    "words, version, approved",
    [
        ("Aprobado por: Ana Ruiz\nPróxima revisión: 01/05/2027", None, None),
        ("Approved by: Ana Ruiz\nNext review: 1 May 2027", None, None),
        ("Versión: 2.1\nPróxima revisión: 15 de mayo de 2027", "2.1", None),
        ("Versión: 2.1\nRevisión: 12 meses", "2.1", None),
        ("Versión 2.1\n12 de marzo de 2024\nAprobada por: Comité", "2.1", None),
        ("Versión 2.0 Enero 2026", "2.0", None),
        ("Versión 2.1\nMayo 2025", "2.1", None),
        ("Última versión: 3.0", "3.0", None),
        ("N.º Fecha Motivo\n1.0 10/01/2024 Primera\n2.0 12/01/2025 Segunda", "2.0", None),
        ("Sustituye a la anterior y fue aprobada el 12/03/2024.", None, "2024-03-12"),
        ("Esta política deroga la aprobada el 12/03/2024.", None, None),
        ("Versión vigente, aprobada el 12/03/2024", None, "2024-03-12"),
        ("Effective date: 1 May 2024 Approval date: 12 March 2024", None, "2024-03-12"),
        ("Versión 2.1\n5 Aprobada el 12/03/2024 por Ana Ruiz", "2.1", "2024-03-12"),
        ("Rev. 3\nAprobada por Ana Ruiz el 12/03/2024. Próxima revisión: 2025", "3", "2024-03-12"),
    ],
)
def test_a_review_date_is_neither_the_version_nor_the_approval(
    words: str, version: str | None, approved: str | None
) -> None:
    fields = said("# Política de copias\n" + words, "policy").fields
    assert (offered(fields["version"]), value(fields["version"])) == (set(), version)
    assert (offered(fields["approved_on"]), value(fields["approved_on"])) == (set(), approved)


def test_the_last_approval_of_a_long_history_is_among_the_options() -> None:
    history = "".join(f"Aprobada el 12/03/{y} por Ana Ruiz\n" for y in range(2019, 2026))
    dates = offered(said("# Política de copias\n" + history, "policy").fields["approved_on"])
    assert "2025-03-12" in dates
    assert "2019-03-12" not in dates


def test_the_words_before_a_name_are_cut_only_when_they_are_not_part_of_it() -> None:
    def holder(line: str) -> str | None:
        return value(said("# Certificado ISO 27001\n" + line, "certificate").fields["party"])

    name = "Tecnologías de la Información de Aragón S.L."
    assert holder(f"Empresa certificada: {name}") == name
    for system in (
        "Sistema de Gestión de Seguridad de la Información",
        "Sistema de Gestión de la Calidad y Seguridad de la Información",
        "Sistema de Seguridad de la Información",
    ):
        said_so = f"Certifica que el {system} de Nube Clara S.L. cumple la norma"
        assert holder(said_so) == "Nube Clara S.L."


@pytest.mark.parametrize(
    "us, text, supplier",
    [
        (
            "Nube Clara S.A.",
            "Entre Nube Clara S.A. (el cliente) y Nube Clara Tech S.L. (el proveedor)",
            "Nube Clara Tech S.L.",
        ),
        ("IBX", "between Acme Hosting Ltd and IBX Ltd", "Acme Hosting Ltd"),
        (
            "Nobody",
            'between Acme Hosting Ltd, a company registered in England (the "Supplier") and '
            'Blue Foods Ltd, a company registered in England (the "Customer")',
            "Acme Hosting Ltd",
        ),
    ],
)
def test_the_supplier_is_told_apart_from_us_and_from_the_customer(
    us: str, text: str, supplier: str
) -> None:
    party = said("# SERVICE AGREEMENT\n" + text, us=us).fields["party"]
    assert (value(party), offered(party)) == (supplier, set())


@pytest.mark.parametrize(
    "clause, end",
    [
        ("El contrato de soporte tendrá una duración de 2 años.", "2028-01-14"),
        ("Duración y prórroga: el contrato tendrá una duración de un año.", "2027-01-14"),
        ("Tras el periodo de prueba, el contrato estará vigente hasta el 31/12/2027", "2027-12-31"),
        ("Precio garantizado hasta el 31/12/2026", None),
    ],
)
def test_the_end_of_the_contract_is_found_among_other_periods(clause: str, end: str | None) -> None:
    assert value(said(CONTRACT + clause).fields["expires_on"]) == end


def test_two_versions_or_approvers_of_a_policy_are_left_for_the_person() -> None:
    fields = said(
        "# Política de copias\nVersión 1.0 Creación\nVersión 2.0 Revisión anual\n"
        "Aprobado por: Ana Ejemplo\nAprobado por: Luis Ejemplo\n",
        "policy",
    ).fields
    assert offered(fields["version"]) == {"1.0", "2.0"}
    assert offered(fields["approver"]) == {"Ana Ejemplo", "Luis Ejemplo"}


def test_a_spanish_address_does_not_make_an_english_date_spanish() -> None:
    fields = said(
        "# SERVICE AGREEMENT\nSupplier: Brightloom Analytics Ltd\n"
        "Calle de la Cruz de la Palma, Madrid\nThe supplier runs the service for the customer.\n"
        "Start date: 03/04/2026"
    ).fields
    assert offered(fields["starts_on"]) == {"2026-04-03", "2026-03-04"}


def test_the_organization_is_known_by_the_start_of_its_name() -> None:
    assert said(CERTIFICATE, "certificate", us="Nube Clara Hosting").ours
    assert not said(CERTIFICATE, "certificate", us="Nube").ours  # maybe a sister company
    assert not said(CERTIFICATE, "certificate", us="Nube Oscura").ours


def test_a_contact_is_not_the_issuer() -> None:
    fields = said(
        "# Certificado ISO 27001\nContacto comercial por: Papeles Norte, S.L.", "certificate"
    ).fields
    assert fields["issuer"] == Finding(value=None, options=[])


@pytest.mark.parametrize(
    "clause",
    [
        "No se establecen niveles de servicio.",
        "Niveles de servicio: no aplica.",
        "NIVELES DE SERVICIO\nNo se pactan niveles de servicio.",
        "There are no service levels.",
    ],
)
def test_a_clause_the_contract_denies_is_not_proposed(clause: str) -> None:
    assert "service_levels" not in {t.term for t in said(CONTRACT + clause).terms}


def test_a_long_word_file_says_that_its_end_was_not_read() -> None:
    assert not said(CONTRACT).truncated
    assert said(CONTRACT + "palabra " * 30_000).truncated


def test_the_wait_ends_before_the_gateway_gives_up() -> None:
    assert documents.WAIT_SECONDS + documents.QUEUE_SECONDS < 30


def test_a_certificate_of_the_organization_itself_says_so() -> None:
    assert read_sample("s-cert-own").ours
    assert not read_sample("cert-es-plain").ours


def test_a_person_can_say_what_the_document_is() -> None:
    sample = one("h-other-offer")
    assert read_document("o.pdf", pdf(sample), us=US).kind is None
    chosen = read_document("o.pdf", pdf(sample), us=US, kind="contract")
    assert chosen.kind == "contract"


# --- files -----------------------------------------------------------------------------------


def encrypted(user_password: str) -> bytes:
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf(one("cert-en")))))
    writer.encrypt(user_password, "owner", algorithm="AES-256")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_a_password_is_asked_for_only_when_the_document_needs_one_to_open() -> None:
    assert refused("a.pdf", encrypted("secret")) == "documents.protected"
    assert read_document("a.pdf", encrypted(""), us=US).kind == "certificate"
    assert refused("a.docx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"x" * 600) == (
        "documents.protected"
    )


@pytest.mark.parametrize(
    ("filename", "data", "code"),
    [
        ("a.pdf", b"", "documents.empty"),
        ("a.exe", b"MZ", "documents.type"),
        ("a", b"%PDF-1.7", "documents.type"),
        ("a.pdf", b"PK\x03\x04", "documents.unreadable"),
        ("a.docx", b"%PDF-1.7", "documents.unreadable"),
        ("a.pdf", b"%PDF-1.7\nnothing else", "documents.unreadable"),
        ("a.docx", b"PK\x03\x04 broken", "documents.unreadable"),
        ("a.pdf", b"%PDF-" + b"0" * documents.MAX_BYTES, "documents.too_large"),
    ],
)
def test_a_file_that_cannot_be_read_says_why(filename: str, data: bytes, code: str) -> None:
    assert refused(filename, data) == code


def test_a_scanned_document_has_no_text_to_read() -> None:
    assert refused("scan.pdf", scanned_pdf()) == "documents.no_text"


def test_word_headers_tables_and_deleted_text() -> None:
    row = "".join(f"<w:tc><w:p><w:r><w:t>{c}</w:t></w:r></w:p></w:tc>" for c in ("Versión", "4.2"))
    header = word_part(f"<w:tbl><w:tr>{row}</w:tr></w:tbl>").replace("w:document", "w:hdr")
    body = "".join(
        f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>"
        for t in ("Política de copias", "Aprobado por: Dirección", "Fecha: 02/03/2026")
    )
    deleted = "<w:p><w:del><w:r><w:delText>Versión 9.9</w:delText></w:r></w:del></w:p>"
    data = word_file(word_part(body + deleted), header1=header)
    reading = read_document("p.docx", data, us=US)
    assert reading.kind == "policy" and value(reading.fields["version"]) == "4.2"
    assert value(reading.fields["approved_on"]) == "2026-03-02"
    found = reading.fields["version"].value
    assert found and found.page is None  # Word decides the pages when it opens the file


def test_invisible_characters_never_reach_a_proposal() -> None:
    line = "Empresa certificada: Nube\u202e Clara\u200b, S.L."
    sample = {"id": "x", "layout": "docx", "pages": [f"Certificado\n{line}\nNorma: ISO 9001"]}
    found = read_document("x.docx", docx(sample), us=US).fields["party"].value
    assert found and "\u202e" not in found.value + found.quote
    assert "\u200b" not in found.value + found.quote


# --- the process -----------------------------------------------------------------------------


def test_xml_entities_are_refused() -> None:
    bomb = '<!DOCTYPE d [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;">]>' + word_part("&b;")
    assert refused("a.docx", word_file(bomb)) == "documents.unreadable"


def test_a_word_file_that_expands_too_far_is_refused() -> None:
    data = word_file(word_part("<w:p/>" * (document_reader.MAX_EXPANDED_BYTES // 6 + 1)))
    assert len(data) < 200_000
    assert refused("a.docx", data) == "documents.too_heavy"


def test_a_pdf_that_expands_too_far_stops_the_reader_and_not_the_api() -> None:
    import zlib

    packed = zlib.compress(zlib.compress(b"\0" * 900_000_000, 9), 9)
    stream = (
        b"<< /Length %d /Filter [/FlateDecode /FlateDecode] >>\nstream\n" % len(packed)
        + packed
        + b"\nendstream"
    )
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 9 9] /Contents 4 0 R >>",
        stream,
    ]
    out = b"%PDF-1.4\n" + b"".join(
        b"%d 0 obj\n%s\nendobj\n" % (i, o) for i, o in enumerate(objects, 1)
    )
    assert refused("b.pdf", out + b"trailer << /Root 1 0 R /Size 5 >>\n") in (
        "documents.too_heavy",
        "documents.unreadable",
        "documents.no_text",
    )


def test_a_reader_that_does_not_finish_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(documents, "WAIT_SECONDS", 0.01)
    assert refused("a.pdf", pdf(one("cert-en"))) == "documents.too_heavy"


def test_only_one_document_is_read_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(documents, "QUEUE_SECONDS", 0.01)
    with documents._turn:
        assert refused("a.pdf", pdf(one("cert-en"))) == "documents.busy"
    assert read_document("a.pdf", pdf(one("cert-en")), us=US).kind == "certificate"


CONFINED = """
import os, socket, subprocess, sys
import atesta_api.platform.document_reader as reader
reader.limit(); reader.confine()
tried = {
    "environment": lambda: open(f"/proc/{os.getppid()}/environ").read(),
    "file": lambda: open("/etc/passwd").read(),
    "write": lambda: open("/tmp/atesta-reader-test", "w"),
    "network": lambda: socket.create_connection(("127.0.0.1", 9)),
    "program": lambda: subprocess.run(["/bin/true"]),
    "fork": os.fork,
    "memory": lambda: bytearray(reader.MEMORY_BYTES),
}
for name, action in tried.items():
    try:
        action()
    except (PermissionError, MemoryError) as error:
        print(name, type(error).__name__)
"""


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS has no address-space limit")
def test_the_reader_reaches_nothing() -> None:
    done = subprocess.run(  # noqa: S603 - a fixed program
        [sys.executable, "-I", "-c", CONFINED], capture_output=True, text=True, check=True
    )
    refusals = dict(line.split() for line in done.stdout.splitlines())
    assert refusals.pop("memory") == "MemoryError"
    assert refusals == dict.fromkeys(
        ("environment", "file", "write", "network", "program", "fork"), "PermissionError"
    )


def test_the_reader_gets_no_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}
    real = subprocess.run

    def spy(*args: Any, **options: Any) -> Any:
        seen.update(options)
        return real(*args, **options)

    monkeypatch.setenv("ATESTA_SECRET", "x")
    monkeypatch.setattr(documents.subprocess, "run", spy)
    read_document("a.pdf", pdf(one("cert-en")), us=US)
    assert seen["env"] == {} and seen["stderr"] is subprocess.DEVNULL
    assert os.environ["ATESTA_SECRET"] == "x"


def test_an_answer_that_is_not_a_reading_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    bad = {"kind": "certificate", "terms": [], "ours": False, "pages": 1, "pages_read": 1}
    when = {"value": "mañana", "page": 1, "quote": "", "basis": "stated"}
    bad["fields"] = {"starts_on": {"value": when, "options": []}}
    done = subprocess.CompletedProcess([], 0, stdout=json.dumps(bad).encode())
    monkeypatch.setattr(documents.subprocess, "run", lambda *_a, **_k: done)
    assert refused("a.pdf", b"%PDF-1.7") == "documents.unreadable"


def test_the_words_are_valid_and_ship_with_the_package() -> None:
    path = Path(document_reader.__file__).with_name("document_words.toml")
    assert set(tomllib.loads(path.read_text("utf-8"))) >= {"certificate", "contract", "policy"}


def test_a_zip_that_is_not_a_word_file_is_unreadable() -> None:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("a.txt", "hello")
    assert refused("a.docx", out.getvalue()) == "documents.unreadable"
