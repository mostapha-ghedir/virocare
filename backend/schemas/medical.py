from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DoctorProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    full_name: str
    specialty: str


class MedicalRecordCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    patient_id: int
    diagnosis: str = Field(min_length=1, max_length=5000)
    notes: str | None = Field(default=None, max_length=10000)


class MedicalRecordUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    diagnosis: str | None = Field(default=None, min_length=1, max_length=5000)
    notes: str | None = Field(default=None, max_length=10000)


class MedicalRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    patient_id: int
    doctor_id: int
    diagnosis: str
    notes: str | None
    created_at: datetime
    updated_at: datetime


class PatientDetailOut(BaseModel):
    profile: "PatientProfileOut"
    records: list[MedicalRecordOut]


from backend.schemas.patient import PatientProfileOut  # noqa: E402

PatientDetailOut.model_rebuild()
