"""HTTP tests for ORCID sign-in and the connect flow.

The OAuth boundary is mocked: OrcidService.orcid_client is replaced by a
fake client and get_orcid_user_info returns the userinfo the test chooses.
"""

from unittest.mock import MagicMock, PropertyMock, patch

import pytest
from flask import redirect

from splent_io.splent_feature_auth.repositories import UserRepository
from splent_io.splent_feature_identities.repositories import (
    ExternalIdentityRepository,
)
from splent_io.splent_feature_orcid.services import OrcidService
from splent_io.splent_feature_profile.repositories import UserProfileRepository

EMAIL = "grace@example.com"
PASSWORD = "secret-123456"
ORCID_INFO = {
    "sub": "0000-0003-4444-5555",
    "given_name": "Grace",
    "family_name": "Hopper",
}


def _fake_client():
    client = MagicMock()
    client.authorize_redirect.return_value = redirect(
        "https://orcid.org/oauth/authorize"
    )
    client.authorize_access_token.return_value = {"access_token": "token123"}
    return client


def _logged_in_user_id(test_client):
    with test_client.session_transaction() as sess:
        return sess.get("_user_id")


def _signup_with_email(test_client):
    with test_client.application.app_context():
        user = UserRepository().create(email=EMAIL, password=PASSWORD, active=True)
        UserProfileRepository().create(user_id=user.id, name="Grace", surname="Hopper")
        return user.id


def _login(test_client):
    test_client.post("/login", data={"email": EMAIL, "password": PASSWORD})


def _orcid_authorize(test_client, user_info, *, session_updates=None):
    with test_client.session_transaction() as sess:
        for key, value in (session_updates or {}).items():
            sess[key] = value
    with (
        patch.object(
            OrcidService,
            "orcid_client",
            new_callable=PropertyMock,
            return_value=_fake_client(),
        ),
        patch.object(
            OrcidService, "get_orcid_user_info", return_value=(user_info, None)
        ),
    ):
        return test_client.get("/orcid/authorize?code=x&state=y")


def _count_users(test_client):
    with test_client.application.app_context():
        return UserRepository().count()


def _providers(test_client, user_id):
    with test_client.application.app_context():
        return {
            i.provider for i in ExternalIdentityRepository().get_all_by_user(user_id)
        }


# --- entry points -------------------------------------------------------


def _providers_block(html, block):
    """The buttons in the providers block of the page (login-providers,
    signup-providers): the block holds a label and links, no div of its
    own, so it ends at the first closing div."""
    assert block in html, f"no {block} block on the page"
    start = html.index(block)
    return html[start : html.index("</div>", start)]


def _sections(html):
    """What profile's edit page draws below its form, to the end of the page."""
    assert "profile-sections" in html, "no sections below the profile form"
    return html[html.index("profile-sections") :]


def _heading_to_team(html):
    # url_for may or may not escape the slash in a query value.
    return "/orcid/login-email?next=/team" in html or (
        "/orcid/login-email?next=%2Fteam" in html
    )


def _signup_page(test_client, query=""):
    if "signup.show_signup_form" not in test_client.application.view_functions:
        pytest.skip("this product has no sign-up page")
    return test_client.get(f"/signup/{query}").get_data(as_text=True)


def test_login_page_offers_orcid(test_client):
    response = test_client.get("/login")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    block = _providers_block(html, "login-providers")
    assert "/orcid/login-email" in block
    assert "btn-orcid" in block
    # Under the button that logs in with a password.
    assert html.index('name="submit"') < html.index("btn-orcid")


def test_signup_page_offers_orcid_after_the_form(test_client):
    html = _signup_page(test_client)

    block = _providers_block(html, "signup-providers")
    assert "/orcid/login-email" in block
    assert "btn-orcid" in block
    assert html.index("</form>", html.index('name="submit"')) < html.index("btn-orcid")


def test_the_buttons_keep_where_the_reader_was_heading(test_client):
    login = test_client.get("/login?next=/team").get_data(as_text=True)
    signup = _signup_page(test_client, "?next=/team")

    assert _heading_to_team(_providers_block(login, "login-providers"))
    assert _heading_to_team(_providers_block(signup, "signup-providers"))


