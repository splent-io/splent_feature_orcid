"""Every revision of this feature fits the table Alembic records it in.

Alembic writes the revision a database is at into version_num, a
VARCHAR(32). MariaDB in strict mode refuses a longer one, and only once the
revision's DDL has run and committed on its own, which leaves the database
with the changes made and the revision before them recorded, so neither
the upgrade nor the downgrade can run again.

What a real database makes of them is in integration/test_revisions.py.
"""

import ast
from pathlib import Path

VERSIONS = Path(__file__).resolve().parents[2] / "migrations" / "versions"
#: The length of version_num (alembic/runtime/migration.py, String(32)).
VERSION_NUM_LENGTH = 32


def revisions() -> dict[str, str]:
    """The revision id of every migration, by file name."""
    found = {}
    for path in sorted(VERSIONS.glob("*.py")):
        for node in ast.parse(path.read_text()).body:
            if isinstance(node, ast.Assign) and any(
                getattr(target, "id", None) == "revision" for target in node.targets
            ):
                found[path.name] = node.value.value
    return found


def test_every_revision_fits_the_version_table():
    found = revisions()

    assert found
    assert {
        name: revision
        for name, revision in found.items()
        if len(revision) > VERSION_NUM_LENGTH
    } == {}


def test_every_revision_is_named_in_its_file_name_or_docstring():
    """The id is what an operator reads in splent db:status and looks for."""
    for name, revision in revisions().items():
        text = (VERSIONS / name).read_text()
        assert name.startswith(revision) or f"Revision ID: {revision}" in text
