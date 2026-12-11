from datetime import datetime

from pydantic import BaseModel, ConfigDict


class PatientProfileOut(BaseModel):
    """Full view: only for the patient themself or an assigned doctor."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    patient_code: str
    full_name: str
    birth_year: int | None
    gender: str | None
    phone: str | None
    created_at: datetime


class PatientPseudonymOut(BaseModel):
    """Laboratory view: pseudonymous code ONLY. No name, e-mail, username or phone."""
    model_config = ConfigDict(from_attributes=True)
    patient_code: str
