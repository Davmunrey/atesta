"""Typed preview content; publishing a reviewed pack needs a separate release workflow."""

import datetime
from datetime import date
from typing import Annotated, Any, Literal, Self
from urllib.parse import urlsplit

from atesta_core.filing import Package
from atesta_core.forms import Column, Table
from atesta_core.reports import Field as ReportField
from atesta_core.reports import Group
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def safe_link(value: str) -> str:
    url = urlsplit(value)
    if url.scheme != "https" or not url.hostname or url.username or url.password:
        raise ValueError("catalog references must be HTTPS URLs without credentials")
    return value


Link = Annotated[Text, AfterValidator(safe_link)]


class Content(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SelectionRule(Content):
    level: Text
    rule: Text


ItemText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class GuideReference(Content):
    """Where a guide says it: cited, never copied (requirement-register spec, issue 226)."""

    guide: Text
    edition: Annotated[str, StringConstraints(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]
    section: Text
    page: Annotated[int, Field(ge=1)]


class ExpectedEvidenceItem(Content):
    es: ItemText
    en: ItemText
    ref: GuideReference


class ExpectedEvidence(Content):
    """What an auditor is likely to ask for, in Grulla's own words with the guide reference.
    A candidate until the owner signs it: a signature is the reviewer's name and the date."""

    items: list[ExpectedEvidenceItem] = Field(min_length=1, max_length=8)
    reviewed_by: Text | None
    reviewed_on: date | None = None

    @model_validator(mode="after")
    def signed_in_full(self) -> Self:
        if (self.reviewed_by is None) != (self.reviewed_on is None):
            raise ValueError("a signed checklist names its reviewer and the review date")
        return self


class PageReference(Content):
    """A section and page of the profile's own guide (its first reference)."""

    section: Text
    page: Annotated[int, Field(ge=1)]


class ScopeProfile(Content):
    """A published compliance profile as a scope option (requirement-register spec, issue 227):
    one value per requirement of the pack, a level or `n.a.`. The guide is cited, never copied.
    A candidate until the owner signs it, like expected evidence."""

    key: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
    title_es: Text
    title_en: Text
    summary_es: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)
    ]
    summary_en: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)
    ]
    refs: list[GuideReference] = Field(min_length=1, max_length=4)
    levels: dict[str, Text]
    criteria: dict[str, PageReference] = Field(default_factory=dict)
    reviewed_by: Text | None
    reviewed_on: date | None = None

    @model_validator(mode="after")
    def signed_in_full(self) -> Self:
        if self.key == "profile":
            raise ValueError("the profile key 'profile' is reserved")
        if (self.reviewed_by is None) != (self.reviewed_on is None):
            raise ValueError("a signed profile names its reviewer and the review date")
        return self


GuideText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class ScopeGuideStep(Content):
    """One valuation question: an asset type and one dimension key, in Grulla's own words."""

    asset: Literal["information", "service"]
    key: Text
    es: GuideText
    en: GuideText
    ref: GuideReference


class ScopeGuideNote(Content):
    es: GuideText
    en: GuideText
    ref: GuideReference


class ScopeGuide(Content):
    """How to value the system before recording the scope (requirement-register spec, issue 225):
    ordered steps on the pack's dimension axis, and the category each level leads to."""

    axis: Text
    category_axis: Text
    category_by_level: dict[str, Text] = Field(min_length=1)
    steps: list[ScopeGuideStep] = Field(min_length=1, max_length=20)
    notes: list[ScopeGuideNote] = Field(default_factory=list, max_length=10)
    reviewed_by: Text | None
    reviewed_on: date | None = None

    @model_validator(mode="after")
    def signed_in_full(self) -> Self:
        if (self.reviewed_by is None) != (self.reviewed_on is None):
            raise ValueError("a signed guide names its reviewer and the review date")
        return self


