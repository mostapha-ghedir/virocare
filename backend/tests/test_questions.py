from sqlalchemy import select

from backend.models import AuditLog, PublicQuestion
from backend.security.rate_limit import limiter
from backend.tests.helpers import create_user, login, token_headers_for

Q = {"text": "Le dépistage du VIH est-il gratuit et anonyme ?", "category": "hiv", "language": "fr"}
ANSWER = "Le dépistage est proposé dans de nombreux centres ; renseignez-vous auprès d'un laboratoire partenaire."


def ask(client, **over):
    return client.post("/api/public/questions", json={**Q, **over})


def test_visitor_asks_without_account_and_gets_a_secret_token(client, session):
    r = ask(client)
    assert r.status_code == 201 and r.json()["status"] == "pending" and len(r.json()["token"]) >= 30
    q = session.scalar(select(PublicQuestion))
    assert q.status == "pending" and q.token == r.json()["token"]


def test_questions_are_private_until_a_doctor_answers(client, world, session):
    token = ask(client).json()["token"]
    assert client.get("/api/public/questions").json() == []
    assert client.get(f"/api/public/questions/track/{token}").json() == {
        "status": "pending", "text": Q["text"], "answer": None, "answered_at": None, "answered_by_name": None}
    qid = session.scalar(select(PublicQuestion.id))
    assert client.post(f"/api/doctor-space/questions/{qid}/answer", json={"answer": ANSWER}, headers=login(client, "doc1")).status_code == 200
    public = client.get("/api/public/questions").json()
    assert len(public) == 1 and public[0]["answer"] == ANSWER and public[0]["answered_by_name"] == "Dr doc1"
    assert public[0]["answered_by_specialty"] == "ID"
    assert "token" not in public[0] and "token" not in str(public)          # the secret never appears in public listings
    tracked = client.get(f"/api/public/questions/track/{token}").json()
    assert tracked["status"] == "answered" and tracked["answer"] == ANSWER


def test_input_validation_and_spam_defenses(client, session):
    assert ask(client, text="short").status_code == 422
    assert ask(client, text="x" * 1001).status_code == 422
    assert ask(client, category="politics").status_code == 422
    assert ask(client, language="de").status_code == 422
    r = ask(client, text="Voir mon site https://spam.example pour des offres")
    assert r.status_code == 422 and "links_not_allowed" in r.text
    assert ask(client, text="Visitez www.spam.example pour une promotion").status_code == 422
    assert client.post("/api/public/questions", json={**Q, "status": "answered"}).status_code == 422     # no mass assignment
    assert session.scalar(select(PublicQuestion)) is None


def test_honeypot_pretends_success_but_stores_nothing(client, session):
    r = ask(client, website="http://bot.example")
    assert r.status_code == 201
    assert session.scalar(select(PublicQuestion)) is None


def test_submission_is_rate_limited(client):
    limiter.enabled = True
    limiter.reset()
    codes = [ask(client).status_code for _ in range(5)]
    assert codes[:3] == [201, 201, 201] and codes[3] == 429


def test_unknown_token_and_tracking_hides_moderated_questions(client, world, session):
    assert client.get("/api/public/questions/track/does-not-exist").status_code == 404
    token = ask(client).json()["token"]
    qid = session.scalar(select(PublicQuestion.id))
    client.post(f"/api/doctor-space/questions/{qid}/answer", json={"answer": ANSWER}, headers=login(client, "doc1"))
    client.put(f"/api/doctor-space/questions/{qid}/hide", headers=login(client, "root"))
    assert client.get("/api/public/questions").json() == []
    assert client.get(f"/api/public/questions/track/{token}").status_code == 404


def test_doctor_can_reject_and_rejected_is_never_public(client, world, session):
    token = ask(client, text="Question inappropriée ou hors sujet ici").json()["token"]
    qid = session.scalar(select(PublicQuestion.id))
    assert client.put(f"/api/doctor-space/questions/{qid}/reject", headers=login(client, "doc1")).json()["status"] == "rejected"
    assert client.get("/api/public/questions").json() == []
    assert client.get(f"/api/public/questions/track/{token}").json()["status"] == "rejected"
    assert client.post(f"/api/doctor-space/questions/{qid}/answer", json={"answer": ANSWER}, headers=login(client, "doc1")).status_code == 409


