"""Dashboards driven like a real user (Chromium, real API, seeded synthetic data). French UI unless stated."""
import pytest
from playwright.sync_api import expect

from backend.tests.test_frontend_browser import (API_URL, FRONT_URL, PW, SHOTS, api_token, goto, page, servers,  # noqa: F401
                                                 unexpected)

DASH = {"admin_demo": "admin", "dr_benali": "doctor", "dr_haddad": "doctor", "lab_nord": "lab", "tech_nord": "lab",
        "patient1": "patient", "patient2": "patient", "patient3": "patient"}


def ui_login(page, user, password=PW):
    goto(page, "login.html")
    page.fill("#identifier", user)
    page.fill("#password", password)
    page.click("#login-form button[type=submit]")
    page.wait_for_url(f"**/{DASH.get(user, 'patient')}_dashboard.html")
    page.wait_for_selector("h1.title")


def other_user(page, user):
    """A second, independent browser session (another person) logged in through the UI."""
    other = page.context.browser.new_context(viewport={"width": 1280, "height": 900}).new_page()
    other.problems = []
    other.on("console", lambda m: other.problems.append(f"console.{m.type}: {m.text}") if m.type in ("error", "warning") else None)
    other.on("pageerror", lambda e: other.problems.append(f"pageerror: {e}"))
    ui_login(other, user)
    return other


def section(page, role, name):
    page.goto(f"{FRONT_URL}/{role}_dashboard.html#{name}")
    page.reload()                                          # deterministic: always fresh data, even for the section already shown
    page.wait_for_selector("h1.title")
    expect(page.locator(".state[role=status]")).to_have_count(0)        # finished loading


def row(page, text):
    return page.locator("table tbody tr", has_text=text)


def submit(page):
    page.locator("dialog[open] button[type=submit]").click()


def confirm(page):
    page.locator("dialog[open] .dialog-foot button").last.click()


def button(page, name, scope=None):
    return (scope or page).get_by_role("button", name=name, exact=False)


# ============================================================ doctor
def test_doctor_lands_on_the_news_and_studies_space(page):
    ui_login(page, "dr_benali")
    assert page.inner_text("h1.title") == "Actualités & études"
    expect(page.locator("article.card")).to_have_count(4)
    page.screenshot(path=str(SHOTS / "10_doctor_space.png"), full_page=True)
    assert unexpected(page) == []


def test_doctor_post_lifecycle_and_html_is_never_executed(page):
    ui_login(page, "dr_haddad")
    button(page, "Nouvelle publication").click()
    page.fill("dialog [name=title]", "Étude sur le suivi")
    page.select_option("dialog [name=category]", "study")
    page.fill("dialog [name=content]", '<img src=x onerror="window.__xss=1"> Résumé partagé entre confrères.')
    page.fill("dialog [name=source_url]", "javascript:alert(1)")
    submit(page)
    expect(page.locator("dialog [data-error-for=source_url]")).not_to_be_empty()          # rejected on the field
    page.fill("dialog [name=source_url]", "https://www.ecdc.europa.eu/en")
    submit(page)
    card = page.locator("article.card", has_text="Étude sur le suivi")
    expect(card).to_be_visible()
    expect(card).to_contain_text("<img src=x")
    assert page.locator("article.card img").count() == 0 and page.evaluate("window.__xss") is None
    button(page, "Modifier", card).click()
    page.fill("dialog [name=title]", "Étude sur le suivi (corrigée)")
    submit(page)
    expect(page.locator("article.card", has_text="(corrigée)")).to_be_visible()
    other_posts = page.locator("article.card", has_text="Bienvenue dans l'espace médecins")
    assert button(page, "Modifier", other_posts).count() == 0               # only the author can edit
    button(page, "Supprimer", page.locator("article.card", has_text="(corrigée)")).click()
    confirm(page)
    expect(page.locator("article.card", has_text="(corrigée)")).to_have_count(0)
    page.select_option("#space-filter", "guideline")
    expect(page.locator("article.card")).to_have_count(1)
    assert unexpected(page) == []


