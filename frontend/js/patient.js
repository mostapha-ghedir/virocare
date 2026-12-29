import { api } from './api.js';
import { badge, confirmDialog, dataTable, h, icon, initDashboard, mount, openDialog, renderAsync, statCard, statusBadge } from './app.js';
import { renderResultCharts } from './charts.js';
import { field, formDialog, text } from './ui_forms.js';
import { formatDate, formatDateTime, getLanguage, t } from './i18n.js';
import { appointmentsTable, statusGuide, btn, ltr, resultInline, resultList, settingsSection, testLabel, toIso } from './sections.js';

const pick = (item, base) => item[`${base}_${getLanguage()}`] || item[`${base}_fr`] || '';

// ================================================================ appointments: the doctor and the laboratory are booked SEPARATELY
const OPEN_REQUEST = ['requested', 'approved_by_lab', 'scheduled'];     // a lab visit can still be booked for these

/** preset: {kind, labId, requestId}. One appointment with ONE provider: a doctor (consultation) or a laboratory (lab visit). */
async function requestDialog(reload, preset = {}) {
  const [doctors, labs, requests] = await Promise.all([api.get('/api/patient/doctors'), api.publicGet('/api/public/labs'), api.get('/api/patient/lab-requests')]);
  const bookable = requests.filter((r) => OPEN_REQUEST.includes(r.status));
  const kindField = field({ name: 'kind', type: 'select', labelKey: 'appointments.type', required: true, value: preset.kind || 'consultation',
    options: ['consultation', 'lab_visit'].map((k) => ({ value: k, labelKey: `appointments.kind.${k}`, label: t(`appointments.kind.${k}`) })) });
  const doctorField = field({ name: 'doctor_id', type: 'select', labelKey: 'roles.doctor', required: true, options: doctors.map((d) => ({ value: d.id, label: `${d.full_name} — ${d.specialty}` })) });
  const labField = field({ name: 'lab_id', type: 'select', labelKey: 'roles.lab', required: true, value: preset.labId ? String(preset.labId) : undefined, options: labs.map((l) => ({ value: l.id, label: l.lab_name })) });
  const requestField = field({ name: 'lab_request_id', type: 'select', labelKey: 'appointments.linked_request', hintKey: 'appointments.linked_request_hint', options: [] });
  const control = (f) => f.querySelector('select, input, textarea');
  const show = (f, visible) => { f.hidden = !visible; control(f).disabled = !visible; control(f).required = visible && control(f).name !== 'lab_request_id'; };
  const fillRequests = () => {
    const sel = control(requestField);
    sel.replaceChildren(h('option', { value: '', i18n: 'appointments.no_request' }),
      ...bookable.filter((r) => String(r.lab_id) === control(labField).value).map((r) => h('option', { value: r.id }, `#${r.id} · ${testLabel(r.test_type)} · ${r.doctor_name}`)));
    if (preset.requestId) sel.value = String(preset.requestId);
  };
  const sync = () => {
    const lab = control(kindField).value === 'lab_visit';
    show(doctorField, !lab); show(labField, lab); show(requestField, lab);
    if (lab) fillRequests();
  };
  control(kindField).addEventListener('change', sync);
  control(labField).addEventListener('change', fillRequests);
  queueMicrotask(sync);
  return formDialog({
    titleKey: 'patient.new_appointment', submitKey: 'patient.send_request', successKey: 'patient.appointment_requested',
    intro: h('p', { class: 'muted', i18n: 'patient.appointment_help' }),
    fields: [kindField, doctorField, labField, requestField,
      field({ name: 'requested_date', type: 'datetime-local', labelKey: 'appointments.requested_date', required: true }),
      field({ name: 'notes', type: 'textarea', labelKey: 'common.notes', maxlength: 1000, hintKey: 'patient.notes_hint' })],
    onSubmit: (d) => {
      const kind = d.get('kind');
      const body = { kind, requested_date: toIso(d.get('requested_date')), notes: text(d.get('notes')) };
      if (kind === 'consultation') body.doctor_id = Number(d.get('doctor_id'));
      else { body.lab_id = Number(d.get('lab_id')); if (d.get('lab_request_id')) body.lab_request_id = Number(d.get('lab_request_id')); }
      return api.post('/api/patient/appointments', body);
    },
  }).then((ok) => ok && reload());
}

