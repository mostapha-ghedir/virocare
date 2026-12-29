"""Synthetic demonstration data (NO real patients, NO real laboratories).

Usage:  python -m scripts.seed_data [--password P] [--reset]
Without --password a random one is generated and printed once (it is never stored in the repository).
All demo accounts share that password. Demo lab values are invented to exercise the charts; they carry no medical meaning.
"""
import argparse
import os
import secrets
import sys
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

import backend.models  # noqa: F401
from backend.database import Base, SessionLocal
from backend.models import (Appointment, AuditLog, DoctorPatient, DoctorPost, DoctorProfile, EducationalContent, LabProfile,
                            LabRequest, LabResult, MedicalRecord, PatientProfile, PublicQuestion, RequestMessage, User)
from backend.security.password import hash_password
from backend.utils.helpers import utcnow

# Verified public pages (existence checked when this project was built); shown as external links.
VIDEOS = [
    ("https://www.ecdc.europa.eu/en/publications-data/video-abc-hepatitis", "hbv",
     ("L'ABC des hépatites (ECDC)", "أبجدية التهاب الكبد (ECDC)", "The ABC of hepatitis (ECDC)")),
    ("https://www.ecdc.europa.eu/en/publications-data/hepatitis-b-and-c-detect-treat-prevent", "hcv",
     ("Hépatites B et C : dépister, traiter, prévenir (ECDC)", "التهاب الكبد B وC: الكشف والعلاج والوقاية (ECDC)", "Hepatitis B and C: Detect. Treat. Prevent. (ECDC)")),
    ("https://www.aidshilfe.de/video-series-basic-knowledge-hivaids", "hiv",
     ("Notions de base sur le VIH/sida (Deutsche Aidshilfe)", "معلومات أساسية عن HIV/الإيدز (Deutsche Aidshilfe)", "Basic knowledge of HIV/AIDS (Deutsche Aidshilfe)")),
]
NOTICE = ("Information générale, ne remplace pas l'avis d'un médecin.",
          "معلومات عامة لا تغني عن استشارة الطبيب.",
          "General information; it does not replace a doctor's advice.")
