"""HTTP tests for ORCID sign-in and the connect flow.

identities runs the round trip; these tests go through ORCID's own
addresses with ORCID simulated (conftest.py): the OAuth client the flow
gets answers the token exchange and /oauth/userinfo as the test chooses,
so everything from the button to the account is exercised.
"""

import re
from types import SimpleNamespace

import pytest
from flask import render_template, url_for
from splent_framework.assets.asset_registry import get_assets
from splent_framework.hooks.template_hooks import get_template_hooks

from splent_io.splent_feature_auth.repositories import UserRepository
from splent_io.splent_feature_auth.services import email_confirmation_installed
from splent_io.splent_feature_identities.repositories import (
    ExternalIdentityRepository,
)
from splent_io.splent_feature_profile.repositories import UserProfileRepository

EMAIL = "grace@example.com"
PASSWORD = "secret-123456"
# What the simulated ORCID answers for (conftest.py), a valid iD.
ORCID_ID = "0000-0002-1825-0097"
COMPLETE = "/account/complete-signup"


def _logged_in_user_id(test_client):
    """The id of the account the session is signed in to, or None. auth
    1.22 keeps "<id>:<session version>", and earlier ones the bare id."""
    with test_client.session_transaction() as sess:
        signed = sess.get("_user_id")
    return str(signed).split(":", 1)[0] if signed else None


def _signup_with_email(test_client):
    with test_client.application.app_context():
        user = UserRepository().create(email=EMAIL, password=PASSWORD, active=True)
        UserProfileRepository().create(user_id=user.id, name="Grace", surname="Hopper")
        return user.id


def _login(test_client):
    test_client.post("/login", data={"email": EMAIL, "password": PASSWORD})


def _orcid_round_trip(test_client, path="/orcid/login"):
    """The button, ORCID, and its callback."""
    test_client.get(path)
    return test_client.get("/orcid/authorize?code=x&state=y")


def _connect(test_client):
    return _orcid_round_trip(test_client, "/account/connect/orcid")


def _link(mailbox, email=EMAIL):
    """The path of the link identities mailed to ``email`` last, or None."""
    for _to, _subject, body in reversed(mailbox.to(email)):
        found = re.search(r"https?://[^/\s]+(/account/complete-signup/\S+)", body)
        if found:
            return found.group(1)
    return None


def _open_with_typed_address(test_client, mailbox, **form):
    """ORCID, the last step with a typed address, and, where the product
    confirms addresses, the link mailed to it and ORCID once more."""
    _orcid_round_trip(test_client)
    data = {"email": EMAIL, "name": "Grace", "surname": "Hopper", **form}
    response = test_client.post(COMPLETE, data=data)
    link = _link(mailbox, data["email"])
    if link is None:
        return response
    # The link opens a page with a button, which goes on to ORCID.
    test_client.post(link)
    return test_client.get("/orcid/authorize?code=x&state=y")


def _count_users(test_client):
    with test_client.application.app_context():
        return UserRepository().count()


def _providers(test_client, user_id):
    with test_client.application.app_context():
        return {
            i.provider for i in ExternalIdentityRepository().get_all_by_user(user_id)
        }


def _flashes(test_client):
    with test_client.session_transaction() as sess:
        return [message for _category, message in sess.get("_flashes", [])]


def _account(test_client, email=EMAIL):
    with test_client.application.app_context():
        users = UserRepository()
        return users.get_by_email(email, active=True) or users.get_by_email(
            email, active=False
        )


@pytest.fixture
def confirming(test_app):
    with test_app.app_context():
        if not email_confirmation_installed():
            pytest.skip("the product confirms no addresses")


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
    return "/orcid/login?next=/team" in html or "/orcid/login?next=%2Fteam" in html


def _signup_page(test_client, query=""):
    if "signup.show_signup_form" not in test_client.application.view_functions:
        pytest.skip("this product has no sign-up page")
    return test_client.get(f"/signup/{query}").get_data(as_text=True)


def test_login_page_offers_orcid(test_client):
    response = test_client.get("/login")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    block = _providers_block(html, "login-providers")
    assert 'href="/orcid/login"' in block
    assert "btn-orcid" in block
    # Under the button that logs in with a password.
    assert html.index('name="submit"') < html.index("btn-orcid")


