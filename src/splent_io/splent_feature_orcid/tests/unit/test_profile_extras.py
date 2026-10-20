"""What an account created through ORCID keeps of ORCID's claims beyond
the name: only what the product's profile has a column for, asked of
profile itself rather than of another feature's model."""

from types import SimpleNamespace

import pytest

from splent_io.splent_feature_orcid import services as orcid_services
from splent_io.splent_feature_orcid.services import profile_extras

BASE_COLUMNS = {"id", "user_id", "name", "surname"}


def _profile_table(**lengths):
    """A stand-in for UserProfile with columns of these lengths."""
    columns = {
        name: SimpleNamespace(type=SimpleNamespace(length=length))
        for name, length in lengths.items()
    }
    return SimpleNamespace(__table__=SimpleNamespace(columns=columns))


@pytest.fixture
def affiliation_column(monkeypatch):
    monkeypatch.setattr(
        orcid_services, "profile_columns", lambda: BASE_COLUMNS | {"affiliation"}
    )
    monkeypatch.setattr(orcid_services, "UserProfile", _profile_table(affiliation=40))


def test_nothing_is_kept_when_the_profile_has_no_column_for_it(monkeypatch):
    monkeypatch.setattr(orcid_services, "profile_columns", lambda: BASE_COLUMNS)

    assert profile_extras({"affiliation": "Analytical Engine Co."}) == {}


def test_the_affiliation_is_kept_when_the_profile_has_the_column(
    affiliation_column,
):
    extras = profile_extras({"affiliation": "  Analytical Engine Co. "})

    assert extras == {"affiliation": "Analytical Engine Co."}


@pytest.mark.parametrize("claim", [None, "", "   ", ["a list"], {"name": "x"}])
def test_a_missing_or_unreadable_claim_is_stored_as_no_value(affiliation_column, claim):
    assert profile_extras({"affiliation": claim}) == {"affiliation": None}


def test_a_claim_longer_than_the_column_is_cut_to_fit(affiliation_column):
    extras = profile_extras({"affiliation": "x" * 50})

    assert extras == {"affiliation": "x" * 40}