ARTICLES = [
    ("hiv", ("Comprendre le VIH", "فهم فيروس HIV", "Understanding HIV"),
     ("Le VIH attaque le système immunitaire, notamment les lymphocytes CD4. Il se transmet par le sang, les rapports sexuels non protégés et de la mère à l'enfant, pas par les contacts de la vie quotidienne. Le dépistage est le seul moyen de savoir si l'on est infecté, et les traitements actuels permettent de contrôler l'infection.",
      "يهاجم فيروس HIV الجهاز المناعي وخاصة خلايا CD4. ينتقل عبر الدم والعلاقات الجنسية غير المحمية ومن الأم إلى الطفل، ولا ينتقل بالمخالطة اليومية. الفحص هو الطريقة الوحيدة لمعرفة الإصابة، والعلاجات الحالية تتيح السيطرة على العدوى.",
      "HIV attacks the immune system, especially CD4 cells. It spreads through blood, unprotected sex and from mother to child, not through everyday contact. Testing is the only way to know, and current treatments can keep the infection under control.")),
    ("hbv", ("L'hépatite B", "التهاب الكبد B", "Hepatitis B"),
     ("L'hépatite B est une infection virale du foie qui peut devenir chronique. Un vaccin sûr et efficace existe. Le suivi repose sur des analyses régulières, dont la charge virale ADN du VHB, interprétées par le médecin.",
      "التهاب الكبد B عدوى فيروسية تصيب الكبد وقد تصبح مزمنة. يتوفر لقاح آمن وفعال. تعتمد المتابعة على تحاليل منتظمة منها الحمض النووي لفيروس HBV يفسرها الطبيب.",
      "Hepatitis B is a viral liver infection that can become chronic. A safe and effective vaccine exists. Follow-up relies on regular tests, including HBV DNA, interpreted by the doctor.")),
    ("hcv", ("L'hépatite C", "التهاب الكبد C", "Hepatitis C"),
     ("L'hépatite C se transmet principalement par le sang. Il n'existe pas de vaccin, mais des traitements antiviraux modernes guérissent la grande majorité des patients. L'ARN du VHC permet de confirmer l'infection et de suivre la réponse au traitement.",
      "ينتقل التهاب الكبد C أساساً عبر الدم. لا يوجد لقاح لكن العلاجات الحديثة المضادة للفيروس تشفي الغالبية العظمى من المرضى. يُستخدم الحمض الريبي لفيروس HCV لتأكيد العدوى ومتابعة الاستجابة للعلاج.",
      "Hepatitis C spreads mainly through blood. There is no vaccine, but modern antiviral treatments cure the large majority of patients. HCV RNA is used to confirm infection and follow the response to treatment.")),
    ("monitoring", ("Pourquoi surveiller sa charge virale ?", "لماذا نتابع الحمل الفيروسي؟", "Why monitor your viral load?"),
     ("La charge virale mesure la quantité de virus dans le sang et le taux de CD4 reflète l'état du système immunitaire. Ces valeurs sont suivies dans le temps ; seul votre médecin peut les interpréter. Cette plateforme n'établit aucun diagnostic.",
      "يقيس الحمل الفيروسي كمية الفيروس في الدم، ويعكس عدد CD4 حالة الجهاز المناعي. تُتابع هذه القيم عبر الزمن ولا يفسرها إلا طبيبك. هذه المنصة لا تضع أي تشخيص.",
      "Viral load measures the amount of virus in the blood and the CD4 count reflects immune status. These values are followed over time and only your doctor can interpret them. This platform makes no diagnosis.")),
    ("privacy", ("Vos données de santé sont protégées", "بياناتك الصحية محمية", "Your health data is protected"),
     ("Les laboratoires ne voient jamais votre nom : ils identifient votre échantillon par un code pseudonyme. Chaque consultation de dossier est journalisée. Ce prototype académique n'est pas certifié pour un usage médical réel.",
      "لا ترى المخابر اسمك أبداً: تحدد عينتك برمز مستعار. يُسجَّل كل اطلاع على السجل. هذا النموذج الأكاديمي غير معتمد للاستخدام الطبي الفعلي.",
      "Laboratories never see your name: they identify your sample with a pseudonymous code. Every record access is logged. This academic prototype is not certified for real medical use.")),
]


def _user(db, username, role, password, **kw):
    u = User(username=username, email=f"{username}@demo.virocare.example".replace("_", "-"),
             hashed_password=hash_password(password), role=role, is_active=True, **kw)
    db.add(u)
    db.flush()
    return u


def reset(db: Session) -> None:
    for table in reversed(Base.metadata.sorted_tables):
        db.execute(delete(table))
    db.commit()


