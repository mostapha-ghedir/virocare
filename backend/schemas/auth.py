from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from backend.utils.validators import validate_password_strength, validate_username


class _Strict(BaseModel):
    # extra="forbid" blocks mass assignment (e.g. is_approved / role injection)
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RegisterBase(_Strict):
    username: str
    email: EmailStr
    password: str
    full_name: str = Field(min_length=2, max_length=120)

    _u = field_validator("username")(validate_username)
    _p = field_validator("password")(validate_password_strength)


class RegisterPatient(RegisterBase):
    role: Literal["patient"]
    birth_year: int | None = Field(default=None, ge=1900, le=2100)
    gender: Literal["male", "female", "other"] | None = None
    phone: str | None = Field(default=None, max_length=30)


class RegisterDoctor(RegisterBase):
    role: Literal["doctor"]
    specialty: str = Field(min_length=2, max_length=100)
    license_number: str = Field(min_length=3, max_length=50)


class RegisterLab(RegisterBase):
    role: Literal["lab"]
    lab_name: str = Field(min_length=2, max_length=150)
    address: str = Field(min_length=3, max_length=255)
    phone: str | None = Field(default=None, max_length=30)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    services: str | None = None


# Discriminated by `role`; "admin" is rejected by validation (cannot register publicly).
RegisterRequest = RegisterPatient | RegisterDoctor | RegisterLab


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class PasswordChange(_Strict):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str

    _p = field_validator("new_password")(validate_password_strength)
