"""What later readings say of the accounts a review decided to remove (issue 858), on PostgreSQL."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from atesta_api.modules.compliance.access_removals import RemovalOutcome
from atesta_api.modules.compliance.removal_checks import RemovalCheck, RemovalFate, fate
from atesta_api.platform.clock import local_today
from atesta_core.accounts import Account
from sqlalchemy import Engine, text

from .test_account_reading import ANA, EVA, LUIS, Systems
from .test_account_reading import systems as systems
from .test_routines import _statements

NOW = datetime.now(UTC)
TWIN = Account("9", "Eva Sol", "eva2@fixture.example", True)
NAMELESS = Account("77", "", "", True)


class Review:
    """A closed review of one system that decided to remove every account it read."""

    def __init__(
        self, systems: Systems, *accounts: Account, before: tuple[Account, ...] = ()
    ) -> None:
        self.systems, self.connection = systems, systems.connect()
        if before:
            self.read(-3, *before)
        self.read(-2, *accounts)
        path = f"/account-systems/{self.connection}/access-review"
        review = systems.post(path, "owner", 201, title="Q4")
        self.path = f"/access-reviews/{review['id']}"
        self.ids = {e["account"]: e["id"] for e in review["entries"]}
        for entry in review["entries"]:
            said = {"entry_id": entry["id"], "decision": "revoke"}
            systems.post(self.path + "/decisions", expect=201, **said)
        systems.post(self.path + "/close", "owner")

    def read(self, days: int, *accounts: Account, reason: str | None = None) -> None:
        self.systems.read(self.connection, *accounts, reason=reason, at=NOW + timedelta(days=days))

    def record(self, account: str, outcome: RemovalOutcome = "removed", ago: int = 0) -> Any:
        return self.systems.post(
            self.path + "/removals",
            expect=201,
            entry_ids=[self.ids[account]],
            outcome=outcome,
            done_on=(local_today() - timedelta(days=ago)).isoformat(),
            note="Checked in the console.",
        )

    def now(self) -> dict[str, tuple[str | None, RemovalFate]]:
        """Each account's state and fate; the list always counts what the review does."""
        review = self.systems.get(self.path)
        [listed] = self.systems.get("/access-reviews")
        assert listed == {k: v for k, v in review.items() if k != "entries"}
        assert review["revoke"] == sum(
            review[k] for k in ("removed", "kept_after_all", "removals_pending")
        )
        return {
            e["account"]: (e["check"] and e["check"]["state"], e["fate"]) for e in review["entries"]
        }

    def asked(self) -> bool:
        return "access_removal" in {d["kind"] for d in self.systems.get("/routines/due")}


def test_an_account_that_is_no_longer_listed_needs_no_record(systems: Systems) -> None:
    review = Review(systems, ANA, LUIS)
    assert review.now() == {ANA.email: (None, "pending"), LUIS.email: (None, "pending")}
    review.read(1, ANA)
    assert review.now() == {ANA.email: ("listed", "pending"), LUIS.email: ("gone", "read")}
    assert review.asked()
    review.read(2, EVA)
    assert {f for _, f in review.now().values()} == {"read"}
    assert not review.asked()
    counts = systems.get(review.path)
    assert (counts["removed"], counts["removals_read"], counts["removals_pending"]) == (2, 2, 0)


@pytest.mark.parametrize("key", [LUIS.id, "57"])
def test_an_account_that_is_back_is_not_a_removal(systems: Systems, key: str) -> None:
    """A vendor that fails once looks like a removal, until the next reading lists it again."""
    review = Review(systems, ANA, LUIS)
    review.record(LUIS.email)
    review.read(1, ANA)
    assert review.now()[LUIS.email] == ("gone", "read")
    review.read(2, ANA, replace(LUIS, id=key))
    assert review.now()[LUIS.email] == ("listed", "contradicted")
    luis = next(e for e in systems.get(review.path)["entries"] if e["account"] == LUIS.email)
    assert datetime.fromisoformat(luis["check"]["gone_at"]) == NOW + timedelta(days=1)
    review.record(LUIS.email, "kept")
    assert review.now()[LUIS.email] == ("listed", "kept")


def test_the_name_somebody_shows_is_not_taken_for_an_email(systems: Systems) -> None:
    shown = replace(EVA, name=ANA.email)
    review = Review(systems, ANA, shown)
    review.read(1, replace(ANA, email="ana.gil@fixture.example"))
    assert review.now() == {ANA.email: (None, "pending"), EVA.email: ("gone", "read")}


def test_a_list_not_read_whole_proves_nothing(systems: Systems) -> None:
    review = Review(systems, ANA, LUIS)
    review.read(1, reason="transient")
    review.read(2)  # the vendor answered an empty list
    assert review.now() == {ANA.email: (None, "pending"), LUIS.email: (None, "pending")}


def test_an_account_recorded_as_removed_and_still_listed_is_asked_about_again(
    systems: Systems, superuser: Engine
) -> None:
    review = Review(systems, LUIS)
    review.record(LUIS.email)
    assert review.now() == {LUIS.email: (None, "recorded")}
    assert not review.asked()
    review.read(1, LUIS)
    assert review.now() == {LUIS.email: ("listed", "contradicted")}
    assert review.asked()
    said = _statements(superuser, systems.org, "ctl.access_review")
    review.record(LUIS.email, ago=1)  # a record the reading already denies is no evidence
    assert _statements(superuser, systems.org, "ctl.access_review") == said
    review.read(2, ANA)
    assert review.now() == {LUIS.email: ("gone", "read")}
    assert not review.asked()


