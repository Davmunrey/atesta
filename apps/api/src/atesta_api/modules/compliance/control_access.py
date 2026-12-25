"""Visibility of common controls reached from the published or local preview catalog."""

from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.models import Control, Framework, Mapping, Requirement
from atesta_api.modules.compliance.scoring import active_frameworks


def visible_controls(session: Session, keys: Collection[str]) -> set[str]:
    """Which of these controls a framework that a customer may see reaches, in one pass."""
    current = set(
        session.scalars(
            select(Control.key).where(Control.key.in_(keys), Control.retired_at.is_(None))
        )
    )
    if not current:
        return set()
    visible = [f.key for f in active_frameworks(session)]
    mapped = session.scalars(
        select(Mapping.control_key)
        .distinct()
        .join(
            Requirement,
            (Requirement.framework_key == Mapping.framework_key)
            & (Requirement.code == Mapping.requirement_code),
        )
        .where(
            Mapping.control_key.in_(current),
            Mapping.framework_key.in_(visible),
            Mapping.retired_at.is_(None),
            Requirement.retired_at.is_(None),
        )
    )
    found = set(mapped)
    if found == current:
        return found
    prepared = session.scalars(
        select(Framework.attributes["preparation_controls"]).where(
            Framework.key.in_(visible), Framework.attributes.has_key("preparation_controls")
        )
    )
    return found | {key for listed in prepared for key in listed if key in current}


def control_is_visible(session: Session, key: str) -> bool:
    return key in visible_controls(session, [key])


def control_titles(session: Session, keys: set[str]) -> dict[str, tuple[str, str]]:
    """Spanish and English title of each control, for lists that name one."""
    rows = session.execute(
        select(Control.key, Control.title_es, Control.title_en).where(Control.key.in_(keys))
    )
    return {key: (es, en) for key, es, en in rows}
