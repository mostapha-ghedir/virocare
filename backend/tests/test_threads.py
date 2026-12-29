from sqlalchemy import select

from backend.models import AuditLog, LabRequest, RequestMessage
from backend.security.rate_limit import limiter
from backend.tests.helpers import future, login, new_request, profile

KARIM = {"full_name": "Karim Benslimane", "phone": "+213 555 12 34 56"}


def post(client, who, rid, body="Bonjour", **extra):
    return client.post(f"/api/requests/{rid}/thread/messages", json={"body": body, **extra}, headers=login(client, who))


def thread(client, who, rid, **query):
    return client.get(f"/api/requests/{rid}/thread", params=query, headers=login(client, who))


def set_identity(session, world):
    p = profile(world.pat)
    p.full_name, p.phone = KARIM["full_name"], KARIM["phone"]
    session.commit()


# ---------------------------------------------------------------- access
def test_only_the_two_sides_of_the_request_can_read_or_write(client, world, session):
    lr = new_request(session, world.doc, world.pat, world.lab)
    for who in ("doc1", "lab1", "tech1"):
        assert thread(client, who, lr.id).status_code == 200
    for who in ("doc2", "lab2"):                                                  # right role, wrong request -> invisible
        assert thread(client, who, lr.id).status_code == 404
        assert post(client, who, lr.id).status_code == 404
    for who in ("pat1", "root"):                                                  # wrong role entirely
        assert thread(client, who, lr.id).status_code == 403
        assert post(client, who, lr.id).status_code == 403
    assert client.get(f"/api/requests/{lr.id}/thread").status_code == 401
    assert thread(client, "doc1", 99999).status_code == 404


def test_conversation_roundtrip_polling_and_labels(client, world, session):
    lr = new_request(session, world.doc, world.pat, world.lab)
    first = post(client, "doc1", lr.id, "Merci de traiter en priorité.")
    assert first.status_code == 201 and first.json()["sender_label"] == "Dr doc1" and first.json()["from_my_side"] is True
    second = post(client, "tech1", lr.id, "Bien reçu, nous commençons.").json()          # a technician speaks for the laboratory
    assert second["sender_label"] == "Lab lab1" and second["from_my_side"] is True
    as_doctor = thread(client, "doc1", lr.id).json()
    assert [m["from_my_side"] for m in as_doctor["messages"]] == [True, False] and as_doctor["my_side"] == "doctor"
    as_lab = thread(client, "lab1", lr.id).json()
    assert as_lab["my_side"] == "lab" and as_lab["patient_code"] == profile(world.pat).patient_code
    newer = thread(client, "doc1", lr.id, after_id=first.json()["id"]).json()["messages"]
    assert [m["id"] for m in newer] == [second["id"]]                                     # polling returns only what is new
    assert "Name pat1" not in thread(client, "lab1", lr.id).text                          # no patient identity in the lab's view


# ---------------------------------------------------------------- pseudonymization guard
def test_doctor_cannot_leak_the_patients_identity_to_the_lab(client, world, session):
    set_identity(session, world)
    lr = new_request(session, world.doc, world.pat, world.lab)
    leaks = ["Le patient Karim Benslimane est à jeun.", "KARIM   benslimane", "dossier de M. Benslimane", "appeler le 0555 12 34 56",
             "joindre au +213555123456", "écrire à pat1@example.com", "contact: PAT1@EXAMPLE.COM"]
    for text in leaks:
        r = post(client, "doc1", lr.id, text)
        assert r.status_code == 400 and r.json()["error"]["code"] == "identifying_information", text
    assert session.scalar(select(RequestMessage).where(RequestMessage.kind == "message")) is None       # nothing was stored
    ok = post(client, "doc1", lr.id, "Patient P-413771 : prélèvement à jeun de 12 h, charge virale de contrôle.")
    assert ok.status_code == 201
    assert post(client, "lab1", lr.id, "Merci, noté.").status_code == 201                  # the lab does not know the identity


def test_identity_guard_also_protects_the_request_notes(client, world, session):
    set_identity(session, world)
    body = {"patient_id": profile(world.pat).id, "lab_id": profile(world.lab).id, "test_type": "cd4"}
    h = login(client, "doc1")
    bad = client.post("/api/doctor/requests", headers=h, json={**body, "clinical_notes": "Karim Benslimane, suivi trimestriel"})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "identifying_information"
    assert client.post("/api/doctor/requests", headers=h, json={**body, "clinical_notes": "Suivi trimestriel, à jeun"}).status_code == 201


