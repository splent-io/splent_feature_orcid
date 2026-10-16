"""Template hooks for splent_feature_orcid.

uvlhub offers ORCID on the login page (after GitHub), shows the linked iD or
a "Connect ORCID" link on the edit-profile page (after GitHub), and keeps
the connect-with-email modal on that page.
"""

from flask import render_template, request
from flask_login import current_user

from splent_framework.hooks.template_hooks import register_template_hook


def orcid_login_button():
    from splent_io.splent_feature_auth.routes import safe_next_url

    next_url = safe_next_url(request.form.get("next") or request.args.get("next"))
    return render_template("hooks/orcid_login_button.html", next_url=next_url)


def orcid_profile_row():
    from splent_io.splent_feature_identities.services import IdentitiesService

    identity = next(
        (
            i
            for i in IdentitiesService().identities_of(current_user.id)
            if i.provider == "orcid"
        ),
        None,
    )
    return render_template("hooks/orcid_profile_row.html", identity=identity)


def orcid_email_modal():
    if request.endpoint != "profile.edit_profile":
        return ""
    return render_template("hooks/orcid_email_modal.html")


register_template_hook("auth.login.providers", orcid_login_button, order=20)
register_template_hook("profile.edit.identities", orcid_profile_row, order=20)
register_template_hook("layout.scripts", orcid_email_modal)
