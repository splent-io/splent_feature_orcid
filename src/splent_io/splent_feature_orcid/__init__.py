from splent_framework.assets.asset_registry import register_asset
from splent_framework.blueprints.base_blueprint import create_blueprint
from splent_framework.refinement import refine_model
from splent_framework.services.service_locator import register_service

from splent_io.splent_feature_orcid.models import UserProfileOrcidMixin
from splent_io.splent_feature_orcid.services import (
    OrcidService,
    register_orcid,
    register_orcid_payload,
)

orcid_bp = create_blueprint(__name__)


def init_feature(app):
    from splent_io.splent_feature_orcid.config import inject_config

    inject_config(app)
    # Which iDs are linked here, for a feature that credits them (dataset).
    register_service(app, "OrcidService", OrcidService)
    # ORCID on identities' registry: identities runs the sign-in, the
    # callback, the connect and the opening of new accounts.
    register_orcid(app)
    # get_orcid() on profile's UserProfile, declared in pyproject.toml
    # ([tool.splent.refinement]). The framework applies the declared
    # extension before this runs; calling it again is a no-op that keeps the
    # feature working where nothing reads the declaration (a script that
    # builds the app by hand).
    refine_model("UserProfile", UserProfileOrcidMixin)
    # The "orcid" key of profile's /api/v1/profile/me. An older profile,
    # which has neither the endpoint nor register_profile_payload, gets a
    # warning in the log instead of an ImportError at start.
    register_orcid_payload(app)
    # ORCID's colours on its button and its profile row, for the public
    # shell. The app shell gets the same file through layout.head.css.
    register_asset(
        "css", "orcid.assets", order=100, subfolder="css", filename="orcid.css"
    )


def inject_context_vars(app):
    return {}
