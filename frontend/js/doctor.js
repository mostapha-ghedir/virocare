import { api } from './api.js';
import { badge, confirmDialog, dataTable, h, icon, initDashboard, mount, openDialog, renderAsync, statCard, statusBadge, toast } from './app.js';
import { renderResultCharts } from './charts.js';
import { openThread, threadButton } from './thread.js';
import { field, formDialog, runAction, text } from './ui_forms.js';
import { formatDate, formatDateTime, getLanguage, t } from './i18n.js';
import { act, appointmentFlow, appointmentsTable, btn, ltr, person, resultInline, resultList, settingsSection, testLabel, workflowSteps } from './sections.js';

const POST_CATEGORIES = ['news', 'study', 'guideline', 'discussion'];
const catOptions = (prefix) => POST_CATEGORIES.map((c) => ({ value: c, labelKey: `${prefix}.${c}`, label: t(`${prefix}.${c}`) }));
const TESTS = ['hiv_viral_load', 'cd4', 'hbv_dna', 'hcv_rna', 'full_panel'];
const dirOf = (lang) => (lang === 'ar' ? 'rtl' : 'ltr');

// ================================================================ doctors' space (landing section)
function postDialog(post, reload) {
  return formDialog({
    titleKey: post ? 'space.edit_post' : 'space.new_post', successKey: 'space.saved', submitKey: 'common.save',
    intro: h('p', { class: 'disclaimer', i18n: 'space.privacy_notice' }),
    fields: [
      field({ name: 'title', labelKey: 'space.title', required: true, minlength: 3, maxlength: 200, value: post?.title }),
      field({ name: 'category', type: 'select', labelKey: 'space.category', required: true, options: catOptions('space.cat'), value: post?.category || 'news' }),
      field({ name: 'content', type: 'textarea', rows: 7, labelKey: 'space.content', required: true, minlength: 10, maxlength: 10000, value: post?.content }),
      field({ name: 'source_url', type: 'url', labelKey: 'space.source_url', hintKey: 'space.source_hint', value: post?.source_url || '' }),
    ],
    onSubmit: (d) => {
      const body = { title: d.get('title'), category: d.get('category'), content: d.get('content'), source_url: text(d.get('source_url')) };
      return post ? api.put(`/api/doctor-space/posts/${post.id}`, body) : api.post('/api/doctor-space/posts', body);
    },
  }).then((ok) => ok && reload());
}

async function spaceSection(container) {
  let category = '';
  const list = h('div', { class: 'cards-list' });
  const filter = h('select', { id: 'space-filter', 'aria-label': t('space.category') }, h('option', { value: '', i18n: 'space.all' }),
    catOptions('space.cat').map((o) => h('option', { value: o.value, i18n: o.labelKey })));
  const load = () => renderAsync(list, () => api.get('/api/doctor-space/posts', { category }), (posts) => h('div', { class: 'cards-list' }, posts.map((p) =>
    h('article', { class: 'card post-card', dataset: { post: p.id } },
      h('div', { class: 'post-head' },
        h('span', { class: 'avatar', 'aria-hidden': 'true' }, String(p.author_name || t('roles.admin')).replace(/^(Dr\.?|د\.)\s*/i, '').slice(0, 1)),
        h('div', { class: 'post-author' }, h('strong', {}, p.author_name || t('roles.admin')), h('span', { class: 'post-meta' }, h('bdi', {}, formatDate(p.created_at)))),
        h('span', { class: 'badge badge-teal', i18n: `space.cat.${p.category}` })),
      h('h2', {}, p.title), h('p', { class: 'prewrap' }, p.content),
      p.source_url ? h('p', {}, icon('external-link'), ' ', h('a', { href: p.source_url, target: '_blank', rel: 'noopener noreferrer' }, h('span', { class: 'ltr' }, new URL(p.source_url).hostname))) : null,
      p.is_mine ? h('div', { class: 'actions' }, btn('common.edit', () => postDialog(p, load), { iconName: 'pencil' }),
        btn('common.delete', async (e) => {
          const button = e.currentTarget;
          if (await confirmDialog({ messageKey: 'space.delete_confirm', confirmKey: 'common.delete', danger: true })
            && await runAction(button, () => api.del(`/api/doctor-space/posts/${p.id}`), 'space.deleted')) load();
        }, { kind: 'ghost', iconName: 'trash-2' })) : null))), { emptyKey: 'space.empty' });
  filter.addEventListener('change', () => { category = filter.value; load(); });
  mount(container, h('div', { class: 'stack' },
    h('p', { class: 'muted', i18n: 'space.intro' }),
    h('div', { class: 'toolbar' }, h('div', { class: 'field' }, h('label', { for: 'space-filter', i18n: 'space.category' }), filter),
      btn('space.new_post', () => postDialog(null, load), { kind: 'primary', iconName: 'plus', small: false })),
    list));
  await load();
}

