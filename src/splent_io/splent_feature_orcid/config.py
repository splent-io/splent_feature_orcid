"""
orcid feature configuration.

The OAuth application registered at https://orcid.org/developer-tools (or
at https://sandbox.orcid.org/developer-tools for the sandbox), and the
ORCID it signs in with. Without both credentials ORCID sign-in is off: the
app logs a warning at start, and whoever tries is told it is not available.

[tool.splent.config_schema] in pyproject.toml declares each one's type, the
secret among them. A framework that reads it (1.22.0 and later) resolves
them itself right after inject_config, and the product's value reaches
app.config as written, so services.py reads the base without its trailing
slash and the scope with its default. An older one leaves them to this
module.
"""

import os

from splent_io.splent_feature_orcid.services import DEFAULT_BASE_URL, DEFAULT_SCOPE


def inject_config(app):
    app.config.update(
        {
            "ORCID_CLIENT_ID": os.getenv("ORCID_CLIENT_ID", ""),
            "ORCID_CLIENT_SECRET": os.getenv("ORCID_CLIENT_SECRET", ""),
            "ORCID_BASE_URL": (
                os.getenv("ORCID_BASE_URL", "").strip() or DEFAULT_BASE_URL
            ).rstrip("/"),
            "ORCID_SCOPE": os.getenv("ORCID_SCOPE", "").strip() or DEFAULT_SCOPE,
        }
    )
