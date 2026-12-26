"""Visibility of common controls reached from the published or local preview catalog."""

from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.models import Control
from atesta_api.modules.compliance.scoring import control_shown


def visible_controls(session: Session, keys: Collection[str]) -> set[str]:
    """Which of these controls a framework that a customer may see reaches, in one pass."""
    shown = select(Control.key).where(
        Control.key.in_(keys), Control.retired_at.is_(None), control_shown()
    )
    return set(session.scalars(shown))


def control_is_visible(session: Session, key: str) -> bool:
    return key in visible_controls(session, [key])


def control_titles(session: Session, keys: set[str]) -> dict[str, tuple[str, str]]:
    """Spanish and English title of each control, for lists that name one."""
    rows = session.execute(
        select(Control.key, Control.title_es, Control.title_en).where(Control.key.in_(keys))
    )
    return {key: (es, en) for key, es, en in rows}