// ================================================================ visitors' questions
function answerDialog(q, reload) {
  return formDialog({
    titleKey: 'questions.answer_title', successKey: 'questions.answered_ok', submitKey: 'questions.publish_answer',
    intro: h('div', { class: 'stack' }, h('blockquote', { class: 'prewrap', lang: q.language, dir: dirOf(q.language) }, q.text),
      h('p', { class: 'disclaimer', i18n: 'questions.answer_notice' })),
    fields: [field({ name: 'answer', type: 'textarea', rows: 7, labelKey: 'qa.answer', required: true, minlength: 20, maxlength: 5000 })],
    onSubmit: (d) => api.post(`/api/doctor-space/questions/${q.id}/answer`, { answer: d.get('answer') }),
  }).then((ok) => ok && reload());
}
async function questionsSection(container) {
  let status = 'pending';
  const list = h('div');
  const filter = h('select', { id: 'q-status' }, ['pending', 'answered', 'rejected', ''].map((s) => h('option', { value: s, i18n: s ? `questions.status.${s}` : 'questions.status.all' })));
  const load = () => renderAsync(list, () => api.get('/api/doctor-space/questions', { status }), (rows) => h('div', { class: 'cards-list' }, rows.map((q) =>
    h('article', { class: 'card', dataset: { question: q.id } },
      h('div', { class: 'row between' }, h('div', { class: 'badge-row' }, h('span', { class: 'badge badge-teal', i18n: `qa.cat_${q.category}` }), h('span', { class: 'badge' }, q.language.toUpperCase()),
        h('span', { class: 'badge', i18n: `questions.status.${q.status}` })), h('span', { class: 'post-meta' }, formatDateTime(q.created_at))),
      h('p', { class: 'prewrap', lang: q.language, dir: dirOf(q.language) }, q.text),
      q.answer ? h('div', {}, h('strong', { i18n: 'qa.answer' }), h('p', { class: 'prewrap', lang: q.language, dir: dirOf(q.language) }, q.answer),
        h('p', { class: 'post-meta' }, q.answered_by_name || '')) : null,
      q.status === 'pending' ? h('div', { class: 'actions' }, btn('questions.answer', () => answerDialog(q, load), { kind: 'primary', iconName: 'message-square-reply' }),
        btn('questions.reject', async (e) => {
          const button = e.currentTarget;
          if (await confirmDialog({ messageKey: 'questions.reject_confirm', confirmKey: 'questions.reject', danger: true })
            && await runAction(button, () => api.put(`/api/doctor-space/questions/${q.id}/reject`), 'questions.rejected_ok')) load();
        }, { kind: 'ghost', iconName: 'ban' })) : null))), { emptyKey: 'questions.empty' });
  filter.addEventListener('change', () => { status = filter.value; load(); });
  mount(container, h('div', { class: 'stack' }, h('p', { class: 'muted', i18n: 'questions.intro' }),
    h('div', { class: 'toolbar' }, h('div', { class: 'field' }, h('label', { for: 'q-status', i18n: 'common.status' }), filter)), list));
  await load();
}