def test_signup_page_offers_orcid_before_the_form(test_client):
    # The quick way in, first (UXA-47).
    html = _signup_page(test_client)

    block = _providers_block(html, "signup-providers")
    assert 'href="/orcid/login"' in block
    assert html.index("btn-orcid") < html.index('name="submit"')


def test_the_buttons_keep_where_the_reader_was_heading(test_client):
    login = test_client.get("/login?next=/team").get_data(as_text=True)
    signup = _signup_page(test_client, "?next=/team")

    assert _heading_to_team(_providers_block(login, "login-providers"))
    assert _heading_to_team(_providers_block(signup, "signup-providers"))


def test_the_buttons_drop_an_offsite_destination(test_client):
    login = test_client.get("/login?next=https://evil.example/").get_data(as_text=True)

    assert "btn-orcid" in login
    assert "evil.example" not in _providers_block(login, "login-providers")


def test_the_email_step_is_gone(test_client):
    """ORCID shares no verified address, and one typed before knowing
    whether an account will be opened served nobody. identities asks for
    it only when the sign-in opens a new account."""
    assert test_client.get("/orcid/login-email").status_code == 404
    assert test_client.post("/account/connect/orcid-with-email").status_code == 404


def test_the_button_goes_straight_to_orcid(test_client, orcid):
    response = test_client.get("/orcid/login")

    assert response.status_code == 302
    assert response.location == "https://orcid.org/oauth/authorize"
    # The callback registered with ORCID.
    assert orcid.redirect_uri.endswith("/orcid/authorize")


@pytest.mark.opens_accounts
def test_the_sandbox_is_a_setting(test_client, test_app, orcid, monkeypatch):
    monkeypatch.setitem(test_app.config, "ORCID_BASE_URL", "https://sandbox.orcid.org")

    response = _orcid_round_trip(test_client)

    assert test_client.get("/orcid/login").location == (
        "https://sandbox.orcid.org/oauth/authorize"
    )
    assert orcid.requests == ["https://sandbox.orcid.org/oauth/userinfo"]
    assert response.location.endswith(COMPLETE)


def test_without_credentials_orcid_is_not_available(test_client):
    response = test_client.get("/orcid/login")

    assert response.status_code == 302
    assert response.location.endswith("/login")
    assert _flashes(test_client) == ["Signing in with ORCID is not available here."]


# --- sign-in ------------------------------------------------------------


@pytest.mark.opens_accounts
def test_an_unlinked_orcid_asks_for_the_details_of_a_new_account(test_client, orcid):
    response = _orcid_round_trip(test_client)

    assert response.status_code == 302
    assert response.location.endswith(COMPLETE)
    assert _count_users(test_client) == 0

    html = test_client.get(COMPLETE).get_data(as_text=True)
    assert f"You signed in with ORCID as {ORCID_ID}" in html
    # ORCID verifies no address, so the person gives one.
    assert 'name="email"' in html
    assert 'value="Grace"' in html and 'value="Hopper"' in html


@pytest.mark.opens_accounts
def test_a_typed_address_opens_nothing_until_its_link_is_followed(
    test_client, orcid, mailbox, confirming
):
    _orcid_round_trip(test_client)

    response = test_client.post(
        COMPLETE, data={"email": EMAIL, "name": "Grace", "surname": "Hopper"}
    )

    assert response.location.endswith("/login")
    assert _account(test_client) is None
    assert _logged_in_user_id(test_client) is None
    [(_to, subject, body)] = mailbox.to(EMAIL)
    assert subject == "Confirm your address to open your account"
    # Whoever did not ask knows it from the iD.
    assert f"signed in with ORCID as {ORCID_ID}" in body
    assert any(f"We sent a link to {EMAIL}" in m for m in _flashes(test_client))


@pytest.mark.opens_accounts
def test_the_link_and_orcid_once_more_open_the_account(
    test_client, orcid, mailbox, confirming
):
    _orcid_round_trip(test_client)
    test_client.post(COMPLETE, data={"email": EMAIL, "name": "Grace", "surname": "H"})

    # The link opens a page with a button, and the button goes to ORCID.
    assert test_client.get(_link(mailbox)).status_code == 200
    following = test_client.post(_link(mailbox))
    assert following.location == "https://orcid.org/oauth/authorize"
    response = test_client.get("/orcid/authorize?code=x&state=y")

    account = _account(test_client)
    assert account.active is True
    assert _logged_in_user_id(test_client) == str(account.id)
    assert "/login" not in response.location
    assert _providers(test_client, account.id) == {"orcid"}
    with test_client.application.app_context():
        identity = ExternalIdentityRepository().get_by_provider_id("orcid", ORCID_ID)
        # The address was confirmed here: ORCID verified nothing.
        assert identity.provider_email_verified is None

    # And from then on ORCID signs in to it.
    test_client.get("/logout")
    _orcid_round_trip(test_client)
    assert _logged_in_user_id(test_client) == str(account.id)


