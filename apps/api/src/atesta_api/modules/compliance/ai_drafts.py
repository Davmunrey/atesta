"""AI drafts of a policy's section, an answer to a client and the points of an internal audit
(ai-drafts spec, ADR-010).

This file only chooses which records each draft may rest on. The `ai` module asks, limits and
checks. Nothing here is recorded: a person saves what they keep with the form that already exists,
and gives every value and every grade (ADR-005).
"""

import re
import uuid
from collections.abc import Iterable
from dataclasses import replace
from datetime import date
from typing import Annotated, cast

from atesta_core.ai_text import (
    ANOTHER_CLIENT,
    REMOVED,
    Passage,
    grades,
    hide,
    opens_with_a_value,
    rank,
    replace_section,
    restore,
    sections,
    without_names,
)
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from atesta_api.modules.ai.api import MAX_PASSAGE, AiDraft, Ask, draft, require_ai
from atesta_api.modules.billing.api import require_framework
from atesta_api.modules.compliance.audits import _row as audit_row
from atesta_api.modules.compliance.catalog_shape import framework_shapes
from atesta_api.modules.compliance.client_questionnaires import (
    MAX_ANSWER,
    _earlier,
    _question,
    _questionnaire,
    _reading,
    _topics_of,
)
from atesta_api.modules.compliance.client_records import drafted, measures_behind
from atesta_api.modules.compliance.corrective import open_actions
from atesta_api.modules.compliance.detail import framework_detail
from atesta_api.modules.compliance.detail_schema import RequirementDetail
from atesta_api.modules.compliance.measure_records import (
    MeasureRecords,
    applicable_codes,
    read_measures,
)
from atesta_api.modules.compliance.models import PolicyText
from atesta_api.modules.compliance.policies import (
    _controls_of,
    _latest_text,
    _open_policy,
    active_policies,
    latest_approvals,
)
from atesta_api.modules.compliance.scoring import active_frameworks
from atesta_api.modules.compliance.text import collapse
from atesta_api.modules.identity.api import Member, Role, require_role
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import Language

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])

POLICY_SECTIONS = 4  # passages of approved policies in one draft
MEASURES = 4
EARLIER_ANSWERS = 3
_HEADING = re.compile(r"^#{1,2} +", re.MULTILINE)
_TITLE = re.compile(r"# [^\n]*(?:\n+|$)")  # the first line of a policy
_CONTACT = "[[contact]]"  # a gap: what was left out of another text is for a person to write
_LANGUAGES: dict[Language, str] = {"es": "Spanish", "en": "English"}

type Contributor = Annotated[Member, Depends(require_role(Role.MEMBER))]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


def _related(queries: Iterable[str], found: list[Passage], limit: int) -> list[Passage]:
    """What answers any of these, the first query's own first. One long query would ask a passage
    to share too much."""
    best = {p.key: p for query in queries for p in rank(query, found, limit)}
    return list(best.values())[:limit]


# --- the records behind a draft --------------------------------------------------------------


def _approved_sections(
    session: Session, org: uuid.UUID, besides: uuid.UUID | None = None
) -> list[Passage]:
    """The approved text of each policy in force, by sections. A draft or a link has none."""
    approved = latest_approvals(session, org)
    titles = {
        (p.id, a.text_number): p.title
        for p in active_policies(session, org)
        if p.id != besides and (a := approved.get(p.id)) and a.text_number
    }
    if not titles:
        return []
    texts = session.scalars(
        select(PolicyText).where(
            PolicyText.organization_id == org,
            tuple_(PolicyText.policy_id, PolicyText.number).in_(list(titles)),
        )
    )
    return [
        Passage(
            f"policy:{t.policy_id}:{t.number}:{place}",
            f"{titles[t.policy_id, t.number]}: {s.heading}"
            if s.heading
            else titles[t.policy_id, t.number],
            s.text,
        )
        for t in sorted(texts, key=lambda t: titles[t.policy_id, t.number])
        for place, s in enumerate(sections(t.body))
    ]


def _title(detail: RequirementDetail) -> str:
    return " / ".join(dict.fromkeys(t for t in (detail.title_en, detail.title_es) if t))


def _declared(records: MeasureRecords, code: str) -> str:
    """How a person declared the measure, and what they wrote about it. Never who."""
    a = records.assessments.get(code)
    if a is None:
        return "Nobody has assessed this measure yet."
    lines = [f"Declared state: {a.implementation.replace('_', ' ')}."]
    if a.performed_on:
        lines.append(f"Last performed on {a.performed_on.isoformat()}.")
    lines.append(
        "Declared as regularly reviewed."
        if a.regularly_reviewed
        else "Not declared as regularly reviewed."
    )
    lines += [text for text in (a.justification, a.notes) if text]
    return "\n".join(lines)


