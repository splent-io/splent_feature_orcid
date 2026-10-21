from flask import (
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_user
from splent_framework.services.service_locator import service_proxy

from splent_io.splent_feature_auth.decorators import login_required
from splent_io.splent_feature_auth.routes import landing_url, safe_next_url
from splent_io.splent_feature_orcid import orcid_bp

orcid_service = service_proxy("OrcidService")


def _next_url():
    return safe_next_url(request.form.get("next") or request.args.get("next"))


def _back_to_login(next_url):
    return redirect(
        url_for("auth.login", next=next_url) if next_url else url_for("auth.login")
    )


@orcid_bp.route("/orcid/login-email", methods=["GET", "POST"])
def login_email():
    next_url = _next_url()

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        if not email:
            flash("Email is required.", "danger")
            return render_template("orcid/login_email.html", next_url=next_url)

        session["orcid_login_email"] = email
        if next_url:
            session["orcid_next_url"] = next_url
        return redirect(url_for("orcid.login"))

    return render_template("orcid/login_email.html", next_url=next_url)


@orcid_bp.route("/orcid/login")
def login():
    next_url = _next_url() or session.get("orcid_next_url")
    if next_url:
        session["orcid_next_url"] = next_url
    else:
        session.pop("orcid_next_url", None)

    # The email entered at /orcid/login-email is used for a new account (ORCID
    # rarely shares one). When connecting ORCID to an account the user is
    # already in, we know who they are, so the step is not needed. Nor is it
    # in a product without signup, where ORCID opens no accounts.
    if (
        not session.get("orcid_connect_mode")
        and not session.get("orcid_login_email")
        and orcid_service.opens_accounts()
    ):
        return redirect(
            url_for("orcid.login_email", next=next_url)
            if next_url
            else url_for("orcid.login_email")
        )

    redirect_uri = url_for("orcid.authorize", _external=True, _scheme="https")

    try:
        return orcid_service.orcid_client.authorize_redirect(redirect_uri)
    except Exception as exc:
        current_app.logger.exception("ORCID authorize_redirect failed: %s", exc)
        flash("ORCID login failed. Please try again.", "danger")
        return _back_to_login(next_url)


@orcid_bp.route("/orcid/authorize")
def authorize():
    next_url = safe_next_url(session.pop("orcid_next_url", None))

    connect_mode = session.pop("orcid_connect_mode", False)
    login_email = session.pop("orcid_login_email", None)
    connect_email = session.pop("orcid_connect_email", None)

    # One instance for the whole callback: the proxy builds a new one on
    # every attribute access.
    service = orcid_service._get_current_object()

    try:
        token = service.orcid_client.authorize_access_token()
    except Exception as exc:
        current_app.logger.exception("ORCID authorize_access_token failed: %s", exc)
        flash(
            "ORCID authorization failed (invalid session or provider error). Please try again.",
            "danger",
        )
        return _back_to_login(next_url)

    user_info, err = service.get_orcid_user_info(token)
    if err:
        flash(err, "danger")
        return _back_to_login(next_url)

    if connect_mode:
        if not current_user.is_authenticated:
            flash("You must be logged in to connect ORCID.", "danger")
            return redirect(url_for("auth.login"))

        _, err = service.link_identity(current_user, user_info, connect_email)
        if err:
            flash(err, "danger")
            return redirect(url_for("profile.edit_profile"))

        flash("ORCID account connected successfully", "success")
        return redirect(url_for("profile.edit_profile"))

    orcid_id = (user_info.get("sub") or "").strip()
    effective_email = (
        login_email or user_info.get("email") or ""
    ).strip().lower() or None

    if not service.get_linked_user(orcid_id):
        # Linked to nobody, so this sign-in would open an account. A product
        # without signup refuses it here, before asking for an email it
        # would never use.
        refusal = service.new_account_refusal()
        if refusal:
            flash(refusal, "danger")
            return _back_to_login(next_url)

        # A new account needs an email; send people without one back to the
        # email step.
        if not effective_email:
            flash(
                "Please enter your email so we can find or create your account.",
                "danger",
            )
            return redirect(
                url_for("orcid.login_email", next=next_url)
                if next_url
                else url_for("orcid.login_email")
            )

    user, err = service.get_or_create_user(user_info, effective_email)
    if err:
        flash(err, "danger")
        return _back_to_login(next_url)

    login_user(user)
    flash("Signed in with ORCID.", "success")
    return redirect(next_url or landing_url())


# ── Connecting ORCID to the signed-in account ────────────────────────────────


@orcid_bp.route("/account/connect/orcid")
@login_required
def connect_orcid():
    session["orcid_connect_mode"] = True
    return redirect(url_for("orcid.login"))


@orcid_bp.route("/account/connect/orcid-with-email", methods=["POST"])
@login_required
def connect_orcid_with_email():
    email = request.form.get("email", "").strip().lower()
    if not email:
        flash("Email is required.", "danger")
        return redirect(url_for("profile.edit_profile"))

    session["orcid_connect_mode"] = True
    session["orcid_connect_email"] = email
    return redirect(url_for("orcid.login"))