# ---------------------------------------------------------------- whose turn is it?
def test_issue_report_turn_taking_and_resolution(client, world, session):
    lr = new_request(session, world.doc, world.pat, world.lab, status="in_progress")
    assert post(client, "doc1", lr.id, "Question ?", kind="issue", issue_type="delay").status_code == 403         # only labs report issues
    issue = post(client, "lab1", lr.id, "Prescription incomplète : traitement en cours ?", kind="issue", issue_type="info_missing")
    assert issue.status_code == 201 and issue.json()["issue_type"] == "info_missing"
    assert thread(client, "doc1", lr.id).json()["awaiting"] == "doctor"
    assert post(client, "doc1", lr.id, "Aucun traitement en cours.").status_code == 201
    assert thread(client, "lab1", lr.id).json()["awaiting"] == "lab"                                           # ball back to the lab
    resolved = client.put(f"/api/requests/{lr.id}/thread/resolve", headers=login(client, "lab1"))
    assert resolved.status_code == 200 and resolved.json()["awaiting"] is None
    assert resolved.json()["messages"][-1]["event"] == "thread_resolved"
    assert client.put(f"/api/requests/{lr.id}/thread/resolve", headers=login(client, "lab1")).status_code == 409


def test_lists_show_who_must_answer_and_unread_counts(client, world, session):
    lr = new_request(session, world.doc, world.pat, world.lab, status="in_progress")
    post(client, "lab1", lr.id, "Échantillon légèrement hémolysé.", kind="issue", issue_type="sample_unsuitable")
    post(client, "lab1", lr.id, "Merci de confirmer.")
    mine = client.get("/api/doctor/requests", headers=login(client, "doc1")).json()[0]
    assert mine["awaiting"] == "doctor" and mine["unread_messages"] == 2
    sender_view = client.get("/api/lab/requests", headers=login(client, "lab1")).json()[0]
    assert sender_view["unread_messages"] == 0 and sender_view["awaiting"] == "doctor"                        # own messages are never unread
    last = thread(client, "doc1", lr.id).json()["messages"][-1]["id"]
    assert client.get("/api/doctor/requests", headers=login(client, "doc1")).json()[0]["unread_messages"] == 2   # reading alone does not mark
    assert client.put(f"/api/requests/{lr.id}/thread/read", json={"last_message_id": last}, headers=login(client, "doc1")).status_code == 204
    assert client.get("/api/doctor/requests", headers=login(client, "doc1")).json()[0]["unread_messages"] == 0
    assert client.get("/api/lab/requests", headers=login(client, "tech1")).json()[0]["unread_messages"] == 0       # a colleague's message is not news for my side
    post(client, "doc1", lr.id, "Réponse du médecin.")
    assert client.get("/api/lab/requests", headers=login(client, "tech1")).json()[0]["unread_messages"] == 1       # but the doctor's is, for every lab user


def test_read_marker_never_goes_backwards_or_beyond_the_thread(client, world, session):
    lr = new_request(session, world.doc, world.pat, world.lab)
    ids = [post(client, "lab1", lr.id, f"m{i}").json()["id"] for i in range(3)]
    h = login(client, "doc1")
    client.put(f"/api/requests/{lr.id}/thread/read", json={"last_message_id": ids[1]}, headers=h)
    assert client.get("/api/doctor/requests", headers=h).json()[0]["unread_messages"] == 1
    client.put(f"/api/requests/{lr.id}/thread/read", json={"last_message_id": 1}, headers=h)                    # older value: ignored
    assert client.get("/api/doctor/requests", headers=h).json()[0]["unread_messages"] == 1
    client.put(f"/api/requests/{lr.id}/thread/read", json={"last_message_id": 10**6}, headers=h)
    assert client.get("/api/doctor/requests", headers=h).json()[0]["unread_messages"] == 0


# ---------------------------------------------------------------- recollection
def test_recollection_sends_the_request_back_to_scheduling(client, world, session):
    lr = new_request(session, world.doc, world.pat, world.lab, status="sample_collected")
    lr.scheduled_at = None
    r = post(client, "lab1", lr.id, "Échantillon coagulé, nouveau prélèvement nécessaire.", kind="issue", issue_type="recollection_needed")
    assert r.status_code == 201
    session.expire_all()
    fresh = session.get(LabRequest, lr.id)
    assert fresh.status == "scheduled" and fresh.scheduled_at is None and fresh.awaiting == "doctor"
    events = [m["params"] for m in thread(client, "doc1", lr.id).json()["messages"] if m["event"] == "status_changed"]
    assert {"from": "sample_collected", "to": "scheduled"} in events
    # the normal path continues: it can be scheduled and collected again
    lab = login(client, "lab1")
    assert client.put(f"/api/lab/requests/{lr.id}/status", json={"status": "scheduled"}, headers=lab).status_code == 400     # a new date is required
    again = client.put(f"/api/lab/requests/{lr.id}/status", json={"status": "scheduled", "scheduled_at": future()}, headers=lab)
    assert again.status_code == 200 and again.json()["scheduled_at"] is not None                                          # re-scheduled
    assert client.put(f"/api/lab/requests/{lr.id}/status", json={"status": "sample_collected"}, headers=lab).status_code == 200