def test_the_buttons_drop_an_offsite_destination(test_client):
    login = test_client.get("/login?next=https://evil.example/").get_data(as_text=True)

    assert "btn-orcid" in login
    assert "evil.example" not in _providers_block(login, "login-providers")


def test_orcid_login_email_stores_the_email_in_session(test_client):
    response = test_client.post("/orcid/login-email", data={"email": EMAIL})

    assert response.status_code == 302
    assert response.location.endswith("/orcid/login")
    with test_client.session_transaction() as sess:
        assert sess["orcid_login_email"] == EMAIL


def test_orcid_login_email_page_carries_csrf_token(test_client):
    response = test_client.get("/orcid/login-email")

    assert response.status_code == 200
    assert b'name="csrf_token"' in response.data


def test_orcid_login_without_an_email_redirects_to_the_email_step(test_client):
    response = test_client.get("/orcid/login")

    assert response.status_code == 302
    assert response.location.endswith("/orcid/login-email")


def test_orcid_login_with_an_email_goes_to_orcid(test_client):
    with test_client.session_transaction() as sess:
        sess["orcid_login_email"] = EMAIL
    with patch.object(
        OrcidService,
        "orcid_client",
        new_callable=PropertyMock,
        return_value=_fake_client(),
    ):
        response = test_client.get("/orcid/login")

    assert response.status_code == 302
    assert response.location.startswith("https://orcid.org/oauth/authorize")


# --- sign-in ------------------------------------------------------------


def test_orcid_callback_creates_and_signs_in_a_new_account(test_client):
    response = _orcid_authorize(
        test_client, ORCID_INFO, session_updates={"orcid_login_email": EMAIL}
    )

    assert response.status_code == 302
    assert _count_users(test_client) == 1
    assert _logged_in_user_id(test_client) is not None


def test_orcid_callback_with_the_email_of_an_existing_account_is_refused(
    test_client,
):
    """Anyone can type someone else's email in the ORCID step."""
    account_id = _signup_with_email(test_client)

    response = _orcid_authorize(
        test_client, ORCID_INFO, session_updates={"orcid_login_email": EMAIL}
    )

    assert response.status_code == 302
    assert "/login" in response.location
    assert _logged_in_user_id(test_client) is None
    assert _count_users(test_client) == 1
    assert _providers(test_client, account_id) == set()


def test_repeated_orcid_callback_does_not_fork_the_account(test_client):
    _orcid_authorize(
        test_client, ORCID_INFO, session_updates={"orcid_login_email": EMAIL}
    )
    test_client.get("/logout")
    _orcid_authorize(
        test_client, ORCID_INFO, session_updates={"orcid_login_email": EMAIL}
    )

    assert _count_users(test_client) == 1


def test_orcid_callback_without_an_email_bounces_back_instead_of_creating_an_account(
    test_client,
):
    response = _orcid_authorize(test_client, ORCID_INFO)

    assert response.status_code == 302
    assert "/orcid/login-email" in response.location
    assert _count_users(test_client) == 0


def test_orcid_callback_uses_the_email_from_the_orcid_claim_when_present(
    test_client,
):
    response = _orcid_authorize(test_client, {**ORCID_INFO, "email": EMAIL})

    assert response.status_code == 302
    with test_client.application.app_context():
        account = UserRepository().get_by_email(EMAIL)
        assert account is not None
        account_id = account.id
    assert _providers(test_client, account_id) == {"orcid"}


def test_orcid_callback_honours_a_safe_next_url(test_client):
    response = _orcid_authorize(
        test_client,
        ORCID_INFO,
        session_updates={"orcid_login_email": EMAIL, "orcid_next_url": "/team"},
    )

    assert response.location.endswith("/team")


def test_orcid_callback_ignores_an_offsite_next_url(test_client):
    response = _orcid_authorize(
        test_client,
        ORCID_INFO,
        session_updates={
            "orcid_login_email": EMAIL,
            "orcid_next_url": "https://evil.example/",
        },
    )

    assert "evil.example" not in response.location


