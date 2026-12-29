from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.models.types import UTCDateTime
from backend.database import Base
from backend.models.enums import LabRequestStatus, values
from backend.utils.helpers import utcnow


class LabProfile(Base):
    __tablename__ = "lab_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    lab_name: Mapped[str] = mapped_column(String(150))
    address: Mapped[str] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    services: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    user: Mapped["User"] = relationship(back_populates="lab_profile")


class LabRequest(Base):
    __tablename__ = "lab_requests"
    __table_args__ = (
        CheckConstraint(f"status IN ({values(LabRequestStatus)})", name="ck_lab_request_status"),
        CheckConstraint("awaiting IS NULL OR awaiting IN ('doctor', 'lab')", name="ck_lab_request_awaiting"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctor_profiles.id", ondelete="RESTRICT"), index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patient_profiles.id", ondelete="RESTRICT"), index=True)
    lab_id: Mapped[int] = mapped_column(ForeignKey("lab_profiles.id", ondelete="RESTRICT"), index=True)
    # "ball in whose court" for the doctor <-> laboratory conversation: None | 'doctor' | 'lab'
    awaiting: Mapped[str | None] = mapped_column(String(10), nullable=True)
    test_type: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), default=LabRequestStatus.requested.value, index=True)
    clinical_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    scheduled_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)

    result: Mapped["LabResult | None"] = relationship(back_populates="lab_request", uselist=False)


class LabResult(Base):
    """One result per request. Measurements are nullable (not every test applies).
    `*_below_detection` flags record results reported as 'not detected / < limit'."""
    __tablename__ = "lab_results"
    __table_args__ = (UniqueConstraint("lab_request_id", name="uq_result_request"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_request_id: Mapped[int] = mapped_column(ForeignKey("lab_requests.id", ondelete="RESTRICT"))
    viral_load_hiv: Mapped[float | None] = mapped_column(Float, nullable=True)   # copies/mL
    hiv_below_detection: Mapped[bool] = mapped_column(Boolean, default=False)
    cd4_count: Mapped[int | None] = mapped_column(Integer, nullable=True)        # cells/mm3
    hbv_dna: Mapped[float | None] = mapped_column(Float, nullable=True)          # IU/mL
    hbv_below_detection: Mapped[bool] = mapped_column(Boolean, default=False)
    hcv_rna: Mapped[float | None] = mapped_column(Float, nullable=True)          # IU/mL
    hcv_below_detection: Mapped[bool] = mapped_column(Boolean, default=False)
    entered_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    validated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    validated_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    transmitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    # transmitted_at = sent by the laboratory to the prescribing doctor AND the patient. released_at/released_by record the same
    # moment (kept as the 'visible to the patient since' marker: a correction clears both so a wrong value disappears).
    released_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    released_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    lab_request: Mapped["LabRequest"] = relationship(back_populates="result")
    revisions: Mapped[list["LabResultRevision"]] = relationship(back_populates="result", order_by="LabResultRevision.revision_number")


class LabResultRevision(Base):
    """Immutable history: before a validated result is corrected, the previous values
    are stored here together with who changed it and why."""
    __tablename__ = "lab_result_revisions"
    __table_args__ = (UniqueConstraint("result_id", "revision_number", name="uq_result_revision"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    result_id: Mapped[int] = mapped_column(ForeignKey("lab_results.id", ondelete="RESTRICT"), index=True)
    revision_number: Mapped[int] = mapped_column(Integer)
    previous_values: Mapped[str] = mapped_column(Text)  # JSON of measurement fields only
    reason: Mapped[str] = mapped_column(Text)
    revised_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    result: Mapped["LabResult"] = relationship(back_populates="revisions")
