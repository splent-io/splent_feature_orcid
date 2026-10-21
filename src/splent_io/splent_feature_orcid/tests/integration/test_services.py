"""Service-level tests for ORCID sign-in and account linking.

Goal: an ORCID iD always lands on the account it is linked to, a sign-in
never joins an existing account just because the email matches (nothing
proves the person owns that address), and linking happens from inside the
account through the connect flow.
"""

import pytest

from splent_io.splent_feature_auth.repositories import UserRepository
from splent_io.splent_feature_identities.repositories import (
    ExternalIdentityRepository,
)
from splent_io.splent_feature_identities.services import IdentitiesService
from splent_io.splent_feature_orcid import services as orcid_services
from splent_io.splent_feature_orcid.repositories import OrcidRepository
from splent_io.splent_feature_orcid.services import OrcidService
from splent_io.splent_feature_profile.repositories import UserProfileRepository
from splent_io.splent_feature_profile.services import profile_columns

EMAIL = "ada@example.com"
PASSWORD = "secret-123456"
ORCID_INFO = {
    "sub": "0000-0002-1111-2222",
    "given_name": "Ada",
    "family_name": "Lovelace",
    "affiliation": "Analytical Engine Co.",
}


def _providers(user_id):
    return {i.provider for i in ExternalIdentityRepository().get_all_by_user(user_id)}


def _signup_with_email(email=EMAIL, name="Ada", surname="Lovelace"):
    user = UserRepository().create(email=email, password=PASSWORD, active=True)
    UserProfileRepository().create(user_id=user.id, name=name, surname=surname)
    return user


# --- a matching email never hands over an account ------------------------


def test_orcid_login_never_joins_an_existing_account_by_email(clean_database):
    """The email of the ORCID step is typed by hand: matching it to an account
    would let anyone with an ORCID sign in as that account's owner."""
    account = _signup_with_email()

    user, err = OrcidService().get_or_create_user(ORCID_INFO, email=EMAIL)

    assert user is None
    assert "connect ORCID from your profile" in err
    assert UserRepository().count() == 1
    assert _providers(account.id) == set()


def test_orcid_login_resolves_a_pre_identity_account_and_backfills_the_link(
    clean_database,
):
    """Accounts from before external identities only have the Orcid row."""
    account = _signup_with_email()
    OrcidRepository().create(orcid_id=ORCID_INFO["sub"], profile_id=account.profile.id)

    user, err = OrcidService().get_or_create_user(ORCID_INFO, email="typed@example.com")

    assert err is None
    assert user.id == account.id
    assert UserRepository().count() == 1
    assert _providers(account.id) == {"orcid"}


# --- idempotency: the same provider identity never forks the account ----


def test_second_orcid_login_returns_the_same_user(clean_database):
    first, _ = OrcidService().get_or_create_user(ORCID_INFO, email=EMAIL)
    second, err = OrcidService().get_or_create_user(ORCID_INFO, email=EMAIL)

    assert err is None
    assert second.id == first.id
    assert UserRepository().count() == 1
    orcid_ids = [
        i
        for i in ExternalIdentityRepository().get_all_by_user(first.id)
        if i.provider == "orcid"
    ]
    assert len(orcid_ids) == 1


def test_oauth_first_account_has_no_usable_password_but_stays_one_account(
    clean_database,
):
    """An account born from ORCID never set a password. Email+password login
    is impossible until a reset, but it never becomes a second account."""
    OrcidService().get_or_create_user(ORCID_INFO, email=EMAIL)

    assert UserRepository().get_by_email(EMAIL).check_password(PASSWORD) is False
    hint = IdentitiesService().login_hint(EMAIL)
    assert hint is not None and "ORCID" in hint

    again, err = OrcidService().get_or_create_user(ORCID_INFO, email=EMAIL)
    assert err is None
    assert again.email == EMAIL
    assert UserRepository().count() == 1


# --- connect flow leaves the account in login-equivalent shape ---------


def test_orcid_link_identity_writes_both_the_identity_and_the_domain_row(
    clean_database,
):
    account = _signup_with_email()

    user, err = OrcidService().link_identity(account, ORCID_INFO, email=EMAIL)

    assert err is None and user.id == account.id
    assert "orcid" in _providers(account.id)
    assert account.profile.get_orcid() == ORCID_INFO["sub"]
    # a later ORCID login now resolves this account by orcid_id, no email needed
    again, err = OrcidService().get_or_create_user(ORCID_INFO, email=None)
    assert err is None
    assert again.id == account.id
    assert UserRepository().count() == 1


def test_link_identity_rejects_an_identity_owned_by_someone_else(clean_database):
    OrcidService().get_or_create_user(ORCID_INFO, email=EMAIL)
    other = _signup_with_email("other@example.com", "Other", "Person")

    user, err = OrcidService().link_identity(other, ORCID_INFO)

    assert user is None
    assert err is not None
    assert "another account" in err


# --- the profile is filled and stays editable ---------------------------