# --- connect flow -------------------------------------------------------


def test_connect_orcid_requires_login(test_client):
    response = test_client.get("/account/connect/orcid")

    assert response.status_code == 302
    assert "/login" in response.location


def test_connect_orcid_while_logged_in_with_email(test_client):
    account_id = _signup_with_email(test_client)
    _login(test_client)

    redirect_resp = test_client.get("/account/connect/orcid")
    assert redirect_resp.status_code == 302
    with test_client.session_transaction() as sess:
        assert sess.get("orcid_connect_mode") is True

    response = _orcid_authorize(test_client, ORCID_INFO)

    assert response.status_code == 302
    assert response.location.endswith("/profile/edit")
    assert _count_users(test_client) == 1
    assert _providers(test_client, account_id) == {"orcid"}
    with test_client.application.app_context():
        profile = UserRepository().get_by_id(account_id).profile
        assert profile.get_orcid() == ORCID_INFO["sub"]


def test_disconnecting_orcid_stops_it_from_signing_in_to_the_account(test_client):
    account_id = _signup_with_email(test_client)
    _login(test_client)
    test_client.get("/account/connect/orcid")
    _orcid_authorize(test_client, ORCID_INFO)

    response = test_client.post(f"/account/disconnect/orcid/{ORCID_INFO['sub']}")
    assert response.status_code == 302
    with test_client.application.app_context():
        assert UserRepository().get_by_id(account_id).profile.get_orcid() is None
    assert _providers(test_client, account_id) == set()

    test_client.get("/logout")
    response = _orcid_authorize(test_client, ORCID_INFO)

    assert "/orcid/login-email" in response.location
    assert _logged_in_user_id(test_client) is None


# --- edit profile -------------------------------------------------------


def test_profile_offers_connect_orcid_until_it_is_linked(test_client):
    _signup_with_email(test_client)
    _login(test_client)

    body = test_client.get("/profile/edit").data.decode()
    assert "/account/connect/orcid" in body
    assert 'id="orcidEmailModal"' in body

    test_client.get("/account/connect/orcid")
    _orcid_authorize(test_client, ORCID_INFO)

    body = test_client.get("/profile/edit").data.decode()
    assert '/account/connect/orcid"' not in body
    sections = _sections(body)
    assert ORCID_INFO["sub"] in sections
    assert 'data-provider="orcid"' in sections


def test_the_orcid_row_speaks_spanish(test_client, test_app, monkeypatch):
    supported = list(test_app.config.get("BABEL_SUPPORTED_LOCALES") or ["en"])
    if "es" not in supported:
        monkeypatch.setitem(
            test_app.config, "BABEL_SUPPORTED_LOCALES", [*supported, "es"]
        )
    _signup_with_email(test_client)
    _login(test_client)
    with test_client.session_transaction() as session:
        session["locale"] = "es"

    sections = _sections(test_client.get("/profile/edit").data.decode())

    assert "Conectar ORCID" in sections


def test_the_orcid_row_is_a_section_below_the_profile_form(test_client):
    _signup_with_email(test_client)
    _login(test_client)

    body = test_client.get("/profile/edit").data.decode()

    sections = _sections(body)
    assert 'data-identity="orcid"' in sections
    assert "/account/connect/orcid" in sections
    # Outside the profile form: the row has links and buttons of its own.
    profile_form_end = body.index("</form>", body.index('name="surname"'))
    assert profile_form_end < body.index('data-identity="orcid"')


# --- /api/v1/profile/me -------------------------------------------------


def test_profile_me_sends_the_orcid_id_once_it_is_linked(test_client):
    _signup_with_email(test_client)
    _login(test_client)

    before = test_client.get("/api/v1/profile/me").get_json()
    test_client.get("/account/connect/orcid")
    _orcid_authorize(test_client, ORCID_INFO)
    after = test_client.get("/api/v1/profile/me").get_json()

    assert before["orcid"] is None
    assert after["orcid"] == ORCID_INFO["sub"]
    assert after["name"] == "Grace"
