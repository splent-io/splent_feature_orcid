"""orcid's get_orcid() on profile's UserProfile is a declared refinement.

Applied without a declaration, the boot warns on every start and checks it
against no other refiner of UserProfile. Declared in pyproject.toml, the
framework applies it from this feature's models module, and the product's
checks see it next to the other refiners of the model.
"""

import tomllib
from pathlib import Path

import splent_io.splent_feature_orcid as orcid
import splent_io.splent_feature_profile as profile
from splent_framework.refinement.parser import parse_extensible, parse_refinement
from splent_framework.refinement.validator import validate_refinements

from splent_io.splent_feature_orcid import models as orcid_models
from splent_io.splent_feature_orcid.models import UserProfileOrcidMixin

ORCID = "splent_feature_orcid"
PROFILE = "splent_feature_profile"


def _splent_table(package) -> dict:
    """[tool.splent] of a feature, from the pyproject.toml beside its src."""
    root = Path(package.__file__).resolve().parents[3]
    with open(root / "pyproject.toml", "rb") as f:
        return tomllib.load(f)["tool"]["splent"]


def test_the_profile_refinement_is_declared():
    config = parse_refinement(_splent_table(orcid).get("refinement", {}))

    assert config is not None
    assert config.refines == PROFILE
    assert [(m.target, m.mixin) for m in config.extends_models] == [
        ("UserProfile", "UserProfileOrcidMixin")
    ]


def test_the_declared_mixin_is_the_one_in_the_models_module():
    # The framework takes it from <feature>.models by the declared name.
    config = parse_refinement(_splent_table(orcid)["refinement"])

    for model in config.extends_models:
        assert getattr(orcid_models, model.mixin) is UserProfileOrcidMixin


def test_profile_offers_user_profile_to_extend():
    config = parse_refinement(_splent_table(orcid)["refinement"])
    contract = _splent_table(profile)["contract"]["extensible"]

    errors = validate_refinements(
        {ORCID: config},
        {PROFILE: parse_extensible(contract)},
        {ORCID, PROFILE},
    )

    assert errors == []