class RequirementContext(Content):
    """Official text of one requirement (content model v2), or Grulla's own guide where the
    standard's text is licensed and cannot be stored (reference-packs spec). A text published only
    in English stands beside the guide. Selection tables by category or dimension are optional; an
    act also published in English carries its official English text."""

    official_text_es: Text | None = None
    official_text_en: Text | None = None
    guidance_es: Text | None = None
    guidance_en: Text | None = None
    applicability_es: Text | None = None
    selection_basis: Text | None = None
    selection_rules: list[SelectionRule] = Field(default_factory=list)
    section: Text
    source_sha256: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")] | None = None
    expected_evidence: ExpectedEvidence | None = None

    @model_validator(mode="after")
    def rules_need_a_basis(self) -> Self:
        if bool(self.selection_basis) != bool(self.selection_rules):
            raise ValueError("selection rules and their basis come together")
        return self

    @model_validator(mode="after")
    def official_text_or_guide(self) -> Self:
        official = (self.official_text_es, self.source_sha256)
        guide = (self.guidance_es, self.guidance_en)
        if any(guide):
            if not all(guide) or self.official_text_es:
                raise ValueError("a guide comes in ES and EN, and never beside official Spanish")
            if bool(self.official_text_en) != bool(self.source_sha256):
                raise ValueError("an official English text beside a guide comes with its hash")
        elif not all(official):
            raise ValueError("a requirement has its official text and hash, or a guide")
        return self


class GroupHeading(Content):
    prefix: Text
    title: Text
    title_en: Text | None = None  # the official English heading, when the act has one


class CoverageEntry(Content):
    """Units of the official source (articles, provisions, annexes) and what the pack does with
    them: covered by named requirements, or excluded with a reason in ES and EN."""

    units: list[Text] = Field(min_length=1)
    status: Literal["covered", "excluded"]
    requirements: list[Text] = Field(default_factory=list)
    reason_es: Text | None = None
    reason_en: Text | None = None

    @model_validator(mode="after")
    def covered_or_explained(self) -> Self:
        if self.status == "covered" and (not self.requirements or self.reason_es or self.reason_en):
            raise ValueError("a covered unit names its requirements and needs no reason")
        if self.status == "excluded" and (
            self.requirements or not (self.reason_es and self.reason_en)
        ):
            raise ValueError("an excluded unit gives its reason in ES and EN")
        return self


class Coverage(Content):
    source: Text
    entries: list[CoverageEntry] = Field(min_length=1)


class TermLabel(Content):
    """A readable label for an official scope term (axis, dimension key or level). Authored text,
    not official: the stored scope keeps the official term."""

    term: Text
    es: Text
    en: Text


ClockKey = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")]


class ReportingClock(Content):
    """A reporting deadline copied from the official text (recorded-routines spec). It starts when
    the organization became aware of the incident, when it classified the incident as significant
    (`starts: classified`), or when the clock named in `after` was met. A classified clock may
    keep an outer limit in hours from awareness, which lapses when classification is later. A clock
    may instead need, or start from, a situation the pack names (incident-situations spec)."""

    key: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
    title_es: Text
    title_en: Text
    hours: Annotated[int, Field(ge=1, le=8760)] | None = None
    months: Annotated[int, Field(ge=1, le=36)] | None = None
    after: Text | None = None
    starts: ClockKey = "aware"  # or "classified", or a situation of the pack
    outer_limit_hours: Annotated[int, Field(ge=1, le=8760)] | None = None
    needs: ClockKey  # "significant", "personal_data" or a situation of the pack
    # Situations whose own clock replaces this one (incident-situations spec).
    unless: list[ClockKey] = Field(default_factory=list)
    requirement: Text

    @model_validator(mode="after")
    def one_duration(self) -> Self:
        if (self.hours is None) == (self.months is None):
            raise ValueError("a reporting clock lasts hours or months, not both")
        if self.starts == "classified" and (self.after is not None or self.needs != "significant"):
            raise ValueError("a clock from classification needs significant and no other clock")
        if self.outer_limit_hours is not None and self.starts != "classified":
            raise ValueError("only a clock from classification has an outer limit")
        return self


class CriterionText(Content):
    """An official text shown next to an incident flag, copied from the act (rule 10). For
    criteria that are not measures, so they stay out of the self-assessment register."""

    section: Text
    title_es: Text
    title_en: Text | None = None
    official_text_es: Text
    official_text_en: Text | None = None
    source: Link
    source_sha256: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]


class IncidentCriterion(Content):
    """What explains an incident flag (recorded-routines spec): a requirement of the pack, or an
    official text given inline."""

    needs: Literal["significant", "personal_data"]
    requirement: Text | None = None
    text: CriterionText | None = None

    @model_validator(mode="after")
    def one_source(self) -> Self:
        if (self.requirement is None) == (self.text is None):
            raise ValueError("an incident criterion names a requirement or an official text")
        return self


