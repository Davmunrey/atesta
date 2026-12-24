"""The assets of a risk analysis from a spreadsheet (spreadsheet-import spec).

Types, dimensions and levels come from the analysis's method, so this names none (rule 9).
"""

import re
import unicodedata
import uuid
from collections import defaultdict
from collections.abc import Iterable, Mapping
from functools import lru_cache
from typing import Annotated, Any, cast

from atesta_core import risk as core
from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from atesta_api.modules.compliance import risk
from atesta_api.modules.compliance.imports import (
    IMPORT_BODY,
    XLSX,
    Choice,
    ImportField,
    ImportPreview,
    ImportResult,
    Refusal,
    RefusedError,
    Target,
    Values,
    apply_import,
    labelled,
    preview_import,
    template,
)
from atesta_api.modules.compliance.models import RiskAssetRevision
from atesta_api.modules.compliance.risk_method import ScaleTerm, methods
from atesta_api.modules.identity.api import Member, Role, require_member, require_role
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Locale, message

router = APIRouter(
    prefix="/api/v1/orgs/{org_id}/risk-analyses/{analysis_id}/assets/import", tags=["compliance"]
)

VALUE = "value_"  # and the key of a dimension
MAX_DEPENDENCY_TEXT = 32_767  # what an Excel cell holds


def _identity(name: str) -> str:
    """Without case, accents or extra spaces. Symbols count: "App C++" is not "App C#"."""
    plain = unicodedata.normalize("NFKD", name.casefold())
    return " ".join("".join(c for c in plain if not unicodedata.combining(c)).split()) or name


def _names(term: ScaleTerm) -> tuple[str, ...]:
    """How a sheet may write a term: whole, by its parts ("Datos / Información"), or its key."""
    parts = [p.strip() for text in (term.es, term.en) for p in re.split(r"[/()]| - ", text)]
    return tuple(dict.fromkeys([term.es, term.en, *(p for p in parts if p), term.key]))


def _level_names(term: ScaleTerm) -> tuple[str, ...]:
    """Spanish sheets agree the level with the dimension: "Alta", "Muy alta"."""
    feminine = (term.es[:-1] + "a",) if term.es.endswith("o") else ()
    return (*_names(term), *feminine)