@pytest.mark.opens_accounts
def test_the_link_with_another_orcid_opens_nothing(
    test_client, orcid, mailbox, confirming
):
    """Eve types Grace's address after signing in with her own iD. Grace
    follows the link and signs in with hers: no account holds Grace's
    address and Eve's iD."""
    orcid.userinfo["sub"] = "0000-0001-5109-3700"
    _orcid_round_trip(test_client)
    test_client.post(COMPLETE, data={"email": EMAIL, "name": "Eve", "surname": "X"})
    test_client.get("/logout")

    orcid.userinfo["sub"] = ORCID_ID
    test_client.post(_link(mailbox))
    response = test_client.get("/orcid/authorize?code=x&state=y")

    assert response.location.endswith(COMPLETE)
    assert _count_users(test_client) == 0
    assert _logged_in_user_id(test_client) is None


@pytest.mark.opens_accounts
def test_a_typed_address_with_an_account_is_answered_like_a_new_one(
    test_client, orcid, mailbox, confirming
):
    """Anyone can type someone else's email after an ORCID sign-in: they
    learn nothing, the holder gets the link that connects the ORCID iD, and
    no account or link is made until that link is followed."""
    account_id = _signup_with_email(test_client)

    _orcid_round_trip(test_client)
    response = test_client.post(
        COMPLETE, data={"email": EMAIL, "name": "Eve", "surname": "X"}
    )

    assert response.location.endswith("/login")
    assert _logged_in_user_id(test_client) is None
    assert _count_users(test_client) == 1
    assert _providers(test_client, account_id) == set()
    assert any(f"We sent a link to {EMAIL}" in m for m in _flashes(test_client))
    [(_to, subject, body)] = mailbox.to(EMAIL)
    assert "Connect ORCID to your account" in subject
    assert _link(mailbox) is not None


@pytest.mark.opens_accounts
def test_the_affiliation_orcid_gives_is_kept_where_the_profile_has_one(
    test_client, orcid, mailbox
):
    from splent_io.splent_feature_profile.models import UserProfile

    if "affiliation" not in UserProfile.__table__.columns:
        pytest.skip("no feature adds an affiliation to the profile")
    orcid.userinfo["affiliation"] = "Brown University"

    _orcid_round_trip(test_client)
    html = test_client.get(COMPLETE).get_data(as_text=True)
    assert 'value="Brown University"' in html
    _open_with_typed_address(test_client, mailbox, affiliation="Brown University")

    with test_client.application.app_context():
        profile = UserProfileRepository().get_by_column(
            "user_id", _account(test_client).id
        )[0]
        assert profile.affiliation == "Brown University"


def test_a_linked_orcid_signs_in_and_honours_a_safe_next_url(test_client, orcid):
    account_id = _signup_with_email(test_client)
    _login(test_client)
    _connect(test_client)
    test_client.get("/logout")

    response = _orcid_round_trip(test_client, "/orcid/login?next=/team")

    assert _logged_in_user_id(test_client) == str(account_id)
    assert response.location.endswith("/team")


def test_an_offsite_next_url_is_ignored(test_client, orcid):
    _signup_with_email(test_client)
    _login(test_client)
    _connect(test_client)
    test_client.get("/logout")

    response = _orcid_round_trip(test_client, "/orcid/login?next=https://evil.example/")

    assert "evil.example" not in response.location


@pytest.mark.opens_accounts
def test_a_repeated_callback_does_not_fork_the_account(test_client, orcid, mailbox):
    _open_with_typed_address(test_client, mailbox)
    test_client.get("/logout")
    _open_with_typed_address(test_client, mailbox, email="second@example.com")

    assert _count_users(test_client) == 1


