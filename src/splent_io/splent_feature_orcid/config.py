"""orcid feature configuration.

The OAuth application registered at https://orcid.org/developer-tools (or
at https://sandbox.orcid.org/developer-tools for the sandbox), and the
ORCID it signs in with. Without both credentials ORCID sign-in is off: the
app logs a warning at start, and whoever tries is told it is not available.

[tool.splent.config_schema] in pyproject.toml declares every key, the
secret among them, and the framework resolves each one into app.config,
typed, right after inject_config: the default, the product's
[tool.splent.config], then the environment. services.py reads the base
without its trailing slash.
"""


def inject_config(app):
    """Nothing to derive: the framework resolves every declared key."""