def seed(db: Session, password: str) -> dict:
    if db.scalar(select(func.count()).select_from(User)):
        raise RuntimeError("Database is not empty. Run with --reset to wipe it first.")
    now = utcnow()
    day = lambda n: now - timedelta(days=n)   # noqa: E731

    admin = _user(db, "admin_demo", "admin", password, is_approved=True)

    def doctor(username, name, spec, lic, approved=True):
        u = _user(db, username, "doctor", password, is_approved=approved)
        p = DoctorProfile(user_id=u.id, full_name=name, specialty=spec, license_number=lic)
        db.add(p); db.flush()
        return u, p

    def lab(username, name, address, services, approved=True, at=(None, None)):
        u = _user(db, username, "lab", password, is_approved=approved)
        p = LabProfile(user_id=u.id, lab_name=name, address=address, phone=None, services=services,
                       latitude=at[0], longitude=at[1])
        db.add(p); db.flush()
        return u, p

    d1u, d1 = doctor("dr_benali", "Dr Démo Benali", "Maladies infectieuses", "DEMO-0001")
    d2u, d2 = doctor("dr_haddad", "Dr Démo Haddad", "Hépato-gastro-entérologie", "DEMO-0002")
    doctor("dr_pending", "Dr Démo En Attente", "Médecine interne", "DEMO-0003", approved=False)
    l1u, l1 = lab("lab_nord", "Laboratoire Démo Nord", "Adresse fictive n°1 (démo)", "Charge virale VIH, CD4, ADN VHB, ARN VHC", at=(35.556, 6.174))
    l2u, l2 = lab("lab_sud", "Laboratoire Démo Sud", "Adresse fictive n°2 (démo)", "Sérologies hépatites B et C, ARN VHC", at=(35.435, 7.143))
    lab("lab_pending", "Laboratoire Démo En Attente", "Adresse fictive n°3 (démo)", "—", approved=False)
    _user(db, "tech_nord", "lab", password, is_approved=True, parent_id=l1u.id)

    patients = []
    for i, (name, year, gender) in enumerate([("Karim Démo", 1985, "male"), ("Lina Démo", 1992, "female"), ("Yacine Démo", 1978, "male"),
                                              ("Meriem Démo", 2000, "female"), ("Sofiane Démo", 1969, "male")], start=1):
        u = _user(db, f"patient{i}", "patient", password, is_approved=True)
        p = PatientProfile(user_id=u.id, patient_code=f"P-{412000 + i * 1771}", full_name=name, birth_year=year, gender=gender)
        db.add(p); db.flush()
        patients.append((u, p))
    p1, p2, p3, p4, p5 = (p for _, p in patients)

    for doc, pat, status in [(d1, p1, "active"), (d1, p2, "active"), (d1, p3, "active"), (d1, p4, "pending"),
                             (d2, p3, "active"), (d2, p5, "active")]:
        db.add(DoctorPatient(doctor_id=doc.id, patient_id=pat.id, status=status))

    db.add_all([MedicalRecord(patient_id=p1.id, doctor_id=d1.id, diagnosis="Suivi VIH (donnée de démonstration)", notes="Entrée synthétique."),
                MedicalRecord(patient_id=p2.id, doctor_id=d1.id, diagnosis="Suivi hépatite B (donnée de démonstration)", notes="Entrée synthétique.")])

    # Transmitted history: (patient, doctor, lab, test_type, days_ago, values)
    history = [
        (p1, d1, l1, "full_panel", 270, dict(viral_load_hiv=52000.0, cd4_count=280)),
        (p1, d1, l1, "full_panel", 180, dict(viral_load_hiv=1800.0, cd4_count=350)),
        (p1, d1, l1, "full_panel", 90, dict(viral_load_hiv=240.0, cd4_count=430)),
        (p1, d1, l1, "full_panel", 20, dict(hiv_below_detection=True, cd4_count=510)),
        (p2, d1, l1, "hbv_dna", 200, dict(hbv_dna=8500000.0)),
        (p2, d1, l1, "hbv_dna", 110, dict(hbv_dna=210000.0)),
        (p2, d1, l2, "hbv_dna", 30, dict(hbv_dna=1500.0)),
        (p3, d1, l2, "hcv_rna", 150, dict(hcv_rna=1200000.0)),
        (p3, d1, l2, "hcv_rna", 25, dict(hcv_below_detection=True)),
    ]
    for pat, doc, lb, test, ago, values in history:
        lr = LabRequest(doctor_id=doc.id, patient_id=pat.id, lab_id=lb.id, test_type=test, status="transmitted",
                        requested_at=day(ago + 5), scheduled_at=day(ago + 3))
        db.add(lr); db.flush()
        released = day(ago) + timedelta(hours=1)          # transmitted = visible to the doctor and the patient at once
        db.add(LabResult(lab_request_id=lr.id, entered_by=lb.user_id, validated_by=lb.user_id, created_at=day(ago + 1),
                         validated_at=day(ago), transmitted_at=day(ago) + timedelta(hours=1),
                         released_at=released, released_by=lb.user_id, **values))

    # Open requests in every state (for the laboratory Kanban)
    def open_request(pat, doc, lb, test, status, **extra):
        lr = LabRequest(doctor_id=doc.id, patient_id=pat.id, lab_id=lb.id, test_type=test, status=status,
                        requested_at=day(2), **extra)
        db.add(lr); db.flush()
        return lr
    req_p1 = open_request(p1, d1, l1, "full_panel", "requested", clinical_notes="Contrôle trimestriel (démo).")
    hbv = open_request(p2, d1, l1, "hbv_dna", "approved_by_lab")
    # an open conversation: the laboratory needs clinical information, the doctor has to answer
    db.add(RequestMessage(lab_request_id=hbv.id, sender_user_id=l1u.id, sender_role="lab", kind="issue", issue_type="info_missing",
                          body="Merci de préciser si le patient est actuellement sous traitement antiviral (information clinique manquante).",
                          created_at=day(1)))
    hbv.awaiting = "doctor"
    req_p3 = open_request(p3, d2, l1, "hcv_rna", "scheduled", scheduled_at=now + timedelta(days=2))
    open_request(p1, d1, l1, "cd4", "sample_collected")
    ip = open_request(p5, d2, l1, "hbv_dna", "in_progress")
    db.add(LabResult(lab_request_id=ip.id, entered_by=l1u.id, hbv_dna=45000.0))      # draft, not validated
    vd = open_request(p3, d2, l1, "hcv_rna", "validated")
    db.add(LabResult(lab_request_id=vd.id, entered_by=l1u.id, validated_by=l1u.id, validated_at=day(0), hcv_below_detection=True))
    open_request(p2, d1, l2, "full_panel", "requested")
    open_request(p5, d2, l1, "cd4", "cancelled")

    # Appointments: the patient sees the DOCTOR first, then the LABORATORY, so these are separate appointments.
    # Final = the patient AND the provider confirmed the same date. The patient's own request is the first proposal.
    def appt(pat, *, doctor=None, lab=None, request=None, **kw):
        fields = dict(kind="consultation" if doctor else "lab_visit", patient_id=pat.id, doctor_id=doctor.id if doctor else None,
                      lab_id=lab.id if lab else None, lab_request_id=request.id if request else None,
                      requested_date=now + timedelta(days=4), proposed_date=now + timedelta(days=4), proposed_by=pat.user_id,
                      patient_confirmed=True, status="pending")
        fields.update(kw)
        db.add(Appointment(**fields))
    soon = now + timedelta(days=6)
    # consultations
    appt(p1, doctor=d1, proposed_date=soon, confirmed_date=soon, doctor_confirmed=True, status="finalized", proposed_by=d1u.id)
    appt(p2, doctor=d1, proposed_date=now + timedelta(days=7), proposed_by=d1u.id, doctor_confirmed=True, patient_confirmed=False, status="confirmed_by_doctor")
    appt(p3, doctor=d1)
    appt(p4, doctor=d1, notes="Première consultation (démo).")
    appt(p5, doctor=d2, status="cancelled")
    # laboratory visits (for the tests the doctor ordered)
    appt(p1, lab=l1, request=req_p1)
    appt(p2, lab=l1, request=hbv, proposed_date=now + timedelta(days=8), proposed_by=l1u.id, lab_confirmed=True, patient_confirmed=False, status="confirmed_by_lab")
    appt(p3, lab=l1, request=req_p3, proposed_date=soon, confirmed_date=soon, lab_confirmed=True, status="finalized", proposed_by=l1u.id)

    # Educational content
    for category, titles, bodies in ARTICLES:
        db.add(EducationalContent(
            title_fr=titles[0], title_ar=titles[1], title_en=titles[2],
            content_fr=bodies[0] + " " + NOTICE[0], content_ar=bodies[1] + " " + NOTICE[1], content_en=bodies[2] + " " + NOTICE[2],
            category=category, is_published=True, created_at=day(30)))
    for url, category, titles in VIDEOS:
        db.add(EducationalContent(
            title_fr=titles[0], title_ar=titles[1], title_en=titles[2],
            content_fr="Vidéo pédagogique d'une source officielle.", content_ar="فيديو تثقيفي من مصدر رسمي.", content_en="Educational video from an official source.",
            video_url=url, category=category, is_published=True, created_at=day(20)))
    for author, category, title, content, url in [
        (d1u, "news", "Bienvenue dans l'espace médecins (démo)",
         "Cet espace est réservé aux médecins approuvés. Partagez des actualités, des études et des retours d'expérience. Ne publiez jamais de données identifiant un patient.", None),
        (d2u, "discussion", "Organisation du suivi trimestriel (démo)",
         "Comment organisez-vous les rappels de bilans pour vos patients ? Publication de démonstration pour illustrer les échanges entre confrères.", None),
        (d1u, "study", "Ressource ECDC : hépatites B et C",
         "Page de l'ECDC sur le dépistage, le traitement et la prévention des hépatites B et C, partagée à titre de ressource.",
         "https://www.ecdc.europa.eu/en/publications-data/hepatitis-b-and-c-detect-treat-prevent"),
        (admin, "guideline", "Rappel de l'administration (démo)",
         "Les publications sont modérées : tout contenu contenant des données personnelles de patients sera masqué.", None),
    ]:
        db.add(DoctorPost(author_id=author.id, category=category, title=title, content=content, source_url=url, created_at=day(5)))
    for category, lang, question, answer_text, by in [
        ("hbv", "fr", "Existe-t-il un vaccin contre l'hépatite B ?",
         "Oui, un vaccin sûr et efficace contre l'hépatite B existe et fait partie des vaccinations recommandées. Parlez-en à votre médecin pour savoir si vous êtes protégé.", d1u),
        ("hiv", "en", "Can HIV be transmitted by shaking hands or sharing a meal?",
         "No. HIV is not transmitted through everyday contact such as handshakes, hugs or sharing food and drinks. It is transmitted through blood, unprotected sex and from mother to child.", d2u),
        ("hcv", "ar", "هل التهاب الكبد C قابل للشفاء؟",
         "نعم، تشفي العلاجات الحديثة المضادة للفيروس الغالبية العظمى من المصابين. يحدد طبيبك العلاج المناسب بعد الفحوص اللازمة.", d1u),
    ]:
        db.add(PublicQuestion(token=secrets.token_urlsafe(24), text=question, category=category, language=lang, status="answered",
                              answer=answer_text, answered_by=by.id, answered_at=day(3), created_at=day(4)))
    for category, lang, question in [("general", "fr", "Où puis-je faire un dépistage près de chez moi ?"),
                                     ("hiv", "en", "How often should a person living with HIV have a viral load test?")]:
        db.add(PublicQuestion(token=secrets.token_urlsafe(24), text=question, category=category, language=lang, status="pending", created_at=day(1)))
    db.add(AuditLog(action="demo_data_seeded", details='{"synthetic": true}'))
    db.commit()
    return {"admin": admin.username}


def main() -> int:
    parser = argparse.ArgumentParser(description="Insert synthetic VIROCARE demo data")
    parser.add_argument("--password", default=os.environ.get("SEED_PASSWORD"))
    parser.add_argument("--reset", action="store_true", help="wipe ALL existing data first")
    args = parser.parse_args()
    generated = args.password is None
    password = args.password or (secrets.token_urlsafe(9) + "aA1")
    with SessionLocal() as db:
        if args.reset:
            reset(db)
        try:
            seed(db, password)
        except RuntimeError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
    print("Demo data inserted. Accounts: admin_demo, dr_benali, dr_haddad, dr_pending, lab_nord, lab_sud, lab_pending, tech_nord, patient1..patient5")
    if generated:
        print(f"Shared demo password (shown once): {password}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
