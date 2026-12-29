from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

IssueType = Literal["sample_unsuitable", "recollection_needed", "info_missing", "delay", "other"]


class MessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    body: str = Field(min_length=1, max_length=4000)
    kind: Literal["message", "issue"] = "message"
    issue_type: IssueType | None = None

    @model_validator(mode="after")
    def _issue_consistency(self):
        if self.kind == "issue" and self.issue_type is None:
            raise ValueError("issue_type_required")
        if self.kind == "message" and self.issue_type is not None:
            raise ValueError("issue_type_not_allowed")
        return self


class MessageOut(BaseModel):
    id: int
    sender_role: str                    # doctor | lab | system
    sender_label: str | None            # doctor's name or laboratory name (never a patient identity)
    kind: str
    issue_type: str | None
    event: str | None
    params: dict | None
    body: str | None
    created_at: datetime
    from_my_side: bool


class ThreadOut(BaseModel):
    request_id: int
    request_status: str
    test_type: str
    patient_code: str
    awaiting: str | None
    my_side: str                        # doctor | lab
    messages: list[MessageOut]


class ReadMark(BaseModel):
    model_config = ConfigDict(extra="forbid")
    last_message_id: int = Field(ge=0)
