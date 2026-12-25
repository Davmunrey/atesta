"""Everyday words for official ones (console-shell spec, issue 623)."""

import pytest
from atesta_core.search_terms import EQUIVALENTS, alternatives, plain


@pytest.mark.parametrize("typed", ["MFA", "doble factor", "Two-factor", "2FA"])
def test_everyday_words_lead_to_the_official_ones(typed: str) -> None:
    assert ["autenticacion"] in alternatives(typed)


def test_the_rest_of_the_query_still_counts() -> None:
    assert ["autenticacion", "externos"] in alternatives("mfa externos")


def test_only_whole_words_are_replaced() -> None:
    assert alternatives("nubes") == []
    assert alternatives("medida") == []


def test_the_list_is_written_as_it_is_compared() -> None:
    for typed, official in EQUIVALENTS:
        assert typed and official
        assert all(term == plain(term) for term in (*typed, *official))