def test_orcid_rate_limiting_is_told_and_opens_nothing(test_client, orcid):
    orcid.status = 429

    response = _orcid_round_trip(test_client)

    assert response.location.endswith("/login")
    assert _flashes(test_client) == [
        "ORCID is rate limiting requests. Please try again in a minute."
    ]


@pytest.mark.parametrize("sub", [None, "", "not-an-id", "0000-0002-1825-0098"])
def test_an_answer_without_a_valid_id_opens_nothing(test_client, orcid, sub):
    orcid.userinfo["sub"] = sub

    response = _orcid_round_trip(test_client)

    assert response.location.endswith("/login")
    assert _flashes(test_client) == ["ORCID did not say who you are. Please try again."]


def test_a_callback_orcid_does_not_confirm_signs_nobody_in(test_client, orcid):
    orcid.token_error = ValueError("mismatching_state")

    response = _orcid_round_trip(test_client)

    assert response.location.endswith("/login")
    assert _logged_in_user_id(test_client) is None


# --- connect flow -------------------------------------------------------


def test_connect_orcid_requires_login(test_client):
    response = test_client.get("/account/connect/orcid")

    assert response.status_code == 302
    assert "/login" in response.location


def test_connect_orcid_while_logged_in_with_email(test_client, orcid):
    account_id = _signup_with_email(test_client)
    _login(test_client)

    response = _connect(test_client)

    assert response.status_code == 302
    assert response.location.endswith("/profile/edit")
    assert _count_users(test_client) == 1
    assert _providers(test_client, account_id) == {"orcid"}
    with test_client.application.app_context():
        profile = UserRepository().get_by_id(account_id).profile
        assert profile.get_orcid() == ORCID_ID


@pytest.mark.opens_accounts
def test_disconnecting_orcid_stops_it_from_signing_in_to_the_account(
    test_client, orcid
):
    account_id = _signup_with_email(test_client)
    _login(test_client)
    _connect(test_client)

    response = test_client.post(f"/account/disconnect/orcid/{ORCID_ID}")
    assert response.status_code == 302
    with test_client.application.app_context():
        assert UserRepository().get_by_id(account_id).profile.get_orcid() is None
    assert _providers(test_client, account_id) == set()

    test_client.get("/logout")
    response = _orcid_round_trip(test_client)

    assert response.location.endswith(COMPLETE)
    assert _logged_in_user_id(test_client) is None


# --- edit profile -------------------------------------------------------


def test_profile_offers_connect_orcid_until_it_is_linked(test_client, orcid):
    _signup_with_email(test_client)
    _login(test_client)

    body = test_client.get("/profile/edit").data.decode()
    assert "/account/connect/orcid" in body
    # The modal that asked for an address to connect with is gone.
    assert "orcidEmailModal" not in body

    _connect(test_client)

    body = test_client.get("/profile/edit").data.decode()
    assert '/account/connect/orcid"' not in body
    sections = _sections(body)
    assert ORCID_ID in sections
    assert 'data-provider="orcid"' in sections


def test_the_linked_id_is_a_link_to_its_record(test_client, orcid):
    _signup_with_email(test_client)
    _login(test_client)
    _connect(test_client)

    sections = _sections(test_client.get("/profile/edit").data.decode())

    assert f'href="https://orcid.org/{ORCID_ID}"' in sections
    assert 'rel="noopener noreferrer"' in sections


def test_a_sandbox_id_links_to_the_sandbox(test_client, test_app, orcid, monkeypatch):
    monkeypatch.setitem(test_app.config, "ORCID_BASE_URL", "https://sandbox.orcid.org")
    _signup_with_email(test_client)
    _login(test_client)
    _connect(test_client)

    sections = _sections(test_client.get("/profile/edit").data.decode())

    assert f'href="https://sandbox.orcid.org/{ORCID_ID}"' in sections


def test_the_identities_page_links_the_id_too(test_client, orcid):
    _signup_with_email(test_client)
    _login(test_client)
    _connect(test_client)

    html = test_client.get("/account/identities").get_data(as_text=True)

    assert f'href="https://orcid.org/{ORCID_ID}"' in html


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


def test_profile_me_sends_the_orcid_id_once_it_is_linked(test_client, orcid):
    _signup_with_email(test_client)
    _login(test_client)

    before = test_client.get("/api/v1/profile/me").get_json()
    _connect(test_client)
    after = test_client.get("/api/v1/profile/me").get_json()

    assert before["orcid"] is None
    assert after["orcid"] == ORCID_ID
    assert after["name"] == "Grace"


