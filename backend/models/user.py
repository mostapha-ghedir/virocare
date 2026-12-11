from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.models.types import UTCDateTime
from backend.database import Base
from backend.models.enums import Role, values
from backend.utils.helpers import utcnow


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(f"role IN ({values(Role)})", name="ck_users_role"),
        CheckConstraint("parent_id IS NULL OR parent_id != id", name="ck_users_not_own_parent"),
        CheckConstraint("parent_id IS NULL OR role = 'lab'", name="ck_users_subaccount_is_lab"),
        Index("ix_users_role", "role"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(10))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)

    parent: Mapped["User | None"] = relationship(remote_side=[id], back_populates="sub_accounts")
    sub_accounts: Mapped[list["User"]] = relationship(back_populates="parent")
    patient_profile: Mapped["PatientProfile | None"] = relationship(back_populates="user", uselist=False)
    doctor_profile: Mapped["DoctorProfile | None"] = relationship(back_populates="user", uselist=False)
    lab_profile: Mapped["LabProfile | None"] = relationship(back_populates="user", uselist=False)

    @property
    def is_sub_account(self) -> bool:
        return self.parent_id is not None
