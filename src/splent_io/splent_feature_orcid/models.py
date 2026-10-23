from splent_io.splent_feature_identities.models import ExternalIdentity


class UserProfileOrcidMixin:
    """profile.get_orcid(), applied to profile's UserProfile.

    Dataset authors and the API read it. Methods only, no columns: the iD is
    the account's ORCID identity in identities' external_identity, the one
    record of who signs in with which provider account.
    """

    def get_orcid(self):
        identity = ExternalIdentity.query.filter_by(
            user_id=self.user_id, provider="orcid"
        ).first()
        return identity.provider_id if identity else None