def test_doctor_answers_and_rejects_public_questions(page):
    ui_login(page, "dr_benali")
    section(page, "doctor", "questions")
    expect(page.locator("article[data-question]")).to_have_count(2)
    target = page.locator("article[data-question]", has_text="dépistage")
    button(page, "Répondre", target).click()
    page.fill("dialog [name=answer]", "short")
    submit(page)
    expect(page.locator("dialog [data-error-for=answer]")).not_to_be_empty()
    answer = "Le dépistage est proposé dans de nombreux centres ; demandez conseil à un professionnel de santé."
    page.fill("dialog [name=answer]", answer)
    submit(page)
    expect(page.locator("article[data-question]")).to_have_count(1)
    button(page, "Rejeter", page.locator("article[data-question]")).click()
    confirm(page)
    expect(page.locator("article[data-question]")).to_have_count(0)
    public = page.request.get(f"{API_URL}/api/public/questions").json()
    assert any(answer == q["answer"] and q["answered_by_name"] == "Dr Démo Benali" for q in public)
    assert not any("How often should a person" in q["text"] for q in public)         # the rejected one is never public
    assert unexpected(page) == []


def test_doctor_patient_dialog_charts_and_new_request(page):
    ui_login(page, "dr_benali")
    section(page, "doctor", "patients")
    expect(page.locator("table tbody tr")).to_have_count(3)
    page.fill("#patient-search", "Lina")
    expect(page.locator("table tbody tr")).to_have_count(1)
    page.fill("#patient-search", "Karim")
    button(page, "Détails", row(page, "Karim")).click()
    expect(page.locator("#patient-charts canvas")).to_have_count(2)                 # viral load and CD4: separate charts
    assert "Charge virale VIH (copies/mL)" in page.inner_text("#patient-charts")
    assert "Numération CD4 (cellules/mm³)" in page.inner_text("#patient-charts")
    assert "sous le seuil de détection non représenté" in page.inner_text("#patient-charts")
    page.screenshot(path=str(SHOTS / "11_doctor_patient_dialog.png"))
    button(page, "Nouvelle demande d'analyse", page.locator("dialog")).click()
    expect(page.locator("dialog[open] [name=patient_id] option:checked")).to_contain_text("Karim")      # preselected
    page.select_option("dialog [name=lab_id]", label="Laboratoire Démo Nord")
    page.select_option("dialog [name=test_type]", "cd4")
    submit(page)
    section(page, "doctor", "requests")
    assert row(page, "Karim").filter(has_text="Numération CD4").filter(has_text="Demandée").count() == 1
    assert unexpected(page) == []


def test_doctor_cannot_see_other_doctors_data_and_dashboards_are_role_guarded(page):
    ui_login(page, "dr_haddad")
    section(page, "doctor", "patients")
    expect(page.locator("table tbody tr")).to_have_count(2)                          # Yacine and Sofiane only
    assert row(page, "Karim").count() == 0
    page.goto(f"{FRONT_URL}/admin_dashboard.html")
    page.wait_for_url("**/doctor_dashboard.html")                                    # wrong role -> own dashboard


