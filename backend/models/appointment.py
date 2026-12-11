from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.types import UTCDateTime
from backend.database import Base
from backend.models.enums import AppointmentStatus, values
from backend.utils.helpers import utcnow


class Appointment(Base):
    """doctor_confirmed / lab_confirmed are the source of truth; `status` is derived by
    the service layer. Changing proposed_date resets the other party's confirmation."""
    __tablename__ = "appointments"
    __table_args__ = (
        CheckConstraint(f"status IN ({values(AppointmentStatus)})", name="ck_appointment_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patient_profiles.id", ondelete="CASCADE"), index=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctor_profiles.id", ondelete="CASCADE"), index=True)
    lab_id: Mapped[int] = mapped_column(ForeignKey("lab_profiles.id", ondelete="CASCADE"), index=True)
    lab_request_id: Mapped[int | None] = mapped_column(ForeignKey("lab_requests.id", ondelete="SET NULL"), nullable=True)
    requested_date: Mapped[datetime] = mapped_column(UTCDateTime())
    proposed_date: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    confirmed_date: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    proposed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    doctor_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    lab_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(25), default=AppointmentStatus.pending.value, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)
