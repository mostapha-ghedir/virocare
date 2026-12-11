from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class AppointmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doctor_id: int
    lab_id: int
    requested_date: datetime
    lab_request_id: int | None = None
    notes: str | None = Field(default=None, max_length=1000)


class AppointmentPropose(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proposed_date: datetime


class AppointmentConfirm(BaseModel):
    """The party states WHICH date it confirms, so a concurrent change cannot be confirmed blindly."""
    model_config = ConfigDict(extra="forbid")
    proposed_date: datetime


class AppointmentBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    lab_request_id: int | None
    requested_date: datetime
    proposed_date: datetime | None
    confirmed_date: datetime | None
    doctor_confirmed: bool
    lab_confirmed: bool
    status: str
    notes: str | None
    created_at: datetime
    updated_at: datetime


class AppointmentPatientView(AppointmentBase):
    doctor_id: int
    doctor_name: str | None = None
    lab_id: int
    lab_name: str | None = None


class AppointmentDoctorView(AppointmentBase):
    patient_id: int
    patient_name: str | None = None
    patient_code: str | None = None
    lab_id: int
    lab_name: str | None = None


class AppointmentLabView(AppointmentBase):
    """No patient id/name: pseudonymous code only."""
    patient_code: str | None = None
