"""Whether ORCID may open an account, against any identities.

identities decides for every provider: a product without signup opens no
accounts. Its registration_is_open and closed_registration_message are new
in the release that ships with this one, so against an older identities
orcid asks the question itself and refuses in plain English instead of
raising AttributeError.
"""

from types import SimpleNamespace

import pytest
from flask import Blueprint, Flask

from splent_io.splent_feature_orcid.services import (
    CLOSED_REGISTRATION_FALLBACK,
    PROVIDER_NAME,
    new_account_refusal,
    opens_accounts,
)


def _app(with_signup):
    app = Flask(__name__)
    if with_signup:
        app.register_blueprint(Blueprint("signup", __name__))
    return app


class _Identities:
    """identities as released with this feature."""

    def __init__(self, open_):
        self.open = open_
        self.asked_for = []

    def registration_is_open(self):
        return self.open

    def closed_registration_message(self, provider):
        self.asked_for.append(provider)
        return f"closed for {provider}"


# An identities from before closed products: neither method.
OLD_IDENTITIES = SimpleNamespace()


def test_identities_decides_when_it_can():
    with _app(with_signup=True).app_context():
        assert opens_accounts(_Identities(open_=False)) is False
        assert opens_accounts(_Identities(open_=True)) is True


def test_the_refusal_is_identities_message_naming_orcid():
    identities = _Identities(open_=False)

    with _app(with_signup=False).app_context():
        assert new_account_refusal(identities) == "closed for ORCID"

    assert identities.asked_for == [PROVIDER_NAME] == ["ORCID"]


def test_an_open_product_refuses_nothing():
    with _app(with_signup=True).app_context():
        assert new_account_refusal(_Identities(open_=True)) is None


@pytest.mark.parametrize("with_signup, opens", [(True, True), (False, False)])
def test_an_older_identities_falls_back_to_signups_blueprint(with_signup, opens):
    with _app(with_signup).app_context():
        assert opens_accounts(OLD_IDENTITIES) is opens


def test_an_older_identities_still_refuses_in_a_closed_product():
    with _app(with_signup=False).app_context():
        assert new_account_refusal(OLD_IDENTITIES) == CLOSED_REGISTRATION_FALLBACK

    assert "administrator" in CLOSED_REGISTRATION_FALLBACK