// ================================================================ requests
async function requestDialog(preselectedPatientId, reload) {
  const [patients, labs] = await Promise.all([api.get('/api/doctor/patients'), api.publicGet('/api/public/labs')]);
  if (!patients.length || !labs.length) { toast(t(patients.length ? 'requests.no_labs' : 'requests.no_patients'), 'warning'); return; }
  return formDialog({
    titleKey: 'requests.new', successKey: 'requests.created_ok', submitKey: 'requests.send',
    intro: h('p', { class: 'disclaimer', i18n: 'requests.notes_warning' }),
    fields: [
      field({ name: 'patient_id', type: 'select', labelKey: 'nav.patients', required: true, options: patients.map((p) => ({ value: p.id, label: `${p.full_name} (${p.patient_code})` })), value: preselectedPatientId ? String(preselectedPatientId) : undefined }),
      field({ name: 'lab_id', type: 'select', labelKey: 'roles.lab', required: true, options: labs.map((l) => ({ value: l.id, label: l.lab_name })) }),
      field({ name: 'test_type', type: 'select', labelKey: 'requests.test', required: true, options: TESTS.map((x) => ({ value: x, labelKey: `test_types.${x}`, label: testLabel(x) })) }),
      field({ name: 'clinical_notes', type: 'textarea', labelKey: 'requests.notes', maxlength: 2000 }),
    ],
    onSubmit: (d) => api.post('/api/doctor/requests', { patient_id: Number(d.get('patient_id')), lab_id: Number(d.get('lab_id')), test_type: d.get('test_type'), clinical_notes: text(d.get('clinical_notes')) }),
  }).then((ok) => ok && reload && reload());
}
const requestsTable = (rows, reload) => dataTable({
  columns: [
    { labelKey: 'nav.patients', render: (r) => person(r.patient_name, r.patient_code) },
    { labelKey: 'roles.lab', key: 'lab_name' },
    { labelKey: 'requests.test', render: (r) => testLabel(r.test_type) },
    { labelKey: 'common.status', render: (r) => statusBadge('request', r.status) },
    { labelKey: 'common.date', render: (r) => formatDate(r.requested_at) },
    { labelKey: 'common.actions', render: (r) => h('div', { class: 'actions' }, threadButton(r, 'doctor', reload),
      ['requested', 'approved_by_lab'].includes(r.status)
        ? btn('requests.cancel', async (e) => {
          const button = e.currentTarget;
          if (await confirmDialog({ messageKey: 'requests.cancel_confirm', confirmKey: 'requests.cancel', danger: true })
            && await runAction(button, () => api.put(`/api/doctor/requests/${r.id}/cancel`), 'requests.cancelled_ok')) reload();
        }, { kind: 'ghost', iconName: 'x' }) : null) },
  ], rows });
async function requestsSection(container) {
  const holder = h('div');
  const load = () => renderAsync(holder, () => api.get('/api/doctor/requests'), (rows) => requestsTable(rows, load), { emptyKey: 'requests.empty' });
  mount(container, h('div', { class: 'stack' }, h('div', { class: 'toolbar' }, btn('requests.new', () => requestDialog(null, load), { kind: 'primary', iconName: 'plus', small: false })), holder));
  await load();
}