def test_recollection_is_refused_when_it_makes_no_sense_and_nothing_is_stored(client, world, session):
    for status in ("requested", "approved_by_lab", "validated", "transmitted"):
        lr = new_request(session, world.doc, world.pat, world.lab, status=status)
        r = post(client, "lab1", lr.id, "Nouveau prélèvement ?", kind="issue", issue_type="recollection_needed")
        assert r.status_code == 409 and r.json()["error"]["code"] == "recollection_not_possible", status
        session.expire_all()
        assert session.get(LabRequest, lr.id).status == status
        assert session.scalar(select(RequestMessage).where(RequestMessage.lab_request_id == lr.id, RequestMessage.kind == "issue")) is None


def test_cancelled_requests_close_the_conversation_but_stay_readable(client, world, session):
    lr = new_request(session, world.doc, world.pat, world.lab, status="cancelled")
    assert post(client, "doc1", lr.id).json()["error"]["code"] == "thread_closed"
    assert thread(client, "doc1", lr.id).status_code == 200


# ---------------------------------------------------------------- timeline, notifications, audit
def test_timeline_records_what_happens_to_the_request(client, world, session):
    h = login(client, "doc1")
    rid = client.post("/api/doctor/requests", headers=h, json={"patient_id": profile(world.pat).id, "lab_id": profile(world.lab).id, "test_type": "cd4"}).json()["id"]
    client.put(f"/api/lab/requests/{rid}/status", json={"status": "approved_by_lab"}, headers=login(client, "lab1"))
    events = [(m["event"], m["params"]) for m in thread(client, "lab1", rid).json()["messages"]]
    assert events[0][0] == "request_created" and events[1] == ("status_changed", {"from": "requested", "to": "approved_by_lab"})
    assert all(m["body"] is None and m["sender_role"] == "system" for m in thread(client, "lab1", rid).json()["messages"])


def test_each_side_is_notified_and_audit_never_stores_the_text(client, world, session):
    lr = new_request(session, world.doc, world.pat, world.lab, status="in_progress")
    secret = "Texte confidentiel de la discussion"
    post(client, "lab1", lr.id, secret, kind="issue", issue_type="delay")
    post(client, "doc1", lr.id, secret + " bis")
    docs = client.get("/api/notifications", headers=login(client, "doc1")).json()
    labs = client.get("/api/notifications", headers=login(client, "lab1")).json()
    assert any(n["message_key"] == "notif_thread_issue" and n["params"] == {"request_id": lr.id} for n in docs)
    assert any(n["message_key"] == "notif_thread_message" and n["params"] == {"request_id": lr.id} for n in labs)
    assert secret not in str(docs) + str(labs)
    rows = session.scalars(select(AuditLog).where(AuditLog.action == "request_message_sent")).all()
    assert len(rows) == 2 and secret not in " ".join(r.details or "" for r in rows) and '"issue_type": "delay"' in rows[0].details


# ---------------------------------------------------------------- input validation and abuse
def test_message_validation(client, world, session):
    lr = new_request(session, world.doc, world.pat, world.lab)
    assert post(client, "doc1", lr.id, "   ").status_code == 422
    assert post(client, "doc1", lr.id, "x" * 4001).status_code == 422
    assert post(client, "lab1", lr.id, "x", kind="issue").status_code == 422                       # issue needs a type
    assert post(client, "lab1", lr.id, "x", issue_type="delay").status_code == 422                 # plain message cannot carry one
    assert post(client, "lab1", lr.id, "x", kind="issue", issue_type="weird").status_code == 422
    assert post(client, "lab1", lr.id, "x", sender_role="doctor").status_code == 422               # no mass assignment
    html = post(client, "lab1", lr.id, "<script>alert(1)</script>")
    assert html.status_code == 201 and html.json()["body"] == "<script>alert(1)</script>"          # stored as plain text; the UI never renders HTML


def test_message_sending_is_rate_limited(client, world, session):
    lr = new_request(session, world.doc, world.pat, world.lab)
    h = login(client, "doc1")
    limiter.enabled = True
    limiter.reset()
    codes = [client.post(f"/api/requests/{lr.id}/thread/messages", json={"body": "ping"}, headers=h).status_code for _ in range(32)]
    assert codes[:30] == [201] * 30 and 429 in codes[30:]
