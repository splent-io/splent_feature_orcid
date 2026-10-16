"""
orcid feature configuration.

The OAuth application registered at https://orcid.org/developer-tools.
Without both values ORCID sign-in is disabled (the redirect fails and the
user is sent back to the login page with a message).
"""

import os


def inject_config(app):
    app.config.update(
        {
            "ORCID_CLIENT_ID": os.getenv("ORCID_CLIENT_ID", ""),
            "ORCID_CLIENT_SECRET": os.getenv("ORCID_CLIENT_SECRET", ""),
        }
    )