class IncidentSituation(Content):
    """A case of an act with deadlines of its own, which a person records on an incident with the
    time it was known (incident-situations spec). `after` offers it once that other one is
    recorded. The official text says what counts; the person decides (ADR-005)."""

    key: ClockKey
    title_es: Text
    title_en: Text
    after: ClockKey | None = None
    text: CriterionText


class MaturityLevel(Content):
    """One step of a maturity scale. The names are Grulla's summary of the guide's levels."""

    key: Annotated[str, StringConstraints(pattern=r"^[A-Z0-9]{1,10}$")]
    points: Annotated[int, Field(ge=0, le=100)]
    es: Text
    en: Text


class Reviewable(Content):
    """Content taken from a guide: a candidate until a named person reviews it."""

    refs: list[GuideReference] = Field(min_length=1)
    reviewed_by: Text | None
    reviewed_on: date | None = None

    @model_validator(mode="after")
    def signed(self) -> Self:
        if (self.reviewed_by is None) != (self.reviewed_on is None):
            raise ValueError("a review needs the reviewer and the review date")
        return self


class MaturityScale(Reviewable):
    """The maturity levels a person may give a measure, and what each category requires
    (status-report-exchange spec)."""

    category_axis: Text
    levels: list[MaturityLevel] = Field(min_length=2)  # lowest first
    required_by_category: dict[str, Text]
    compliance_target: Annotated[int, Field(ge=1, le=100)]

    @model_validator(mode="after")
    def ordered(self) -> Self:
        points = {level.key: level.points for level in self.levels}
        values = [level.points for level in self.levels]
        if len(points) != len(self.levels) or values != sorted(set(values)):
            raise ValueError("maturity levels are distinct and go from fewest points to most")
        if any(points.get(key, 0) == 0 for key in self.required_by_category.values()):
            raise ValueError("a category requires a declared maturity level worth points")
        return self


class IncidentExchange(Reviewable):
    """The classes and impact levels of a guide's yearly incident file, verbatim
    (status-report-exchange spec)."""

    platform: Text  # where the organization imports the file
    classification_guide: Text  # the guide that defines the classes and impacts
    classes: list[Text] = Field(min_length=1)
    impacts: list[Text] = Field(min_length=1)
    refused_names: list[Text] = Field(default_factory=list)

    @model_validator(mode="after")
    def distinct(self) -> Self:
        if any(len(set(v)) != len(v) for v in (self.classes, self.impacts)):
            raise ValueError("incident classes and impacts are listed once")
        return self


class PackContext(Content):
    # `reference`: identifiers of a licensed standard with Grulla's own guides, no official text.
    content_state: Literal["template", "reference", "partial", "complete"]
    assessment_enabled: Literal[False]
    summary_es: Text
    summary_en: Text
    scope_es: Text
    scope_en: Text
    applicability_es: Text
    applicability_en: Text
    limitations_es: Text
    limitations_en: Text
    preparation_controls: list[Text]
    source_refs: list[Link] = Field(min_length=1)
    verified_on: date
    # Official group headings in the source's order, by requirement-code prefix (rule 10). A list,
    # because JSONB does not keep object key order.
    groups_es: list[GroupHeading] = Field(default_factory=list)
    term_labels: list[TermLabel] = Field(default_factory=list)
    reporting_clocks: list[ReportingClock] = Field(default_factory=list)
    scope_profiles: list[ScopeProfile] = Field(default_factory=list)
    scope_guide: ScopeGuide | None = None
    incident_criteria: list[IncidentCriterion] = Field(default_factory=list)
    maturity_scale: MaturityScale | None = None
    incident_exchange: IncidentExchange | None = None
    incident_situations: list[IncidentSituation] = Field(default_factory=list)

    def stored(self) -> dict[str, Any]:
        """The content as fingerprinted and stored. A pack without the fields that came later
        keeps the content it had, so it stays importable under the same version."""
        later = {"maturity_scale", "incident_exchange"}
        absent = {name for name in later if getattr(self, name) is None}
        if not self.incident_situations:
            absent.add("incident_situations")
        content = self.model_dump(mode="json", exclude=absent)
        for clock in content["reporting_clocks"]:
            if not clock["unless"]:
                del clock["unless"]
        return content


class PackMetadata(Content):
    id: Text
    name: Text
    version: Text
    jurisdiction: Text
    source: Link
    license_notes: Text
    status: Literal["draft"]
    attributes: PackContext