# ============================================================ the whole result pipeline, step by step, through the UI
def test_result_pipeline_lab_to_doctor_to_patient(page):
    doctor = page
    ui_login(doctor, "dr_benali")
    section(doctor, "doctor", "requests")
    button(doctor, "Nouvelle demande d'analyse").first.click()
    doctor.select_option("dialog [name=patient_id]", label="Lina Démo (P-415542)")
    doctor.select_option("dialog [name=lab_id]", label="Laboratoire Démo Nord")
    doctor.select_option("dialog [name=test_type]", "hbv_dna")
    submit(doctor)
    expect(doctor.locator(".toast")).to_contain_text("envoyée au laboratoire")

    lab = other_user(page, "lab_nord")
    section(lab, "lab", "requests")
    card = lab.locator('[data-column=requested] .kanban-card', has_text="P-415542")
    expect(card).to_have_count(1)
    rid = card.get_attribute("data-request")
    mine = lab.locator(f'.kanban-card[data-request="{rid}"]')
    patient = other_user(page, "patient2")
    section(patient, "patient", "results")
    before = patient.locator("table tbody tr").count()
    assert before == 3

    button(lab, "Accepter", mine).click()
    expect(lab.locator(f'[data-column=approved_by_lab] .kanban-card[data-request="{rid}"]')).to_have_count(1)
    button(lab, "Planifier", mine).click()
    lab.fill("dialog [name=when]", "2031-01-15T09:30")
    submit(lab)
    expect(lab.locator(f'[data-column=scheduled] .kanban-card[data-request="{rid}"]')).to_have_count(1)
    button(lab, "Prélèvement effectué", mine).click()
    button(lab, "Démarrer l'analyse", mine).click()
    expect(lab.locator(f'[data-column=in_progress] .kanban-card[data-request="{rid}"]')).to_have_count(1)

    button(lab, "Saisir les résultats", mine).click()
    assert lab.locator("dialog [name=cd4_count]").count() == 0 and lab.locator("dialog [name=hbv_dna]").count() == 1   # only what was requested
    lab.fill("dialog [name=hbv_dna]", "120000")
    submit(lab)                                                                       # confirmation checkbox not ticked
    expect(lab.locator("dialog [data-error-for=confirm]")).not_to_be_empty()
    lab.check("dialog [name=confirm]")
    submit(lab)
    expect(mine).to_contain_text("Brouillon")
    button(lab, "Valider", mine).click()
    confirm(lab)
    expect(lab.locator(f'[data-column=validated] .kanban-card[data-request="{rid}"]')).to_have_count(1)
    lab.screenshot(path=str(SHOTS / "12_lab_kanban.png"), full_page=True)

    # validated only: nobody outside the lab can see it yet - neither the doctor nor the patient
    section(doctor, "doctor", "results")
    assert row(doctor, "P-415542").filter(has_text="120").count() == 0
    section(patient, "patient", "results")
    assert patient.locator("table tbody tr").count() == before

    button(lab, "Transmettre au médecin et au patient", mine).click()
    expect(lab.locator("dialog[open]")).to_contain_text("ET au patient")
    confirm(lab)
    expect(lab.locator(f'[data-column=transmitted] .kanban-card[data-request="{rid}"]')).to_have_count(1)

    # ONE action by the laboratory: the doctor and the patient both have the result, and nothing is left for the doctor to release
    section(doctor, "doctor", "results")
    mine_row = row(doctor, "P-415542").filter(has_text="ADN du VHB").filter(has_text="Visible par le patient").first
    expect(mine_row).to_be_visible()
    assert button(doctor, "Communiquer", mine_row).count() == 0
    section(patient, "patient", "results")
    assert patient.locator("table tbody tr").count() == before + 1
    expect(patient.locator("table tbody")).to_contain_text("120")
    patient.locator("button.bell").first.click()
    expect(patient.locator(".dropdown")).to_contain_text("nouveau résultat")
    section(doctor, "doctor", "overview")
    expect(doctor.locator(".stat", has_text="Résultats reçus")).to_be_visible()
    for p in (lab, patient):
        assert unexpected(p) == []
    assert unexpected(doctor) == []


def test_technician_has_no_privileged_actions(page):
    ui_login(page, "tech_nord")
    nav = [a.inner_text().strip() for a in page.locator(".nav a").all()]
    assert "Techniciens" not in nav
    section(page, "lab", "requests")
    labels = " | ".join(b.inner_text() for b in page.locator(".kanban-card button").all())
    for forbidden in ("Valider", "Transmettre", "Corriger", "Annuler"):
        assert forbidden not in labels, forbidden
    assert "Modifier le brouillon" in labels or "Saisir les résultats" in labels
    page.goto(f"{FRONT_URL}/lab_dashboard.html#technicians")
    assert page.inner_text("h1.title") != "Techniciens"                                # unknown section -> first one