// ================================================================ results (lab -> doctor -> patient)
const resultDialog = (r) => openDialog({ titleKey: 'results.details', wide: false, body: h('div', {}, h('p', { class: 'muted' }, `${r.test_type ? testLabel(r.test_type) : ''} · ${r.lab_name} · `, h('bdi', {}, formatDateTime(r.transmitted_at))), resultList(r)) });
const resultsTable = (rows) => dataTable({
  columns: [
    { labelKey: 'nav.patients', render: (r) => ltr(r.patient_code) },
    { labelKey: 'requests.test', render: (r) => testLabel(r.test_type) },
    { labelKey: 'roles.lab', key: 'lab_name' },
    { labelKey: 'results.received', render: (r) => formatDate(r.transmitted_at) },
    { labelKey: 'results.values', render: (r) => resultInline(r) },
    { labelKey: 'common.status', render: () => badge('results.visible_to_patient', 'success', true) },
    { labelKey: 'common.actions', render: (r) => btn('common.view', () => resultDialog(r), { iconName: 'eye' }) },
  ], rows });
async function resultsSection(container) {
  const holder = h('div');
  const load = () => renderAsync(holder, () => api.get('/api/doctor/results'), (rows) => resultsTable([...rows].reverse()), { emptyKey: 'results.empty_doctor' });
  mount(container, h('div', { class: 'stack' }, h('p', { class: 'muted', i18n: 'results.doctor_intro' }),
    workflowSteps([{ titleKey: 'results.flow_1', textKey: 'results.flow_1_text', state: 'done' }, { titleKey: 'results.flow_2', textKey: 'results.flow_2_text', state: 'current' }, { titleKey: 'results.flow_3', textKey: 'results.flow_3_text' }]),
    holder));
  await load();
}

// ================================================================ patients (+ records, charts)
function recordDialog(patientId, record, reload) {
  return formDialog({
    titleKey: record ? 'records.edit' : 'records.new', successKey: 'records.saved',
    intro: h('p', { class: 'disclaimer', i18n: 'records.notice' }),
    fields: [field({ name: 'diagnosis', type: 'textarea', rows: 3, labelKey: 'records.diagnosis', required: true, maxlength: 5000, value: record?.diagnosis }),
      field({ name: 'notes', type: 'textarea', rows: 4, labelKey: 'common.notes', maxlength: 10000, value: record?.notes || '' })],
    onSubmit: (d) => (record ? api.put(`/api/doctor/medical-records/${record.id}`, { diagnosis: d.get('diagnosis'), notes: text(d.get('notes')) })
      : api.post('/api/doctor/medical-records', { patient_id: patientId, diagnosis: d.get('diagnosis'), notes: text(d.get('notes')) })),
  }).then((ok) => ok && reload());
}
async function patientDialog(patientId, onChange) {
  const body = h('div', { class: 'stack' });
  const { dialog, close } = openDialog({ title: '…', body, wide: true });
  const load = async () => {
    await renderAsync(body, async () => {
      const [detail, results] = await Promise.all([api.get(`/api/doctor/patients/${patientId}`), api.get(`/api/doctor/patients/${patientId}/results`)]);
      return { detail, results };
    }, ({ detail, results }) => {
      const { profile, records } = detail;
      dialog.querySelector('#dialog-title').textContent = `${profile.full_name} (${profile.patient_code})`;
      const charts = h('div', { class: 'grid cols-2', id: 'patient-charts' });
      queueMicrotask(() => { if (!renderResultCharts(charts, results)) mount(charts, h('p', { class: 'muted', i18n: 'results.no_data' })); });
      return h('div', { class: 'stack' },
        h('dl', { class: 'kv' }, h('dt', { i18n: 'auth.birth_year' }), h('dd', {}, profile.birth_year ?? '—'), h('dt', { i18n: 'auth.gender' }), h('dd', {}, profile.gender ? h('span', { i18n: `auth.gender_${profile.gender}` }) : '—'),
          h('dt', { i18n: 'common.phone' }), h('dd', {}, profile.phone ? ltr(profile.phone) : '—')),
        h('div', { class: 'actions' }, btn('requests.new', async () => { close(); await requestDialog(patientId, onChange); }, { kind: 'primary', iconName: 'flask-conical' }),
          btn('records.new', () => recordDialog(patientId, null, load), { iconName: 'file-plus' }),
          btn('patients.revoke', async (e) => {
            const button = e.currentTarget;
            if (await confirmDialog({ messageKey: 'patients.revoke_confirm', confirmKey: 'patients.revoke', danger: true })
              && await runAction(button, () => api.put(`/api/doctor/patients/${patientId}/revoke`), 'patients.revoked_ok')) { close(); onChange(); }
          }, { kind: 'ghost', iconName: 'user-minus' })),
        h('h3', { i18n: 'nav.records' }),
        records.length ? h('div', { class: 'cards-list' }, records.map((r) => h('div', { class: 'card' },
          h('strong', {}, r.diagnosis), r.notes ? h('p', { class: 'prewrap' }, r.notes) : null,
          h('div', { class: 'row between' }, h('span', { class: 'post-meta' }, formatDate(r.updated_at)), btn('common.edit', () => recordDialog(patientId, r, load), { kind: 'ghost', iconName: 'pencil' })))))
          : h('p', { class: 'muted', i18n: 'records.empty' }),
        h('h3', { i18n: 'nav.history' }), charts);
    }, { isEmpty: () => false });
  };
  await load();
}
async function patientsSection(container) {
  const holder = h('div');
  let q = '';
  const load = () => renderAsync(holder, () => api.get('/api/doctor/patients', { q }), (rows) => dataTable({
    columns: [
      { labelKey: 'common.code', render: (p) => ltr(p.patient_code) },
      { labelKey: 'common.name', key: 'full_name' },
      { labelKey: 'auth.birth_year', render: (p) => p.birth_year ?? '—' },
      { labelKey: 'auth.gender', render: (p) => (p.gender ? h('span', { i18n: `auth.gender_${p.gender}` }) : '—') },
      { labelKey: 'common.actions', render: (p) => btn('common.details', () => patientDialog(p.id, load), { iconName: 'user-round-search' }) },
    ], rows }), { emptyKey: 'patients.empty' });
  const search = h('input', { id: 'patient-search', type: 'search', i18nPlaceholder: 'patients.search', autocomplete: 'off' });
  let timer;
  search.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => { q = search.value.trim(); load(); }, 250); });
  mount(container, h('div', { class: 'stack' }, h('div', { class: 'toolbar' }, h('div', { class: 'field' }, h('label', { for: 'patient-search', i18n: 'common.search' }), search)), holder));
  await load();
}