def test_orcid_login_fills_the_profile_from_orcid_data(clean_database):
    user, _ = OrcidService().get_or_create_user(ORCID_INFO, email=EMAIL)

    profile = user.profile
    assert profile.name == "Ada"
    assert profile.surname == "Lovelace"
    assert profile.get_orcid() == ORCID_INFO["sub"]


def _with_an_affiliation_column():
    if "affiliation" not in profile_columns():
        pytest.skip("this product's profile keeps no affiliation")


def test_orcid_login_fills_the_affiliation_when_the_profile_keeps_one(
    clean_database,
):
    _with_an_affiliation_column()

    user, err = OrcidService().get_or_create_user(ORCID_INFO, email=EMAIL)

    assert err is None
    assert user.profile.affiliation == "Analytical Engine Co."


def test_an_orcid_login_without_an_affiliation_leaves_it_empty(clean_database):
    _with_an_affiliation_column()
    info = {key: value for key, value in ORCID_INFO.items() if key != "affiliation"}

    user, err = OrcidService().get_or_create_user(info, email=EMAIL)

    assert err is None
    assert user.profile.affiliation is None


def test_an_orcid_login_creates_the_account_when_the_profile_keeps_no_affiliation(
    clean_database, monkeypatch
):
    """A product without academic_profile: the claim is not kept, and the
    account is created all the same."""
    columns = profile_columns() - {"affiliation"}
    monkeypatch.setattr(orcid_services, "profile_columns", lambda: columns)

    user, err = OrcidService().get_or_create_user(ORCID_INFO, email=EMAIL)

    assert err is None
    assert user.profile.name == "Ada"
    assert UserRepository().count() == 1


def test_a_refused_orcid_login_leaves_the_existing_account_untouched(
    clean_database,
):
    account = _signup_with_email()

    OrcidService().get_or_create_user(ORCID_INFO, email=EMAIL)

    profile = UserRepository().get_by_id(account.id).profile
    assert profile.name == "Ada"
    assert profile.get_orcid() is None


def test_disconnecting_orcid_drops_the_profile_row(clean_database):
    account = _signup_with_email()
    OrcidService().link_identity(account, ORCID_INFO)

    IdentitiesService().disconnect(account, "orcid", ORCID_INFO["sub"])

    assert account.profile.get_orcid() is None
    assert OrcidRepository().get_by_orcid_id(ORCID_INFO["sub"]) is None


# --- across providers ---------------------------------------------------


def test_orcid_login_does_not_join_a_github_account_with_the_same_email(
    clean_database,
):
    github = pytest.importorskip("splent_io.splent_feature_github.services")
    github_user, _ = github.GithubService().get_or_create_user(
        {"id": 424242, "login": "adalovelace", "name": "Ada Lovelace", "email": EMAIL}
    )

    orcid_user, err = OrcidService().get_or_create_user(ORCID_INFO, email=EMAIL)

    assert orcid_user is None and err is not None
    assert UserRepository().count() == 1
    assert _providers(github_user.id) == {"github"}


# --- a product without signup opens no accounts ------------------------


@pytest.fixture
def without_signup(test_app, monkeypatch):
    """The product as if it did not install signup, which opens
    registration."""
    monkeypatch.delitem(test_app.blueprints, "signup", raising=False)


def test_with_signup_an_unlinked_orcid_opens_an_account(test_app, clean_database):
    if "signup" not in test_app.blueprints:
        pytest.skip("the product does not install signup")

    user, err = OrcidService().get_or_create_user(ORCID_INFO, email=EMAIL)

    assert err is None
    assert user is not None
    assert UserRepository().count() == 1


def test_without_signup_an_unlinked_orcid_opens_no_account(
    clean_database, without_signup
):
    user, err = OrcidService().get_or_create_user(ORCID_INFO, email=EMAIL)

    assert user is None
    assert "administrator" in err
    assert UserRepository().count() == 0
    assert OrcidRepository().get_by_orcid_id(ORCID_INFO["sub"]) is None


def test_without_signup_the_refusal_says_nothing_about_an_existing_account(
    clean_database, without_signup
):
    """The same words whether or not the typed email has an account."""
    _signup_with_email()

    _, taken = OrcidService().get_or_create_user(ORCID_INFO, email=EMAIL)
    _, free = OrcidService().get_or_create_user(ORCID_INFO, email="new@example.com")

    assert taken == free


def test_without_signup_a_linked_orcid_still_signs_in(clean_database, without_signup):
    account = _signup_with_email()
    OrcidService().link_identity(account, ORCID_INFO, email=EMAIL)

    user, err = OrcidService().get_or_create_user(ORCID_INFO, email=None)

    assert err is None
    assert user.id == account.id


def test_without_signup_orcid_can_still_be_connected(clean_database, without_signup):
    account = _signup_with_email()

    user, err = OrcidService().link_identity(account, ORCID_INFO, email=EMAIL)

    assert err is None and user.id == account.id
    assert _providers(account.id) == {"orcid"}
