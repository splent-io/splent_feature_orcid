"""ORCID, as identities' OAuth flow sees it.

identities runs the sign-in, the callback, the connect and the opening of
a new account for every provider. What only ORCID knows is here: its
endpoints under ORCID_BASE_URL (the sandbox in development and tests), its
scope (ORCID_SCOPE), and how to read who signed in from its userinfo
endpoint. ORCID verifies no address it could hand over, so a new account
always asks for one, which counts as not verified until its holder follows
the link identities mails to it.
"""

import re
from importlib import import_module

from flask import current_app
from flask_babel import gettext as _

from splent_io.splent_feature_identities.oauth import (
    OAuthProvider,
    ProviderAccount,
    ProviderError,
    fetch_json,
    register_oauth_provider,
)
from splent_io.splent_feature_identities.services import IdentitiesService

PROVIDER = "orcid"
# The name people know the provider by, in the messages they read.
PROVIDER_NAME = "ORCID"
#: Where ORCID lives when ORCID_BASE_URL says nothing.
DEFAULT_BASE_URL = "https://orcid.org"
#: What the sign-in asks ORCID for when ORCID_SCOPE says nothing: the iD and
#: the name, which is all a sign-in needs.
DEFAULT_SCOPE = "/authenticate"

# An iD: four groups of four characters, the last one a check digit or X.
_ORCID_ID = re.compile(r"^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$")

# What ORCID says about a person, by the profile field it starts. A field
# no installed feature asks for (affiliation without academic_profile) is
# simply not on the form.
PROFILE_CLAIMS = {
    "given_name": "name",
    "family_name": "surname",
    "affiliation": "affiliation",
}


def base_url(config=None) -> str:
    """ORCID_BASE_URL without its trailing slash."""
    config = config if config is not None else current_app.config
    return (config.get("ORCID_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")


def normalize_orcid(value) -> str | None:
    """``value`` as an ORCID iD (0000-0002-1825-0097), or None when it is not one.

    An iD written as its URL (https://orcid.org/0000-...) is accepted, an x
    check character is written X, and the check digit (ISO 7064 11,2) has
    to be right.
    """
    if not isinstance(value, str):
        return None
    candidate = value.strip().rsplit("/", 1)[-1].upper()
    if not _ORCID_ID.match(candidate):
        return None
    digits = candidate.replace("-", "")
    total = 0
    for digit in digits[:-1]:
        total = (total + int(digit)) * 2
    check = (12 - total % 11) % 11
    expected = "X" if check == 10 else str(check)
    return candidate if digits[-1] == expected else None


def fetch_orcid_account(client, token) -> ProviderAccount:
    """Who signed in, from ORCID's userinfo endpoint."""
    provider = orcid_provider()
    data = fetch_json(client, provider, f"{base_url()}/oauth/userinfo", token)
    orcid_id = normalize_orcid((data or {}).get("sub"))
    if orcid_id is None:
        current_app.logger.warning("ORCID userinfo without a valid iD in 'sub'")
        raise ProviderError(
            _(
                "%(provider)s did not say who you are. Please try again.",
                provider=PROVIDER_NAME,
            )
        )
    details = {}
    for claim, field in PROFILE_CLAIMS.items():
        value = data.get(claim)
        if isinstance(value, str) and value.strip():
            details[field] = " ".join(value.split())
    return ProviderAccount(provider_id=orcid_id, username=orcid_id, details=details)


def orcid_url(identity) -> str:
    """Where the linked iD can be seen, on the ORCID the product signs in
    with (the sandbox's iDs only exist on the sandbox)."""
    return f"{base_url()}/{identity.provider_id}"


def orcid_provider(config=None) -> OAuthProvider:
    """ORCID as a provider of identities' flow, on ORCID_BASE_URL and with
    ORCID_SCOPE."""
    config = config if config is not None else current_app.config
    base = base_url(config)
    return OAuthProvider(
        name=PROVIDER,
        label=PROVIDER_NAME,
        authorize_url=f"{base}/oauth/authorize",
        access_token_url=f"{base}/oauth/token",
        callback_endpoint="orcid.authorize",
        client_id_setting="ORCID_CLIENT_ID",
        client_secret_setting="ORCID_CLIENT_SECRET",
        fetch_account=fetch_orcid_account,
        scope=(config.get("ORCID_SCOPE") or DEFAULT_SCOPE).strip(),
        client_kwargs={"token_endpoint_auth_method": "client_secret_post"},
        account_url=orcid_url,
    )


def register_orcid(app) -> None:
    """Register ORCID on identities' registry, once per app."""
    register_oauth_provider(app, orcid_provider(app.config))


def orcid_of(user_id) -> str | None:
    """The ORCID iD linked to the account, or None."""
    identity = IdentitiesService().identity_of(user_id, PROVIDER)
    return identity.provider_id if identity else None


class OrcidRepository:
    """The ORCID iDs linked to accounts here, read from identities'
    external_identity. The feature keeps no table of its own."""

    def get_by_orcid_id(self, orcid_id: str):
        """The ORCID identity the iD is linked as, or None."""
        return IdentitiesService().get_identity(PROVIDER, orcid_id)


class OrcidService:
    """The ORCID iDs this product can vouch for, for other features.

    An iD is linked here only once its holder signed in with it through
    ORCID, so a feature that lets someone credit an iD (dataset's upload
    API) asks is_linked() first, and never imports this feature: it finds
    the service through the locator, and does without it when ORCID is not
    installed. ``repository.get_by_orcid_id`` is what dataset 0.1 calls.
    """

    def __init__(self):
        self.repository = OrcidRepository()

    def is_linked(self, orcid_id) -> bool:
        """Whether the iD (as written, or as its URL) is linked to an
        account here."""
        normalized = normalize_orcid(orcid_id)
        return (
            normalized is not None
            and self.repository.get_by_orcid_id(normalized) is not None
        )

    def orcid_of(self, user_id) -> str | None:
        return orcid_of(user_id)


def from_profile(module: str, name: str):
    """profile's ``name`` from its ``module``, None when it has none.

    register_profile_payload is newer than some profiles a product may
    still pin. An older one has no payload module at all, so it is looked
    up here rather than imported at the top of the file, where it would
    stop the product from starting.

    Only a missing module or a missing name means an older profile. An
    import that fails inside profile's module (a dependency it cannot
    import, an error in its code) is raised as it is, so it is not taken
    for an older profile and hidden.
    """
    qualified = f"splent_io.splent_feature_profile.{module}"
    try:
        found = import_module(qualified)
    except ModuleNotFoundError as e:
        if e.name != qualified:
            raise
        return None
    return getattr(found, name, None)


def orcid_payload(user, profile) -> dict:
    """The account's ORCID iD for /api/v1/profile/me, None when it has none.

    A form that fills in the author of a deposit reads it from there.
    """
    return {"orcid": orcid_of(profile.user_id)}


def register_orcid_payload(app) -> bool:
    """Add the "orcid" key to profile's /api/v1/profile/me.

    An older profile has no register_profile_payload (see from_profile):
    the key is left out with a warning and the rest of ORCID works.
    Answers whether the key was added.
    """
    register = from_profile("payload", "register_profile_payload")
    if register is None:
        app.logger.warning(
            "The installed profile has no register_profile_payload, so the "
            "ORCID iD is left out of /api/v1/profile/me"
        )
        return False
    register(orcid_payload)
    return True