# --- a product without signup ------------------------------------------


@pytest.fixture
def without_signup(test_app, monkeypatch):
    """The product as if it did not install signup, which opens
    registration. Its pages stay routed; only the check sees it gone."""
    monkeypatch.delitem(test_app.blueprints, "signup", raising=False)


def _in_spanish(test_client, test_app, monkeypatch):
    supported = list(test_app.config.get("BABEL_SUPPORTED_LOCALES") or ["en"])
    if "es" not in supported:
        monkeypatch.setitem(
            test_app.config, "BABEL_SUPPORTED_LOCALES", [*supported, "es"]
        )
    with test_client.session_transaction() as sess:
        sess["locale"] = "es"


def test_without_signup_an_unlinked_orcid_opens_no_account(
    test_client, orcid, without_signup
):
    response = _orcid_round_trip(test_client)

    assert response.status_code == 302
    assert response.location.endswith("/login")
    assert _count_users(test_client) == 0
    assert _logged_in_user_id(test_client) is None
    assert any("Ask an administrator for access" in m for m in _flashes(test_client))


def test_without_signup_the_refusal_speaks_spanish(
    test_client, test_app, monkeypatch, orcid, without_signup
):
    _in_spanish(test_client, test_app, monkeypatch)

    _orcid_round_trip(test_client)

    assert any("Pide acceso a un administrador" in m for m in _flashes(test_client))


def test_without_signup_a_linked_orcid_still_signs_in(
    test_client, orcid, without_signup
):
    account_id = _signup_with_email(test_client)
    _login(test_client)
    _connect(test_client)
    test_client.get("/logout")

    response = _orcid_round_trip(test_client)

    assert response.status_code == 302
    assert _logged_in_user_id(test_client) == str(account_id)


def test_without_signup_orcid_can_still_be_connected(
    test_client, orcid, without_signup
):
    account_id = _signup_with_email(test_client)
    _login(test_client)

    response = _connect(test_client)

    assert response.location.endswith("/profile/edit")
    assert _providers(test_client, account_id) == {"orcid"}


# --- ORCID's colours ------------------------------------------------------


def _tag_with_class(html, css_class):
    match = re.search(rf"<a\b[^>]*\b{css_class}\b[^>]*>", html, re.S)
    assert match, f"no element with {css_class}"
    return match.group(0)


def test_the_button_carries_no_inline_style(test_client):
    html = test_client.get("/login").get_data(as_text=True)

    assert "style=" not in _tag_with_class(html, "btn-orcid")


@pytest.mark.opens_accounts
def test_an_account_orcid_opened_sets_a_password_before_disconnecting_it(
    test_client, orcid, mailbox
):
    """Nobody knows its password, so ORCID is its only way in: the row
    offers a password first, and the disconnect is refused."""
    _open_with_typed_address(test_client, mailbox)
    account = _account(test_client)
    assert account.has_usable_password is False

    page = test_client.get("/profile/edit").get_data(as_text=True)
    refused = test_client.post(f"/account/disconnect/orcid/{ORCID_ID}")

    assert "data-set-password-first" in page
    assert "orcid-identity__disconnect" not in page
    assert refused.location.endswith("/account#password")
    assert _providers(test_client, account.id) == {"orcid"}


@pytest.mark.parametrize("can_disconnect", [False, True])
def test_the_row_offers_a_password_before_the_last_way_in(test_app, can_disconnect):
    with test_app.test_request_context():
        html = render_template(
            "hooks/orcid_profile_row.html",
            identity=SimpleNamespace(provider_id=ORCID_ID),
            orcid_url=f"https://orcid.org/{ORCID_ID}",
            can_disconnect=can_disconnect,
        )

    assert ("orcid-identity__disconnect" in html) is can_disconnect
    assert ("data-set-password-first" in html) is not can_disconnect


@pytest.mark.parametrize("linked", [False, True])
def test_the_profile_row_carries_no_inline_style(test_app, linked):
    identity = SimpleNamespace(provider_id=ORCID_ID) if linked else None

    with test_app.test_request_context():
        html = render_template(
            "hooks/orcid_profile_row.html",
            identity=identity,
            orcid_url=f"https://orcid.org/{ORCID_ID}" if linked else None,
        )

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
