"""The product's boot reads orcid's refinement of UserProfile from its
declaration, so it checks it against the other refiners of the model and
logs no "without declaring it" warning."""

from splent_framework.refinement.registry import get_registry

from splent_io.splent_feature_profile.models import UserProfile


def test_the_boot_knows_the_declared_refinement(test_app):
    entry = get_registry().declared("splent_feature_orcid", "model", "UserProfile")

    assert entry is not None
    assert entry.replacement == "UserProfileOrcidMixin"


def test_user_profile_answers_get_orcid(test_app):
    assert callable(getattr(UserProfile, "get_orcid", None))
