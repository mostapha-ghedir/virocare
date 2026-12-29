"""The doctor <-> laboratory conversation, driven through the UI by two independent sessions (seeded synthetic data)."""
import re

from playwright.sync_api import expect

from backend.tests.test_frontend_browser import API_URL, FRONT_URL, SHOTS, api_token, page, servers, unexpected  # noqa: F401
from backend.tests.test_frontend_dashboards import button, confirm, other_user, row, section, submit, ui_login


def thread_dialog(p):
    return p.locator("dialog[open]")


def send(p, text, issue=None):
    if issue:
        p.select_option("dialog[open] [name=issue]", issue)
    p.fill("dialog[open] [name=body]", text)
    p.locator("dialog[open] .thread-composer button[type=submit]").click()


def test_seeded_open_conversation_is_visible_to_both_sides(page):
    doctor = page
    ui_login(doctor, "dr_benali")
    section(doctor, "doctor", "overview")
    assert doctor.locator(".stat", has_text="Conversations à suivre").locator(".stat-value").inner_text() == "1"
    section(doctor, "doctor", "requests")
    waiting = doctor.locator("table tbody tr").filter(has=doctor.locator(".turn-dot"))
    expect(waiting).to_have_count(1)
    expect(waiting.locator(".count-pill")).to_have_text("1")                                  # one unread message from the laboratory
    lab = other_user(page, "lab_nord")
    section(lab, "lab", "requests")
    card = lab.locator(".kanban-card", has_text="P-415542").filter(has_text="En attente de l'autre partie")
    expect(card).to_have_count(1)                                                             # the lab knows the ball is in the doctor's court
    assert unexpected(doctor) == [] and unexpected(lab) == []


def test_doctor_and_laboratory_talk_about_a_request_with_turn_taking_and_identity_protection(page):
    doctor = page
    ui_login(doctor, "dr_benali")
    section(doctor, "doctor", "requests")
    waiting = doctor.locator("table tbody tr").filter(has=doctor.locator(".turn-dot"))
    button(doctor, "Conversation", waiting).click()
    dlg = thread_dialog(doctor)
    expect(dlg).to_contain_text("Information manquante")
    expect(dlg).to_contain_text("En attente de votre réponse")
    assert dlg.locator(".msg-other").count() == 1 and dlg.locator(".msg-mine").count() == 0
    doctor.screenshot(path=str(SHOTS / "20_thread_doctor.png"))

    send(doctor, "La patiente Lina Démo est sous traitement depuis 3 mois.")                   # the identity guard must refuse this
    expect(dlg.locator(".alert-error")).to_contain_text("identifient le patient")
    assert dlg.locator(".msg-mine").count() == 0                                               # nothing was stored
    send(doctor, "Le patient P-415542 n'est sous aucun traitement antiviral à ce jour.")
    expect(dlg.locator(".msg-mine")).to_have_count(1)
    expect(dlg).to_contain_text("En attente de l'autre partie")                                # the turn went back to the laboratory
    doctor.keyboard.press("Escape")

    lab = other_user(page, "lab_nord")
    section(lab, "lab", "requests")
    card = lab.locator(".kanban-card", has_text="P-415542").filter(has_text="Conversation").first
    expect(card.locator(".count-pill")).to_have_text("1")
    button(lab, "Conversation", card).click()
    ldlg = thread_dialog(lab)
    expect(ldlg).to_contain_text("n'est sous aucun traitement")
    expect(ldlg).to_contain_text("Dr Démo Benali")
    assert "Lina" not in ldlg.inner_text()                                                     # the lab never saw the name
    lab.screenshot(path=str(SHOTS / "21_thread_lab.png"))
    button(lab, "Marquer comme résolu", ldlg).click()
    expect(ldlg).to_contain_text("Rien en attente")
    expect(ldlg).to_contain_text("a clos la discussion")
    expect(ldlg.locator(".msg-system").last).to_be_visible()
    lab.keyboard.press("Escape")
    section(lab, "lab", "requests")
    assert lab.locator(".kanban-card", has_text="En attente").count() == 0
    assert unexpected(doctor) == [] and unexpected(lab) == []


