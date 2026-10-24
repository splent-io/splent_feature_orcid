"""Template hooks for splent_feature_orcid.

ORCID offers itself on the login page (auth's auth.login.providers) and on
the sign-up page when the product has one (signup's signup.providers), after
GitHub. On the edit-profile page it shows the linked iD, as a link to it on
ORCID, or a "Connect ORCID" link, as a section of its own (profile's
profile.edit.sections).

Every slot is filled by name, so a product without signup simply has no
sign-up page to show the button on. The button goes straight to ORCID:
identities asks for an address afterwards, and only when the sign-in opens
a new account.

ORCID's colours are in assets/css/orcid.css. The public shell loads it from
the asset registry (see __init__.py), and the app shell, which does not
render the registry, through its layout.head.css slot.
"""

from flask import render_template, request, url_for
from flask_login import current_user
from markupsafe import Markup

from splent_framework.hooks.template_hooks import register_template_hook

# After GitHub, which takes 10, in every slot both of them fill.
ORDER = 20


def orcid_login_button():
    from splent_io.splent_feature_auth.routes import safe_next_url

    # The login and the sign-up both carry where the reader was heading, in
    # the query string and, after a failed post, in their form.
    next_url = safe_next_url(request.form.get("next") or request.args.get("next"))
    return render_template("hooks/orcid_login_button.html", next_url=next_url)


def orcid_profile_row():
    from splent_io.splent_feature_identities.services import IdentitiesService
    from splent_io.splent_feature_orcid.services import PROVIDER, orcid_url

    identities = IdentitiesService()
    identity = identities.identity_of(current_user.id, PROVIDER)
    return render_template(
        "hooks/orcid_profile_row.html",
        identity=identity,
        orcid_url=orcid_url(identity) if identity else None,
        # The only way the account signs in is not disconnected: the row
        # offers to set a password first.
        can_disconnect=identity is not None
        and identities.keeps_a_way_in(current_user, PROVIDER, identity.provider_id),
    )


def orcid_stylesheet():
    href = url_for("orcid.assets", subfolder="css", filename="orcid.css")
    return Markup(f'<link rel="stylesheet" href="{href}">')


register_template_hook("auth.login.providers", orcid_login_button, order=ORDER)
register_template_hook("signup.providers", orcid_login_button, order=ORDER)
register_template_hook("profile.edit.sections", orcid_profile_row, order=ORDER)
register_template_hook("layout.head.css", orcid_stylesheet)