def test_lab_manages_its_technicians(page):
    ui_login(page, "lab_nord")
    section(page, "lab", "technicians")
    expect(page.locator("table tbody tr")).to_have_count(1)
    button(page, "Nouveau compte technicien").first.click()
    page.fill("dialog [name=username]", "tech_two")
    page.fill("dialog [name=email]", "tech-two@demo.virocare.example")
    page.fill("dialog [name=password]", "weakpass")
    submit(page)
    expect(page.locator("dialog [data-error-for=password]")).not_to_be_empty()
    page.fill("dialog [name=password]", "Str0ngPassword1")
    submit(page)
    expect(page.locator("table tbody tr")).to_have_count(2)
    button(page, "Désactiver", row(page, "tech_two")).click()
    expect(row(page, "tech_two")).to_contain_text("Désactivé")
    assert page.request.post(f"{API_URL}/api/auth/login", form={"username": "tech_two", "password": "Str0ngPassword1"}).status == 403


# ============================================================ appointments across the three roles
def test_doctor_and_laboratory_appointments_are_booked_separately_through_the_ui(page):
    patient = page
    ui_login(patient, "patient1")
    section(patient, "patient", "appointments")
    consultations = patient.locator(".card[data-kind=consultation]")
    visits = patient.locator(".card[data-kind=lab_visit]")
    expect(consultations.locator("tbody tr")).to_have_count(1)           # seeded: one finalized consultation
    expect(visits.locator("tbody tr")).to_have_count(1)                  # seeded: one visit waiting for the laboratory

    # 1) the patient sees the DOCTOR first: a consultation
    button(patient, "Réserver une consultation", consultations).click()
    expect(patient.locator("dialog [name=doctor_id]")).to_be_visible()
    expect(patient.locator("dialog [name=lab_id]")).to_be_hidden()       # one provider at a time
    patient.select_option("dialog [name=doctor_id]", label="Dr Démo Benali — Maladies infectieuses")
    patient.fill("dialog [name=requested_date]", "2031-03-01T10:00")
    submit(patient)
    expect(consultations.locator("tbody tr")).to_have_count(2)

    # 2) ...then the LABORATORY: a separate appointment, linked to the test the doctor ordered
    button(patient, "Réserver une visite au laboratoire", visits).click()
    expect(patient.locator("dialog [name=doctor_id]")).to_be_hidden()
    patient.select_option("dialog [name=lab_id]", label="Laboratoire Démo Nord")
    options = patient.locator("dialog [name=lab_request_id] option").all_inner_texts()
    assert len(options) >= 2 and "Aucune analyse précise" in options[0]       # the patient's own prescriptions are offered
    prescribed = patient.locator("dialog [name=lab_request_id] option", has_text="Bilan complet").first.get_attribute("value")
    patient.select_option("dialog [name=lab_request_id]", value=prescribed)                  # chosen by what it is, never by position
    patient.fill("dialog [name=requested_date]", "2031-03-04T08:30")
    submit(patient)
    expect(visits.locator("tbody tr")).to_have_count(2)

    # the doctor only sees the consultation (with the patient's name) and answers with ANOTHER date
    doctor = other_user(page, "dr_benali")
    section(doctor, "doctor", "appointments")
    pending = row(doctor, "Karim").filter(has_text="En attente")
    expect(pending).to_have_count(1)
    assert "Visite au laboratoire" not in doctor.inner_text("table")
    button(doctor, "Proposer une date", pending).click()
    doctor.fill("dialog [name=date]", "2031-03-05T09:00")
    submit(doctor)
    expect(row(doctor, "Karim").filter(has_text="Confirmé par le médecin")).to_have_count(1)

    # the patient has to accept the doctor's date: it is NOT final yet
    section(patient, "patient", "appointments")
    waiting = consultations.locator("tbody tr").filter(has_text="Confirmé par le médecin")
    expect(waiting).to_have_count(1)
    button(patient, "Confirmer cette date", waiting).click()
    expect(consultations.locator("tbody tr").filter(has_text="Finalisé")).to_have_count(2)

    # the laboratory only sees visits, by pseudonymous code, and confirms the patient's date: final at once
    lab = other_user(page, "lab_nord")
    section(lab, "lab", "appointments")
    assert "Karim" not in lab.inner_text("table") and "Consultation" not in lab.inner_text("table")
    new_visit = row(lab, "P-413771").filter(has_text="2031")
    expect(new_visit).to_have_count(1)
    button(lab, "Confirmer cette date", new_visit).click()
    expect(row(lab, "P-413771").filter(has_text="2031").filter(has_text="Finalisé")).to_have_count(1)

    section(patient, "patient", "appointments")
    expect(visits.locator("tbody tr").filter(has_text="Finalisé")).to_have_count(1)
    expect(visits.locator("tbody tr").filter(has_text="En attente")).to_have_count(1)      # the seeded one is still waiting
    patient.screenshot(path=str(SHOTS / "30_patient_appointments.png"), full_page=True)
    for p in (doctor, lab, patient):
        assert unexpected(p) == []


