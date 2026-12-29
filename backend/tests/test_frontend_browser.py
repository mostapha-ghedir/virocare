"""Real-browser tests (Chromium via Playwright) against a real uvicorn backend and the dev static server,
using the ports required by the project (frontend 5500, API 8000). Skipped if Playwright/ports are unavailable."""
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

pytest.importorskip("playwright")
from playwright.sync_api import expect, sync_playwright  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FRONT_URL, API_URL = "http://127.0.0.1:5500", "http://127.0.0.1:8000"
SHOTS = Path(os.environ.get("VIROCARE_SHOTS", "/tmp/vc_shots"))
PW = "Demo-Passw0rd-123"       # shared password of the seeded demo accounts


def _port_free(port):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def _wait(url, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url, timeout=1)
            return
        except Exception:
            time.sleep(0.3)
    raise RuntimeError(f"{url} did not start")


@pytest.fixture(scope="module")
def servers(tmp_path_factory):
    if not (_port_free(5500) and _port_free(8000)):
        pytest.skip("ports 5500/8000 are busy")
    db = tmp_path_factory.mktemp("browser") / "b.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db}", "JWT_SECRET_KEY": "browser-test-secret-0123456789-abcdef",
           "BCRYPT_ROUNDS": "4", "CORS_ORIGINS": "http://localhost:5500,http://127.0.0.1:5500",
           "RATE_LIMIT_ENABLED": "false"}      # rate limiting is covered by unit tests; browser tests share one IP
    subprocess.run([sys.executable, "-m", "scripts.init_db"], cwd=ROOT, env=env, check=True, capture_output=True)
    subprocess.run([sys.executable, "-m", "scripts.seed_data", "--password", PW], cwd=ROOT, env=env, check=True, capture_output=True)
    api = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.main:app", "--port", "8000"], cwd=ROOT, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    web = subprocess.Popen([sys.executable, "-m", "http.server", "5500", "--bind", "127.0.0.1", "--directory", "frontend"],
                           cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        _wait(f"{API_URL}/api/health")
        _wait(f"{FRONT_URL}/dev/styleguide.html")
        yield
    finally:
        for p in (api, web):
            p.terminate()
            p.wait(timeout=10)


