import { api } from './api.js';
import { badge, confirmDialog, dataTable, h, icon, initDashboard, mount, openDialog, renderAsync, statCard, statusBadge } from './app.js';
import { renderResultCharts } from './charts.js';
import { field, formDialog, text } from './ui_forms.js';
import { formatDate, formatDateTime, getLanguage, t } from './i18n.js';
import { appointmentsTable, statusGuide, btn, ltr, resultInline, resultList, settingsSection, testLabel, toIso } from './sections.js';

const pick = (item, base) => item[`${base}_${getLanguage()}`] || item[`${base}_fr`] || '';

// ================================================================ appointments
async function requestDialog(reload) {
  const [doctors, labs] = await Promise.all([api.get('/api/patient/doctors'), api.publicGet('/api/public/labs')]);
  return formDialog({
    titleKey: 'patient.new_appointment', submitKey: 'patient.send_request', successKey: 'patient.appointment_requested',
    intro: h('p', { class: 'muted', i18n: 'patient.appointment_help' }),
    fields: [
      field({ name: 'doctor_id', type: 'select', labelKey: 'roles.doctor', required: true, options: doctors.map((d) => ({ value: d.id, label: `${d.full_name} — ${d.specialty}` })) }),
      field({ name: 'lab_id', type: 'select', labelKey: 'roles.lab', required: true, options: labs.map((l) => ({ value: l.id, label: l.lab_name })) }),
      field({ name: 'requested_date', type: 'datetime-local', labelKey: 'appointments.requested_date', required: true }),
      field({ name: 'notes', type: 'textarea', labelKey: 'common.notes', maxlength: 1000, hintKey: 'patient.notes_hint' }),
    ],
    onSubmit: (d) => api.post('/api/patient/appointments', { doctor_id: Number(d.get('doctor_id')), lab_id: Number(d.get('lab_id')),
      requested_date: toIso(d.get('requested_date')), notes: text(d.get('notes')) }),
  }).then((ok) => ok && reload());
}
async function appointmentsSection(container) {
  const holder = h('div');
  const load = () => renderAsync(holder, () => api.get('/api/patient/appointments'), (rows) => appointmentsTable(rows, 'patient', load), { emptyKey: 'patient.no_appointments' });
  mount(container, h('div', { class: 'stack' }, h('p', { class: 'muted', i18n: 'patient.appointments_intro' }),
    h('div', { class: 'toolbar' }, btn('patient.new_appointment', () => requestDialog(load), { kind: 'primary', iconName: 'calendar-plus', small: false })), holder, statusGuide()));
  await load();
}

// ================================================================ results (only those released by the doctor)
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
      h('div', { class: 'grid cols-2' }, articles.map((a) => h('article', { class: 'card stack' },
        h('span', { class: 'badge badge-teal' }, a.category), h('h2', {}, pick(a, 'title')),
        h('details', {}, h('summary', { i18n: 'landing.read_more' }), h('p', { class: 'prewrap' }, pick(a, 'content')))))),
      videos.length ? h('h2', { i18n: 'landing.videos_title' }) : null,
      h('div', { class: 'grid cols-3' }, videos.map((v) => h('div', { class: 'card link-card' }, h('strong', {}, pick(v, 'title')),
        h('a', { class: 'btn btn-secondary btn-sm', href: v.video_url, target: '_blank', rel: 'noopener noreferrer' }, icon('external-link'), h('span', { i18n: 'landing.watch_video' })),
        h('span', { class: 'muted', i18n: 'landing.external_notice' })))));
  }, { isEmpty: (d) => d.items.length === 0, emptyKey: 'states.empty' });
}

// ================================================================ overview
async function overviewSection(container, ctx) {
  await renderAsync(container, async () => ({ appointments: await api.get('/api/patient/appointments'), results: await api.get('/api/patient/results') }), ({ appointments, results }) => {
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
        upcoming ? h('p', {}, h('strong', {}, formatDateTime(upcoming.confirmed_date)), ' · ', upcoming.doctor_name, ' · ', upcoming.lab_name) : h('p', { class: 'muted', i18n: 'patient.ov_next_none' })),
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
