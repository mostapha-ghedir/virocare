import json
from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    message_key: str
    params: dict | None = None
    is_read: bool
    created_at: datetime

    @field_validator("params", mode="before")
    @classmethod
    def _parse(cls, v):
        return json.loads(v) if isinstance(v, str) else v
