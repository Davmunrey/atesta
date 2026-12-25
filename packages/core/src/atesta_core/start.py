"""Which frameworks a new organization's answers propose (guided-start spec, #631).

A proposal is a pointer with its reason, never a statement that a law applies (ADR-005). The
questions and rules are catalog content: nothing here names a framework (rule 9).
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

UNKNOWN = "unknown"  # "No lo sé": proposes nothing, and stays listed as something to find out


@dataclass(frozen=True, slots=True)
class Rule:
    question: str
    option: str
    framework: str


@dataclass(frozen=True, slots=True)
class Proposal:
    framework: str
    rules: tuple[Rule, ...]


def propose(rules: Iterable[Rule], answers: Mapping[str, Iterable[str]]) -> list[Proposal]:
    """One proposal per framework, in the order of the rules, with every rule that gave it."""
    found: dict[str, list[Rule]] = {}
    for rule in rules:
        if rule.option in set(answers.get(rule.question, ())):
            found.setdefault(rule.framework, []).append(rule)
    return [Proposal(framework, tuple(why)) for framework, why in found.items()]


def to_find_out(answers: Mapping[str, Iterable[str]]) -> list[str]:
    return [question for question, options in answers.items() if UNKNOWN in options]
