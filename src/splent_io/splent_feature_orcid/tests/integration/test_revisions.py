"""Every revision of this feature is recorded in a version table of the test
database, the way splent db:upgrade records it after running it.

The table is a scratch one, created here and dropped at the end, so the
feature's own alembic table is left as it is.
"""

from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from splent_framework.db import db

MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"
TABLE = "alembic_test_revisions"


def test_every_revision_is_recorded_in_a_version_table(test_app):
    script = ScriptDirectory(str(MIGRATIONS))
    revisions = [r.revision for r in script.walk_revisions()]
    assert revisions

    with test_app.app_context():
        db.session.remove()
        with db.engine.connect() as connection:
            context = MigrationContext.configure(
                connection, opts={"version_table": TABLE}
            )
            try:
                for revision in revisions:
                    context.stamp(script, revision)
                    connection.commit()
                    assert context.get_current_revision() == revision
            finally:
                connection.rollback()
                connection.execute(sa.text(f"DROP TABLE IF EXISTS {TABLE}"))
                connection.commit()