class RequirementContent(Content):
    id: Text
    title_es: Text
    title_en: Text | None = None
    applies_to: list[Text] = Field(default_factory=list)
    source: Link
    attributes: RequirementContext


class ControlContent(Content):
    id: Text
    title_es: Text
    title_en: Text
    description_es: Text
    description_en: Text
    manual: bool
    prowler_checks: list[Text]
    atesta_checks: list[Text]
    remediation_refs: list[Link] = Field(min_length=1)


class MappingContent(Content):
    """A candidate until the owner signs it in session: the reviewer's name and the date, both or
    neither (control-model-schema spec, #210). The database keeps the name; git keeps the date."""

    requirement_id: Text
    control_id: Text
    rationale: Text
    source: Link
    reviewed_by: Text | None = None
    reviewed_on: date | None = None

    @model_validator(mode="after")
    def signed_in_full(self) -> Self:
        if (self.reviewed_by is None) != (self.reviewed_on is None):
            raise ValueError("a signed mapping names its reviewer and the review date")
        return self


class Requirements(Content):
    requirements: list[RequirementContent]


class Mappings(Content):
    mappings: list[MappingContent]


# The Member States as the Publications Office names them (ISO 3166-1 alpha-3).
EU_MEMBER_STATES = frozenset(
    {
        "AUT",
        "BEL",
        "BGR",
        "CYP",
        "CZE",
        "DEU",
        "DNK",
        "ESP",
        "EST",
        "FIN",
        "FRA",
        "GRC",
        "HRV",
        "HUN",
        "IRL",
        "ITA",
        "LTU",
        "LUX",
        "LVA",
        "MLT",
        "NLD",
        "POL",
        "PRT",
        "ROU",
        "SVK",
        "SVN",
        "SWE",
    }
)


class NationalMeasure(Content):
    """A national measure a Member State notified for the act, as the Publications Office lists
    it. The title is official text in the national language; `declaration` is the published code,
    kept verbatim and never interpreted."""

    celex: Text
    title: Text
    act_type: Text | None = None
    reference: Text | None = None
    date: datetime.date
    notified_on: datetime.date
    url: Link
    declaration: Text | None = None


class MemberStateStatus(Content):
    country: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
    status: Literal["notified", "none_notified"]
    measures: list[NationalMeasure]

    @model_validator(mode="after")
    def measures_match_status(self) -> Self:
        if (self.status == "notified") != bool(self.measures):
            raise ValueError("a notified status lists its measures, and only a notified one")
        return self


class NationalReference(Content):
    """A national text that cites the act, with one paragraph quoted from its official
    publication (rule 10)."""

    id: Text
    title: Text
    url: Link
    section: Text
    quote_es: Text


class Authority(Content):
    """A competent authority or CSIRT, only as an official source names it."""

    name: Text
    role: Text
    source: Link


class NationalContext(Content):
    """What official national sources say about the act, checked on a date. The summary is
    Grulla's own words; references quote the official text."""

    country: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
    checked_on: date
    sources: list[Link] = Field(min_length=1)
    summary_es: Text
    summary_en: Text
    references: list[NationalReference] = Field(default_factory=list)
    authorities: list[Authority] = Field(default_factory=list)


class Transposition(Content):
    """National measures notified for a directive, for exactly the 27 Member States, from one
    pull of the Publications Office (transposition spec, issue 437). Context, never requirements; a
    candidate until the owner signs it: the reviewer's name and the date, both or neither."""

    act: Annotated[str, StringConstraints(pattern=r"^[0-9]{5}[A-Z][0-9]{4}$")]
    source: Link
    listing: Link
    relation: Text
    pulled_on: date
    member_states: list[MemberStateStatus]
    national_context: list[NationalContext] = Field(default_factory=list)
    reviewed_by: Text | None = None
    reviewed_on: date | None = None

    @model_validator(mode="after")
    def complete_and_signed_in_full(self) -> Self:
        countries = [s.country for s in self.member_states]
        if len(countries) != len(EU_MEMBER_STATES) or set(countries) != EU_MEMBER_STATES:
            raise ValueError("a transposition record lists each of the 27 Member States once")
        if any(m.notified_on > self.pulled_on for s in self.member_states for m in s.measures):
            raise ValueError("a measure cannot be notified after the pull")
        contexts = [c.country for c in self.national_context]
        if len(contexts) != len(set(contexts)) or set(contexts) - EU_MEMBER_STATES:
            raise ValueError("one national context per Member State")
        if (self.reviewed_by is None) != (self.reviewed_on is None):
            raise ValueError("a signed record names its reviewer and the review date")
        return self


