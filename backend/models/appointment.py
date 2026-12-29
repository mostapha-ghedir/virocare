from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.types import UTCDateTime
from backend.database import Base
from backend.models.enums import AppointmentStatus, values
from backend.utils.helpers import utcnow


class Appointment(Base):
    """An appointment between the PATIENT and ONE provider: a doctor (kind='consultation') or a laboratory (kind='lab_visit').
    Normally the patient sees the doctor first and the laboratory afterwards, so these are two independent appointments.
    It is final when the patient AND the provider have confirmed the same proposed date. Changing the proposed date resets
    the other side's confirmation. `status` is derived from the confirmation flags by the service layer.
    Legacy rows (created before the split) may carry both ids; they are treated as consultations."""
    __tablename__ = "appointments"
    __table_args__ = (
        CheckConstraint(f"status IN ({values(AppointmentStatus)})", name="ck_appointment_status"),
        CheckConstraint("kind IN ('consultation', 'lab_visit')", name="ck_appointment_kind"),
        CheckConstraint("(kind = 'consultation' AND doctor_id IS NOT NULL) OR (kind = 'lab_visit' AND lab_id IS NOT NULL)",
                        name="ck_appointment_provider"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(12), default="consultation", server_default="consultation")
    patient_id: Mapped[int] = mapped_column(ForeignKey("patient_profiles.id", ondelete="CASCADE"), index=True)
    doctor_id: Mapped[int | None] = mapped_column(ForeignKey("doctor_profiles.id", ondelete="CASCADE"), index=True, nullable=True)
    lab_id: Mapped[int | None] = mapped_column(ForeignKey("lab_profiles.id", ondelete="CASCADE"), index=True, nullable=True)
    lab_request_id: Mapped[int | None] = mapped_column(ForeignKey("lab_requests.id", ondelete="SET NULL"), nullable=True)
    requested_date: Mapped[datetime] = mapped_column(UTCDateTime())
    proposed_date: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    confirmed_date: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    proposed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    patient_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    doctor_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    lab_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(25), default=AppointmentStatus.pending.value, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)
