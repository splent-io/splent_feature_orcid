"""Fold the orcid table into identities' external_identity.

Every ORCID iD lived twice: as an external_identity row with provider
'orcid', which signs people in, and as an orcid row keyed by profile, which
get_orcid() read. The two were written side by side and could drift apart.
external_identity is now the only one, so each orcid row is carried over and
the table goes.

An orcid row reaches its account through user_profile. Carrying one over
means:

- the account already has that iD in external_identity: it stays, with the
  earlier of the two dates and the iD as its username if it had none;
- the account has no ORCID identity yet: one is added with the row's iD
  and date.

Anything else would lose a link or give it to the wrong account, so the
migration stops before changing anything and names the rows: an orcid row
whose profile or account is gone, an iD that external_identity links to
another account, or an account that external_identity already links to
another iD.

The downgrade puts the table back with a row for every ORCID identity of an
account that has a profile, and leaves external_identity as it is.

Revision ID: orcid0002_into_external_identity
Revises: bcc0681b4189
"""

import sys

import sqlalchemy as sa
from alembic import op

revision = "orcid0002_into_external_identity"
down_revision = "bcc0681b4189"
branch_labels = None
depends_on = None

PROVIDER = "orcid"
# The iD's length, which the orcid table's column holds.
ORCID_ID_LENGTH = 19


class FoldRefused(Exception):
    """Some orcid rows cannot be carried over without losing or moving a link.

    Deliberately not a RuntimeError. Flask-Migrate catches RuntimeError and
    sends it to a logger that Alembic's logging configuration disables, so
    splent db:upgrade would only report a generic failure.
    """


def plan(legacy, identities):
    """What carrying the orcid rows over takes.

    ``legacy`` holds (row id, iD, date, user id or None) for every orcid
    row, and ``identities`` (identity id, user id, iD, username, date) for
    every ORCID row of external_identity. Returns (inserts, updates,
    conflicts): the identities to add as dicts, the existing ones to touch
    as (identity id, values), and a line for every row that cannot be
    carried over.
    """
    by_id = {str(i[2]): i for i in identities}
    by_user = {i[1]: i for i in identities}
    inserts, updates, conflicts = [], [], []
    for row_id, orcid_id, date, user_id in legacy:
        orcid_id = (orcid_id or "").strip()
        if user_id is None:
            conflicts.append(f"orcid row {row_id} ({orcid_id}) belongs to no account")
            continue
        linked = by_id.get(orcid_id)
        if linked is not None:
            identity_id, linked_user, _id, username, created = linked
            if linked_user != user_id:
                conflicts.append(
                    f"orcid row {row_id}: {orcid_id} is user {user_id}'s here and "
                    f"user {linked_user}'s in external_identity"
                )
                continue
            values = {}
            if not username:
                values["provider_username"] = orcid_id
            if date is not None and (created is None or date < created):
                values["created_at"] = date
            if values:
                updates.append((identity_id, values))
            continue
        other = by_user.get(user_id)
        if other is not None:
            conflicts.append(
                f"orcid row {row_id}: user {user_id} has {orcid_id} here and "
                f"{other[2]} in external_identity"
            )
            continue
        inserts.append(
            {
                "user_id": user_id,
                "provider": PROVIDER,
                "provider_id": orcid_id,
                "provider_username": orcid_id,
                "created_at": date,
            }
        )
        by_id[orcid_id] = (None, user_id, orcid_id, orcid_id, date)
        by_user[user_id] = by_id[orcid_id]
    return inserts, updates, conflicts


def refusal(conflicts) -> str:
    return (
        "orcid0002 cannot fold the orcid table into external_identity without "
        "losing a link or giving it to another account:\n"
        + "\n".join(f"  {line}" for line in conflicts)
        + "\nFix these rows (delete the orcid row, or the external_identity row "
        "that is wrong) and run splent db:upgrade again. Nothing was changed."
    )


def _orcid():
    return sa.table(
        "orcid",
        sa.column("id", sa.Integer),
        sa.column("orcid_id", sa.String),
        sa.column("registration_date", sa.DateTime),
        sa.column("profile_id", sa.Integer),
    )


def _profiles():
    return sa.table(
        "user_profile", sa.column("id", sa.Integer), sa.column("user_id", sa.Integer)
    )


def _identities():
    return sa.table(
        "external_identity",
        sa.column("id", sa.Integer),
        sa.column("user_id", sa.Integer),
        sa.column("provider", sa.String),
        sa.column("provider_id", sa.String),
        sa.column("provider_username", sa.String),
        sa.column("created_at", sa.DateTime),
    )


def upgrade():
    connection = op.get_bind()
    if not sa.inspect(connection).has_table("orcid"):
        return
    orcid, profiles, identities = _orcid(), _profiles(), _identities()
    legacy = connection.execute(
        sa.select(
            orcid.c.id, orcid.c.orcid_id, orcid.c.registration_date, profiles.c.user_id
        )
        .select_from(orcid.outerjoin(profiles, profiles.c.id == orcid.c.profile_id))
        .order_by(orcid.c.id)
    ).all()
    current = connection.execute(
        sa.select(
            identities.c.id,
            identities.c.user_id,
            identities.c.provider_id,
            identities.c.provider_username,
            identities.c.created_at,
        ).where(identities.c.provider == PROVIDER)
    ).all()
    inserts, updates, conflicts = plan(legacy, current)
    # Decided before anything is written: the table only goes once every
    # row has somewhere to go.
    if conflicts:
        message = refusal(conflicts)
        print(message, file=sys.stderr)
        raise FoldRefused(message)

    for identity_id, values in updates:
        connection.execute(
            identities.update().where(identities.c.id == identity_id).values(**values)
        )
    if inserts:
        connection.execute(identities.insert(), inserts)
    op.drop_table("orcid")
    if legacy:
        print(
            f"orcid0002: {len(legacy)} orcid row(s) folded into external_identity "
            f"({len(inserts)} added, {len(updates)} completed)."
        )


def downgrade():
    op.create_table(
        "orcid",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("orcid_id", sa.String(length=ORCID_ID_LENGTH), nullable=False),
        sa.Column("registration_date", sa.DateTime(), nullable=False),
        sa.Column("profile_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["profile_id"], ["user_profile.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("orcid_id"),
        sa.UniqueConstraint("profile_id"),
    )
    connection = op.get_bind()
    profiles, identities = _profiles(), _identities()
    rows = connection.execute(
        sa.select(identities.c.provider_id, identities.c.created_at, profiles.c.id)
        .select_from(
            identities.join(profiles, profiles.c.user_id == identities.c.user_id)
        )
        .where(identities.c.provider == PROVIDER)
        .order_by(identities.c.id)
    ).all()
    # The orcid table holds an iD of 19 characters, which every real one is.
    restored = [
        {"orcid_id": orcid_id, "registration_date": created, "profile_id": profile_id}
        for orcid_id, created, profile_id in rows
        if orcid_id and len(orcid_id) <= ORCID_ID_LENGTH
    ]
    if restored:
        connection.execute(_orcid().insert(), restored)
    skipped = len(rows) - len(restored)
    if skipped:
        print(
            f"orcid0002 downgrade: {skipped} ORCID identit(ies) longer than an "
            "iD were left out of the orcid table; external_identity keeps them."
        )
