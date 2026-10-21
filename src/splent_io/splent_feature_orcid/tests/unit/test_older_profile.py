"""orcid against a profile older than the one released with it.

profile_columns and register_profile_payload are new in that profile. An
older one has neither, and no payload module at all, so orcid looks them
up instead of importing them: the columns are then read from UserProfile's
table, and the "orcid" key of /api/v1/profile/me is left out with a
warning, instead of the product failing to start.
"""

import logging
import sys
from types import ModuleType, SimpleNamespace

import pytest
from flask import Flask

from splent_io.splent_feature_orcid import services as orcid_services
from splent_io.splent_feature_orcid.services import (
    from_profile,
    orcid_payload,
    register_orcid_payload,
    resolve_profile_columns,
    table_columns,
)
from splent_io.splent_feature_profile import services as profile_services
from splent_io.splent_feature_profile.models import UserProfile

SERVICES = "splent_io.splent_feature_profile.services"
PAYLOAD = "splent_io.splent_feature_profile.payload"


class _Columns(dict):
    """A table's columns: iterated as columns, looked up by name."""

    def __iter__(self):
        return iter(self.values())


@pytest.fixture
def older(monkeypatch):
    """Make a profile module look like an older profile's.

    ``"missing"`` takes the module away (ImportError on import), ``"empty"``
    leaves a module without the new function (AttributeError on lookup).
    """

    def make(module, how):
        stand_in = None if how == "missing" else ModuleType(module)
        monkeypatch.setitem(sys.modules, module, stand_in)

    return make


@pytest.fixture
def app():
    return Flask(__name__)


def test_the_current_profile_answers_the_columns_itself():
    assert resolve_profile_columns() is profile_services.profile_columns
    assert orcid_services.profile_columns is profile_services.profile_columns


@pytest.mark.parametrize("how", ["missing", "empty"])
def test_without_profile_columns_the_columns_are_read_from_the_table(older, how):
    older(SERVICES, how)

    assert from_profile("services", "profile_columns") is None
    assert resolve_profile_columns() is table_columns


@pytest.mark.parametrize(
    "error",
    [
        ModuleNotFoundError("No module named 'markdown'", name="markdown"),
        ImportError("cannot import name 'thing' from 'somewhere'"),
        AttributeError("'NoneType' object has no attribute 'config'"),
    ],
    ids=["a dependency it lacks", "a name its import lacks", "an error in its code"],
)
def test_a_profile_that_fails_to_import_is_not_taken_for_an_older_one(
    monkeypatch, error
):
    # Only a missing module or name is an older profile. Anything that goes
    # wrong inside profile's module is raised, never hidden as one.
    def failing(name):
        raise error

    monkeypatch.setattr(orcid_services, "import_module", failing)

    with pytest.raises(type(error)):
        from_profile("payload", "register_profile_payload")


def test_the_table_has_the_columns_profile_columns_answers():
    columns = table_columns()

    assert {"id", "user_id", "name", "surname"} <= columns
    assert columns == {column.key for column in UserProfile.__table__.columns}
    assert columns == profile_services.profile_columns()


def test_the_table_fallback_finds_a_column_a_refiner_added(monkeypatch):
    table = SimpleNamespace(
        columns=_Columns(
            {
                name: SimpleNamespace(key=name, type=SimpleNamespace(length=None))
                for name in ("id", "user_id", "name", "surname", "affiliation")
            }
        )
    )
    monkeypatch.setattr(orcid_services, "UserProfile", SimpleNamespace(__table__=table))
    monkeypatch.setattr(orcid_services, "profile_columns", table_columns)

    extras = orcid_services.profile_extras({"affiliation": "Analytical Engine Co."})

    assert extras == {"affiliation": "Analytical Engine Co."}


def test_the_current_profile_gets_the_orcid_key(monkeypatch, app):
    received = []
    payload = ModuleType(PAYLOAD)
    payload.register_profile_payload = received.append
    monkeypatch.setitem(sys.modules, PAYLOAD, payload)

    assert register_orcid_payload(app) is True
    assert received == [orcid_payload]


@pytest.mark.parametrize("how", ["missing", "empty"])
def test_without_register_profile_payload_the_key_is_skipped_with_a_warning(
    older, app, caplog, how
):
    older(PAYLOAD, how)

    with caplog.at_level(logging.WARNING, logger=app.logger.name):
        assert register_orcid_payload(app) is False

    assert "register_profile_payload" in caplog.text
    assert "/api/v1/profile/me" in caplog.text