function appointmentsCard(kind, rows, reload) {
  const mine = rows.filter((a) => a.kind === kind);
  return h('div', { class: 'card', dataset: { kind } },
    h('div', { class: 'card-header' }, h('h2', { i18n: kind === 'lab_visit' ? 'patient.section_lab_visits' : 'patient.section_consultations' }),
      btn(kind === 'lab_visit' ? 'patient.book_lab_visit' : 'patient.book_consultation', () => requestDialog(reload, { kind }), { kind: 'primary', iconName: kind === 'lab_visit' ? 'flask-conical' : 'stethoscope' })),
    h('p', { class: 'muted', i18n: kind === 'lab_visit' ? 'patient.lab_visits_intro' : 'patient.consultations_intro' }),
    mine.length ? appointmentsTable(mine, 'patient', reload) : h('p', { class: 'muted', i18n: kind === 'lab_visit' ? 'patient.no_lab_visits' : 'patient.no_consultations' }));
}
async function appointmentsSection(container) {
  const holder = h('div');
  const load = () => renderAsync(holder, () => api.get('/api/patient/appointments'),
    (rows) => h('div', { class: 'stack' }, appointmentsCard('consultation', rows, load), appointmentsCard('lab_visit', rows, load)), { isEmpty: () => false });
  mount(container, h('div', { class: 'stack' }, h('p', { class: 'muted', i18n: 'patient.appointments_intro' }), holder, statusGuide()));
  await load();
}

// ================================================================ results (sent by the laboratory to the doctor and to the patient)
const resultDialog = (r) => openDialog({ titleKey: 'results.details', body: h('div', { class: 'stack' },
  h('p', { class: 'muted' }, `${testLabel(r.test_type)} · ${r.lab_name} · `, h('bdi', {}, formatDateTime(r.released_at))), resultList(r),
  h('p', { class: 'disclaimer', i18n: 'patient.not_a_diagnosis' })) });
const resultsTable = (rows) => dataTable({ columns: [
  { labelKey: 'common.date', render: (r) => formatDate(r.transmitted_at) },
  { labelKey: 'requests.test', render: (r) => testLabel(r.test_type) },
  { labelKey: 'roles.lab', key: 'lab_name' },
  { labelKey: 'results.values', render: (r) => resultInline(r) },
  { labelKey: 'common.actions', render: (r) => btn('common.view', () => resultDialog(r), { iconName: 'eye' }) }], rows });
async function resultsSection(container) {
  await renderAsync(container, () => api.get('/api/patient/results'), (rows) => h('div', { class: 'stack' },
    h('p', { class: 'muted', i18n: 'patient.results_intro' }), resultsTable([...rows].reverse()), h('p', { class: 'disclaimer', i18n: 'patient.not_a_diagnosis' })), { emptyKey: 'patient.no_results' });
}
async function historySection(container) {
  await renderAsync(container, () => api.get('/api/patient/results'), (rows) => {
    const charts = h('div', { class: 'grid cols-2', id: 'history-charts' });
    queueMicrotask(() => renderResultCharts(charts, rows));
    return h('div', { class: 'stack' }, h('p', { class: 'muted', i18n: 'patient.history_intro' }), h('h2', { class: 'sr-only', i18n: 'nav.history' }), charts, h('h2', { i18n: 'nav.results' }), resultsTable([...rows].reverse()),
      h('p', { class: 'disclaimer', i18n: 'patient.not_a_diagnosis' }));
  }, { emptyKey: 'patient.no_results' });
}

// ================================================================ educational resources (public content chosen by the administration)
async function resourcesSection(container) {
  await renderAsync(container, async () => ({ items: await api.publicGet('/api/public/content') }), ({ items }) => {
    const articles = items.filter((i) => !i.video_url);
    const videos = items.filter((i) => i.video_url);
    return h('div', { class: 'stack' },
      h('div', { class: 'row' }, h('a', { class: 'btn btn-secondary', href: 'index.html#qa' }, icon('message-circle-question'), h('span', { i18n: 'landing.cta_ask' }))),
      h('div', { class: 'grid cols-2' }, articles.map((a) => h('article', { class: 'card article-card' },
        h('div', { class: 'card-meta' }, h('span', { class: 'badge badge-teal' }, a.category)),
        h('h3', {}, pick(a, 'title')),
        h('details', {}, h('summary', { i18n: 'landing.read_more' }), h('p', { class: 'prewrap' }, pick(a, 'content')))))),
      videos.length ? h('h2', { i18n: 'landing.videos_title' }) : null,
      h('div', { class: 'grid cols-3' }, videos.map((v) => h('div', { class: 'card link-card' }, h('strong', {}, pick(v, 'title')),
        h('a', { class: 'btn btn-secondary btn-sm', href: v.video_url, target: '_blank', rel: 'noopener noreferrer' }, icon('external-link'), h('span', { i18n: 'landing.watch_video' })),
        h('span', { class: 'muted', i18n: 'landing.external_notice' })))));
  }, { isEmpty: (d) => d.items.length === 0, emptyKey: 'states.empty' });
}

