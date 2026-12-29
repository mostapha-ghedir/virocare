"""Import every model so Base.metadata (and Alembic) sees all tables."""
from backend.models.appointment import Appointment
from backend.models.audit import AuditLog, Notification
from backend.models.communication import RequestMessage, RequestReadState
from backend.models.education import DoctorPost, EducationalContent, PublicQuestion
from backend.models.laboratory import LabProfile, LabRequest, LabResult, LabResultRevision
from backend.models.medical import DoctorPatient, DoctorProfile, MedicalRecord
from backend.models.patient import PatientProfile
from backend.models.user import User

__all__ = [
    "Appointment", "AuditLog", "RequestMessage", "RequestReadState", "DoctorPost", "PublicQuestion", "Notification", "EducationalContent", "LabProfile",
    "LabRequest", "LabResult", "LabResultRevision", "DoctorPatient", "DoctorProfile",
    "MedicalRecord", "PatientProfile", "User",
]
