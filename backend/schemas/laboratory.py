from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

TestType = Literal["hiv_viral_load", "cd4", "hbv_dna", "hcv_rna", "full_panel"]
StatusLiteral = Literal[
    "requested", "approved_by_lab", "scheduled", "sample_collected",
    "in_progress", "validated", "transmitted", "cancelled",
]


class LabPublicOut(BaseModel):
    """Public listing: no user identifiers."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    lab_name: str
    address: str
    phone: str | None
    latitude: float | None
    longitude: float | None
    services: str | None


class LabRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    patient_id: int
    lab_id: int
    test_type: TestType
    clinical_notes: str | None = Field(default=None, max_length=2000)


class LabRequestStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: StatusLiteral
    scheduled_at: datetime | None = None


class LabRequestOut(BaseModel):
    """Doctor view (doctor is allowed to know the patient)."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    doctor_id: int
    patient_id: int
    patient_name: str | None = None
    patient_code: str | None = None
    lab_id: int
    lab_name: str | None = None
    test_type: str
    status: str
    clinical_notes: str | None
    requested_at: datetime
    scheduled_at: datetime | None
    updated_at: datetime
    result_id: int | None = None
    awaiting: str | None = None        # 'doctor' | 'lab' | None (who must answer in the conversation)
    unread_messages: int = 0


class LabResultCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    viral_load_hiv: float | None = Field(default=None, ge=0)        # copies/mL
    hiv_below_detection: bool = False
    cd4_count: int | None = Field(default=None, ge=0, le=5000)      # cells/mm3
    hbv_dna: float | None = Field(default=None, ge=0)               # IU/mL
    hbv_below_detection: bool = False
    hcv_rna: float | None = Field(default=None, ge=0)               # IU/mL
    hcv_below_detection: bool = False

    @model_validator(mode="after")
    def _consistent(self):
        for value, flag in ((self.viral_load_hiv, self.hiv_below_detection),
                            (self.hbv_dna, self.hbv_below_detection),
                            (self.hcv_rna, self.hcv_below_detection)):
            if flag and value is not None:
                raise ValueError("value_and_below_detection_conflict")
        has_value = any(v is not None for v in (self.viral_load_hiv, self.cd4_count, self.hbv_dna, self.hcv_rna)) \
            or self.hiv_below_detection or self.hbv_below_detection or self.hcv_below_detection
        if not has_value:
            raise ValueError("at_least_one_result_required")
        return self


class LabResultCorrect(LabResultCreate):
    reason: str = Field(min_length=5, max_length=1000)


class LabResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    lab_request_id: int
    viral_load_hiv: float | None
    hiv_below_detection: bool
    cd4_count: int | None
    hbv_dna: float | None
    hbv_below_detection: bool
    hcv_rna: float | None
    hcv_below_detection: bool
    validated_at: datetime | None
    transmitted_at: datetime | None
    created_at: datetime


class ResultContextOut(LabResultOut):
    """Result as shown to a patient or doctor (never contains validator/entry user ids)."""
    test_type: str | None = None
    lab_name: str | None = None
    patient_id: int | None = None
    patient_code: str | None = None
    released_at: datetime | None = None   # set when the doctor released the result to the patient


class LabRequestForLab(BaseModel):
    """Laboratory view: pseudonymous patient_code only; no patient id, name or contact."""
    id: int
    patient_code: str
    test_type: str
    status: str
    clinical_notes: str | None
    requested_at: datetime
    scheduled_at: datetime | None
    updated_at: datetime
    result: LabResultOut | None = None
    revision_count: int = 0
    awaiting: str | None = None
    unread_messages: int = 0


class PatientLabRequestOut(BaseModel):
    """What a patient may know about the tests their doctor ordered (no clinical notes)."""
    id: int
    test_type: str
    status: str
    lab_id: int
    lab_name: str
    doctor_name: str
    requested_at: datetime
    scheduled_at: datetime | None
