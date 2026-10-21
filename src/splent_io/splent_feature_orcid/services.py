import secrets
from importlib import import_module

from flask import current_app
from splent_framework.services.BaseService import BaseService
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_auth.repositories import UserRepository
from splent_io.splent_feature_identities.oauth import oauth_for
from splent_io.splent_feature_identities.services import IdentitiesService
from splent_io.splent_feature_orcid.repositories import OrcidRepository
from splent_io.splent_feature_profile.models import UserProfile
from splent_io.splent_feature_profile.repositories import UserProfileRepository


def from_profile(module: str, name: str):
    """profile's ``name`` from its ``module``, None when it has none.

    profile_columns and register_profile_payload are new in the profile
    released with this version of orcid. An older profile has neither (and
    no payload module at all), so they are looked up here rather than
    imported at the top of the file, where they would stop the product
    from starting.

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


def table_columns() -> set[str]:
    """UserProfile's columns read from its table, its refiners' included.

    What profile_columns answers, for an older profile that has no such
    function.
    """
    return {column.key for column in UserProfile.__table__.columns}


def resolve_profile_columns():
    """profile's profile_columns, or table_columns when profile is older."""
    return from_profile("services", "profile_columns") or table_columns


# Looked up, not imported: an older profile has no profile_columns and the
# import would stop the product from starting (see from_profile).
profile_columns = resolve_profile_columns()

PROVIDER = "orcid"
# The name people know the provider by, in the messages they read.
PROVIDER_NAME = "ORCID"

# The refusal in a product without signup, when identities is too old to
# word it (see new_account_refusal).
CLOSED_REGISTRATION_FALLBACK = (
    "New accounts are opened by an administrator. Ask an administrator for access."
)

# What ORCID says about a person beyond the name, by the profile column that
# keeps it. profile has none of these columns itself. A feature that adds one
# to UserProfile (academic_profile adds affiliation) gets it filled when an
# account is created through ORCID, and a product without one does not keep
# it.
PROFILE_CLAIMS = {"affiliation": "affiliation"}


def profile_extras(user_info) -> dict:
    """The ORCID claims the product's profile has a column for.

    Asked of profile's own list of columns, so this works whichever feature
    added the column. A claim that is missing, empty or not text is stored
    as no value at all.
    """
    columns = profile_columns()
    extras = {}
    for claim, column in PROFILE_CLAIMS.items():
        if column in columns:
            value = user_info.get(claim)
            value = value.strip() if isinstance(value, str) else ""
            extras[column] = _fit_column(value, column) or None
    return extras


def _fit_column(value: str, column: str) -> str:
    # Cut to what the column holds: a long claim must not stop the account
    # from being created.
    found = UserProfile.__table__.columns.get(column)
    length = getattr(getattr(found, "type", None), "length", None)
    return value[:length] if length else value


def opens_accounts(identities=None) -> bool:
    """Whether signing in with ORCID may open a new account here.

    identities decides, for every provider alike: only a product that
    installs signup opens accounts. registration_is_open is new in the
    identities released with this version of orcid. Against an older
    identities, which has no such method, the same question is asked here
    (is signup's blueprint registered) instead of raising AttributeError.
    """
    identities = IdentitiesService() if identities is None else identities
    if hasattr(identities, "registration_is_open"):
        return identities.registration_is_open()
    return "signup" in current_app.blueprints


def new_account_refusal(identities=None) -> str | None:
    """None when signing in with ORCID may open an account here, otherwise
    the translated message that refuses it.

    The message is identities', the same for every provider.
    closed_registration_message is new in the identities released with this
    version of orcid, so against an older one, which has no such method,
    the refusal is a plain English sentence instead of an AttributeError.
    """
    identities = IdentitiesService() if identities is None else identities
    if opens_accounts(identities):
        return None
    if hasattr(identities, "closed_registration_message"):
        return identities.closed_registration_message(PROVIDER_NAME)
    return CLOSED_REGISTRATION_FALLBACK