def test_keeping_it_after_all_settles_it_whatever_the_reading_says(systems: Systems) -> None:
    review = Review(systems, LUIS)
    review.record(LUIS.email, "kept")
    review.read(1, LUIS)
    assert review.now() == {LUIS.email: ("listed", "kept")}
    assert not review.asked()


def test_disabled_or_without_its_roles_is_neither_proof_nor_a_contradiction(
    systems: Systems,
) -> None:
    review = Review(systems, ANA, LUIS)
    review.read(1, replace(ANA, roles=()), replace(LUIS, enabled=False))
    assert review.now() == {
        ANA.email: ("no_roles", "pending"),
        LUIS.email: ("disabled", "pending"),
    }
    review.record(ANA.email)
    review.record(LUIS.email)
    assert {f for _, f in review.now().values()} == {"recorded"}
    review.read(2, ANA, LUIS)  # the role and the access are back
    assert {f for _, f in review.now().values()} == {"contradicted"}


def test_an_account_that_cannot_be_told_from_another_says_nothing(systems: Systems) -> None:
    named = replace(EVA, email="")
    review = Review(systems, ANA, named, NAMELESS, replace(TWIN, email="", id="8"))
    review.read(1, ANA)  # both people called Eva Sol left
    assert review.now() == {
        ANA.email: ("listed", "pending"),
        "Eva Sol": (None, "pending"),
        "77": ("gone", "read"),
    }


def test_the_evidence_says_how_many_the_reading_confirms(
    systems: Systems, superuser: Engine
) -> None:
    review = Review(systems, ANA, LUIS)
    review.read(1, ANA)
    review.record(ANA.email, "kept")
    statement = _statements(superuser, systems.org, "ctl.access_review")[-1]
    assert "removed: 1, of which 1 no longer appear in the accounts" in statement
    assert LUIS.email not in statement


def test_a_review_whose_accounts_were_typed_is_never_checked(systems: Systems) -> None:
    m365 = systems.connect()
    systems.read(m365, ANA, LUIS, at=NOW - timedelta(days=2))
    typed = systems.post(
        "/access-reviews",
        "owner",
        201,
        title="By hand",
        system="Microsoft 365",
        accounts=[{"account": LUIS.email}],
    )
    path = f"/access-reviews/{typed['id']}"
    [entry] = typed["entries"]
    systems.post(path + "/decisions", expect=201, entry_id=entry["id"], decision="revoke")
    systems.post(path + "/close", "owner")
    systems.read(m365, ANA, at=NOW + timedelta(days=1))
    assert systems.get(path)["entries"][0]["check"] is None


@pytest.mark.parametrize(
    ("days", "expected"), [(-1, "recorded"), (0, "recorded"), (1, "contradicted")]
)
def test_only_a_reading_from_a_later_day_contradicts_a_record(days: int, expected: str) -> None:
    noon = datetime(2026, 12, 10, 12, tzinfo=UTC)
    read = RemovalCheck(state="listed", read_at=noon + timedelta(days=days))
    assert fate("removed", noon.date(), read) == expected


def test_a_changed_role_is_not_a_lost_one(systems: Systems) -> None:
    review = Review(systems, ANA)
    review.record(ANA.email)
    review.read(1, replace(ANA, roles=("Global Administrator",)))
    assert review.now() == {ANA.email: ("listed", "contradicted")}


def test_a_system_that_never_says_who_is_active_still_contradicts(systems: Systems) -> None:
    silent = replace(LUIS, enabled=None)
    review = Review(systems, silent)
    review.record(LUIS.email)
    review.read(1, silent)
    assert review.now() == {LUIS.email: ("listed", "contradicted")}


def test_correcting_the_last_contradicted_record_leaves_the_evidence(
    systems: Systems, superuser: Engine
) -> None:
    review = Review(systems, LUIS)
    review.record(LUIS.email, ago=3)
    before = _statements(superuser, systems.org, "ctl.access_review")
    review.read(1, LUIS)
    review.record(LUIS.email, "kept")
    after = _statements(superuser, systems.org, "ctl.access_review")
    assert len(after) == len(before) + 1


def test_a_disconnected_system_promises_no_other_reading(
    systems: Systems, superuser: Engine
) -> None:
    review = Review(systems, LUIS)
    assert systems.get(review.path)["from_reading"] is True
    with superuser.begin() as conn:
        conn.execute(
            text("UPDATE connections SET status = 'disconnected' WHERE id = :c"),
            {"c": review.connection},
        )
    assert systems.get(review.path)["from_reading"] is False
    assert systems.get("/access-reviews")[0]["from_reading"] is False


def test_an_older_account_of_the_same_person_does_not_hide_this_one(systems: Systems) -> None:
    again = replace(LUIS, id="57")
    review = Review(systems, ANA, again, before=(ANA, LUIS))
    review.read(1, ANA)
    assert review.now()[LUIS.email] == ("gone", "read")


def test_a_record_of_an_account_already_gone_writes_the_evidence(
    systems: Systems, superuser: Engine
) -> None:
    review = Review(systems, ANA, LUIS)
    review.record(ANA.email)
    before = _statements(superuser, systems.org, "ctl.access_review")
    review.read(1, EVA)
    review.record(LUIS.email)
    after = _statements(superuser, systems.org, "ctl.access_review")
    assert len(after) == len(before) + 1
    assert "removed: 2, of which 2 no longer appear" in after[-1]
