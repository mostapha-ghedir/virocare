from backend.models import DoctorProfile, LabProfile, PatientProfile, User
from backend.security.password import hash_password

PASSWORD = "Str0ngPassword1"


def create_user(db, username, role="patient", *, approved=True, active=True, parent_id=None, with_profile=True):
    u = User(username=username, email=f"{username}@example.com", hashed_password=hash_password(PASSWORD),
             role=role, is_approved=approved, is_active=active, parent_id=parent_id)
    db.add(u)
    db.flush()
    if with_profile and parent_id is None:
        if role == "patient":
            db.add(PatientProfile(user_id=u.id, patient_code=f"P-{100000 + u.id}", full_name=f"Name {username}"))
        elif role == "doctor":
            db.add(DoctorProfile(user_id=u.id, full_name=f"Dr {username}", specialty="ID", license_number=f"L-{username}"))
        elif role == "lab":
            db.add(LabProfile(user_id=u.id, lab_name=f"Lab {username}", address="1 Test St"))
    db.commit()
    return u


def login(client, username, password=PASSWORD):
    r = client.post("/api/auth/login", data={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def token_headers_for(user_id):
    """Directly mint a token (to test accounts that cannot log in)."""
    from backend.security.jwt import create_access_token
    return {"Authorization": f"Bearer {create_access_token(user_id)}"}


def patient_payload(**over):
    d = {"role": "patient", "username": "alice", "email": "alice@example.com",
         "password": PASSWORD, "full_name": "Alice Test"}
    d.update(over)
    return d


from datetime import timedelta  # noqa: E402

from backend.models import DoctorPatient, LabRequest  # noqa: E402
from backend.utils.helpers import utcnow  # noqa: E402


def profile(user):
    return {"patient": lambda: user.patient_profile, "doctor": lambda: user.doctor_profile,
            "lab": lambda: user.lab_profile}[user.role]()


def link(db, doctor_user, patient_user, status="active"):
    db.add(DoctorPatient(doctor_id=profile(doctor_user).id, patient_id=profile(patient_user).id, status=status))
    db.commit()


def new_request(db, doctor_user, patient_user, lab_user, status="requested", test_type="full_panel"):
    lr = LabRequest(doctor_id=profile(doctor_user).id, patient_id=profile(patient_user).id,
                    lab_id=profile(lab_user).id, test_type=test_type, status=status)
    db.add(lr)
    db.commit()
    return lr


def future(days=3):
    return (utcnow() + timedelta(days=days)).isoformat()