def test_patient_books_the_visit_for_a_prescribed_test_from_the_overview(page):
    ui_login(page, "patient3")
    section(page, "patient", "overview")
    card = page.locator("#tests-to-do")
    expect(card).to_be_visible()
    assert "ARN du VHC" in card.inner_text()
    todo = card.locator("tbody tr").filter(has_text="Planifiée")
    expect(todo.get_by_text("Visite réservée")).to_have_count(1)                 # seeded: already has a finalized visit
    assert button(page, "Réserver la visite", todo).count() == 0
    ui = other_user(page, "patient1")
    section(ui, "patient", "overview")
    seeded = ui.locator("#tests-to-do tbody tr").filter(has_text="Bilan complet").filter(has_text="Demandée")
    expect(seeded.first.get_by_text("Visite réservée")).to_have_count(1)         # patient1's seeded prescription has a visit booked
    todo_p2 = other_user(page, "patient2")
    section(todo_p2, "patient", "overview")
    row_p2 = todo_p2.locator("#tests-to-do tbody tr").filter(has_text="Laboratoire Démo Sud").filter(has_text="Demandée")
    button(todo_p2, "Réserver la visite", row_p2).click()                        # prefilled laboratory and test
    assert todo_p2.locator("dialog [name=kind]").input_value() == "lab_visit"
    expect(todo_p2.locator("dialog [name=lab_id] option:checked")).to_have_text("Laboratoire Démo Sud")   # the laboratory of THIS prescription
    expect(todo_p2.locator("dialog [name=lab_request_id] option:checked")).to_contain_text("Bilan complet")
    todo_p2.fill("dialog [name=requested_date]", "2031-05-05T11:00")
    submit(todo_p2)
    section(todo_p2, "patient", "overview")
    expect(todo_p2.locator("#tests-to-do tbody tr").filter(has_text="Laboratoire Démo Sud").filter(has_text="Demandée").get_by_text("Visite réservée")).to_have_count(1)
    for p in (ui, todo_p2):
        assert unexpected(p) == []
    assert unexpected(page) == []


# ============================================================ patient
def test_patient_sees_results_history_and_resources(page):
    ui_login(page, "patient1")
    section(page, "patient", "results")
    expect(page.locator("table tbody tr")).to_have_count(4)
    button(page, "Voir", page.locator("table tbody tr").first).click()
    expect(page.locator("dialog[open]")).to_contain_text("510")
    page.keyboard.press("Escape")
    section(page, "patient", "history")
    expect(page.locator("#history-charts canvas")).to_have_count(2)
    section(page, "patient", "resources")
    expect(page.locator("article.card")).to_have_count(5)
    expect(page.locator(".link-card a[target=_blank]")).to_have_count(3)
    assert unexpected(page) == []


def test_patient_sees_every_transmitted_result(page):
    ui_login(page, "patient2")
    section(page, "patient", "overview")
    assert unexpected(page) == []
    ui_login_other = other_user(page, "patient3")
    section(ui_login_other, "patient", "results")
    expect(ui_login_other.locator("table tbody tr")).to_have_count(2)                   # both transmitted HCV results


