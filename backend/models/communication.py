from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base
from backend.models.types import UTCDateTime
from backend.utils.helpers import utcnow

ISSUE_TYPES = ("sample_unsuitable", "recollection_needed", "info_missing", "delay", "other")


class RequestMessage(Base):
    """One entry of the conversation attached to a laboratory request (doctor <-> laboratory).
    Immutable: messages are never edited or deleted. kind='system' rows are generated events (timeline)."""
    __tablename__ = "request_messages"
    __table_args__ = (
        CheckConstraint("kind IN ('message', 'issue', 'system')", name="ck_message_kind"),
        CheckConstraint("sender_role IN ('doctor', 'lab', 'system')", name="ck_message_sender_role"),
        CheckConstraint("issue_type IS NULL OR issue_type IN "
                        "('sample_unsuitable', 'recollection_needed', 'info_missing', 'delay', 'other')", name="ck_message_issue_type"),
        Index("ix_request_messages_thread", "lab_request_id", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_request_id: Mapped[int] = mapped_column(ForeignKey("lab_requests.id", ondelete="CASCADE"))
    sender_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    sender_role: Mapped[str] = mapped_column(String(10))
    kind: Mapped[str] = mapped_column(String(10))
    issue_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    event: Mapped[str | None] = mapped_column(String(40), nullable=True)      # system events only (translation key suffix)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)             # text for messages, JSON params for system events
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class RequestReadState(Base):
    __tablename__ = "request_read_states"
    __table_args__ = (UniqueConstraint("user_id", "lab_request_id", name="uq_read_state"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    lab_request_id: Mapped[int] = mapped_column(ForeignKey("lab_requests.id", ondelete="CASCADE"), index=True)
    last_read_message_id: Mapped[int] = mapped_column(Integer, default=0)
