"""orcid0002 against the test database, up and down.

Each test puts back the orcid table the first revision created, fills it
and external_identity the way the earlier versions of this feature did, and
runs the migration's upgrade and downgrade on them the way Alembic does.
The tables go back to what the models say when the test ends.
"""

import importlib.util
from datetime import datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from splent_framework.db import db
from splent_framework.fixtures.fixtures import _reset_db

from splent_io.splent_feature_auth.repositories import UserRepository
from splent_io.splent_feature_profile.repositories import UserProfileRepository

VERSIONS = Path(__file__).resolve().parents[2] / "migrations" / "versions"
EARLY = datetime(2023, 3, 1, 9, 0, 0)
LATE = datetime(2025, 3, 1, 9, 0, 0)
ADA_ID = "0000-0002-1825-0097"
LINUS_ID = "0000-0001-5109-3700"


def _load(filename):
    spec = importlib.util.spec_from_file_location(
        f"{filename[:-3]}_under_test", VERSIONS / filename
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FIRST = _load("bcc0681b4189_splent_feature_orcid.py")
MIGRATION = _load("orcid0002_into_external_identity.py")


def _run(module, step):
    # The ORM session lets go of the tables first, or MariaDB makes the
    # DDL wait for it.
    db.session.remove()
    with db.engine.connect() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            getattr(module, step)()
        connection.commit()


def _has_orcid_table():
    return sa.inspect(db.engine).has_table("orcid")


def _select(sql):
    with db.engine.connect() as connection:
        return [tuple(row) for row in connection.execute(sa.text(sql))]


def _insert(table, **values):
    names = ", ".join(values)
    marks = ", ".join(f":{name}" for name in values)
    with db.engine.begin() as connection:
        connection.execute(
            sa.text(f"INSERT INTO {table} ({names}) VALUES ({marks})"), values
        )


def _legacy_row(profile_id, orcid_id, date=EARLY):
    _insert("orcid", orcid_id=orcid_id, registration_date=date, profile_id=profile_id)


def _identity(user_id, provider_id, username=None, date=LATE, provider="orcid"):
    _insert(
        "external_identity",
        user_id=user_id,
        provider=provider,
        provider_id=provider_id,
        provider_username=username,
        created_at=date,
    )


def _identities():
    return _select(
        "SELECT user_id, provider, provider_id, provider_username, created_at "
        "FROM external_identity ORDER BY id"
    )


def _drop_orcid_table():
    db.session.remove()
    with db.engine.begin() as connection:
        connection.execute(sa.text("DROP TABLE IF EXISTS orcid"))


@pytest.fixture
def legacy(test_app):
    """The orcid table back, and two accounts with profiles: Ada and Linus.
    Yields {name: (user id, profile id)}."""
    with test_app.app_context():
        _reset_db()
        accounts = {}
        for name in ("ada", "linus"):
            user = UserRepository().create(
                email=f"{name}@example.com", password="secret-123456", active=True
            )
            profile = UserProfileRepository().create(
                user_id=user.id, name=name, surname="x"
            )
            accounts[name] = (user.id, profile.id)
        _drop_orcid_table()
        _run(FIRST, "upgrade")
        yield accounts
        _drop_orcid_table()
        _reset_db()


def test_every_orcid_row_ends_up_in_external_identity(legacy):
    (ada, ada_profile), (linus, linus_profile) = legacy["ada"], legacy["linus"]
    # Ada signed up with ORCID before external_identity existed: only the
    # orcid row knows her iD.
    _legacy_row(ada_profile, ADA_ID, EARLY)
    # Linus has both rows, written side by side, the identity without its
    # username and later than the orcid row.
    _legacy_row(linus_profile, LINUS_ID, EARLY)
    _identity(linus, LINUS_ID, username=None, date=LATE)

    _run(MIGRATION, "upgrade")

    assert not _has_orcid_table()
    assert sorted(_identities()) == sorted(
        [
            (ada, "orcid", ADA_ID, ADA_ID, EARLY),
            (linus, "orcid", LINUS_ID, LINUS_ID, EARLY),
        ]
    )


def test_identities_of_other_providers_are_left_alone(legacy):
    (ada, ada_profile) = legacy["ada"]
    _legacy_row(ada_profile, ADA_ID)
    _identity(ada, "42", username="ada", date=LATE, provider="github")

    _run(MIGRATION, "upgrade")

    assert (ada, "github", "42", "ada", LATE) in _identities()


def test_an_empty_orcid_table_just_goes(legacy):
    _run(MIGRATION, "upgrade")

    assert not _has_orcid_table()
    assert _identities() == []


def test_a_link_that_would_move_stops_the_upgrade_untouched(legacy):
    """The orcid row says Ada's, external_identity says Linus's: an
    operator decides, the migration does not."""
    (ada, ada_profile), (linus, _profile) = legacy["ada"], legacy["linus"]
    _legacy_row(ada_profile, ADA_ID)
    _identity(linus, ADA_ID, username=ADA_ID)
    before = _identities()

    with pytest.raises(MIGRATION.FoldRefused) as refusal:
        _run(MIGRATION, "upgrade")

    assert f"{ADA_ID} is user {ada}'s here and user {linus}'s" in str(refusal.value)
    assert _has_orcid_table()
    assert _select("SELECT orcid_id FROM orcid") == [(ADA_ID,)]
    assert _identities() == before


def test_an_account_with_two_ids_stops_the_upgrade(legacy):
    (ada, ada_profile) = legacy["ada"]
    _legacy_row(ada_profile, ADA_ID)
    _identity(ada, LINUS_ID)

    with pytest.raises(MIGRATION.FoldRefused):
        _run(MIGRATION, "upgrade")

    assert _has_orcid_table()


def test_an_orcid_row_of_a_profile_that_is_gone_stops_the_upgrade(legacy):
    with db.engine.begin() as connection:
        connection.execute(sa.text("SET FOREIGN_KEY_CHECKS=0"))
        connection.execute(
            sa.text(
                "INSERT INTO orcid (orcid_id, registration_date, profile_id) "
                "VALUES (:i, :d, 9999)"
            ),
            {"i": ADA_ID, "d": EARLY},
        )
        connection.execute(sa.text("SET FOREIGN_KEY_CHECKS=1"))

    with pytest.raises(MIGRATION.FoldRefused) as refusal:
        _run(MIGRATION, "upgrade")

    assert "belongs to no account" in str(refusal.value)


def test_the_downgrade_puts_the_orcid_table_back_from_the_identities(legacy):
    ada_profile = legacy["ada"][1]
    linus, linus_profile = legacy["linus"]
    _legacy_row(ada_profile, ADA_ID, EARLY)
    _run(MIGRATION, "upgrade")
    # Linked after the upgrade, through external_identity alone.
    _identity(linus, LINUS_ID, username=LINUS_ID, date=LATE)

    _run(MIGRATION, "downgrade")

    assert _has_orcid_table()
    assert sorted(
        _select("SELECT orcid_id, registration_date, profile_id FROM orcid")
    ) == sorted([(ADA_ID, EARLY, ada_profile), (LINUS_ID, LATE, linus_profile)])
    # external_identity keeps them too: it is what signs people in.
    assert {row[2] for row in _identities()} == {ADA_ID, LINUS_ID}


def test_the_migration_runs_up_down_and_up_again(legacy):
    (ada, ada_profile) = legacy["ada"]
    _legacy_row(ada_profile, ADA_ID, EARLY)

    _run(MIGRATION, "upgrade")
    _run(MIGRATION, "downgrade")
    _run(MIGRATION, "upgrade")

    assert not _has_orcid_table()
    assert _identities() == [(ada, "orcid", ADA_ID, ADA_ID, EARLY)]