// ================================================================ medical records (by patient)
async function recordsSection(container) {
  const patients = await api.get('/api/doctor/patients');
  const holder = h('div');
  const select = h('select', { id: 'record-patient' }, patients.map((p) => h('option', { value: p.id }, `${p.full_name} (${p.patient_code})`)));
  const load = () => renderAsync(holder, async () => (await api.get(`/api/doctor/patients/${select.value}`)).records, (records) => h('div', { class: 'cards-list' }, records.map((r) =>
    h('div', { class: 'card' }, h('strong', {}, r.diagnosis), r.notes ? h('p', { class: 'prewrap' }, r.notes) : null,
      h('div', { class: 'row between' }, h('span', { class: 'post-meta' }, formatDate(r.updated_at)), btn('common.edit', () => recordDialog(Number(select.value), r, load), { kind: 'ghost', iconName: 'pencil' }))))), { emptyKey: 'records.empty' });
  if (!patients.length) { mount(container, h('p', { class: 'muted', i18n: 'patients.empty' })); return; }
  select.addEventListener('change', load);
  mount(container, h('div', { class: 'stack' }, h('div', { class: 'toolbar' }, h('div', { class: 'field' }, h('label', { for: 'record-patient', i18n: 'nav.patients' }), select),
    btn('records.new', () => recordDialog(Number(select.value), null, load), { kind: 'primary', iconName: 'file-plus', small: false })), holder));
  await load();
}

