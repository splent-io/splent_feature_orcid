from splent_framework.fixtures.fixtures import *  # noqa: F401,F403

import pytest
from flask import redirect

# A sign-in with ORCID opens an account only where the product installs
# signup (identities' registration_is_open), which orcid does not require.
# The tests that open one run with signup, and the neutral app of the
# release gate holds it because the tests import it.
try:
    from splent_io.splent_feature_signup import signup_bp  # noqa: F401
except ImportError:  # a product without signup, which skips those tests
    pass


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "opens_accounts: opens an account through the provider, skipped on a "
        "product without signup",
    )


@pytest.fixture(autouse=True)
def _signup_it_needs(request):
    if request.node.get_closest_marker("opens_accounts") is None:
        return
    if "signup" not in request.getfixturevalue("test_app").blueprints:
        pytest.skip("this product does not install signup")


#: Who signs in, unless a test says otherwise: what ORCID's userinfo
#: endpoint answers for an iD with a valid check digit.
USERINFO = {
    "sub": "0000-0002-1825-0097",
    "given_name": "Grace",
    "family_name": "Hopper",
}


class _Response:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class FakeOrcid:
    """ORCID as the tests make it answer, without leaving the process.

    ``userinfo`` is what /oauth/userinfo returns and ``status`` its HTTP
    status. ``token_error`` makes the token exchange fail, as a forged or
    replayed callback does. ``requests`` keeps the addresses asked for, and
    ``redirect_uri`` the callback the sign-in sent ORCID.
    """

    def __init__(self):
        self.userinfo = dict(USERINFO)
        self.status = 200
        self.token_error = None
        self.requests = []
        self.redirect_uri = None

    def client(self):
        fake = self

        class Client:
            def authorize_redirect(self, redirect_uri):
                from splent_io.splent_feature_orcid.services import base_url

                fake.redirect_uri = redirect_uri
                return redirect(f"{base_url()}/oauth/authorize")

            def authorize_access_token(self):
                if fake.token_error is not None:
                    raise fake.token_error
                return {"access_token": "token", "orcid": fake.userinfo.get("sub")}

            def get(self, url, token=None):
                fake.requests.append(url)
                return _Response(fake.status, fake.userinfo)

        return Client()


@pytest.fixture
def orcid(test_app, monkeypatch):
    """ORCID configured, and simulated: the flow's OAuth client is the
    fake one for the length of the test."""
    fake = FakeOrcid()
    monkeypatch.setitem(test_app.config, "ORCID_CLIENT_ID", "APP-TEST")
    monkeypatch.setitem(test_app.config, "ORCID_CLIENT_SECRET", "secret")
    # ORCID itself, whatever the product's .env says. A test that wants
    # the sandbox sets it.
    monkeypatch.setitem(test_app.config, "ORCID_BASE_URL", "https://orcid.org")
    monkeypatch.setattr(
        "splent_io.splent_feature_identities.flow.oauth_client",
        lambda name, app=None: fake.client(),
    )
    return fake


class Mailbox(list):
    def to(self, address):
        return [mail for mail in self if mail[0] == address]


@pytest.fixture
def mailbox(test_app, monkeypatch):
    """The product's MailService, replaced by one that keeps what it is
    asked to send instead of reaching an SMTP server."""
    sent = Mailbox()

    class KeepingMailService:
        def send(self, to, subject, body, reply_to=None):
            sent.append((to, subject, body))
            return True

    monkeypatch.setitem(test_app.splent_services, "MailService", KeepingMailService)
    return sent
