"""The decisions of orcid0002, the migration that folds the orcid table
into identities' external_identity.

What it does to real tables is in
integration/test_into_external_identity_migration.py.
"""

import importlib.util
from datetime import datetime
from pathlib import Path

FEATURE = Path(__file__).resolve().parents[2]
MIGRATION = FEATURE / "migrations" / "versions" / "orcid0002_into_external_identity.py"

EARLY = datetime(2023, 1, 1)
LATE = datetime(2025, 1, 1)
ADA_ID = "0000-0002-1825-0097"
LINUS_ID = "0000-0001-5109-3700"


def _load():
    spec = importlib.util.spec_from_file_location("orcid0002_under_test", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_it_follows_the_first_revision():
    m = _load()

    assert m.revision == "orcid0002_into_external_identity"
    assert m.down_revision == "bcc0681b4189"


def test_an_id_without_an_identity_becomes_one():
    m = _load()

    inserts, updates, conflicts = m.plan([(1, ADA_ID, EARLY, 10)], [])

    assert inserts == [
        {
            "user_id": 10,
            "provider": "orcid",
            "provider_id": ADA_ID,
            "provider_username": ADA_ID,
            "created_at": EARLY,
        }
    ]
    assert updates == [] and conflicts == []


def test_an_id_already_an_identity_keeps_it_with_the_earlier_date():
    m = _load()

    inserts, updates, conflicts = m.plan(
        [(1, ADA_ID, EARLY, 10)], [(5, 10, ADA_ID, None, LATE)]
    )

    assert inserts == [] and conflicts == []
    assert updates == [(5, {"provider_username": ADA_ID, "created_at": EARLY})]


def test_an_identity_that_already_says_everything_is_left_alone():
    m = _load()

    _inserts, updates, _conflicts = m.plan(
        [(1, ADA_ID, LATE, 10)], [(5, 10, ADA_ID, ADA_ID, EARLY)]
    )

    assert updates == []


def test_a_row_whose_account_is_gone_is_a_conflict():
    m = _load()

    _inserts, _updates, conflicts = m.plan([(3, ADA_ID, EARLY, None)], [])

    assert conflicts == [f"orcid row 3 ({ADA_ID}) belongs to no account"]


def test_an_id_linked_to_another_account_is_a_conflict():
    m = _load()

    _inserts, _updates, conflicts = m.plan(
        [(3, ADA_ID, EARLY, 10)], [(5, 11, ADA_ID, ADA_ID, EARLY)]
    )

    assert conflicts == [
        f"orcid row 3: {ADA_ID} is user 10's here and user 11's in external_identity"
    ]


def test_an_account_with_another_id_is_a_conflict():
    """One ORCID iD per account (identities' UNIQUE(user_id, provider))."""
    m = _load()

    _inserts, _updates, conflicts = m.plan(
        [(3, ADA_ID, EARLY, 10)], [(5, 10, LINUS_ID, LINUS_ID, EARLY)]
    )

    assert conflicts == [
        f"orcid row 3: user 10 has {ADA_ID} here and {LINUS_ID} in external_identity"
    ]


def test_two_rows_never_add_two_identities_to_one_account():
    m = _load()

    inserts, _updates, conflicts = m.plan(
        [(1, ADA_ID, EARLY, 10), (2, LINUS_ID, EARLY, 10)], []
    )

    assert len(inserts) == 1
    assert len(conflicts) == 1


def test_the_refusal_lists_every_conflict_and_what_to_do():
    m = _load()

    text = m.refusal(["orcid row 3 (x) belongs to no account", "orcid row 4: y"])

    assert "  orcid row 3 (x) belongs to no account\n  orcid row 4: y" in text
    assert "splent db:upgrade" in text
    assert "Nothing was changed" in text


def test_the_refusal_is_not_a_runtime_error():
    # Flask-Migrate swallows RuntimeError into a logger that Alembic's
    # fileConfig disables, so splent db:upgrade would only print a generic line.
    assert not issubclass(_load().FoldRefused, RuntimeError)
