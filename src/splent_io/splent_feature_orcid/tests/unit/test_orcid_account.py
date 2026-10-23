"""Who signed in, read from ORCID's userinfo endpoint.

ORCID is the only thing this feature knows that identities does not: its
endpoints under ORCID_BASE_URL, what a valid iD looks like, and which of
its claims start the form of a new account.
"""

import pytest

from splent_io.splent_feature_identities.oauth import ProviderError
from splent_io.splent_feature_orcid.services import (
    DEFAULT_BASE_URL,
    PROFILE_CLAIMS,
    fetch_orcid_account,
    normalize_orcid,
    orcid_provider,
    orcid_url,
)


@pytest.mark.parametrize(
    "value, expected",
    [
        ("0000-0002-1825-0097", "0000-0002-1825-0097"),
        (" 0000-0002-1825-0097 ", "0000-0002-1825-0097"),
        ("https://orcid.org/0000-0002-1825-0097", "0000-0002-1825-0097"),
        ("https://sandbox.orcid.org/0000-0001-5109-3700", "0000-0001-5109-3700"),
        ("0000-0002-1694-233x", "0000-0002-1694-233X"),
    ],
)
def test_an_id_is_read_in_any_of_the_forms_orcid_writes_it(value, expected):
    assert normalize_orcid(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        42,
        "0000-0002-1825-0098",  # wrong check digit
        "0000000218250097",
        "0000-0002-1825-009",
        "abcd-0002-1825-0097",
    ],
)
def test_anything_else_is_no_id(value):
    assert normalize_orcid(value) is None


class _Response:
    def __init__(self, payload, status_code=200):
        self.payload, self.status_code = payload, status_code

    def json(self):
        return self.payload


class _Client:
    def __init__(self, payload, status_code=200):
        self.response = _Response(payload, status_code)
        self.asked = []

    def get(self, url, token=None):
        self.asked.append((url, token))
        return self.response


@pytest.fixture(autouse=True)
def on_orcid_itself(test_app, monkeypatch):
    monkeypatch.setitem(test_app.config, "ORCID_BASE_URL", DEFAULT_BASE_URL)


def _read(test_app, payload):
    client = _Client(payload)
    with test_app.test_request_context():
        return fetch_orcid_account(client, {"access_token": "t"}), client


def test_the_account_is_the_id_with_the_names_for_the_form(test_app):
    account, client = _read(
        test_app,
        {
            "sub": "0000-0002-1825-0097",
            "given_name": "  Josiah ",
            "family_name": "Carberry  Jr.",
            "email": "typed@example.com",
        },
    )

    assert account.provider_id == "0000-0002-1825-0097"
    assert account.username == "0000-0002-1825-0097"
    assert account.details == {"name": "Josiah", "surname": "Carberry Jr."}
    # ORCID verifies no address it could hand over: none is taken from it.
    assert account.email is None
    assert client.asked == [("https://orcid.org/oauth/userinfo", {"access_token": "t"})]


def test_the_userinfo_is_asked_of_the_configured_orcid(test_app, monkeypatch):
    monkeypatch.setitem(test_app.config, "ORCID_BASE_URL", "https://sandbox.orcid.org")

    _account, client = _read(test_app, {"sub": "0000-0002-1825-0097"})

    assert client.asked[0][0] == "https://sandbox.orcid.org/oauth/userinfo"


def test_an_affiliation_starts_the_field_of_the_same_name(test_app):
    account, _client = _read(
        test_app, {"sub": "0000-0002-1825-0097", "affiliation": "Brown University"}
    )

    assert account.details["affiliation"] == "Brown University"
    assert PROFILE_CLAIMS == {
        "given_name": "name",
        "family_name": "surname",
        "affiliation": "affiliation",
    }


@pytest.mark.parametrize("value", [None, "", "   ", ["a list"], {"name": "x"}])
def test_a_missing_or_unreadable_claim_starts_nothing(test_app, value):
    account, _client = _read(
        test_app, {"sub": "0000-0002-1825-0097", "given_name": value}
    )

    assert "name" not in account.details


@pytest.mark.parametrize("sub", [None, "", "0000-0002-1825-0098", 12])
def test_an_answer_without_a_valid_id_is_an_error_for_the_person(test_app, sub):
    with pytest.raises(ProviderError) as error:
        _read(test_app, {"sub": sub})

    assert str(error.value) == "ORCID did not say who you are. Please try again."


def test_the_provider_lives_under_the_base_url():
    provider = orcid_provider({"ORCID_BASE_URL": "https://sandbox.orcid.org/"})

    assert provider.name == "orcid"
    assert provider.label == "ORCID"
    assert provider.authorize_url == "https://sandbox.orcid.org/oauth/authorize"
    assert provider.access_token_url == "https://sandbox.orcid.org/oauth/token"
    assert provider.scope == "/authenticate"
    assert provider.callback_endpoint == "orcid.authorize"
    assert provider.client_kwargs == {
        "token_endpoint_auth_method": "client_secret_post"
    }


def test_without_a_base_url_it_is_orcid_itself():
    provider = orcid_provider({})

    assert provider.authorize_url == "https://orcid.org/oauth/authorize"


def test_a_linked_id_links_to_its_record_on_the_configured_orcid(test_app, monkeypatch):
    class Identity:
        provider_id = "0000-0002-1825-0097"

    with test_app.app_context():
        assert orcid_url(Identity()) == "https://orcid.org/0000-0002-1825-0097"
        monkeypatch.setitem(
            test_app.config, "ORCID_BASE_URL", "https://sandbox.orcid.org"
        )
        assert orcid_url(Identity()) == "https://sandbox.orcid.org/0000-0002-1825-0097"
