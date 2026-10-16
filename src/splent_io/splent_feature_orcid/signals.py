"""Signal handlers for splent_feature_orcid."""

from splent_framework.signals.signal_utils import connect_signal


@connect_signal("identity-disconnected", "splent_feature_orcid")
def on_identity_disconnected(sender, user, provider, provider_id, **kwargs):
    # Drop the profile's ORCID row too, or a later sign-in with the same iD
    # would still resolve this account through it.
    if provider != "orcid":
        return
    from splent_io.splent_feature_orcid.services import OrcidService

    OrcidService().forget(user, provider_id)