// ================================================================ overview
// ================================================================ tests ordered by the doctor: the next step is a laboratory visit
function testsToDoCard(requests, appointments, reload) {
  const active = requests.filter((r) => !['transmitted', 'cancelled'].includes(r.status));
  const hasVisit = (r) => appointments.some((a) => a.kind === 'lab_visit' && a.lab_request_id === r.id && a.status !== 'cancelled');
  return h('div', { class: 'card', id: 'tests-to-do' }, h('div', { class: 'card-header' }, h('h2', { i18n: 'patient.tests_to_do' })),
    active.length ? dataTable({ columns: [
      { labelKey: 'requests.test', render: (r) => testLabel(r.test_type) },
      { labelKey: 'roles.lab', key: 'lab_name' }, { labelKey: 'roles.doctor', key: 'doctor_name' },
      { labelKey: 'common.status', render: (r) => statusBadge('request', r.status) },
      { labelKey: 'common.actions', render: (r) => (OPEN_REQUEST.includes(r.status) && !hasVisit(r)
        ? btn('patient.book_visit_for', () => requestDialog(reload, { kind: 'lab_visit', labId: r.lab_id, requestId: r.id }), { kind: 'primary', iconName: 'calendar-plus' })
        : (hasVisit(r) ? badge('patient.visit_booked', 'success', true) : null)) }], rows: active })
      : h('p', { class: 'muted', i18n: 'patient.no_tests' }));
}

async function overviewSection(container, ctx) {
  await renderAsync(container, async () => ({ appointments: await api.get('/api/patient/appointments'), results: await api.get('/api/patient/results'), requests: await api.get('/api/patient/lab-requests') }), ({ appointments, results, requests }) => {
    const upcoming = appointments.filter((a) => a.status === 'finalized' && new Date(a.confirmed_date) > new Date()).sort((a, b) => new Date(a.confirmed_date) - new Date(b.confirmed_date))[0];
    const open = appointments.filter((a) => !['cancelled', 'finalized'].includes(a.status));
    const latest = [...results].reverse().slice(0, 3);
    return h('div', { class: 'stack' },
      h('div', { class: 'welcome' }, h('h2', { i18n: 'patient.welcome_title', i18nParams: { name: ctx.user.username } }), h('p', { class: 'muted', i18n: 'patient.welcome_text' })),
      h('div', { class: 'grid cols-3' },
        statCard({ iconName: 'calendar-check', value: upcoming ? formatDate(upcoming.confirmed_date) : '—', labelKey: 'patient.ov_next' }),
        statCard({ iconName: 'hourglass', value: open.length, labelKey: 'patient.ov_open', tone: 'amber' }),
        statCard({ iconName: 'file-check', value: results.length, labelKey: 'patient.ov_results', tone: 'teal' })),
      h('div', { class: 'card' }, h('h2', { i18n: 'patient.ov_next' }),
        upcoming ? h('p', {}, h('strong', {}, formatDateTime(upcoming.confirmed_date)), ' · ', t(`appointments.kind.${upcoming.kind}`), ' · ', upcoming.kind === 'lab_visit' ? upcoming.lab_name : upcoming.doctor_name) : h('p', { class: 'muted', i18n: 'patient.ov_next_none' })),
      testsToDoCard(requests, appointments, () => overviewSection(container, ctx)),
      h('div', { class: 'card' }, h('div', { class: 'card-header' }, h('h2', { i18n: 'patient.ov_latest' }), h('a', { class: 'btn btn-secondary btn-sm', href: '#results', i18n: 'nav.results' })),
        latest.length ? resultsTable(latest) : h('p', { class: 'muted', i18n: 'patient.no_results' })),
      h('div', { class: 'card row between' }, h('div', {}, h('h2', { i18n: 'nav.resources' }), h('p', { class: 'muted', i18n: 'patient.ov_resources_text' })),
        h('a', { class: 'btn btn-secondary', href: '#resources' }, icon('book-open'), h('span', { i18n: 'nav.resources' }))),
      h('p', { class: 'disclaimer', i18n: 'patient.privacy_note' }));
  }, { isEmpty: () => false });
}

await initDashboard({ role: 'patient', sections: [
  { id: 'overview', icon: 'layout-dashboard', labelKey: 'nav.overview', render: overviewSection },
  { id: 'appointments', icon: 'calendar-check', labelKey: 'nav.my_appointments', render: appointmentsSection },
  { id: 'results', icon: 'file-check', labelKey: 'nav.results', render: resultsSection },
  { id: 'history', icon: 'line-chart', labelKey: 'nav.history', render: historySection },
  { id: 'resources', icon: 'book-open', labelKey: 'nav.resources', render: resourcesSection },
  { id: 'settings', icon: 'settings', labelKey: 'nav.settings', render: settingsSection },
] });
