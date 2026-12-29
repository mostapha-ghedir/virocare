from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Kind = Literal["consultation", "lab_visit"]


class AppointmentCreate(BaseModel):
    """The patient books ONE appointment with ONE provider: a doctor (consultation) or a laboratory (lab_visit)."""
    model_config = ConfigDict(extra="forbid")
    kind: Kind
    doctor_id: int | None = None
    lab_id: int | None = None
    requested_date: datetime
    lab_request_id: int | None = None        # optional, lab visits only: the prescription this visit is for
    notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _one_provider(self):
        if self.kind == "consultation" and (self.doctor_id is None or self.lab_id is not None or self.lab_request_id is not None):
            raise ValueError("appointment_provider_mismatch")
        if self.kind == "lab_visit" and (self.lab_id is None or self.doctor_id is not None):
            raise ValueError("appointment_provider_mismatch")
        return self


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
    kind: str
    lab_request_id: int | None
    requested_date: datetime
    proposed_date: datetime | None
    confirmed_date: datetime | None
    patient_confirmed: bool
    doctor_confirmed: bool
    lab_confirmed: bool
    status: str
    notes: str | None
    created_at: datetime
    updated_at: datetime


class AppointmentPatientView(AppointmentBase):
    doctor_id: int | None = None
    doctor_name: str | None = None
    lab_id: int | None = None
    lab_name: str | None = None
    request_test_type: str | None = None


class AppointmentDoctorView(AppointmentBase):
    patient_id: int
    patient_name: str | None = None
    patient_code: str | None = None


class AppointmentLabView(AppointmentBase):
    """No patient id/name: pseudonymous code only."""
    patient_code: str | None = None
    request_test_type: str | None = None
