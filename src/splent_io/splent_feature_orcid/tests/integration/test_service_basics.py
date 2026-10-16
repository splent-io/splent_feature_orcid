"""OrcidService basics, ported from uvlhub's orcid tests: the userinfo call
and get_or_create_user with incomplete input."""

from types import SimpleNamespace
from unittest.mock import MagicMock, PropertyMock, patch

from splent_io.splent_feature_auth.repositories import UserRepository
from splent_io.splent_feature_orcid.repositories import OrcidRepository
from splent_io.splent_feature_orcid.services import OrcidService

NEW_INFO = {
    "sub": "0000-0001-2345-6789",
    "given_name": "Ada",
    "family_name": "Lovelace",
}


def _response(status_code, payload=None):
    return SimpleNamespace(status_code=status_code, json=lambda: payload, text="")


def _userinfo(response):
    client = MagicMock()
    client.get.return_value = response
    with patch.object(
        OrcidService, "orcid_client", new_callable=PropertyMock, return_value=client
    ):
        return OrcidService().get_orcid_user_info(token={"access_token": "x"})


def test_get_orcid_user_info_returns_data_on_success(clean_database):
    data, err = _userinfo(_response(200, {"sub": "0000-0001"}))

    assert err is None
    assert data["sub"] == "0000-0001"


def test_get_orcid_user_info_reports_rate_limiting(clean_database):
    data, err = _userinfo(_response(429))

    assert data is None
    assert "rate-limiting" in err


def test_get_orcid_user_info_rejects_missing_sub(clean_database):
    data, err = _userinfo(_response(200, {}))

    assert data is None
    assert err


def test_get_or_create_user_creates_a_new_account(clean_database):
    user, err = OrcidService().get_or_create_user(NEW_INFO)

    assert err is None
    assert user.id is not None
    assert UserRepository().count() == 1


def test_get_or_create_user_rejects_missing_information(clean_database):
    user, err = OrcidService().get_or_create_user(None)

    assert user is None
    assert err


def test_get_or_create_user_rejects_missing_orcid_id(clean_database):
    user, err = OrcidService().get_or_create_user({"given_name": "Ada"})

    assert user is None
    assert err


def test_get_by_orcid_id(clean_database):
    user, _ = OrcidService().get_or_create_user(NEW_INFO)

    record = OrcidRepository().get_by_orcid_id(NEW_INFO["sub"])
    assert record.profile_id == user.profile.id
    assert repr(record) == f"Orcid<{NEW_INFO['sub']}>"
    assert OrcidRepository().get_by_orcid_id("0000-0000-0000-0000") is None