def orcid_payload(user, profile) -> dict:
    """The profile's ORCID iD for /api/v1/profile/me, None when it has none.

    A form that fills in the author of a deposit reads it from there.
    """
    record = OrcidRepository().get_by_profile_id(profile.id)
    return {"orcid": record.orcid_id if record else None}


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


def register_orcid_client(app):
    """Register ORCID on the product's Authlib registry, once per app."""
    oauth_for(app).register(
        name=PROVIDER,
        client_id=app.config.get("ORCID_CLIENT_ID") or None,
        client_secret=app.config.get("ORCID_CLIENT_SECRET") or None,
        access_token_url="https://orcid.org/oauth/token",
        authorize_url="https://orcid.org/oauth/authorize",
        client_kwargs={
            "scope": "/authenticate",
            "token_endpoint_auth_method": "client_secret_post",
        },
    )
    if not app.config.get("ORCID_CLIENT_ID") or not app.config.get(
        "ORCID_CLIENT_SECRET"
    ):
        app.logger.warning(
            "ORCID_CLIENT_ID/ORCID_CLIENT_SECRET not configured; ORCID login disabled"
        )


class OrcidService(BaseService):
    def __init__(self):
        super().__init__(OrcidRepository())
        self.user_repository = UserRepository()
        self.user_profile_repository = UserProfileRepository()
        self.identities = IdentitiesService()

    @property
    def orcid_client(self):
        return oauth_for(current_app).create_client(PROVIDER)

    def opens_accounts(self) -> bool:
        return opens_accounts(self.identities)

    def new_account_refusal(self) -> str | None:
        return new_account_refusal(self.identities)

    def get_orcid_user_info(self, token):
        try:
            resp = self.orcid_client.get(
                "https://orcid.org/oauth/userinfo", token=token
            )
        except Exception as exc:
            current_app.logger.exception("ORCID userinfo request failed: %s", exc)
            return None, "Could not reach ORCID. Please try again."

        if not resp:
            current_app.logger.error("ORCID userinfo empty response")
            return None, "ORCID did not return user information. Please try again."

        if resp.status_code != 200:
            current_app.logger.error(
                "ORCID userinfo failed (%s): %s",
                resp.status_code,
                getattr(resp, "text", None),
            )
            if resp.status_code == 429:
                return (
                    None,
                    "ORCID is rate-limiting requests. Please try again in a minute.",
                )
            return None, "ORCID user information request failed. Please try again."

        data = resp.json() or {}
        orcid_id = (data.get("sub") or "").strip()
        if not orcid_id:
            current_app.logger.error("ORCID userinfo missing 'sub': %s", data)
            return None, "ORCID did not provide an ORCID iD. Please try again."

        return data, None

    def _existing_user_for_orcid(self, orcid_id: str):
        orcid_record = self.repository.get_by_orcid_id(orcid_id)
        if not orcid_record:
            return None, orcid_record
        profile = self.user_profile_repository.get_by_id(orcid_record.profile_id)
        user = self.user_repository.get_by_id(profile.user_id) if profile else None
        return user, orcid_record

    def get_linked_user(self, orcid_id: str):
        """Return the account this ORCID iD is already linked to, if any.

        Accounts created before external identities existed only have the
        ``Orcid`` row; they are resolved through it and get the missing
        identity row backfilled.
        """
        identity = self.identities.get_identity(PROVIDER, orcid_id)
        if identity and identity.user_id:
            return self.user_repository.get_by_id(identity.user_id)

        user, _ = self._existing_user_for_orcid(orcid_id)
        if user and not identity:
            self.identities.add_identity(
                user.id, PROVIDER, orcid_id, provider_username=orcid_id
            )
        return user

    def get_or_create_user(self, user_info, email=None):
        if not user_info:
            return None, "Missing ORCID user information."

        orcid_id = (user_info.get("sub") or "").strip()
        try:
            if not orcid_id:
                return None, "Missing ORCID iD."

            given_name = (user_info.get("given_name") or "").strip()
            family_name = (user_info.get("family_name") or "").strip()

            # 1. An account already linked to this ORCID iD
            user = self.get_linked_user(orcid_id)
            if user:
                return user, None

            # 2. A product without signup is closed: an administrator opens
            # its accounts, and ORCID is not a way around that. Asked before
            # the email, so the refusal says nothing about who has an account.
            refusal = self.new_account_refusal()
            if refusal:
                return None, refusal

            # 3. Never link to an existing account by email: nothing proves the
            # person owns it (the email is typed by hand), so doing it would let
            # anyone with an ORCID sign in as someone else. Linking goes through
            # the connect flow, where the account holder is already signed in.
            if self.identities.email_in_use(email):
                return None, (
                    "An account with this email already exists. Sign in with your usual method "
                    "and connect ORCID from your profile."
                )

            # 4. Create new user
            user = self.user_repository.create(
                commit=False,
                email=email,
                password=secrets.token_urlsafe(24),
                active=True,
            )
            profile = self.user_profile_repository.create(
                commit=False,
                user_id=user.id,
                name=given_name,
                surname=family_name,
                **profile_extras(user_info),
            )
            self.repository.create(
                commit=False, orcid_id=orcid_id, profile_id=profile.id
            )
            self.identities.add_identity(
                user.id,
                PROVIDER,
                orcid_id,
                provider_username=orcid_id,
                email=email,
                commit=False,
            )
            self.repository.session.commit()
            return user, None

        except IntegrityError as exc:
            current_app.logger.warning(
                "IntegrityError creating ORCID user (%s): %s", orcid_id, exc
            )
            self.repository.session.rollback()
            user, _ = self._existing_user_for_orcid(orcid_id)
            if user:
                return user, None
            return (
                None,
                "Could not create your account due to a concurrency issue. Please try again.",
            )

        except SQLAlchemyError as exc:
            current_app.logger.exception(
                "Database error creating ORCID user (%s): %s", orcid_id, exc
            )
            self.repository.session.rollback()
            return (
                None,
                "Could not create your account due to a database error. Please try again.",
            )

    def link_identity(self, user: User, user_info, email=None):
        """Attach an ORCID identity to an already-authenticated user.

        Writes both the identity row and the ``Orcid`` domain row so the
        connect flow leaves the account in the same shape an ORCID login
        would, and a future ORCID login resolves this account by orcid_id.
        """
        orcid_id = (user_info.get("sub") or "").strip()
        if not orcid_id:
            return None, "Missing ORCID iD."

        email = (email or user_info.get("email") or "").strip().lower() or None

        existing = self.identities.get_identity(PROVIDER, orcid_id)
        if existing and existing.user_id and existing.user_id != user.id:
            return None, "This ORCID iD is already linked to another account."

        try:
            if not existing:
                self.identities.add_identity(
                    user.id,
                    PROVIDER,
                    orcid_id,
                    provider_username=orcid_id,
                    email=email,
                    commit=False,
                )
            profile = getattr(user, "profile", None)
            if profile and not self.repository.get_by_orcid_id(orcid_id):
                self.repository.create(
                    commit=False, orcid_id=orcid_id, profile_id=profile.id
                )
            self.repository.session.commit()
            return user, None
        except (IntegrityError, SQLAlchemyError) as exc:
            current_app.logger.warning("Could not link ORCID %s: %s", orcid_id, exc)
            self.repository.session.rollback()
            return None, "Could not connect ORCID. Please try again."

    def forget(self, user: User, orcid_id: str) -> None:
        """Drop the profile's ORCID row after the identity was disconnected."""
        record = self.repository.get_by_orcid_id(orcid_id)
        profile = getattr(user, "profile", None)
        if record and profile and record.profile_id == profile.id:
            self.repository.delete(record.id)
