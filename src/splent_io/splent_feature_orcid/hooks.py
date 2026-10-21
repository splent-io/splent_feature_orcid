"""Template hooks for splent_feature_orcid.

ORCID offers itself on the login page (auth's auth.login.providers) and on
the sign-up page when the product has one (signup's signup.providers), after
GitHub. On the edit-profile page it shows the linked iD, or a "Connect ORCID"
link, as a section of its own (profile's profile.edit.sections), and keeps
the connect-with-email modal on that page.

Every slot is filled by name, so a product without signup simply has no
sign-up page to show the button on. In such a product ORCID opens no
accounts, so its button skips the email step, which only serves a new one.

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
    from splent_io.splent_feature_orcid.services import opens_accounts

    # The login and the sign-up both carry where the reader was heading, in
    # the query string and, after a failed post, in their form.
    next_url = safe_next_url(request.form.get("next") or request.args.get("next"))
    # The email step only serves a new account, which a product without
    # signup never opens through ORCID.
    endpoint = "orcid.login_email" if opens_accounts() else "orcid.login"
    return render_template(
        "hooks/orcid_login_button.html", endpoint=endpoint, next_url=next_url
    )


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


def orcid_stylesheet():
    href = url_for("orcid.assets", subfolder="css", filename="orcid.css")
    return Markup(f'<link rel="stylesheet" href="{href}">')


def orcid_email_modal():
    if request.endpoint != "profile.edit_profile":
        return ""
    return render_template("hooks/orcid_email_modal.html")


register_template_hook("auth.login.providers", orcid_login_button, order=ORDER)
register_template_hook("signup.providers", orcid_login_button, order=ORDER)
register_template_hook("profile.edit.sections", orcid_profile_row, order=ORDER)
register_template_hook("layout.scripts", orcid_email_modal)
register_template_hook("layout.head.css", orcid_stylesheet)