def test_change_password_from_settings(page):
    page.request.post(f"{API_URL}/api/auth/register", data={"role": "patient", "username": "pwuser", "email": "pwuser@demo.virocare.example",
                                                            "password": "Str0ngPassword1", "full_name": "Pw User"})
    ui_login(page, "pwuser", "Str0ngPassword1")
    section(page, "patient", "settings")
    page.fill("[name=current_password]", "Wrong-Password-1")
    page.fill("[name=new_password]", "An0therStrongPass")
    page.fill("[name=confirm_password]", "An0therStrongPass")
    page.locator("form button[type=submit]").click()
    expect(page.locator("form [data-form-error]")).to_have_text("Le mot de passe actuel est incorrect.")
    assert "settings" in page.url or "patient_dashboard" in page.url          # still signed in (no logout on a form error)
    page.fill("[name=current_password]", "Str0ngPassword1")
    page.fill("[name=confirm_password]", "different")
    page.locator("form button[type=submit]").click()
    expect(page.locator("[data-error-for=confirm_password]")).to_have_text("Les deux mots de passe diffèrent.")
    page.fill("[name=confirm_password]", "An0therStrongPass")
    page.locator("form button[type=submit]").click()
    expect(page.locator(".toast")).to_contain_text("Mot de passe modifié")
    assert page.request.post(f"{API_URL}/api/auth/login", form={"username": "pwuser", "password": "An0therStrongPass"}).ok


# ============================================================ administrator
def test_admin_overview_matches_the_api(page):
    ui_login(page, "admin_demo")
    section(page, "admin", "overview")
    stats = page.request.get(f"{API_URL}/api/admin/stats", headers=api_token(page, "admin_demo")).json()
    shown = [int(v) for v in page.locator(".stat-value").all_inner_texts()]
    assert shown == [stats["total_patients"], stats["total_doctors"], stats["total_labs"], stats["total_requests"], stats["pending_approvals"]]
    expect(page.locator("table tbody tr")).to_have_count(10)                            # recent activity
    page.screenshot(path=str(SHOTS / "13_admin_overview.png"), full_page=True)
    assert unexpected(page) == []


def test_admin_approves_a_doctor_who_can_then_log_in(page):
    assert page.request.post(f"{API_URL}/api/auth/login", form={"username": "dr_pending", "password": PW}).status == 403
    ui_login(page, "admin_demo")
    section(page, "admin", "approvals")
    expect(page.locator("table tbody tr")).to_have_count(2)
    assert "DEMO-0003" in page.inner_text("table")                                      # the license number is shown before approving
    button(page, "Approuver", row(page, "dr_pending")).click()
    expect(page.locator("table tbody tr")).to_have_count(1)
    assert page.request.post(f"{API_URL}/api/auth/login", form={"username": "dr_pending", "password": PW}).ok


def test_admin_users_filters_and_deactivation(page):
    ui_login(page, "admin_demo")
    section(page, "admin", "patients")
    assert "patient" in page.inner_text(".disclaimer").lower()
    patients = page.request.get(f"{API_URL}/api/admin/users?role=patient", headers=api_token(page, "admin_demo")).json()
    expect(page.locator("table tbody tr")).to_have_count(len(patients))
    page.fill("#user-search", "patient5")
    expect(page.locator("table tbody tr")).to_have_count(1)
    button(page, "Désactiver", row(page, "patient5")).click()
    confirm(page)
    expect(row(page, "patient5")).to_contain_text("Désactivé")
    assert page.request.post(f"{API_URL}/api/auth/login", form={"username": "patient5", "password": PW}).status == 403
    button(page, "Réactiver", row(page, "patient5")).click()
    expect(row(page, "patient5")).to_contain_text("Actif")
    assert button(page, "Désactiver", row(page, "admin")).count() == 0 if row(page, "admin_demo").count() else True


def test_admin_publishes_content_and_visitors_see_only_what_is_published(page):
    ui_login(page, "admin_demo")
    section(page, "admin", "content")
    before = len(page.request.get(f"{API_URL}/api/public/content").json())
    button(page, "Nouveau contenu").first.click()
    for name, value in {"title_fr": "Nouvel article", "title_ar": "مقال جديد", "title_en": "New article", "content_fr": "Texte français du nouvel article.",
                        "content_ar": "نص عربي للمقال الجديد.", "content_en": "English text of the new article.", "category": "hiv"}.items():
        page.fill(f"dialog [name={name}]", value)
    submit(page)                                                                         # saved as a draft
    expect(row(page, "Nouvel article")).to_contain_text("Brouillon")
    assert len(page.request.get(f"{API_URL}/api/public/content").json()) == before
    button(page, "Publier", row(page, "Nouvel article")).click()
    expect(row(page, "Nouvel article")).to_contain_text("Publié")
    assert len(page.request.get(f"{API_URL}/api/public/content").json()) == before + 1
    goto(page, "index.html")
    expect(page.locator("#articles-list")).to_contain_text("Nouvel article")
    page.select_option(".lang-select select", "ar")
    expect(page.locator("#articles-list")).to_contain_text("مقال جديد")


