from datetime import datetime

import pytz
from splent_framework.db import db


class Orcid(db.Model):
    """The ORCID iD on a user's profile.

    The table keeps the name and columns of the application this feature was
    ported from, so an existing database carries over as is.
    """

    id = db.Column(db.Integer, primary_key=True)
    orcid_id = db.Column(db.String(19), unique=True, nullable=False)
    registration_date = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(pytz.utc)
    )

    profile_id = db.Column(db.Integer, db.ForeignKey("user_profile.id"), unique=True)

    def __repr__(self):
        return f"Orcid<{self.orcid_id}>"


class UserProfileOrcidMixin:
    """profile.get_orcid(), applied to profile's UserProfile.

    Dataset authors and the API read it. Methods only, no columns: the iD
    lives in the orcid table, keyed by profile.
    """

    def get_orcid(self):
        record = Orcid.query.filter_by(profile_id=self.id).first()
        return record.orcid_id if record else None