class CrosswalkRow(Content):
    """How one requirement relates to the references of another pack, as the cited guide says."""

    requirement: Text
    level: Literal["analogous", "partial", "none"]
    main: list[Text] = Field(default_factory=list)
    supporting: list[Text] = Field(default_factory=list)
    refs: list[PageReference] = Field(min_length=1, max_length=8)
    note_es: Text | None = None
    note_en: Text | None = None

    @model_validator(mode="after")
    def consistent(self) -> Self:
        related = self.main + self.supporting
        if len(related) != len(set(related)):
            raise ValueError("a crosswalk row names each reference once")
        if self.level != "none" and not self.main:
            raise ValueError("a related requirement names at least one main reference")
        if (self.note_es is None) != (self.note_en is None):
            raise ValueError("a crosswalk note comes in ES and EN")
        return self


class Crosswalk(Content):
    """A published relation between this pack's requirements and another pack's references
    (framework-crosswalk spec, issue 553). Context only: it never assesses or scores. The guide
    is cited, never copied. A candidate until the owner signs it."""

    framework: Text
    guide: Text
    edition: Annotated[str, StringConstraints(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]
    source: Link
    source_sha256: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
    limits_es: Text
    limits_en: Text
    reviewed_by: Text | None
    reviewed_on: date | None = None
    rows: list[CrosswalkRow] = Field(min_length=1)

    @model_validator(mode="after")
    def signed_in_full(self) -> Self:
        if (self.reviewed_by is None) != (self.reviewed_on is None):
            raise ValueError("a signed crosswalk names its reviewer and the review date")
        return self


class OptionItem(Content):
    """A code of a closed list. Countries and currencies have no name here: they are ISO codes."""

    code: Text
    es: Text | None = None
    en: Text | None = None


class FormSource(Content):
    title: Text
    url: Link
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class BroughtRow(Content):
    """A row made from a recorded supplier or contract: `values` copies its fields, `links` points
    to the row made from the same record, or to the only row of that table."""

    table: Text
    values: dict[str, Literal["name", "starts_on", "expires_on"]] = Field(default_factory=dict)
    links: dict[str, Text] = Field(default_factory=dict)
    fixed: dict[str, Text] = Field(default_factory=dict)


class BringIn(Content):
    supplier: list[BroughtRow]
    contract: list[BroughtRow]


class FormTitle(BaseModel):
    """What a framework's page says of its form: that there is one, and its name."""

    title_es: str
    title_en: str


class OfficialForm(Content):
    """Tables an organization fills in and exports in the authority's format (official-forms
    spec). The definition is content; atesta_core.forms gives it its meaning."""

    id: Text
    title_es: Text
    title_en: Text
    sources: list[FormSource] = Field(min_length=1)
    package: Package
    bring_in: BringIn
    options: dict[str, list[OptionItem]]
    tables: list[Table] = Field(min_length=1)

    @model_validator(mode="after")
    def coherent(self) -> Self:
        tables = {t.code: t for t in self.tables}
        if len(tables) != len(self.tables):
            raise ValueError("duplicate form table")
        columns = {(t.code, c.code): c for t in self.tables for c in t.columns}
        if len(columns) != sum(len(t.columns) for t in self.tables):
            raise ValueError("duplicate form column")
        for (table, _), column in columns.items():
            self._check_column(columns, table, column)
        for t in self.tables:
            for listing in t.listed_in:
                for mine, theirs in listing.columns.items():
                    if (t.code, mine) not in columns or (listing.table, theirs) not in columns:
                        raise ValueError("a listing names an unknown column")
        if any(len({o.code for o in items}) != len(items) for items in self.options.values()):
            raise ValueError("duplicate option")
        p = self.package
        for code in (p.entity_code, p.entity_country):
            named_by = columns.get((p.entity_table, code))
            if named_by is None or not named_by.essential:
                raise ValueError("the reporting entity's code and country are essential columns")
        if not (tables[p.entity_table].single and tables[p.entity_table].at_least_one):
            raise ValueError("the reporting entity is exactly one row")
        for made in (*self.bring_in.supplier, *self.bring_in.contract):
            named = {(made.table, c) for c in (*made.values, *made.links, *made.fixed)}
            links = {columns.get((made.table, c)) for c in made.links}
            if made.table not in tables or not named <= set(columns):
                raise ValueError("a brought-in row names an unknown column")
            if any(c is None or c.type != "reference" for c in links):
                raise ValueError("a brought-in link is not a reference")
        return self

    def _check_column(
        self, columns: dict[tuple[str, str], Column], table: str, column: Column
    ) -> None:
        """References end in one step at a stored column, so reading a value always finishes."""
        if (column.type == "choice") != (column.options is not None):
            raise ValueError("a choice column, and only a choice column, names its options")
        if column.options is not None and column.options not in self.options:
            raise ValueError("unknown option list")
        source = table if column.via is None else ""
        if column.via is not None:
            through = columns.get((table, column.via))
            if through is None or through.type != "reference" or through.table is None:
                raise ValueError("a copied column reads through a reference")
            source = through.table
        elif column.type == "reference":
            source = column.table or ""
        else:
            if column.table or column.field:
                raise ValueError("only a reference names a table")
            return
        read = columns.get((source, column.field or ""))
        if read is None or read.type == "reference" or read.via is not None:
            raise ValueError("a reference reads a stored column")


class ReportOption(OptionItem):
    """`written` is the option as the authority's workbook spells it, when it is not `en`."""

    written: Text | None = None


class ReportWorkbook(Content):
    """The authority's own file, which the person downloads there: Grulla does not serve it."""

    authority: Text
    title: Text
    url: Link
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    code_row: int = Field(ge=1)  # the row that holds each field's code
    first_row: int = Field(ge=2)  # and the first one to fill in


class AuthorityReport(Content):
    """One report, filled in stage by stage. `stage_field` is the choice that says which stage it
    is; a report without it has a single stage."""

    id: Text
    about: Literal["incident", "threat"]
    title_es: Text
    title_en: Text
    stages: list[Text] = Field(min_length=1)
    stage_field: Text | None = None
    workbook: ReportWorkbook
    groups: list[Group] = Field(min_length=1)

    @property
    def fields(self) -> list[ReportField]:
        return [f for g in self.groups for f in g.fields]


class ReportTitles(BaseModel):
    """What a framework's page says of its reports: their names."""

    reports: list[FormTitle]


class ReportSet(Content):
    """The reports a framework asks for (incident-reports spec). The definition is content;
    atesta_core.reports gives it its meaning."""

    reports: list[AuthorityReport] = Field(min_length=1)
    options: dict[str, list[ReportOption]]

    @model_validator(mode="after")
    def coherent(self) -> Self:
        if len({r.id for r in self.reports}) != len(self.reports):
            raise ValueError("duplicate report")
        if any(len({o.code for o in items}) != len(items) for items in self.options.values()):
            raise ValueError("duplicate option")
        for report in self.reports:
            self._check_report(report)
        return self

    def _check_report(self, report: AuthorityReport) -> None:
        fields = {f.code: f for f in report.fields}
        if len(fields) != len(report.fields):
            raise ValueError("duplicate report field")
        if len({(f.sheet, f.column) for f in report.fields}) != len(fields):
            raise ValueError("two report fields share a column")
        if (report.stage_field is None) != (len(report.stages) == 1):
            raise ValueError("a report with several stages names the field that tells them apart")
        if report.stage_field is not None:
            stage = fields.get(report.stage_field)
            if stage is None or self._codes(stage) != set(report.stages):
                raise ValueError("the stages are the options of the stage field")
        for field in report.fields:
            if (field.type in ("choice", "choices")) != (field.options in self.options):
                raise ValueError("a choice, and only a choice, names an option list")
            if set(field.required_in) - set(report.stages):
                raise ValueError("unknown stage")
            if (field.note_es is None) != (field.note_en is None):
                raise ValueError("a note is in both languages")
            for condition in field.when:
                other = fields.get(condition.field)
                if other is None or set(condition.values) - self._codes(other):
                    raise ValueError("a condition names an unknown field or option")

    def _codes(self, field: ReportField) -> set[str]:
        return {o.code for o in self.options.get(field.options or "", [])}


class Pack(Content):
    metadata: PackMetadata
    requirements: list[RequirementContent]
    mappings: list[MappingContent]
    coverage: Coverage | None = None
    transposition: Transposition | None = None
    crosswalks: list[Crosswalk] = Field(default_factory=list)
    form: OfficialForm | None = None
    reports: ReportSet | None = None
