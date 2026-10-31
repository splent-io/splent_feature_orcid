"""How the environment turns into this feature's settings, through the
framework, and what the product's registry gets from them."""

import tomllib
from pathlib import Path

import pytest
from flask import Flask

from splent_io.splent_feature_identities.oauth import oauth_client, oauth_provider
from splent_io.splent_feature_orcid.config import inject_config
from splent_io.splent_feature_orcid.services import base_url, register_orcid

schema = pytest.importorskip("splent_framework.params.schema")
runtime = pytest.importorskip("splent_framework.params.runtime")

PYPROJECT = Path(__file__).resolve().parents[5] / "pyproject.toml"


def _settings():
    """An app with this feature's settings resolved as the boot does."""
    if not PYPROJECT.is_file():
        pytest.skip("an installed package ships no pyproject.toml")
    with open(PYPROJECT, "rb") as handle:
        declared = schema.read_pyproject("splent_feature_orcid", tomllib.load(handle))
    app = Flask(__name__)
    registry = runtime.ParamRegistry()
    registry.add(declared)
    app.extensions[runtime.PARAMS_KEY] = registry
    inject_config(app)
    runtime.resolve_feature(app, "splent_io.splent_feature_orcid")
    return app


def test_orcid_itself_when_nothing_says_otherwise(monkeypatch):
    monkeypatch.delenv("ORCID_BASE_URL", raising=False)

    assert _settings().config["ORCID_BASE_URL"] == "https://orcid.org"


@pytest.mark.parametrize(
    "value, expected",
    [
        ("https://sandbox.orcid.org", "https://sandbox.orcid.org"),
        ("https://sandbox.orcid.org/", "https://sandbox.orcid.org"),
        ("  ", "https://orcid.org"),
    ],
)
def test_the_base_url_is_read_without_its_trailing_slash(monkeypatch, value, expected):
    monkeypatch.setenv("ORCID_BASE_URL", value)

    assert base_url(_settings().config) == expected


def test_the_credentials_are_empty_unless_set(monkeypatch):
    monkeypatch.delenv("ORCID_CLIENT_ID", raising=False)
    monkeypatch.delenv("ORCID_CLIENT_SECRET", raising=False)

    config = _settings().config
    assert config["ORCID_CLIENT_ID"] == ""
    assert config["ORCID_CLIENT_SECRET"] == ""


def test_the_sandbox_reaches_the_registered_client(monkeypatch):
    monkeypatch.setenv("ORCID_BASE_URL", "https://sandbox.orcid.org")
    monkeypatch.setenv("ORCID_CLIENT_ID", "APP-SANDBOX")
    monkeypatch.setenv("ORCID_CLIENT_SECRET", "secret")
    monkeypatch.delenv("ORCID_SCOPE", raising=False)
    app = _settings()

    register_orcid(app)

    client = oauth_client("orcid", app)
    assert client.authorize_url == "https://sandbox.orcid.org/oauth/authorize"
    assert client.access_token_url == "https://sandbox.orcid.org/oauth/token"
    assert client.client_id == "APP-SANDBOX"
    assert client.client_kwargs["scope"] == "/authenticate"
    # A timeout on every request, from identities.
    assert client.client_kwargs["default_timeout"] > 0
    assert oauth_provider("orcid", app).label == "ORCID"


def test_the_sign_in_asks_for_authenticate_unless_told_otherwise(monkeypatch):
    monkeypatch.delenv("ORCID_SCOPE", raising=False)

    assert _settings().config["ORCID_SCOPE"] == "/authenticate"


def test_the_scope_reaches_the_registered_client(monkeypatch):
    monkeypatch.setenv("ORCID_SCOPE", " /read-limited ")
    app = _settings()

    register_orcid(app)

    assert oauth_client("orcid", app).client_kwargs["scope"] == "/read-limited"
