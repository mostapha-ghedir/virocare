from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from backend.utils.validators import validate_password_strength, validate_username
from pydantic import field_validator


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    email: EmailStr
    role: str
    is_active: bool
    is_approved: bool
    parent_id: int | None
    created_at: datetime


class SubAccountCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    username: str
    email: EmailStr
    password: str

    _u = field_validator("username")(validate_username)
    _p = field_validator("password")(validate_password_strength)


class StatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: bool


class AdminStats(BaseModel):
    total_patients: int
    total_doctors: int
    total_labs: int
    total_requests: int
    pending_approvals: int


class AdminUserOut(UserOut):
    """Account-level data for administrators. No patient identity or medical data."""
    full_name: str | None = None      # doctors only
    specialty: str | None = None
    license_number: str | None = None
    lab_name: str | None = None
    address: str | None = None


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int | None
    action: str
    resource_type: str | None
    resource_id: int | None
    timestamp: datetime
    ip_address: str | None
    details: str | None