class AssetTarget:
    kind = "risk_assets"
    key_field = "name"

    def __init__(
        self, session: Session, member: Member, analysis_id: uuid.UUID, lang: Locale
    ) -> None:
        self._session, self._member, self._analysis_id = session, member, analysis_id
        org = member.organization_id
        analysis = risk._analysis(session, org, analysis_id)
        method = methods()[analysis.method]
        rows = risk._assets(session, org, [analysis_id])[analysis_id]
        self._recorded: dict[str, list[RiskAssetRevision]] = defaultdict(list)
        for row in rows:
            self._recorded[_identity(row.name)].append(row)
        self._by_id = {str(row.asset_id): row for row in rows}
        self._new_ids: dict[str, uuid.UUID] = defaultdict(uuid.uuid4)
        self._dimensions = [d.key for d in method.dimensions]
        # What Atesta wrote in a template reads back as it was, even with a ";" inside a name.
        self._written: dict[str, set[frozenset[str]]] = defaultdict(set)
        for row in rows:
            if names := self._depends_on(row):
                self._written["; ".join(names)].add(frozenset(map(_identity, names)))
        self._links: dict[str, list[uuid.UUID]] = {}  # by identity, from the last `together`

        def label(term: ScaleTerm) -> str:
            return term.es if lang == "es" else term.en

        types = tuple(Choice(t.key, label(t), _names(t)) for t in method.asset_types)
        levels = tuple(Choice(t.key, label(t), _level_names(t)) for t in method.levels)
        self.fields: list[ImportField] = [
            labelled(lang, "asset", "name"),
            labelled(lang, "asset", "asset_type", kind="choice", choices=types, required=True),
            labelled(lang, "asset", "owner"),
            *(
                ImportField(VALUE + d.key, label(d), _names(d), kind="choice", choices=levels)
                for d in method.dimensions
            ),
            labelled(lang, "asset", "depends_on", max_length=MAX_DEPENDENCY_TEXT, whole=True),
        ]

    def _depends_on(self, row: RiskAssetRevision) -> list[str]:
        names = [self._by_id[d].name for d in row.depends_on if d in self._by_id]
        return sorted(names, key=lambda name: (_identity(name), name))

    def identify(self, values: Values) -> tuple[str, str]:
        name = str(values["name"])
        same = self._recorded.get(_identity(name), [])
        if len(same) > 1:
            raise RefusedError(Refusal("asset_ambiguous", "name", {"name": name}))
        return _identity(name), same[0].name if same else name

    def current(self, identity: str) -> Values | None:
        same = self._recorded.get(identity)
        return self._values(same[0]) if same else None

    def _values(self, row: RiskAssetRevision) -> Values:
        out: Values = {"name": row.name, "asset_type": row.asset_type}
        if row.owner:
            out["owner"] = row.owner
        out |= {VALUE + dimension: level for dimension, level in row.values.items()}
        if names := self._depends_on(row):
            out["depends_on"] = "; ".join(names)
        return out

    def settle(self, values: Values, current: Values | None) -> Values | None:
        after = values if current is None else {**current, **values, "name": current["name"]}
        text = str(after.get("depends_on", ""))
        if text and text not in self._written:
            listed = _listed(text)
            if not listed:  # "-" in the cell: it names nothing, as an empty one
                return self.settle({k: v for k, v in values.items() if k != "depends_on"}, current)
            if len(listed) > risk.MAX_ASSETS:
                raise RefusedError(Refusal("asset_limit", "depends_on", {"max": risk.MAX_ASSETS}))
            # One spelling and one order, so the same list written another way is no change. A
            # text with a name that is not recorded stays: it may be one name with a ";" inside.
            names = {
                i: self._recorded[i][0].name for i in map(_identity, listed) if i in self._recorded
            }
            if whole := self._recorded.get(_identity(text)):
                after = {**after, "depends_on": whole[0].name}
            elif all(_identity(name) in names for name in listed):
                after = {**after, "depends_on": "; ".join(names[i] for i in sorted(names))}
        return after

    def check(self, identity: str, values: Values, current: Values | None) -> object:
        return risk.AssetIn(
            name=str(values["name"]),
            asset_type=str(values["asset_type"]),
            owner=str(values.get("owner", "")),
            values={d: str(values[VALUE + d]) for d in self._dimensions if VALUE + d in values},
        )

    def together(self, items: Mapping[str, Values]) -> dict[str, Refusal]:
        """One kind of refusal at a time, so no row falls for one that is not coming in."""
        self._links = {}
        named: dict[str, frozenset[str]] = {}
        refused: dict[str, Refusal] = {}
        for identity, values in items.items():
            if (kept := self._kept(identity, values)) is not None:
                self._links[identity] = kept
                continue
            read = self._read(str(values.get("depends_on", "")), items)
            if isinstance(read, Refusal):
                refused[identity] = read
            else:
                named[identity] = read
        if refused:
            return refused | self._left_without(set(refused), named, items)
        for identity, names in named.items():
            self._links[identity] = [self._id(name) for name in names]
        graph: dict[uuid.UUID, Iterable[uuid.UUID]] = {
            row.asset_id: [uuid.UUID(d) for d in row.depends_on] for row in self._by_id.values()
        }
        circle = core.in_cycles(graph | {self._id(i): self._links[i] for i in items})
        # What is recorded has no circle, so a row that changes its links closes each one.
        if closing := [i for i in named if self._id(i) in circle]:
            return dict.fromkeys(closing, Refusal("dependency_cycle", "depends_on"))
        room = max(risk.MAX_ASSETS - len(self._by_id), 0)
        beyond = [i for i in items if i not in self._recorded][room:]
        return dict.fromkeys(beyond, Refusal("asset_limit", None, {"max": risk.MAX_ASSETS}))

    def _read(self, text: str, items: Mapping[str, Values]) -> frozenset[str] | Refusal:
        """The identities a cell names, or why it cannot be told."""
        listed = {_identity(name): name for name in _listed(text)}
        unknown = [n for i, n in listed.items() if i not in self._recorded and i not in items]
        readings = set(self._written.get(text, ()))
        whole = _identity(text)
        if whole in self._recorded or whole in items:
            readings.add(frozenset([whole]))
        if not readings and unknown:
            return self._unknown(unknown[0])
        if not unknown:
            readings.add(frozenset(listed))
        if len(readings) > 1:
            return Refusal("dependency_unclear", "depends_on", {"name": text[:60]})
        names = readings.pop()
        for name in sorted(names):
            if len(self._recorded.get(name, [])) > 1:
                shown = self._recorded[name][0].name[:60]
                return Refusal("asset_ambiguous", "depends_on", {"name": shown})
        return names

    def _left_without(
        self, fallen: set[str], named: Mapping[str, frozenset[str]], items: Mapping[str, Values]
    ) -> dict[str, Refusal]:
        """The rows that name a new asset that is not coming in, and those that name them."""
        users: dict[str, list[str]] = defaultdict(list)
        for identity, names in named.items():
            for name in names:
                users[name].append(identity)
        out: dict[str, Refusal] = {}
        pending = list(fallen)
        while pending:
            gone = pending.pop()
            if gone in self._recorded:
                continue
            for user in users[gone]:
                if user not in out:
                    out[user] = self._unknown(str(items[gone]["name"]))
                    pending.append(user)
        return out

    @staticmethod
    def _unknown(name: str) -> Refusal:
        return Refusal("dependency_unknown", "depends_on", {"name": name[:60]})

    def _kept(self, identity: str, values: Values) -> list[uuid.UUID] | None:
        """The recorded links, when the row leaves them as they are."""
        same = self._recorded.get(identity)
        if not same or values.get("depends_on") != self._values(same[0]).get("depends_on"):
            return None
        return [self._by_id[d].asset_id for d in same[0].depends_on if d in self._by_id]

    def _id(self, identity: str) -> uuid.UUID:
        same = self._recorded.get(identity)
        return same[0].asset_id if same else self._new_ids[identity]

    def write(self, identity: str, checked: object, current: Values | None) -> None:
        body = cast(risk.AssetIn, checked)
        same = self._recorded.get(identity)
        risk.write_asset(
            self._session,
            self._member,
            self._analysis_id,
            self._id(identity),
            body.model_copy(update={"depends_on": self._links[identity]}),
            same[0] if same else None,
        )

    def existing(self) -> Iterable[tuple[Values, str]]:
        for row in self._by_id.values():
            values = self._values(row)
            if len(str(values.get("depends_on", ""))) > MAX_DEPENDENCY_TEXT:
                del values["depends_on"]  # Excel would cut it; an empty cell changes nothing
            yield values, ""


