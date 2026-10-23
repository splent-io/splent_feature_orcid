"""ORCID's addresses, on identities' one OAuth flow.

/orcid/authorize is the callback registered with ORCID, so it keeps its
address and endpoint whatever the flow does (uvlhub's frozen URLs list it).
"""

from splent_io.splent_feature_auth.decorators import login_required
from splent_io.splent_feature_identities.flow import (
    begin_connect,
    begin_sign_in,
    finish,
)
from splent_io.splent_feature_orcid import orcid_bp
from splent_io.splent_feature_orcid.services import PROVIDER


@orcid_bp.route("/orcid/login")
def login():
    return begin_sign_in(PROVIDER)


@orcid_bp.route("/orcid/authorize")
def authorize():
    return finish(PROVIDER)


@orcid_bp.route("/account/connect/orcid")
@login_required
def connect_orcid():
    return begin_connect(PROVIDER)
