"""The linked ORCID iD, read from identities' external_identity, the one
record of who signs in with which provider account."""

from splent_io.splent_feature_auth.repositories import UserRepository
from splent_io.splent_feature_identities.services import IdentitiesService
from splent_io.splent_feature_orcid.services import (
    OrcidService,
    orcid_of,
    orcid_payload,
)
from splent_io.splent_feature_profile.repositories import UserProfileRepository

ORCID_ID = "0000-0002-1825-0097"


def _account(email="grace@example.com"):
    user = UserRepository().create(email=email, password="secret-123456", active=True)
    profile = UserProfileRepository().create(user_id=user.id, name="Grace", surname="H")
    return user, profile


def test_an_account_without_orcid_has_no_id(clean_database):
    user, profile = _account()

    assert orcid_of(user.id) is None
    assert profile.get_orcid() is None
    assert orcid_payload(user, profile) == {"orcid": None}


def test_the_linked_id_is_the_accounts_orcid_identity(clean_database):
    user, profile = _account()
    IdentitiesService().add_identity(user.id, "orcid", ORCID_ID, ORCID_ID)

    assert orcid_of(user.id) == ORCID_ID
    assert profile.get_orcid() == ORCID_ID
    assert orcid_payload(user, profile) == {"orcid": ORCID_ID}


def test_another_provider_is_not_an_orcid(clean_database):
    user, profile = _account()
    IdentitiesService().add_identity(user.id, "github", 1, "grace")

    assert profile.get_orcid() is None


def test_each_account_reads_its_own(clean_database):
    grace, grace_profile = _account()
    ada, ada_profile = _account("ada@example.com")
    IdentitiesService().add_identity(grace.id, "orcid", ORCID_ID)

    assert grace_profile.get_orcid() == ORCID_ID
    assert ada_profile.get_orcid() is None


def test_disconnecting_forgets_it(test_app, clean_database):
    user, profile = _account()
    IdentitiesService().add_identity(user.id, "orcid", ORCID_ID)

    with test_app.test_request_context():
        IdentitiesService().disconnect(user, "orcid", ORCID_ID)

    assert profile.get_orcid() is None


# --- OrcidService, for the features that credit an iD -----------------------


def test_the_service_says_which_ids_are_linked_here(clean_database):
    user, _profile = _account()
    IdentitiesService().add_identity(user.id, "orcid", ORCID_ID)

    service = OrcidService()

    assert service.is_linked(ORCID_ID) is True
    assert service.is_linked(f"https://orcid.org/{ORCID_ID}") is True
    assert service.is_linked("0000-0001-5109-3700") is False
    assert service.is_linked("not an iD") is False
    assert service.orcid_of(user.id) == ORCID_ID


def test_a_github_id_is_never_taken_for_an_orcid(clean_database):
    user, _profile = _account()
    IdentitiesService().add_identity(user.id, "github", ORCID_ID, "grace")

    assert OrcidService().repository.get_by_orcid_id(ORCID_ID) is None


def test_the_service_is_on_the_locator(test_app, clean_database):
    """dataset finds it there, without importing this feature, and asks
    its repository for the iD an upload credits (dataset 0.1)."""
    from splent_framework.services.service_locator import service_proxy

    user, _profile = _account()
    IdentitiesService().add_identity(user.id, "orcid", ORCID_ID)

    service = service_proxy("OrcidService")._get_current_object()

    assert isinstance(service, OrcidService)
    assert service.repository.get_by_orcid_id(ORCID_ID).user_id == user.id
    assert service.repository.get_by_orcid_id("0000-0001-5109-3700") is None
