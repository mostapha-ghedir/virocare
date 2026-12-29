# VIROCARE — Project Status

## Current phase
Phases 1-7 are done and tested; Phase 6 (all pages and the 4 dashboards) is COMPLETE. Phase 8 (README, docs/*.md,
render.yaml, French thesis summary, final report) is NOT done yet.

## Completed (implemented AND tested)
- config.py (env-based settings, rejects placeholder JWT secret), database.py (SQLite FK pragma)
- 13 SQLAlchemy 2.0 models, CHECK/UNIQUE/FK constraints
- Pydantic v2 schemas (extra="forbid", password policy, admin registration blocked)
- Alembic initial migration (0001, batch mode for SQLite) + scripts/init_db.py
- Tests Phase 2: 14 passed (test_models.py)
- Phase 3: security/{password,jwt,permissions,rate_limit}.py, dependencies.py (get_current_user,
  require_active_user, require_approved_user, require_role, require_main_lab_account),
  object-level helpers (assert_doctor_assigned, assert_lab_owns_request, assert_patient_owns,
  get_lab_for_user with sub-account scope inheritance), auth_service, audit_service,
  routers: POST /api/auth/register, POST /api/auth/login, GET /api/auth/me,
  admin: GET users/pending, PUT users/{id}/approve, PUT users/{id}/deactivate,
  main.py (CORS allow-list, security headers, centralized error format, slowapi), scripts/create_admin.py
- Tests Phase 3: 44 more (test_auth, test_admin, test_permissions, test_scripts)
- TOTAL: 58 passed (python -m pytest backend/tests)
- Manual smoke test with real uvicorn + curl: register doctor -> pending login 403 -> admin approves ->
  doctor token denied on admin endpoint (403) -> OK. CORS allows only listed origins. Rate limit 429 observed.

- Phase 4: 51 API endpoints (see /docs). Services: laboratory_service (state machine, results, validation,
  transmission, corrections with revisions), appointment_service (dual confirmation), medical_service,
  notification_service. Routers: public, patient, doctor, lab, appointments, notifications, admin (stats, users,
  audit logs, content CRUD, activate/deactivate/approve).
- UTCDateTime type: timestamps are timezone-aware (fixes the Phase 3 naive-datetime issue). No schema change; a test
  proves migrations match models exactly.
- Tests: 125 passed (python -m pytest backend/tests), ALSO verified in a clean venv with the pinned requirements.txt
  (SQLAlchemy 2.0.36, FastAPI 0.115.6, Pydantic 2.10.4). Mutation check: removing the assignment check, the
  validation check, the transmitted filter, or the confirmation reset each makes tests fail.

- Phase 5 (frontend foundation, all verified in a real Chromium against the real API):
  * css/: style.css (design tokens, components), dashboard.css (shell, stats, kanban, bell), auth.css, responsive.css.
    Logical properties => RTL needs no overrides. Focus rings, skip link, reduced-motion, mobile stacked tables.
  * js/api.js (single fetch layer, ApiError with stable codes, 401 handler), auth.js (login/logout/requireRole,
    safeNext against open redirects), i18n.js (FR default, AR RTL, EN; Latin digits in Arabic; data-i18n attributes),
    app.js (safe DOM builder `h()`, toasts, <dialog> confirm, loading/empty/error states with retry, tables, badges,
    forms with field errors, dashboard shell with hash router + notification bell), config.js.
  * locales/{fr,ar,en}.json: 197 keys each (errors, validation, statuses, notifications, auth, nav, units).
  * vendor/: Chart.js 4.4.7 and Lucide 0.468.0 served locally (CSP-friendly, works offline).
  * dev/styleguide.html: developer-only component page (not part of the product; has demo numbers, no medical data).
  * Tests: 11 static (key parity, every backend error code/status/notification translated, no innerHTML/eval,
    storage policy, no CDN scripts) + 8 real-browser tests (CSP violations = failure, RTL layout, language
    persistence, XSS string rendered as text, form errors, API auth flow, role guard, 401 redirect, mobile overflow).
  * TOTAL: 144 passed. Mutation checks: missing translation / innerHTML / English-in-Arabic each fail a test.

## Pending
Phases 3-8 (security/auth, business logic, frontend, integration, docs/deploy).
Not implemented yet: seed_data.py, all product pages (index/login/register/dashboards), charts.js, docs/*.md, render.yaml, README.

## Architectural decisions (approved assumptions from Phase 1)
1. FKs for patient/doctor/lab point to the *profile* tables (not users).
2. DoctorPatient table defines "assigned patient" scope.
3. LabResultRevision table + entered_by/validated_by for separation of duties.
4. Result fields carry *_below_detection flags (no clinical interpretation).
5. PatientProfile has full_name + birth_year (replaces age); labs see patient_code only.
6. Appointment: doctor_confirmed/lab_confirmed are source of truth; added lab_request_id, proposed_by.
7. Notification table (in-app, translation keys). Admin CRUD for educational content (Phase 4).
8. PyJWT instead of python-jose; passlib + bcrypt==4.0.1; slowapi for rate limiting;
   single root requirements.txt.
9. Patient codes are random (P-xxxxxx), not sequential.
10. SUPERSEDED by owner decision A below (two-step release).
11. Doctor<->patient assignment: patient booking creates a PENDING link; the doctor accepts by confirming an
    appointment (link becomes ACTIVE); the doctor can revoke. Only ACTIVE links grant access.
12. Doctors see only medical records THEY authored (least privilege), even for a shared patient.
13. State machine: manual transitions requested->approved_by_lab->scheduled->sample_collected->in_progress (+cancelled);
    validated/transmitted ONLY via validate/transmit endpoints; validated/transmitted -> in_progress ONLY via correction.
14. Correction (main lab only, reason required): stores a LabResultRevision, clears validation/transmission, request
    returns to in_progress, must be re-validated and re-transmitted.
15. Technicians: change status (not cancel) and enter results; only the main lab account validates, transmits, corrects,
    manages technicians. Approval of a technician is inherited from the approved parent.
16. Appointment: proposing sets the proposer's confirmation and resets the other party's; confirm must state the date it
    confirms (409 if it changed); finalized appointments are locked (cancel and rebook).
17. Lab views contain patient_code only (no patient id/name); admins never see patient identity or clinical data.

## Known issues
- Doctor free-text clinical_notes is sent to the lab and could contain identifying details (documented risk; UI must warn).
- Four-eyes is NOT enforced: the same main-lab user may enter and validate a result (entered_by/validated_by are recorded).
- Revision contents are stored and audited but not yet exposed through an API (only revision_count).
- List endpoints other than admin ones are not paginated (acceptable for the prototype data volume).
- A patient cannot yet see the status of a pending doctor assignment; no endpoint lists a patient's lab requests.
- Finalized appointments cannot be rescheduled (cancel + rebook).
- Rate limiter is in-memory (single process only). Behind Render's proxy use uvicorn --proxy-headers.
- Login lockout per account is not implemented (only per-IP rate limiting).
- Tokens cannot be revoked before expiry (30 min); mitigated because is_active/is_approved are re-read from DB on every request.
- Login/registration error codes differ for 'pending' vs 'bad password' only AFTER correct credentials (documented tradeoff).
- Registration reveals whether a username/email exists (409); accepted tradeoff for usability, document in security.md.
- Patient-code generation helper exists; collision-retry logic comes with registration (Phase 3).
- DB check constraint for sub-account only guarantees role=lab; parent being a main lab is enforced in services.

## Next step
Phase 6: index, login, register, then doctor/lab/patient/admin dashboards (each section: loading/empty/error/success),
charts.js (one chart per metric, no mixed units), new i18n keys per page (keep the 3 files in parity), seed_data.py
so dashboards have synthetic data to show.

## Frontend decisions (Phase 5)
- ES modules (<script type=module>); strict CSP on every page (script-src 'self'; no inline scripts/styles).
- Bearer token in sessionStorage ONLY (tab-scoped); localStorage holds only the language. Risk (XSS can read it) is
  mitigated by CSP + no innerHTML policy enforced by a test; documented limitation (httpOnly cookie + CSRF is the
  stronger option if front and API are served from one origin).
- Dynamic text (errors, notifications, table labels) is bound to translation KEYS so it follows language changes.
- Dev servers: `python -m http.server 5500 --directory frontend` + uvicorn on 8000 (API base auto-detected from port 5500).
- Known frontend limitations: no automated test yet for the Phase 6 pages; the Arabic strings were written by the
  assistant and should be reviewed by a native speaker / the supervisor before the thesis defense.

## Owner decisions (given during phase 6)
A. Results flow in TWO steps: the laboratory *transmits* to the prescribing doctor only; the doctor then *releases* it to
   their patient (PUT /api/doctor/results/{id}/release). Patients see only released results. LabResult gained
   released_at/released_by. A correction withdraws the release (re-validate -> re-transmit -> re-release). Status
   'transmitted' therefore means "transmitted to the doctor". Notifications: transmit -> doctor, release -> patient.
B. Public pages: the administrator alone decides the public content (news, lessons, education) via /api/admin/content.
C. Doctors' professional space (/api/doctor-space/posts): approved doctors and admins read; doctors publish
   news/studies/guidelines/discussions (title, text, optional http(s) source link); authors edit/delete their own;
   admins moderate (hide/unhide/delete) and may post. Not public. Single-language free text; must not contain patient data.
   UI decision pending confirmation: this space is the doctor's landing section after login.

## Phase 6 backend additions (tested)
- migration 0002 (doctor_posts, lab_results.released_*), verified upgrade -> downgrade -> upgrade
- PUT /api/auth/password (change own password; tokens are NOT revoked, documented)
- seed_data.py (synthetic: 1 admin, 2+1 doctors, 2+1 labs, 1 technician, 5 patients, requests in all 8 states, 9 transmitted
  results, appointments, 5 articles + 3 videos in FR/AR/EN, 4 doctor posts). Labs have NO coordinates (no invented locations).
- tests: 153 passed without browser tests; mutation checks on release/post/moderation controls all fail the suite.

D. Visitors can ask public questions (no account). A question stays private until a doctor answers it; doctors answer or
   reject, admins hide/delete. Visitors get a secret tracking token (no identity stored); links in questions are
   rejected; honeypot field; 3/min + 20/day rate limit. Endpoints: POST/GET /api/public/questions, GET
   /api/public/questions/track/{token}; staff: /api/doctor-space/questions (+answer/reject/hide/unhide/delete).
   Migration 0003 verified up/down/up. Questions' text is NOT written to the audit log.

## Phase 6 frontend verification
- 21 real-browser tests (Chromium, real API, seeded DB): landing content from the backend in FR/AR/EN, RTL mobile, ask/track
  question end-to-end with a real doctor answering through the API, XSS strings shown as text, login redirect per role,
  safe `next`, registration for the 3 roles with server-side errors shown on the right fields.
- Screenshots reviewed by eye; found and fixed: invisible brand in the header, unbalanced feature grid, raw category
  labels, bidi scrambling of names/dates in Arabic (fixed in i18n.js by bidi isolates + <bdi>).
- Static tests: no inline style/script/handlers in HTML (CSP), every Lucide icon used exists in the vendored build.
- Config: RATE_LIMIT_ENABLED (false only outside production; the app refuses to start in production otherwise).
- Videos are external links to official pages (ECDC, Aidshilfe); only the ECDC 'ABC of hepatitis' page was opened to verify.
- TOTAL TESTS: 189 passed (python -m pytest backend/tests).

## One-click local setup for Windows (added on owner request)
- start_virocare.bat: finds Python 3.11-3.13 (py launcher, usual install folders, PATH; prefers 3.12 = tested); if missing,
  installs Python 3.12 for the current user via winget, else downloads python-3.12.10-amd64.exe from python.org and RUNS IT ONLY
  AFTER verifying its Authenticode signature (Python Software Foundation). No admin rights. Then: private .venv, pip install of
  the pinned requirements.txt, then scripts/launcher.py.
- scripts/launcher.py (cross-platform): creates .env with a random 64-byte secret (never overwrites), migrations, synthetic demo
  data on the FIRST run only (random password saved in demo_accounts.txt), starts API :8000 + web :5500 on 127.0.0.1 only,
  waits until healthy, opens the browser, stops both on Ctrl+C/SIGTERM. Options: --no-browser, --check, --reseed.
  Detects "already running" and "port busy by another program" without touching anything.
- stop_virocare.bat (kills only VIROCARE processes), START_HERE.txt (user instructions).
- TESTED: launcher really executed (first run, second run keeps data, busy port, already running + graceful stop, reseed) and a
  brand-new venv installing only requirements.txt then running the launcher (all PASS). .bat checked STATICALLY only
  (CRLF, ASCII, labels, parentheses, signature check before execution, no delayed expansion).
- NOT TESTED: the .bat on a real Windows machine (no Windows here). Risks: winget/PowerShell policies, antivirus, corporate proxy,
  user-profile paths containing parentheses.
- Total tests: see last run (python -m pytest backend/tests).

## Phase 6 dashboards (complete, driven through a real browser)
- doctor_dashboard: starts on "News & studies" (doctors' space), overview, public questions queue (answer/reject),
  patients (search, dialog with records + one chart per metric + new request + revoke), laboratory requests (create/cancel),
  lab results (release to patient with confirmation), appointments (propose/confirm/cancel), medical records, settings.
- lab_dashboard: Kanban with the 7 statuses (+ cancelled), result entry limited to the requested test type with a
  confirmation checkbox, validation, transmission to the DOCTOR, corrections with reason, appointments, technician
  management (main account only). Technician sees no validate/transmit/correct/cancel and no Technicians section.
- patient_dashboard: overview, appointments (request/cancel), released results only, health history charts, educational
  resources (admin content), settings. Never sees a result before the doctor releases it.
- admin_dashboard: overview (stats + recent activity), approvals (license/lab details shown), users with filters, labs,
  doctors, patients (accounts only), public content CRUD (draft/publish, 3 languages), moderation of doctors' space and
  public questions, audit log with filter + paging, settings.
- Shared: change password, bell with notifications, language switch re-translates live content, off-canvas menu < 1100px,
  tables become stacked cards < 900px, topbar adapts on phones.
- Bugs found by these tests and FIXED: wrong current password returned 401 and logged the user out (now 400
  invalid_current_password); form-level server errors with no visible field were swallowed (now shown in the banner);
  Pydantic URL errors had no translation; probing for optional translations spammed warnings (hasTranslation);
  action buttons hidden by horizontal table scroll; icons shrinking in wrapped buttons; topbar overflowing on phones;
  Kanban column of 9 cards stretching the board; stale view when clicking the current section (now refreshes).
- TESTS: 227 expected to pass (python -m pytest backend/tests; ~2 min). Includes 23 dashboard browser tests, a full
  lab -> doctor -> patient result pipeline through the UI, appointment flow across 3 roles, overflow scans at 1280/1000/800/375 px.

## Known limitations (frontend)
- Arabic/French texts were written by the assistant: need review by a native speaker/supervisor before the defense.
- Revision contents of corrected results are not displayed (only the revision count).
- Doctor/patient/lab lists are not paginated (admin lists are).
- Lists do not auto-refresh; the user refreshes by clicking the current section (the bell polls every 60 s).
- Medical-record screen is per patient; there is no global full-text search.
- The Kanban has no drag-and-drop (explicit buttons only; the backend validates every transition anyway).
- Not tested on Windows/Edge/Safari/Firefox (Chromium only).

## Communication system - increment 1 DONE: doctor <-> laboratory conversation per request
- Backend: request_messages + request_read_states tables, lab_requests.awaiting (migration 0004, verified up/down/up incl. the
  CHECK constraint). Endpoints /api/requests/{id}/thread (GET with after_id polling, POST messages, PUT read, PUT resolve).
  Only the prescribing doctor and the staff of the target laboratory (main + technicians) can read/write; others get 404/403.
  Messages are immutable, <= 4000 chars, plain text, 30/min rate limit, audit logs metadata only (never the text).
- Lab issue reports (sample_unsuitable, recollection_needed, info_missing, delay, other) set 'awaiting = doctor'; the doctor's
  answer passes the turn back; either side can mark resolved. 'recollection_needed' sends the request back to 'scheduled'
  (only between sample collection and validation); a laboratory can re-schedule an already scheduled request.
- PSEUDONYMIZATION GUARD (utils/identity_guard.py): doctor texts (messages AND the clinical notes of a request) are refused
  with 400 identifying_information if they contain the patient's full name, a name part (>= 4 letters), phone digits or e-mail.
  Limits: it cannot catch misspellings, nicknames or identifiers inside attachments.
- Timeline: status changes, creation and corrections are recorded as system events in the same conversation.
- Unread = messages written by the OTHER side; read marker never goes backwards. Notifications notif_thread_* go to the OTHER
  side's main account (technicians see unread counters on the Kanban, not bell notifications).
- UI (adopted redesign): thread dialog (bubbles, issue badges, timeline events, polling every 10 s, Ctrl+Enter), 'Conversation'
  button with unread counter and 'your turn' dot on requests (doctor table, lab Kanban), 'Conversations to follow' stat, bell
  notification -> 'Open the conversation'.
- Seed: one open conversation (lab asks the doctor for missing clinical information).
- Bugs/weaknesses found by the new tests and FIXED: unread counted colleagues' own side; recollection needed a re-scheduling
  transition; two weak assertions in my own tests (an 'or True', a '200 or 409'); a secret collision caused by my shell env.
- TESTS: 247 passed (python -m pytest backend/tests, ~3.5 min). 7/7 mutations on the new controls are killed.

## Roadmap agreed with the owner (decision B reversed: attachments ARE wanted)
2. Clinical case per patient/episode: reason, history, findings, DIAGNOSIS WRITTEN BY THE DOCTOR (never generated), plan and
   recommendations written by the doctor, plain-language summary published to the patient, existing charts embedded.
3. Attachments (PDF + JPEG/PNG/WebP exports of radiographs/ultrasound; DICOM NOT in v1): magic-byte validation, size limit,
   image re-encoding (strips EXIF), random names outside the web root, authenticated download with nosniff + sandbox CSP,
   per-file access control, audit, explicit 'no identifying information' confirmation before a file is visible to a laboratory.
   No antivirus scanning available (documented limit).
4. Doctor <-> patient care thread, result notes + read receipts, follow-up plans and reminders, notification center.

## Owner decisions of 2026-12-15 (REPLACE earlier rules A and the 3-party appointment rule)
E. RESULTS REACH THE DOCTOR AND THE PATIENT AT THE SAME MOMENT. The laboratory's single 'transmit' action makes the result
   visible to the prescribing doctor AND the patient (the patient has a right to their own results). The doctor-release step
   (PUT /api/doctor/results/{id}/release, 'Send to patient' button, 'results to release' card) was REMOVED.
   Pseudonymization is unchanged: the laboratory never learns who the patient is; the platform resolves request -> patient
   internally. A correction still withdraws the result from BOTH until it is validated and transmitted again.
   Migration 0005 (data only) makes already-transmitted results visible to their patients.
   Clinical caution recorded for the thesis: clinical practice often prefers announcing HIV/HBV/HCV results during a
   consultation. An optional per-request 'hold for the doctor' flag was NOT implemented (owner decision: patient right of access).
F. APPOINTMENTS ARE SEPARATE: a patient books a CONSULTATION with a doctor and, separately, a LABORATORY VISIT (optionally
   linked to one of their own lab requests, only before the sample is collected). Each is between the patient and ONE
   provider and is final when the patient AND the provider confirmed the SAME date; the patient's request is the first
   proposal; any party may propose another date (it resets everybody else's confirmation). Doctors only see consultations,
   laboratories only lab visits (by pseudonymous code). Confirming a consultation still assigns the patient to the doctor.
   Statuses unchanged: pending (waiting for the provider), confirmed_by_doctor / confirmed_by_lab (provider agreed, waiting
   for the patient), finalized, cancelled. New: GET /api/patient/lab-requests (the tests ordered for me, no clinical notes).
   Migration 0006 converts legacy rows to consultations without claiming the patient agreed to a provider-proposed date
   (tested on 5 legacy shapes; downgrade is lossy: lab visits are deleted).
- UI: patient 'My appointments' has two cards (consultations / laboratory visits) with separate booking buttons, overview
  card 'Tests ordered by your doctor' with 'Book the visit', confirmation pills Patient + Doctor/Laboratory, updated status guide.
- TESTS: 257 passed (python -m pytest backend/tests, ~3.5 min). Appointment rules mutation-checked: 11 mutants killed (4 initially
  survived because legacy rows with both ids were untested; a test now covers them).
- Browser tests now select data by content, never by position (order-independence fix).
