from datetime import datetime

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


class EducationalContentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title_fr: str = Field(min_length=1, max_length=200)
    title_ar: str = Field(min_length=1, max_length=200)
    title_en: str = Field(min_length=1, max_length=200)
    content_fr: str
    content_ar: str
    content_en: str
    video_url: HttpUrl | None = None
    category: str = Field(min_length=1, max_length=50)
    is_published: bool = False


class EducationalContentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title_fr: str
    title_ar: str
    title_en: str
    content_fr: str
    content_ar: str
    content_en: str
    video_url: str | None
    category: str
    is_published: bool
    created_at: datetime


class VideoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title_fr: str
    title_ar: str
    title_en: str
    video_url: str
    category: str


PostCategory = Literal["news", "study", "guideline", "discussion"]


class DoctorPostIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=3, max_length=200)
    content: str = Field(min_length=10, max_length=10000)
    category: PostCategory
    source_url: HttpUrl | None = None      # http(s) only; javascript: and other schemes are rejected


class DoctorPostOut(BaseModel):
    id: int
    title: str
    content: str
    category: str
    source_url: str | None
    is_hidden: bool
    created_at: datetime
    updated_at: datetime
    author_name: str | None      # doctor's full name; None when written by the administration
    author_role: str
    is_mine: bool


QuestionCategory = Literal["hiv", "hbv", "hcv", "general"]
Lang = Literal["fr", "ar", "en"]


class QuestionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=10, max_length=1000)
    category: QuestionCategory = "general"
    language: Lang = "fr"
    website: str | None = Field(default=None, max_length=200)     # honeypot: real users never fill it

    @field_validator("text")
    @classmethod
    def _no_links(cls, v: str) -> str:
        lowered = v.lower()
        if "http://" in lowered or "https://" in lowered or "www." in lowered:
            raise ValueError("links_not_allowed")
        return v


class QuestionSubmitted(BaseModel):
    token: str
    status: str


class PublicQuestionOut(BaseModel):
    """Public view: no token, no author identity beyond the answering doctor's professional label."""
    id: int
    text: str
    category: str
    language: str
    answer: str
    answered_at: datetime
    answered_by_name: str | None
    answered_by_specialty: str | None


class QuestionTrackOut(BaseModel):
    status: str                      # pending | answered | rejected
    text: str
    answer: str | None = None
    answered_at: datetime | None = None
    answered_by_name: str | None = None


class DoctorQuestionOut(BaseModel):
    id: int
    text: str
    category: str
    language: str
    status: str
    answer: str | None
    answered_at: datetime | None
    answered_by_name: str | None
    is_hidden: bool
    created_at: datetime


class AnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    answer: str = Field(min_length=20, max_length=5000)
