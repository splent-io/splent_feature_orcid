"""HTTP tests for ORCID sign-in and the connect flow.

The OAuth boundary is mocked: OrcidService.orcid_client is replaced by a
fake client and get_orcid_user_info returns the userinfo the test chooses.
"""

import re
from types import SimpleNamespace
from unittest.mock import MagicMock, PropertyMock, patch

import pytest
from flask import redirect, render_template, url_for
from splent_framework.assets.asset_registry import get_assets
from splent_framework.hooks.template_hooks import get_template_hooks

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


# --- a product without signup ------------------------------------------


@pytest.fixture
def without_signup(test_app, monkeypatch):
    """The product as if it did not install signup, which opens
    registration. Its pages stay routed; only the check sees it gone."""
    monkeypatch.delitem(test_app.blueprints, "signup", raising=False)


def _flashes(test_client):
    with test_client.session_transaction() as sess:
        return [message for _category, message in sess.get("_flashes", [])]


def _in_spanish(test_client, test_app, monkeypatch):
    supported = list(test_app.config.get("BABEL_SUPPORTED_LOCALES") or ["en"])
    if "es" not in supported:
        monkeypatch.setitem(
            test_app.config, "BABEL_SUPPORTED_LOCALES", [*supported, "es"]
        )
    with test_client.session_transaction() as sess:
        sess["locale"] = "es"


def test_with_signup_an_unlinked_orcid_opens_an_account(test_client, test_app):
    if "signup" not in test_app.blueprints:
        pytest.skip("the product does not install signup")

    _orcid_authorize(
        test_client, ORCID_INFO, session_updates={"orcid_login_email": EMAIL}
    )

    assert _count_users(test_client) == 1
    assert _logged_in_user_id(test_client) is not None


def test_without_signup_an_unlinked_orcid_opens_no_account(test_client, without_signup):
    response = _orcid_authorize(
        test_client, ORCID_INFO, session_updates={"orcid_login_email": EMAIL}
    )

    assert response.status_code == 302
    assert response.location.endswith("/login")
    assert _count_users(test_client) == 0
    assert _logged_in_user_id(test_client) is None
    assert any("Ask an administrator for access" in m for m in _flashes(test_client))


def test_without_signup_the_refusal_comes_before_the_email_step(
    test_client, without_signup
):
    """No email is asked for an account that will not be opened."""
    response = _orcid_authorize(test_client, ORCID_INFO)

    assert "/orcid/login-email" not in response.location
    assert response.location.endswith("/login")
    assert _count_users(test_client) == 0


def test_without_signup_the_refusal_speaks_spanish(
    test_client, test_app, monkeypatch, without_signup
):
    _in_spanish(test_client, test_app, monkeypatch)

    _orcid_authorize(
        test_client, ORCID_INFO, session_updates={"orcid_login_email": EMAIL}
    )

    assert any("Pide acceso a un administrador" in m for m in _flashes(test_client))


def test_without_signup_a_linked_orcid_still_signs_in(test_client, without_signup):
    account_id = _signup_with_email(test_client)
    _login(test_client)
    test_client.get("/account/connect/orcid")
    _orcid_authorize(test_client, ORCID_INFO)
    test_client.get("/logout")

    response = _orcid_authorize(test_client, ORCID_INFO)

    assert response.status_code == 302
    assert _logged_in_user_id(test_client) == str(account_id)


def test_without_signup_orcid_can_still_be_connected(test_client, without_signup):
    account_id = _signup_with_email(test_client)
    _login(test_client)
    test_client.get("/account/connect/orcid")

    response = _orcid_authorize(test_client, ORCID_INFO)

    assert response.location.endswith("/profile/edit")
    assert _providers(test_client, account_id) == {"orcid"}


def test_without_signup_the_button_goes_straight_to_orcid(test_client, without_signup):
    block = _providers_block(
        test_client.get("/login").get_data(as_text=True), "login-providers"
    )

    assert "btn-orcid" in block
    assert "/orcid/login" in block
    assert "/orcid/login-email" not in block


def test_without_signup_the_sign_in_skips_the_email_step(test_client, without_signup):
    with patch.object(
        OrcidService,
        "orcid_client",
        new_callable=PropertyMock,
        return_value=_fake_client(),
    ):
        response = test_client.get("/orcid/login")

    assert response.status_code == 302
    assert response.location.startswith("https://orcid.org/oauth/authorize")


# --- ORCID's colours ------------------------------------------------------


def _tag_with_class(html, css_class):
    match = re.search(rf"<a\b[^>]*\b{css_class}\b[^>]*>", html, re.S)
    assert match, f"no element with {css_class}"
    return match.group(0)


def test_the_button_carries_no_inline_style(test_client):
    html = test_client.get("/login").get_data(as_text=True)

    assert "style=" not in _tag_with_class(html, "btn-orcid")


@pytest.mark.parametrize("linked", [False, True])
def test_the_profile_row_carries_no_inline_style(test_app, linked):
    identity = SimpleNamespace(provider_id=ORCID_INFO["sub"]) if linked else None

    with test_app.test_request_context():
        html = render_template("hooks/orcid_profile_row.html", identity=identity)

    assert 'data-identity="orcid"' in html
    assert "style=" not in html
    assert "#A6CE39" not in html.upper()


def test_the_stylesheet_is_registered_for_the_public_shell(test_app):
    with test_app.test_request_context():
        href = url_for("orcid.assets", subfolder="css", filename="orcid.css")

        assert any(asset.startswith(href) for asset in get_assets("css"))


def test_the_app_shell_loads_the_stylesheet(test_client):
    from splent_io.splent_feature_orcid.hooks import orcid_stylesheet

    assert orcid_stylesheet in get_template_hooks("layout.head.css")
    html = test_client.get("/login").get_data(as_text=True)

    assert "orcid.css" in html


def test_the_stylesheet_holds_orcids_green(test_client, test_app):
    with test_app.test_request_context():
        href = url_for("orcid.assets", subfolder="css", filename="orcid.css")

    response = test_client.get(href)

    assert response.status_code == 200
    css = response.get_data(as_text=True)
    assert ".btn.btn-orcid" in css
    assert "#a6ce39" in css