def _measures_written_about(session: Session, member: Member, keys: Iterable[str]) -> list[Passage]:
    """The measures of those controls about which somebody wrote something."""
    return [
        Passage(
            f"measure:{key}:{code}",
            f"{framework.name} {code}",
            f"{_title(detail)}\n{_declared(framework.records, code)}",
        )
        for key, framework in measures_behind(session, member, set(keys)).items()
        for code, detail in framework.records.measures.items()
        if (a := framework.records.assessments.get(code)) and (a.notes or a.justification)
    ]


# --- a section of a policy ---------------------------------------------------------------------


class PolicyDraftIn(BaseModel):
    text_number: int = Field(ge=1)  # the text the person is looking at
    section: int = Field(ge=0, le=1000)  # its place in that text's `sections`
    wish: str = Field(default="", max_length=2000)  # what the section must say

    _tidy = field_validator("wish")(collapse)


class PolicyDraft(AiDraft):
    body: str  # the whole policy with the section replaced, to open in the editor
    left_out: list[str]  # contact details of the section that the draft does not have


@router.post("/policies/{policy_id}/ai-draft")
def draft_policy_section(
    policy_id: uuid.UUID, body: PolicyDraftIn, member: Contributor, session: DbSession
) -> PolicyDraft:
    """Propose one section of a policy. Saving and approving it are a person's, as always."""
    require_ai(session, member)
    org = member.organization_id
    policy = _open_policy(session, org, policy_id)
    latest = _latest_text(session, org, policy_id)
    if latest is None or latest.number != body.text_number:
        raise _error(409, "compliance.policy_text_stale")
    current = sections(latest.body)
    if body.section >= len(current):
        raise _error(404, "compliance.policy_section_not_found")
    section = current[body.section]
    # Contact details go out as numbers and come back in their place.
    hidden, kept = hide(section.text[: MAX_PASSAGE + 1])
    # The draft replaces it whole, so the model reads it whole.
    if max(len(section.text), len(hidden)) > MAX_PASSAGE:
        raise _error(422, "compliance.policy_section_too_long")
    passages = [
        Passage(
            f"policy:{policy.id}:{latest.number}:{body.section}",
            f"{policy.title}: {section.heading or policy.title}",
            hidden,
        )
    ]
    if body.wish:
        passages.append(Passage("person", "What the person wants it to say", body.wish))
    queries = [f"{policy.title} {section.heading}", body.wish]
    written_about = _measures_written_about(session, member, _controls_of(policy))
    passages += _related(queries, written_about, MEASURES)
    others = _approved_sections(session, org, besides=policy.id)
    passages += _related(queries, others, POLICY_SECTIONS)
    written = latest.body
    out = draft(session, member, Ask("policy", policy_id, passages))
    if not out.enough:
        return PolicyDraft(**out.model_dump(), body=written, left_out=[])
    for part in out.parts:
        part.text = restore(part.text, kept).replace(REMOVED, _CONTACT)
    # The heading is ours: the model writes under it, and starts no other section.
    title = _TITLE.match(section.text)
    heading = f"## {section.heading}" if section.heading else title[0].strip() if title else ""
    text = "\n\n".join(t for t in (heading, _HEADING.sub("### ", out.text)) if t)
    return PolicyDraft(
        **out.model_dump(),
        body=replace_section(written, body.section, text),
        left_out=[k for k in kept.values() if k not in text],
    )


# --- an answer to a client -----------------------------------------------------------------------


@router.post("/client-questionnaires/{questionnaire_id}/questions/{question_id}/ai-draft")
def draft_client_answer(
    questionnaire_id: uuid.UUID, question_id: uuid.UUID, member: Contributor, session: DbSession
) -> AiDraft:
    """Propose the text of an answer. Its value stays with the fixed rules and the person."""
    require_ai(session, member)
    org = member.organization_id
    questionnaire = _questionnaire(session, org, questionnaire_id)
    if questionnaire.status != "open":
        raise _error(409, "compliance.client_questionnaire_not_open")
    question = _question(session, org, questionnaire_id, question_id)
    lang = cast(Language, questionnaire.lang)
    reading = _reading(question)
    records = _topics_of(session, member, [reading])
    passages: list[Passage] = []
    if said := drafted((records[t] for t in reading.topics), lang):
        # The measures' own notes stay out: they are written for the organization, not a client.
        passages.append(Passage("records", "What is recorded about this topic", said))
    passages += rank(question.text, _approved_sections(session, org), POLICY_SECTIONS)
    earlier = _earlier(session, org)
    before = [
        Passage(f"answer:{e.id}", "An answer given before", f"{e.text}\n{e.said}")
        for e in earlier
        if e.said and e.id != question.id
    ]
    passages += rank(question.text, before, EARLIER_ANSWERS)
    # Who else asked is no business of this client, nor of the provider.
    others = {e.before.client for e in earlier} - {questionnaire.client}
    passages = [
        replace(p, about=without_names(p.about, others), text=without_names(p.text, others))
        for p in passages
    ]
    return draft(
        session,
        member,
        Ask(
            "client_answer",
            question.id,
            passages,
            language=_LANGUAGES[lang],
            question=question.text,
            refuses=_not_for_a_client,
            max_length=MAX_ANSWER,
        ),
    )


