from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.models.types import UTCDateTime
from backend.database import Base
from backend.utils.helpers import utcnow


class EducationalContent(Base):
    __tablename__ = "educational_content"

    id: Mapped[int] = mapped_column(primary_key=True)
    title_fr: Mapped[str] = mapped_column(String(200))
    title_ar: Mapped[str] = mapped_column(String(200))
    title_en: Mapped[str] = mapped_column(String(200))
    content_fr: Mapped[str] = mapped_column(Text)
    content_ar: Mapped[str] = mapped_column(Text)
    content_en: Mapped[str] = mapped_column(Text)
    video_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    category: Mapped[str] = mapped_column(String(50), index=True)
    is_published: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


POST_CATEGORIES = ("news", "study", "guideline", "discussion")


class DoctorPost(Base):
    """Professional space reserved for doctors (and moderated by administrators).
    Single-language free text written by the author; must never contain patient data."""
    __tablename__ = "doctor_posts"
    __table_args__ = (CheckConstraint("category IN ('news', 'study', 'guideline', 'discussion')", name="ck_post_category"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(20), index=True)
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)

    author: Mapped["User"] = relationship()


QUESTION_CATEGORIES = ("hiv", "hbv", "hcv", "general")
QUESTION_STATUSES = ("pending", "answered", "rejected")


class PublicQuestion(Base):
    """A question asked by an anonymous visitor and answered by a doctor. Nothing identifying the visitor is stored.
    `token` is the visitor's secret tracking code; it is never exposed in public listings."""
    __tablename__ = "public_questions"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'answered', 'rejected')", name="ck_question_status"),
        CheckConstraint("category IN ('hiv', 'hbv', 'hcv', 'general')", name="ck_question_category"),
        CheckConstraint("language IN ('fr', 'ar', 'en')", name="ck_question_language"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    text: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(10), index=True)
    language: Mapped[str] = mapped_column(String(2))
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    answered_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    answered_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    is_hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)

    answerer: Mapped["User | None"] = relationship()
