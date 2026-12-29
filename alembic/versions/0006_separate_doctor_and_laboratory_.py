"""separate doctor and laboratory appointments

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-14 06:27:49.013801
"""
from alembic import op
import sqlalchemy as sa


revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('appointments', schema=None) as batch_op:
        batch_op.add_column(sa.Column('kind', sa.String(length=12), server_default='consultation', nullable=False))
        batch_op.add_column(sa.Column('patient_confirmed', sa.Boolean(), server_default='0', nullable=False))
        batch_op.alter_column('doctor_id', existing_type=sa.INTEGER(), nullable=True)
        batch_op.alter_column('lab_id', existing_type=sa.INTEGER(), nullable=True)

    # Legacy rows were doctor+laboratory appointments: they become consultations with the doctor.
    # The patient's own requested date counts as the patient's agreement; a date that a provider proposed (and that the
    # patient never answered) is NOT counted as agreed by the patient. Finalized rows were agreed by everybody.
    op.execute("""
        UPDATE appointments SET
            patient_confirmed = CASE WHEN proposed_date IS NULL OR status = 'finalized' THEN 1 ELSE 0 END,
            proposed_by = COALESCE(proposed_by, (SELECT user_id FROM patient_profiles WHERE patient_profiles.id = appointments.patient_id)),
            proposed_date = COALESCE(proposed_date, requested_date)
    """)
    op.execute("""
        UPDATE appointments SET status = CASE
            WHEN status = 'cancelled' THEN 'cancelled'
            WHEN doctor_confirmed = 1 AND patient_confirmed = 1 THEN 'finalized'
            WHEN doctor_confirmed = 1 THEN 'confirmed_by_doctor'
            ELSE 'pending' END
    """)
    op.execute("UPDATE appointments SET confirmed_date = COALESCE(confirmed_date, proposed_date) WHERE status = 'finalized'")

    with op.batch_alter_table('appointments', schema=None) as batch_op:
        batch_op.create_check_constraint('ck_appointment_kind', "kind IN ('consultation', 'lab_visit')")
        batch_op.create_check_constraint(
            'ck_appointment_provider',
            "(kind = 'consultation' AND doctor_id IS NOT NULL) OR (kind = 'lab_visit' AND lab_id IS NOT NULL)")


def downgrade() -> None:
    # Lossy by nature: laboratory visits have no doctor and cannot exist in the old schema, so they are removed.
    op.execute("DELETE FROM appointments WHERE kind = 'lab_visit'")
    with op.batch_alter_table('appointments', schema=None) as batch_op:
        batch_op.drop_constraint('ck_appointment_provider', type_='check')
        batch_op.drop_constraint('ck_appointment_kind', type_='check')
    with op.batch_alter_table('appointments', schema=None) as batch_op:
        batch_op.alter_column('lab_id', existing_type=sa.INTEGER(), nullable=False)
        batch_op.alter_column('doctor_id', existing_type=sa.INTEGER(), nullable=False)
        batch_op.drop_column('patient_confirmed')
        batch_op.drop_column('kind')
