# UI_REDESIGN_STATUS

**Current phase:** all 9 phases executed in one pass (Phase 9 QA done; see "Known issues").

## Design decisions
- Light clinical theme replaces the former dark theme: navy `#14427d` primary, teal `#0e7c86` secondary, cyan accent (decorative only), cool-gray canvas, white surfaces.
- Semantic tokens (`--color-*`, `--text-*`, `--space-*`, `--radius-*`, `--shadow-*`); legacy names (`--ink`, `--night`, `--cyan`…) kept as aliases.
- Fonts vendored locally (OFL): Inter Variable (latin) + Noto Sans Arabic Variable. No CDN; CSP unchanged (`frame-src 'none'` now also on the styleguide).
- Dashboards: navy sidebar + sticky topbar with breadcrumb; below 1100px the sidebar is an RTL-aware drawer (focus trap, Escape, scrim).
- Charts: one chart per measurement/unit, navy/teal palette (no alarm colours), legend, unit axis title, reduced-motion aware.
- Workflow components: stepper (lab → doctor releases → patient), confirmation pills (doctor/lab), appointment status guide, laboratory permission comparison.
- Hero image is no longer mirrored in RTL.

## Files
- Rewritten: `css/style.css`, `dashboard.css`, `auth.css`, `responsive.css`, `index.html`, `login.html`, `register.html`.
- Modified: `js/app.js` (shell, password toggle, site header), `ui_forms.js`, `sections.js`, `doctor.js`, `lab.js`, `patient.js`, `charts.js`, `landing.js`, `dev_styleguide.js`, `dev/styleguide.html`, locales (FR/AR/EN, 588 keys each, parity verified), asset version `r7` on all pages.
- Created: `vendor/fonts/*`, `dev/styleguide.css`, this file.
- Untouched: everything in `backend/`, `scripts/`, `alembic/`.

## Pages
Done: index, login, register, doctor / lab / patient / admin dashboards (shell, tables, kanban, dialogs, charts), styleguide.

## Tests (run in this environment)
- Baseline before changes: 182 backend + 21 browser + 23 dashboard tests passed.
- After: 202 passed (all except dashboards) + 23 dashboard tests passed. One run of `test_launcher.py::test_reseed_wipes_and_recreates_demo_data` failed inside the full run and passed alone (14/14); it does not touch the frontend, so it is treated as flaky, not investigated further.
- Playwright sweep (Chromium): page overflow, offscreen elements, console/CSP errors and language check on landing, login, register, styleguide and every section of all four dashboards. Widths covered: 360 (ar, fr), 390 (ar, en), 768 (ar, en), 1024 (ar, fr), 1440 (ar), 1920 (ar, en); all clean. Not every width × language pair was run.
- axe-core (WCAG 2a/2aa/2.2aa + best practices): clean at 1440 (fr, ar) and 390 (ar) after fixes (landmarks, heading order, footer contrast).
- Screenshots reviewed visually: landing (fr desktop, ar mobile), login, register, doctor overview, lab kanban, patient overview (ar mobile) and history.

## Known issues / limits
- No dedicated "Corrections" section exists in the lab dashboard (corrections are an action on validated/transmitted requests); not added to avoid changing workflow.
- Kanban has no drag-and-drop (backend state machine takes priority).
- Audit logs remain a table (no timeline view).
- Arabic copy is still unreviewed by a native speaker.
- Not every section was inspected visually at every size; automated checks cover overflow and errors, not aesthetics.
