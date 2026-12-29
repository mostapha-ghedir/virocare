"""Pseudonymization guard. Laboratories must never learn who a patient is, but the doctor who writes to them knows the
patient's name. This detects the patient's own identifiers inside free text so the server can refuse it (the check
is server-side: it never relies on the browser)."""
import re
import unicodedata

from backend.models import PatientProfile
from backend.utils.exceptions import BadRequest

MIN_TOKEN = 4          # shorter name parts are too common as ordinary words


def _norm(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " " + re.sub(r"[^\w]+", " ", stripped, flags=re.UNICODE).strip() + " "


def find_identifiers(text: str, patient: PatientProfile) -> list[str]:
    """Returns the kinds of identifier found ('full_name', 'name_part', 'phone', 'email'); empty if none."""
    found: list[str] = []
    haystack = _norm(text)
    name = _norm(patient.full_name).strip()
    if name and f" {name} " in haystack:
        found.append("full_name")
    elif any(len(token) >= MIN_TOKEN and f" {token} " in haystack for token in name.split()):
        found.append("name_part")
    digits = re.sub(r"\D", "", text)
    phone = re.sub(r"\D", "", patient.phone or "")
    if len(phone) >= 6 and phone[-8:] in digits:
        found.append("phone")
    email = (patient.user.email or "").lower()
    if email and (email in text.lower() or (len(email.split("@")[0]) >= 5 and email.split("@")[0] in text.lower())):
        found.append("email")
    return found


def assert_no_identifiers(text: str | None, patient: PatientProfile) -> None:
    if text and find_identifiers(text, patient):
        raise BadRequest("identifying_information",
                         "The text contains information that identifies the patient; the laboratory must only see the patient code")