@pytest.fixture()
def page(servers):
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        # map tiles are third-party: tests must not depend on the network
        context.route("https://tile.openstreetmap.org/**", lambda r: r.fulfill(body=bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010804000000b51c0c020000000b4944415478da63fcff1f0003030200efa1a65b0000000049454e44ae426082"), content_type="image/png"))
        pg = context.new_page()
        pg.problems = []
        pg.on("console", lambda m: pg.problems.append(f"console.{m.type}: {m.text}") if m.type in ("error", "warning") else None)
        pg.on("pageerror", lambda e: pg.problems.append(f"pageerror: {e}"))
        yield pg
        browser.close()


def open_guide(page):
    page.goto(f"{FRONT_URL}/dev/styleguide.html")
    page.wait_for_selector("h1")
    page.wait_for_selector("svg.lucide")


def test_styleguide_loads_without_errors_or_csp_violations(page):
    open_guide(page)
    page.wait_for_selector("#state-error .btn")        # async error state rendered
    assert page.problems == []
    assert page.evaluate("document.documentElement.lang") == "fr"
    assert page.evaluate("document.documentElement.dir") == "ltr"
    assert page.inner_text("h1") == "Vue d'ensemble"
    page.screenshot(path=str(SHOTS / "1_fr_ltr_desktop.png"), full_page=True)


def test_language_switch_rtl_and_persistence(page):
    open_guide(page)
    page.select_option(".lang-select select", "ar")
    expect(page.locator("html")).to_have_attribute("dir", "rtl")
    assert page.evaluate("document.documentElement.lang") == "ar"
    assert page.inner_text("h1") == "نظرة عامة"
    # RTL layout is real: first table column is to the right of the last one
    xs = page.eval_on_selector_all("table th", "els => els.map(e => e.getBoundingClientRect().x)")
    assert xs[0] > xs[-1]
    page.screenshot(path=str(SHOTS / "2_ar_rtl_desktop.png"), full_page=True)
    page.reload()
    page.wait_for_selector("h1")
    assert page.evaluate("document.documentElement.dir") == "rtl" and page.inner_text("h1") == "نظرة عامة"
    page.select_option(".lang-select select", "en")
    expect(page.locator("html")).to_have_attribute("dir", "ltr")
    assert page.inner_text("h1") == "Overview"
    assert page.problems == []


def test_backend_text_is_never_interpreted_as_html(page):
    open_guide(page)
    assert page.evaluate("window.__xss") is None
    assert page.locator("table img").count() == 0
    assert "<img src=x" in page.inner_text("table")


def test_form_validation_and_api_error_translation(page):
    open_guide(page)
    page.click("#demo-form button[type=submit]")
    assert page.inner_text("[data-error-for=identifier]") == "Ce champ est obligatoire."
    assert page.get_attribute("#f-user", "aria-invalid") == "true"
    page.fill("#f-user", "someone")
    page.fill("#f-pass", "whatever-password")
    page.click("#demo-form button[type=submit]")
    page.wait_for_selector("[data-form-error]:not([hidden])")
    assert page.inner_text("[data-form-error]") == "Identifiant ou mot de passe incorrect."
    page.select_option(".lang-select select", "en")                       # no re-submit: message must follow the language
    expect(page.locator("[data-form-error]")).to_have_text("Incorrect username/e-mail or password.")
    page.select_option(".lang-select select", "ar")
    page.click("#demo-form button[type=submit]")
    expect(page.locator("[data-form-error]")).to_contain_text("غير صحيحة")


def test_dialog_toast_and_error_state(page):
    open_guide(page)
    assert page.inner_text("#state-error").startswith("Serveur injoignable")
    page.select_option(".lang-select select", "en")
    expect(page.locator("#state-error")).to_contain_text("Cannot reach the server")   # dynamic content follows the language
    page.select_option(".lang-select select", "fr")
    expect(page.locator("#state-error")).to_contain_text("Serveur injoignable")
    page.click("#danger-btn")
    assert page.locator("dialog[open]").count() == 1
    page.keyboard.press("Escape")
    page.wait_for_selector(".toast")
    assert page.locator("dialog").count() == 0


def test_mobile_layout_has_no_horizontal_scroll(page):
    page.set_viewport_size({"width": 375, "height": 800})
    open_guide(page)
    page.select_option(".lang-select select", "ar")
    expect(page.locator("html")).to_have_attribute("dir", "rtl")
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    assert page.get_attribute("table.table td", "data-label") == "الرمز"          # stacked-table labels follow the language
    page.screenshot(path=str(SHOTS / "3_ar_rtl_mobile.png"), full_page=True)


def test_api_client_auth_flow_against_real_backend(page):
    open_guide(page)
    result = page.evaluate("""async () => {
      const { api, ApiError, tokenStore } = await import('/js/api.js');
      const auth = await import('/js/auth.js');
      const app = await import('/js/app.js');
      const out = {};
      const reg = await api.register({ role: 'patient', username: 'browserpat', email: 'browserpat@example.com',
        password: 'Str0ngPassword1', full_name: 'Browser Patient' });
      out.registered = reg.user.is_approved;
      try { await api.register({ role: 'patient', username: 'browserpat', email: 'b2@example.com', password: 'Str0ngPassword1', full_name: 'X Y' }); }
      catch (e) { out.dupCode = e.code; out.dupMsg = app.errorMessage(e); }
      try { await auth.login('browserpat', 'Wrong-Password-1'); } catch (e) { out.badLogin = e.code; }
      try { await api.register({ role: 'admin', username: 'hacker', email: 'h@example.com', password: 'Str0ngPassword1', full_name: 'H H' }); }
      catch (e) { out.adminReg = [e.status, e.code]; }
      try { await api.register({ role: 'doctor', username: 'browserdoc', email: 'bd@example.com', password: 'Str0ngPassword1',
        full_name: 'Doc Tor', specialty: 'ID', license_number: 'LIC-777' }); await auth.login('browserdoc', 'Str0ngPassword1'); }
      catch (e) { out.pendingDoc = [e.code, app.errorMessage(e)]; }
      const user = await auth.login('browserpat', 'Str0ngPassword1');
      out.role = user.role;
      out.profile = (await api.get('/api/patient/profile')).patient_code;
      out.tokenInSession = !!sessionStorage.getItem('virocare_token');
      out.tokenInLocal = Object.keys(localStorage).some(k => /token/i.test(k)) ||
        Object.values(localStorage).some(v => String(v).split('.').length === 3 && String(v).length > 60);
      try { await api.get('/api/admin/stats'); } catch (e) { out.adminDenied = e.status; }
      out.safeNext = [auth.safeNext('admin_dashboard.html'), auth.safeNext('//evil.com'), auth.safeNext('https://evil.com/x.html')];
      return out;
    }""")
    assert result["registered"] is True
    assert result["dupCode"] == "account_exists" and "déjà utilisé" in result["dupMsg"]
    assert result["badLogin"] == "invalid_credentials"
    assert result["adminReg"] == [422, "validation_error"]
    assert result["pendingDoc"][0] == "account_pending_approval" and "approbation" in result["pendingDoc"][1]
    assert result["role"] == "patient" and result["profile"].startswith("P-")
    assert result["tokenInSession"] is True and result["tokenInLocal"] is False
    assert result["adminDenied"] == 403
    assert result["safeNext"] == ["admin_dashboard.html", None, None]


def test_role_guard_and_session_expiry_redirects(page):
    open_guide(page)
    page.evaluate("""async () => {
      const { api } = await import('/js/api.js');
      const auth = await import('/js/auth.js');
      try { await api.register({ role: 'patient', username: 'guardpat', email: 'guardpat@example.com', password: 'Str0ngPassword1', full_name: 'Guard Pat' }); } catch (e) {}
      await auth.login('guardpat', 'Str0ngPassword1');
    }""")
    # a patient asking for an admin-only page is sent to the patient dashboard
    page.evaluate("() => { import('/js/auth.js').then(a => a.requireRole(['admin'])); }")
    page.wait_for_url("**/patient_dashboard.html")
    # invalid/expired token -> the 401 handler ends the session and redirects to the login page
    open_guide(page)
    page.evaluate("""() => {
      sessionStorage.setItem('virocare_token', 'not-a-valid-token');
      Promise.all([import('/js/api.js'), import('/js/auth.js')]).then(([m]) => m.api.get('/api/auth/me').catch(() => {}));
    }""")
    page.wait_for_url("**/login.html?expired=1")
    assert page.evaluate("sessionStorage.getItem('virocare_token')") is None
    # no token at all -> login with a safe 'next'
    open_guide(page)
    page.evaluate("() => { import('/js/auth.js').then(a => a.requireRole(['doctor'])); }")
    page.wait_for_url("**/login.html?next=styleguide.html")



# =============================================================== public pages (seeded database)
def goto(page, path):
    page.goto(f"{FRONT_URL}/{path}")
    page.wait_for_selector("h1")


def unexpected(page):
    """Console problems minus the browser's own log line for HTTP 4xx answers that the test provoked on purpose
    (CSP violations, script errors and 5xx stay reported)."""
    return [m for m in page.problems if "Failed to load resource: the server responded with a status of 4" not in m]


def api_token(page, username, password=PW):
    r = page.request.post(f"{API_URL}/api/auth/login", form={"username": username, "password": password})
    assert r.ok, r.text()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_landing_page_is_filled_from_the_backend(page):
    goto(page, "index.html")
    expect(page.locator("#articles-list article")).to_have_count(5)
    expect(page.locator("#labs-list .card")).to_have_count(2)          # the pending laboratory is not listed
    expect(page.locator("#videos-list .card")).to_have_count(3)
    expect(page.locator("#qa-list article")).to_have_count(3)
    assert "En Attente" not in page.inner_text("#labs-list")
    links = page.eval_on_selector_all("#videos-list a", "els => els.map(a => [a.target, a.rel])")
    assert links and all(t == "_blank" and "noopener" in r for t, r in links)
    assert page.problems == []
    page.screenshot(path=str(SHOTS / "4_landing_fr.png"), full_page=True)


def test_landing_page_follows_the_language(page):
    goto(page, "index.html")
    page.select_option(".lang-select select", "ar")
    expect(page.locator("html")).to_have_attribute("dir", "rtl")
    expect(page.locator("h1").first).to_contain_text("منصة آمنة")
    expect(page.locator("#articles-list")).to_contain_text("فهم فيروس HIV")      # backend content in Arabic
    expect(page.locator("#qa-list")).to_contain_text("أجاب:")
    page.screenshot(path=str(SHOTS / "5_landing_ar.png"), full_page=True)
    page.select_option(".lang-select select", "en")
    expect(page.locator("#articles-list")).to_contain_text("Understanding HIV")
    assert page.problems == []


def test_landing_page_mobile_rtl_has_no_horizontal_scroll(page):
    page.set_viewport_size({"width": 375, "height": 800})
    goto(page, "index.html")
    page.select_option(".lang-select select", "ar")
    expect(page.locator("html")).to_have_attribute("dir", "rtl")
    expect(page.locator("#qa-list article")).to_have_count(3)
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    page.screenshot(path=str(SHOTS / "6_landing_ar_mobile.png"), full_page=True)


def test_visitor_asks_a_question_and_follows_it_until_a_doctor_answers(page):
    goto(page, "index.html")
    page.fill("#q-text", "abc")                                          # client-side validation
    page.click("#ask-form button[type=submit]")
    expect(page.locator("[data-error-for=text]")).to_have_text("Valeur trop courte.")
    page.fill("#q-text", "Voir https://spam.example pour des offres gratuites")   # server-side validation
    page.click("#ask-form button[type=submit]")
    expect(page.locator("[data-error-for=text]")).to_contain_text("liens")
    question = "Quels sont les premiers signes à surveiller après un contact à risque ?"
    page.fill("#q-text", question)
    page.select_option("#q-cat", "hiv")
    page.click("#ask-form button[type=submit]")
    expect(page.locator("#ask-thanks")).to_be_visible()
    token = page.inner_text("#issued-token")
    assert len(token) >= 30
    assert page.input_value("#t-token") == token                         # the follow form is prefilled
    page.click("#track-form button[type=submit]")
    expect(page.locator("#track-result")).to_contain_text("En attente de la réponse")
    assert question not in page.inner_text("#qa-list")                    # NOT public before a doctor answers
    # a doctor answers through the real API
    doctor = api_token(page, "dr_benali")
    pending = page.request.get(f"{API_URL}/api/doctor-space/questions?status=pending", headers=doctor).json()
    qid = next(q["id"] for q in pending if q["text"] == question)
    answer = "Consultez un professionnel de santé sans attendre ; seul un test permet de répondre à cette question."
    assert page.request.post(f"{API_URL}/api/doctor-space/questions/{qid}/answer", headers=doctor, data={"answer": answer}).ok
    page.click("#track-form button[type=submit]")
    expect(page.locator("#track-result")).to_contain_text(answer)
    page.reload()
    expect(page.locator("#qa-list")).to_contain_text(question)
    expect(page.locator("#qa-list")).to_contain_text("Dr Démo Benali")
    assert unexpected(page) == []


def test_unknown_tracking_code_and_html_in_questions(page):
    goto(page, "index.html")
    page.fill("#t-token", "not-a-real-code")
    page.click("#track-form button[type=submit]")
    expect(page.locator("#track-form [data-form-error]")).to_have_text("Question introuvable.")
    evil = '<img src=x onerror="window.__xss=1"> merci de répondre à cette question'
    r = page.request.post(f"{API_URL}/api/public/questions", data={"text": evil, "category": "general", "language": "fr"})
    assert r.status == 201
    doctor = api_token(page, "dr_benali")
    qid = next(q["id"] for q in page.request.get(f"{API_URL}/api/doctor-space/questions?status=pending", headers=doctor).json() if "<img" in q["text"])
    page.request.post(f"{API_URL}/api/doctor-space/questions/{qid}/answer", headers=doctor,
                      data={"answer": "<script>window.__xss=2</script> Réponse générale à cette question de démonstration."})
    page.reload()
    expect(page.locator("#qa-list")).to_contain_text("<img src=x")        # shown as text
    assert page.locator("#qa-list img").count() == 0
    assert page.evaluate("window.__xss") is None


@pytest.mark.parametrize("username,target", [
    ("admin_demo", "admin_dashboard.html"), ("dr_benali", "doctor_dashboard.html"), ("lab_nord", "lab_dashboard.html"),
    ("tech_nord", "lab_dashboard.html"), ("patient1", "patient_dashboard.html")])
def test_login_redirects_each_role_to_its_dashboard(page, username, target):
    goto(page, "login.html")
    page.fill("#identifier", username)
    page.fill("#password", PW)
    page.click("#login-form button[type=submit]")
    page.wait_for_url(f"**/{target}")
    assert page.evaluate("sessionStorage.getItem('virocare_token')")


def test_login_errors_notices_and_safe_redirect(page):
    goto(page, "login.html?expired=1")
    expect(page.locator("#notice")).to_contain_text("Votre session a expiré")
    page.fill("#identifier", "patient1")
    page.fill("#password", "Wrong-Password-1")
    page.click("#login-form button[type=submit]")
    expect(page.locator("[data-form-error]")).to_have_text("Identifiant ou mot de passe incorrect.")
    page.select_option(".lang-select select", "ar")
    expect(page.locator("[data-form-error]")).to_contain_text("غير صحيحة")      # visible message follows the language
    page.select_option(".lang-select select", "fr")
    page.fill("#identifier", "dr_pending")
    page.fill("#password", PW)
    page.click("#login-form button[type=submit]")
    expect(page.locator("[data-form-error]")).to_contain_text("approbation")
    page.fill("#identifier", "")
    page.click("#login-form button[type=submit]")
    expect(page.locator("[data-error-for=identifier]")).to_have_text("Ce champ est obligatoire.")
    # an external 'next' is ignored; a known dashboard is honoured
    goto(page, "login.html?next=https://evil.example/x.html")
    page.fill("#identifier", "patient1")
    page.fill("#password", PW)
    page.click("#login-form button[type=submit]")
    page.wait_for_url("**/patient_dashboard.html")
    assert "evil.example" not in page.url


def test_register_patient_then_login(page):
    goto(page, "register.html")
    expect(page.locator("#specialty")).to_be_hidden()
    expect(page.locator("#approval-notice")).to_be_hidden()
    page.fill("#full_name", "Nouveau Patient Démo")
    page.fill("#username", "newpatient")
    page.fill("#email", "newpatient@demo.virocare.example")
    page.fill("#password", "alllowercase123")                               # backend rejects: no upper-case letter
    page.click("#register-form button[type=submit]")
    expect(page.locator("[data-error-for=password]")).to_contain_text("majuscule")
    page.fill("#password", "Str0ngPassword1")
    page.fill("#birth_year", "1990")
    page.select_option("#gender", "female")
    page.click("#register-form button[type=submit]")
    page.wait_for_url("**/login.html?registered=1")
    expect(page.locator("#notice")).to_contain_text("Compte créé")
    page.fill("#identifier", "newpatient")
    page.fill("#password", "Str0ngPassword1")
    page.click("#login-form button[type=submit]")
    page.wait_for_url("**/patient_dashboard.html")


def test_register_doctor_and_lab_need_approval_and_duplicates_are_rejected(page):
    goto(page, "register.html")
    page.locator("label:has(input[value=doctor])").click()
    expect(page.locator("#specialty")).to_be_visible()
    expect(page.locator("#birth_year")).to_be_hidden()
    expect(page.locator("#approval-notice")).to_be_visible()
    page.fill("#full_name", "Dr Nouveau Démo")
    page.fill("#username", "newdoctor")
    page.fill("#email", "newdoctor@demo.virocare.example")
    page.fill("#password", "Str0ngPassword1")
    page.fill("#specialty", "Infectiologie")
    page.fill("#license_number", "DEMO-9001")
    page.click("#register-form button[type=submit]")
    page.wait_for_url("**/login.html?pending=1")
    expect(page.locator("#notice")).to_contain_text("approuver")
    page.fill("#identifier", "newdoctor")
    page.fill("#password", "Str0ngPassword1")
    page.click("#login-form button[type=submit]")
    expect(page.locator("[data-form-error]")).to_contain_text("approbation")
    # laboratory
    goto(page, "register.html")
    page.locator("label:has(input[value=lab])").click()
    expect(page.locator("#lab_name")).to_be_visible()
    page.fill("#full_name", "Responsable Labo")
    page.fill("#username", "newlab")
    page.fill("#email", "newlab@demo.virocare.example")
    page.fill("#password", "Str0ngPassword1")
    page.fill("#lab_name", "Laboratoire Nouveau Démo")
    page.fill("#address", "Adresse fictive n°9 (démo)")
    page.click("#register-form button[type=submit]")
    page.wait_for_url("**/login.html?pending=1")
    labs = page.request.get(f"{API_URL}/api/public/labs").json()
    assert "Laboratoire Nouveau Démo" not in [l["lab_name"] for l in labs]          # not public until approved
    # duplicate username
    goto(page, "register.html")
    page.fill("#full_name", "Autre Personne")
    page.fill("#username", "patient1")
    page.fill("#email", "other@demo.virocare.example")
    page.fill("#password", "Str0ngPassword1")
    page.click("#register-form button[type=submit]")
    expect(page.locator("[data-form-error]")).to_contain_text("déjà utilisé")