// ================================================================ appointments / overview / settings
async function appointmentsSection(container) {
  const holder = h('div');
  const load = () => renderAsync(holder, () => api.get('/api/doctor/appointments'), (rows) => appointmentsTable(rows, 'doctor', load), { emptyKey: 'appointments.empty' });
  mount(container, h('div', { class: 'stack' }, h('p', { class: 'muted', i18n: 'appointments.doctor_intro' }), appointmentFlow(), holder));
  await load();
}
async function overviewSection(container) {
  await renderAsync(container, async () => {
    const [patients, requests, results, appointments, questions] = await Promise.all([api.get('/api/doctor/patients'), api.get('/api/doctor/requests'),
      api.get('/api/doctor/results'), api.get('/api/doctor/appointments'), api.get('/api/doctor-space/questions', { status: 'pending' })]);
    return { patients, requests, results, appointments, questions };
  }, ({ patients, requests, results, appointments, questions }) => {
    const recent = results.filter((r) => Date.now() - new Date(r.transmitted_at) < 14 * 86400000);
    const open = requests.filter((r) => !['transmitted', 'cancelled'].includes(r.status));
    const reload = () => overviewSection(container);
    return h('div', { class: 'stack' },
      h('div', { class: 'grid cols-4' },
        statCard({ iconName: 'users', value: patients.length, labelKey: 'nav.patients' }),
        statCard({ iconName: 'flask-conical', value: open.length, labelKey: 'overview.open_requests', tone: 'teal' }),
        statCard({ iconName: 'file-check', value: recent.length, labelKey: 'overview.new_results', tone: 'amber' }),
        statCard({ iconName: 'message-circle-question', value: questions.length, labelKey: 'overview.pending_questions' }),
        statCard({ iconName: 'messages-square', value: requests.filter((r) => r.awaiting === 'doctor' || r.unread_messages > 0).length, labelKey: 'overview.conversations', tone: 'amber' })),
      h('div', { class: 'card' }, h('div', { class: 'card-header' }, h('h2', { i18n: 'overview.latest_results' })),
        results.length ? resultsTable([...results].reverse().slice(0, 5)) : h('p', { class: 'muted', i18n: 'results.empty_doctor' })),
      h('div', { class: 'card' }, h('div', { class: 'card-header' }, h('h2', { i18n: 'overview.recent_requests' })),
        requests.length ? requestsTable(requests.slice(0, 5), reload) : h('p', { class: 'muted', i18n: 'requests.empty' })),
      h('div', { class: 'card' }, h('div', { class: 'card-header' }, h('h2', { i18n: 'nav.appointments' })),
        appointments.length ? appointmentsTable(appointments.slice(0, 5), 'doctor', reload) : h('p', { class: 'muted', i18n: 'appointments.empty' })));
  }, { isEmpty: () => false });
}

// A notification about a conversation opens it directly (see the bell in app.js)
document.addEventListener('virocare:open-thread', (e) => openThread(e.detail.requestId, 'doctor', () => document.querySelector('.nav a[aria-current="page"]')?.click()));

await initDashboard({ role: 'doctor', sections: [
  { id: 'space', icon: 'newspaper', labelKey: 'nav.doctor_space', render: spaceSection },
  { id: 'overview', icon: 'layout-dashboard', labelKey: 'nav.overview', render: overviewSection },
  { id: 'questions', icon: 'message-circle-question', labelKey: 'nav.qa_queue', render: questionsSection },
  { id: 'patients', icon: 'users', labelKey: 'nav.patients', render: patientsSection },
  { id: 'requests', icon: 'flask-conical', labelKey: 'nav.requests', render: requestsSection },
  { id: 'results', icon: 'file-check', labelKey: 'nav.lab_results', render: resultsSection },
  { id: 'appointments', icon: 'calendar-check', labelKey: 'nav.appointments', render: appointmentsSection },
  { id: 'records', icon: 'folder-heart', labelKey: 'nav.records', render: recordsSection },
  { id: 'settings', icon: 'settings', labelKey: 'nav.settings', render: settingsSection },
] });