@lru_cache(maxsize=8)  # a file may repeat one long text in every row
def _listed(text: str) -> tuple[str, ...]:
    parts = (" ".join(part.split()) for part in re.split(r"[;\n]", text))
    return tuple(name for name in parts if name.strip("-–—"))  # a dash means none


type Contributor = Annotated[Member, Depends(require_role(Role.MEMBER))]


def _maker(session: Session, member: Member, analysis_id: uuid.UUID) -> Any:
    def make(lang: Locale) -> Target:
        # Locked, as its form does: no row follows the acceptance.
        risk._open(session, member.organization_id, analysis_id)
        return AssetTarget(session, member, analysis_id, lang)

    return make


@router.get("/template.xlsx", response_class=Response)
def asset_template(
    analysis_id: uuid.UUID,
    member: Annotated[Member, Depends(require_member)],
    session: DbSession,
    lang: Locale = "es",
) -> Response:
    name = message(lang, "import.template.asset_file")
    return Response(
        template(AssetTarget(session, member, analysis_id, lang), lang),
        media_type=XLSX,
        headers={"content-disposition": f'attachment; filename="{name}.xlsx"'},
    )


@router.post("/preview", openapi_extra={"requestBody": IMPORT_BODY})
async def preview_assets(
    analysis_id: uuid.UUID, request: Request, member: Contributor, session: DbSession
) -> ImportPreview:
    return await preview_import(request, _maker(session, member, analysis_id))


@router.post("/apply", openapi_extra={"requestBody": IMPORT_BODY})
async def apply_assets(
    analysis_id: uuid.UUID, request: Request, member: Contributor, session: DbSession
) -> ImportResult:
    return await apply_import(
        request,
        _maker(session, member, analysis_id),
        session=session,
        member=member,
        audit_target=("risk_analysis", str(analysis_id)),
    )
