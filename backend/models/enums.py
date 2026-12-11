"""Shared enumerations (string-valued so they are stable in the DB and JSON)."""
from enum import Enum


class Role(str, Enum):
    admin = "admin"
    doctor = "doctor"
    lab = "lab"
    patient = "patient"


class LabRequestStatus(str, Enum):
    requested = "requested"
    approved_by_lab = "approved_by_lab"
    scheduled = "scheduled"
    sample_collected = "sample_collected"
    in_progress = "in_progress"
    validated = "validated"
    transmitted = "transmitted"
    cancelled = "cancelled"


class AppointmentStatus(str, Enum):
    pending = "pending"
    confirmed_by_lab = "confirmed_by_lab"
    confirmed_by_doctor = "confirmed_by_doctor"
    finalized = "finalized"
    cancelled = "cancelled"


class DoctorPatientStatus(str, Enum):
    pending = "pending"
    active = "active"
    revoked = "revoked"


def values(enum_cls: type[Enum]) -> str:
    """SQL list of enum values for CHECK constraints."""
    return ", ".join(f"'{e.value}'" for e in enum_cls)