def test_new_messages_arrive_without_reloading(page):
    doctor = page
    ui_login(doctor, "dr_haddad")
    section(doctor, "doctor", "requests")
    button(doctor, "Conversation", row(doctor, "ARN du VHC").filter(has_text="Planifiée")).click()
    dlg = thread_dialog(doctor)
    expect(dlg).to_contain_text("Aucun message")
    # the laboratory writes through the API while the dialog stays open: polling must bring it in
    rid = doctor.locator("dialog[open] .thread-head strong").first.inner_text().lstrip("#")
    lab_headers = api_token(doctor, "lab_nord")
    sent = doctor.request.post(f"{API_URL}/api/requests/{rid}/thread/messages", headers=lab_headers,
                               data={"body": "Le prélèvement est prévu demain matin.", "kind": "message"})
    assert sent.status == 201
    expect(dlg).to_contain_text("Le prélèvement est prévu demain matin.", timeout=20000)        # arrives by polling (10 s period)
    assert unexpected(doctor) == []


def test_recollection_moves_the_request_back_to_scheduling_in_the_ui(page):
    lab = page
    ui_login(lab, "lab_nord")
    section(lab, "lab", "requests")
    card = lab.locator('[data-column=sample_collected] .kanban-card').first
    expect(card).to_have_count(1)
    rid = card.get_attribute("data-request")
    button(lab, "Conversation", card).click()
    ldlg = thread_dialog(lab)
    lab.select_option("dialog[open] [name=issue]", "recollection_needed")
    expect(ldlg).to_contain_text("repasse à « Planifiée »")
    send(lab, "Échantillon coagulé : merci de reprogrammer un prélèvement.")
    expect(ldlg).to_contain_text("Nouveau prélèvement nécessaire")
    expect(ldlg).to_contain_text(re.compile(r"Statut : \W*Prélèvement effectué\W* → \W*Planifiée"))   # timeline event (values are bidi-isolated)
    lab.keyboard.press("Escape")
    section(lab, "lab", "requests")
    moved = lab.locator(f'[data-column=scheduled] .kanban-card[data-request="{rid}"]')
    expect(moved).to_have_count(1)
    button(lab, "Changer la date", moved).click()
    lab.fill("dialog [name=when]", "2031-06-10T08:30")
    submit(lab)
    expect(lab.locator(f'[data-column=scheduled] .kanban-card[data-request="{rid}"]')).to_contain_text("2031")
    doctor = other_user(page, "dr_benali")
    section(doctor, "doctor", "requests")
    expect(doctor.locator("table tbody tr", has_text="Numération CD4").filter(has=doctor.locator(".turn-dot")).first).to_be_visible()   # the doctor is asked to act
    assert unexpected(lab) == [] and unexpected(doctor) == []


def test_notification_opens_the_conversation(page):
    lab = other_user(page, "lab_nord")
    doctor = page
    ui_login(doctor, "dr_benali")
    section(doctor, "doctor", "requests")
    rid = doctor.locator("table tbody tr", has_text="Laboratoire Démo Nord").filter(has_not_text="Annulée").first.locator("[data-thread]").get_attribute("data-thread")
    sent = doctor.request.post(f"{API_URL}/api/requests/{rid}/thread/messages", headers=api_token(doctor, "lab_nord"),
                               data={"body": "Un point à confirmer sur cette demande.", "kind": "issue", "issue_type": "delay"})
    assert sent.status == 201, sent.text()
    doctor.reload()
    doctor.wait_for_selector("h1.title")
    doctor.locator("button.bell").first.click()
    open_btn = doctor.locator(".dropdown .item.unread", has_text="problème a été signalé").get_by_role("button", name="Ouvrir la conversation").first
    open_btn.click()
    expect(thread_dialog(doctor)).to_contain_text("Un point à confirmer sur cette demande.")
    assert unexpected(doctor) == [] and unexpected(lab) == []


def test_conversation_in_arabic_rtl_and_on_a_phone(page):
    ui_login(page, "dr_benali")
    page.evaluate("localStorage.setItem('virocare_lang', 'ar')")
    page.set_viewport_size({"width": 375, "height": 800})
    page.goto(f"{FRONT_URL}/doctor_dashboard.html#requests")
    page.reload()
    page.wait_for_selector("h1.title")
    expect(page.locator(".state[role=status]")).to_have_count(0)
    page.locator("[data-thread]").first.click()
    dlg = thread_dialog(page)
    expect(dlg).to_be_visible()
    assert page.evaluate("document.documentElement.dir") == "rtl"
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    box = dlg.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 376                                       # the dialog fits the phone
    page.screenshot(path=str(SHOTS / "22_thread_ar_mobile.png"))
    assert unexpected(page) == []
