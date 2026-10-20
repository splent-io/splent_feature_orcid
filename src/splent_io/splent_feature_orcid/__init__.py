from splent_framework.blueprints.base_blueprint import create_blueprint
from splent_framework.refinement import refine_model
from splent_framework.services.service_locator import register_service

from splent_io.splent_feature_orcid.models import UserProfileOrcidMixin
from splent_io.splent_feature_orcid.services import (
    OrcidService,
    orcid_payload,
    register_orcid_client,
)
from splent_io.splent_feature_profile.payload import register_profile_payload

orcid_bp = create_blueprint(__name__)


def init_feature(app):
    from splent_io.splent_feature_orcid.config import inject_config

    inject_config(app)
    register_service(app, "OrcidService", OrcidService)
    register_orcid_client(app)
    refine_model("UserProfile", UserProfileOrcidMixin)
    # The "orcid" key of profile's /api/v1/profile/me.
    register_profile_payload(orcid_payload)


def inject_context_vars(app):
    return {}
