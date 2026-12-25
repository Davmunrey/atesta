"""The checks of a connector definition over what the vendor answered (connector-definitions spec).

Pure: rows in, observations out. The rule that matters (ADR-005): what the vendor did not say is
never a pass. A field that is absent, null or of another type makes its check unanswered, unless
the definition states what absence means because the vendor documents it.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from atesta_core.connectors.definition import Check, Condition, Definition, ReadOnly
from atesta_core.connectors.readonly import Report, Verdict


class UnansweredError(ValueError):
    """The vendor's answer does not hold what the check needs: not evaluated, never a pass."""


@dataclass(frozen=True, slots=True)
class Observation:
    check_id: str
    status: str  # pass or fail
    severity: str
    resource_type: str
    resource_id: str
    resource_name: str


def read_field(row: object, path: str) -> Any:
    """The value at a dotted path, or None. A key that itself holds dots is not supported.

    `*` is every item of a list, or every value of an object whose keys are the vendor's own ids:
    the answer is then the list of what each one holds.
    """
    parts = path.split(".")
    for index, part in enumerate(parts):
        if part == "*":
            if isinstance(row, dict):
                row = list(row.values())
            if not isinstance(row, list):
                return None
            rest = ".".join(parts[index + 1 :])
            return [read_field(item, rest) if rest else item for item in row]
        if isinstance(row, dict):
            row = row.get(part)
        elif isinstance(row, list) and part.isdigit() and int(part) < len(row):
            row = row[int(part)]
        else:
            return None
    return row


def _moment(value: object) -> datetime:
    """An ISO 8601 text, or seconds or milliseconds since 1970."""
    try:
        if isinstance(value, str) and not value.isdigit():
            moment = datetime.fromisoformat(value)
            return moment if moment.tzinfo else moment.replace(tzinfo=UTC)
        if isinstance(value, bool) or not isinstance(value, int | float | str):
            raise UnansweredError("not a date")
        seconds = float(value)
        return datetime.fromtimestamp(seconds / 1000 if seconds > 1e11 else seconds, UTC)
    except (ValueError, OverflowError, OSError):
        raise UnansweredError("not a date") from None


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise UnansweredError("not a number")
    return value


def holds(condition: Condition, row: object, now: datetime) -> bool:
    value = read_field(row, condition.field)
    if condition.operator == "present":
        return (value not in (None, "", [], {})) is condition.value
    if value is None:
        if not condition.has_default:
            raise UnansweredError(f"the answer has no {condition.field}")
        if isinstance(condition.default, bool) and condition.operator.endswith("_days"):
            return condition.default  # "never signed in" is not a date, but it has a meaning
        value = condition.default
    wanted = condition.value
    match condition.operator:
        case "is":
            # 1 == True in Python: a vendor's 1 must not pass for a documented true.
            if type(value) is not type(wanted):
                raise UnansweredError(f"{condition.field} is of another type")
            return bool(value == wanted)
        case "in":
            return bool(value in wanted)
        case "not_in":
            return bool(value not in wanted)
        case "contains":
            if not isinstance(value, list):
                raise UnansweredError(f"{condition.field} is not a list")
            return wanted in value
        case "contains_any":
            if not isinstance(value, list):
                raise UnansweredError(f"{condition.field} is not a list")
            return any(item in value for item in wanted)
        case "at_least":
            return bool(_number(value) >= wanted)
        case "at_most":
            return bool(_number(value) <= wanted)
        case "older_than_days":
            return _moment(value) < now - timedelta(days=wanted)
        case _:
            return _moment(value) >= now - timedelta(days=wanted)


def _all(conditions: Sequence[Condition], row: object, now: datetime) -> bool:
    # Every condition is read, so a missing field is noticed even after a false one.
    return all([holds(condition, row, now) for condition in conditions])


def _label(row: object, path: str, fallback: str) -> str:
    value = read_field(row, path) if path else None
    if isinstance(value, bool) or not isinstance(value, str | int):
        return fallback
    # PostgreSQL text holds no NUL and no half of a pair, and one name must not fill a page.
    clean = str(value).encode(errors="replace").decode().replace("\x00", "")
    return clean[:300] or fallback


def evaluate(
    check: Check, rows: Sequence[object], account: str, now: datetime
) -> list[Observation]:
    """What `check` finds. Empty when there was nothing to look at: not evaluated.

    `rows` is the whole list; a caller that could not read all of it must not call.
    """

    def on(row: object, passed: bool) -> Observation:
        resource_id = _label(row, check.resource_id, "")
        if not resource_id:
            raise UnansweredError("a row has no id")
        return Observation(
            check.id,
            "pass" if passed else "fail",
            check.severity,
            check.resource_type,
            resource_id,
            _label(row, check.resource_name, resource_id),
        )

    def whole(passed: bool) -> Observation:
        status = "pass" if passed else "fail"
        return Observation(check.id, status, check.severity, check.resource_type, account, account)

    if check.mode == "one":
        if len(rows) != 1:
            raise UnansweredError("the answer is not one object")
        return [whole(_all(check.passes, rows[0], now))]
    chosen = [row for row in rows if _all(check.where, row, now)]
    if check.mode == "each":
        return [on(row, _all(check.passes, row, now)) for row in chosen]
    if check.mode == "none":
        return [on(row, False) for row in chosen] or [whole(True)]
    below = check.maximum is None or len(chosen) <= check.maximum
    return [whole(len(chosen) >= check.minimum and below)]


def granted(read_only: ReadOnly, value: object) -> list[str]:
    """The scopes or the role in the vendor's answer. Raises when it does not say."""
    if isinstance(value, str):
        # No scope holds a space or a comma, and some vendors change from one to the other.
        spaced = read_only.separator in (" ", ",")
        parts = re.split(r"[\s,]+", value) if spaced else [value]
        if read_only.separator and not spaced:
            parts = value.split(read_only.separator)
        found = [part.strip() for part in parts if part.strip()]
    elif isinstance(value, list):
        # One list per place the credential reaches, such as each site: all of them count.
        found = [i for item in value for i in (item if isinstance(item, list) else [item])]
        if not all(isinstance(item, str) for item in found):
            raise UnansweredError("the vendor does not say what the credential may do")
    else:
        raise UnansweredError("the vendor does not say what the credential may do")
    return found


def check_read_only(definition: Definition, value: object) -> Report:
    """The verdict on a credential, failing closed (rule 1).

    A role must be one of the required ones: roles exclude each other. Scopes add up, so all the
    required ones must be there and nothing outside the allowed ones.
    """
    rule = definition.read_only
    if rule.proof == "key_type":
        return Report(Verdict.OK, (), ())
    try:
        found = granted(rule, value)
    except UnansweredError:
        return Report(Verdict.INCOMPLETE, rule.required, ())
    if rule.proof == "role":
        extra = sorted(set(found) - set(rule.required))
        missing = () if found else rule.required
    else:
        extra = sorted(set(found) - set(rule.required) - set(rule.allowed))
        missing = tuple(sorted(set(rule.required) - set(found)))
    verdict = Verdict.OVER_PRIVILEGED if extra else Verdict.INCOMPLETE if missing else Verdict.OK
    return Report(verdict, tuple(missing), tuple(item[:200] for item in extra[:50]))


def limits(definition: Definition) -> list[str]:
    """What a verification of this connector cannot show, as codes the console explains."""
    if definition.scan is not None:
        return list(definition.scan.limits)
    found = []
    if definition.read_only.proof == "key_type":
        found.append("credential_kind_not_readable")
    if definition.pin_request is None:
        found.append("account_not_readable")
    return found
