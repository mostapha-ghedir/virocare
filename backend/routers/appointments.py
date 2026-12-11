"""Shared appointment actions. Visibility and authority depend on the caller's party (doctor/lab/patient)
and are checked per object; each party gets its own view (labs never see patient identity)."""
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from backend.dependencies import get_db, require_role
from backend.models import User
from backend.models.enums import Role
from backend.schemas.appointment import AppointmentConfirm, AppointmentPropose
from backend.services import appointment_service as svc

router = APIRouter(prefix="/api/appointments", tags=["appointments"])
Party = Annotated[User, Depends(require_role(Role.doctor, Role.lab, Role.patient))]
DB = Annotated[Session, Depends(get_db)]


@router.put("/{appointment_id}/propose", response_model=None)
def propose(appointment_id: int, data: AppointmentPropose, request: Request, user: Party, db: DB):
    appt, party = svc.get_for_user(db, user, appointment_id)
    return svc.view_for(db, party, svc.propose(db, user, appt, party, data.proposed_date, request))


@router.put("/{appointment_id}/confirm", response_model=None)
def confirm(appointment_id: int, data: AppointmentConfirm, request: Request, user: Party, db: DB):
    appt, party = svc.get_for_user(db, user, appointment_id)
    return svc.view_for(db, party, svc.confirm(db, user, appt, party, data.proposed_date, request))


@router.put("/{appointment_id}/cancel", response_model=None)
def cancel(appointment_id: int, request: Request, user: Party, db: DB):
    appt, party = svc.get_for_user(db, user, appointment_id)
    return svc.view_for(db, party, svc.cancel(db, user, appt, request))
