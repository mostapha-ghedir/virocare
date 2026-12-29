"""transmitted results are visible to the patient at once

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-13
"""
from alembic import op

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Data only: results that the laboratory already transmitted but the doctor had not yet "released" become visible to the
    # patient, exactly as every newly transmitted result now is.
    op.execute("UPDATE lab_results SET released_at = transmitted_at, released_by = validated_by "
               "WHERE transmitted_at IS NOT NULL AND released_at IS NULL")


def downgrade() -> None:
    # Not reversible without losing information (we cannot know which results the doctor had released): intentionally a no-op.
    pass