def test_admin_moderates_the_doctors_space_and_reads_the_audit_log(page):
    ui_login(page, "admin_demo")
    section(page, "admin", "moderation")
    target = row(page, "Organisation du suivi trimestriel")
    button(page, "Masquer", target).first.click()
    expect(target).to_contain_text("Masqué")
    doctor_posts = page.request.get(f"{API_URL}/api/doctor-space/posts", headers=api_token(page, "dr_benali")).json()
    assert "Organisation du suivi trimestriel (démo)" not in [p["title"] for p in doctor_posts]
    section(page, "admin", "audit")
    page.select_option("#audit-action", "doctor_post_hidden")
    expect(page.locator("table tbody tr")).to_have_count(1)
    assert "doctor_post" in page.inner_text("table")
    assert unexpected(page) == []


# ============================================================ cross-cutting UI quality
@pytest.mark.parametrize("role,user,sections", [
    ("admin", "admin_demo", ["overview", "approvals", "users", "content", "moderation", "audit"]),
    ("doctor", "dr_benali", ["space", "overview", "questions", "patients", "requests", "results", "appointments", "records"]),
    ("lab", "lab_nord", ["overview", "entry", "validation", "transmission", "appointments", "technicians"]),
    ("patient", "patient1", ["overview", "appointments", "results", "history", "resources"])])
def test_no_hidden_table_columns_at_desktop_and_no_page_overflow_on_phones_in_arabic(page, role, user, sections):
    ui_login(page, user)
    for name in sections:
        section(page, role, name)
        assert page.evaluate("[...document.querySelectorAll('.table-wrap')].every(w => w.scrollWidth <= w.clientWidth + 2)"), f"{role}#{name}: hidden table columns"
    page.evaluate("localStorage.setItem('virocare_lang', 'ar')")
    page.set_viewport_size({"width": 375, "height": 800})
    for name in sections:
        page.goto(f"{FRONT_URL}/{role}_dashboard.html#{name}")
        page.reload()
        page.wait_for_selector("h1.title")
        expect(page.locator(".state[role=status]")).to_have_count(0)
        assert page.evaluate("document.documentElement.dir") == "rtl"
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"), f"{role}#{name}: page overflows on a phone"
    assert unexpected(page) == []


def test_language_switch_translates_a_live_dashboard(page):
    ui_login(page, "dr_benali")
    section(page, "doctor", "patients")
    page.select_option(".lang-select select", "ar")
    expect(page.locator("html")).to_have_attribute("dir", "rtl")
    expect(page.locator("h1.title")).to_have_text("المرضى")
    expect(page.locator("table thead th").first).to_have_text("الرمز")
    assert "Patients" not in page.inner_text(".nav")
    page.select_option(".lang-select select", "en")
    expect(page.locator("h1.title")).to_have_text("Patients")
    assert unexpected(page) == []


def test_clicking_the_current_section_refreshes_it(page):
    ui_login(page, "dr_benali")
    section(page, "doctor", "requests")
    before = page.locator("table tbody tr").count()
    headers = api_token(page, "dr_benali")
    patient_id = page.request.get(f"{API_URL}/api/doctor/patients", headers=headers).json()[0]["id"]
    lab_id = page.request.get(f"{API_URL}/api/public/labs").json()[0]["id"]
    created = page.request.post(f"{API_URL}/api/doctor/requests", headers=headers,         # made behind the page's back
                                data={"patient_id": patient_id, "lab_id": lab_id, "test_type": "cd4"})
    assert created.status == 201
    assert page.locator("table tbody tr").count() == before                                  # the page is stale...
    page.locator(".nav a[data-section=requests]").click()                                    # ...until the user clicks the section again
    expect(page.locator("table tbody tr")).to_have_count(before + 1)