def _not_for_a_client(text: str) -> bool:
    return opens_with_a_value(text) or grades(text) or ANOTHER_CLIENT in text or REMOVED in text


# --- the points of an internal audit --------------------------------------------------------------


class AuditPointsIn(BaseModel):
    framework_key: str = Field(max_length=100)
    requirement_code: str = Field(max_length=100)


@router.post("/internal-audits/{audit_id}/ai-points")
def draft_audit_points(
    audit_id: uuid.UUID, body: AuditPointsIn, member: Contributor, session: DbSession
) -> AiDraft:
    """Propose what to look at in one measure. Findings and their kind are a person's."""
    require_ai(session, member)
    org = member.organization_id
    row = audit_row(session, org, audit_id)
    if row.report is not None:
        raise _error(409, "compliance.audit_concluded")
    if row.plan.cancelled_reason:
        raise _error(409, "compliance.audit_cancelled")
    named = [f for f in active_frameworks(session) if f.key == body.framework_key]
    if not named or body.framework_key not in row.plan.frameworks:
        raise _error(404, "compliance.not_found")
    require_framework(session, org, body.framework_key)
    shape = framework_shapes(session, named)
    if not shape or body.requirement_code not in applicable_codes(session, org, shape[0]):
        raise _error(404, "compliance.not_found")
    detail = framework_detail(body.framework_key, member, session)
    records = read_measures(session, org, detail, {body.requirement_code})
    passages = _audited(session, org, detail.name, body, records, local_today())
    return draft(
        session,
        member,
        Ask("audit", audit_id, passages, kinds=("check", "weak"), refuses=grades, max_length=4000),
    )


# What the owner read before turning it on: no result of a scan and no words of a reviewer.
def _audited(
    session: Session,
    org: uuid.UUID,
    framework: str,
    asked: AuditPointsIn,
    records: MeasureRecords,
    today: date,
) -> list[Passage]:
    code = asked.requirement_code
    measure = records.measures[code]
    about, key = f"{framework} {code}", f"{asked.framework_key}:{code}"
    context = measure.guidance
    official = (
        context and (context.official_text_en or context.guidance_en or context.official_text_es)
    ) or ""
    passages = [
        Passage(f"catalog:{key}", about, f"{_title(measure)}\n{official}".strip()),
        Passage(
            f"measure:{key}",
            f"{about}: what is declared",
            f"Today is {today.isoformat()}.\n{_declared(records, code)}",
        ),
        Passage(f"evidence:{key}", f"{about}: evidence", _evidence(records, code)),
    ]
    for control in measure.controls:
        lines = [control.description_en]
        if review := control.review:
            said = "found it right" if review.status == "pass" else "found it wrong"
            state = "expired on" if review.expired else "is valid until"
            lines.append(f"A person {said}. That review {state} {review.valid_until.isoformat()}.")
        elif control.manual:
            lines.append("No person has reviewed it.")
        passages.append(Passage(f"control:{control.key}", control.title_en, "\n".join(lines)))
    actions = [
        f"{action.title} (due {state.due_on.isoformat() if state.due_on else 'without a date'})"
        for action, state in open_actions(session, org)
        if (action.framework_key, action.requirement_code) == (asked.framework_key, code)
    ]
    if actions:
        passages.append(
            Passage(f"actions:{key}", f"{about}: open corrective actions", "\n".join(actions))
        )
    queries = [
        t
        for c in measure.controls
        for t in (measure.title_en, measure.title_es, c.title_en, c.title_es)
        if t
    ]
    return passages + _related(queries, _approved_sections(session, org), POLICY_SECTIONS)


def _evidence(records: MeasureRecords, code: str) -> str:
    """How much there is, how old, and whether it can be opened. Never its title or content."""
    pieces = records.pieces(code)
    if not pieces:
        return "There is no evidence of this measure."
    dates = sorted(p.collected_at.date().isoformat() for p in pieces)
    opens = sum(p.opens for p in pieces)
    return (
        f"Pieces of evidence: {len(pieces)}. The oldest is from {dates[0]} and the newest from"
        f" {dates[-1]}. With something to open (a link, a file or a scan): {opens}. Only a written"
        f" statement: {len(pieces) - opens}."
    )