def test_first_answer_wins_and_answers_are_validated(client, world, session):
    ask(client)
    qid = session.scalar(select(PublicQuestion.id))
    h1, h2 = login(client, "doc1"), login(client, "doc2")
    assert client.post(f"/api/doctor-space/questions/{qid}/answer", json={"answer": "trop court"}, headers=h1).status_code == 422
    assert client.post(f"/api/doctor-space/questions/{qid}/answer", json={"answer": ANSWER}, headers=h1).status_code == 200
    again = client.post(f"/api/doctor-space/questions/{qid}/answer", json={"answer": ANSWER + " (autre)"}, headers=h2)
    assert again.status_code == 409 and again.json()["error"]["code"] == "question_already_handled"
    assert client.post("/api/doctor-space/questions/999/answer", json={"answer": ANSWER}, headers=h1).status_code == 404


def test_staff_listing_filters(client, world, session):
    for i in range(3):
        ask(client, text=f"Question numéro {i} sur les hépatites ?", category="hbv" if i else "hiv")
    h = login(client, "doc1")
    assert len(client.get("/api/doctor-space/questions?status=pending", headers=h).json()) == 3
    assert len(client.get("/api/doctor-space/questions?category=hbv", headers=h).json()) == 2
    assert client.get("/api/doctor-space/questions?status=weird", headers=h).status_code == 422
    first = client.get("/api/doctor-space/questions", headers=h).json()[-1]["id"]
    client.post(f"/api/doctor-space/questions/{first}/answer", json={"answer": ANSWER}, headers=h)
    assert len(client.get("/api/doctor-space/questions?status=pending", headers=h).json()) == 2


def test_only_doctors_answer_and_only_staff_see_the_queue(client, world, session):
    ask(client)
    qid = session.scalar(select(PublicQuestion.id))
    create_user(session, "docp", "doctor", approved=False)
    assert client.get("/api/doctor-space/questions").status_code == 401
    for name in ("pat1", "lab1", "tech1"):
        h = login(client, name)
        assert client.get("/api/doctor-space/questions", headers=h).status_code == 403
        assert client.post(f"/api/doctor-space/questions/{qid}/answer", json={"answer": ANSWER}, headers=h).status_code == 403
    pending_doc = session.scalar(select(type(world.doc)).where(type(world.doc).username == "docp"))
    assert client.get("/api/doctor-space/questions", headers=token_headers_for(pending_doc.id)).status_code == 403
    assert client.post(f"/api/doctor-space/questions/{qid}/answer", json={"answer": ANSWER}, headers=login(client, "root")).status_code == 403  # admins moderate, they do not answer


def test_admin_moderation_and_audit_trail(client, world, session):
    token = ask(client).json()["token"]
    qid = session.scalar(select(PublicQuestion.id))
    client.post(f"/api/doctor-space/questions/{qid}/answer", json={"answer": ANSWER}, headers=login(client, "doc1"))
    ah, dh = login(client, "root"), login(client, "doc1")
    assert client.put(f"/api/doctor-space/questions/{qid}/hide", headers=dh).status_code == 403
    assert client.put(f"/api/doctor-space/questions/{qid}/hide", headers=ah).json()["is_hidden"] is True
    assert client.get("/api/doctor-space/questions", headers=dh).json() == []                      # hidden for doctors
    assert client.get("/api/doctor-space/questions", headers=ah).json()[0]["is_hidden"] is True    # visible to the moderator
    assert client.put(f"/api/doctor-space/questions/{qid}/unhide", headers=ah).json()["is_hidden"] is False
    assert len(client.get("/api/public/questions").json()) == 1
    assert client.delete(f"/api/doctor-space/questions/{qid}", headers=dh).status_code == 403
    assert client.delete(f"/api/doctor-space/questions/{qid}", headers=ah).status_code == 204
    assert client.get(f"/api/public/questions/track/{token}").status_code == 404
    actions = {a.action for a in session.scalars(select(AuditLog))}
    assert {"public_question_submitted", "public_question_answered", "public_question_hidden",
            "public_question_unhidden", "public_question_deleted"} <= actions
    submitted = session.scalar(select(AuditLog).where(AuditLog.action == "public_question_submitted"))
    assert submitted.user_id is None and Q["text"] not in (submitted.details or "")                # no question text in the audit log
