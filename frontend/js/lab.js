import { api } from './api.js';
import { badge, confirmDialog, dataTable, h, icon, initDashboard, mount, openDialog, renderAsync, statCard, statusBadge } from './app.js';
import { field, formDialog, num, runAction, text } from './ui_forms.js';
import { openThread, threadButton } from './thread.js';
import { formatDate, formatDateTime, t } from './i18n.js';
import { act, appointmentFlow, appointmentsTable, btn, ltr, resultInline, resultList, settingsSection, testLabel, toIso } from './sections.js';

const COLUMNS = ['requested', 'approved_by_lab', 'scheduled', 'sample_collected', 'in_progress', 'validated', 'transmitted'];
const isMain = (ctx) => !ctx.user.parent_id;           // technicians are sub-accounts of the main laboratory account
const setStatus = (r, status, extra = {}) => api.put(`/api/lab/requests/${r.id}/status`, { status, ...extra });

// ---- which measurements each test type may contain (mirrors the backend rule) ----
const GROUPS = {
  hiv: { value: 'viral_load_hiv', flag: 'hiv_below_detection', labelKey: 'metrics.viral_load_hiv', unitKey: 'units.copies_ml', step: 'any' },
  cd4: { value: 'cd4_count', flag: null, labelKey: 'metrics.cd4_count', unitKey: 'units.cells_mm3', step: '1' },
  hbv: { value: 'hbv_dna', flag: 'hbv_below_detection', labelKey: 'metrics.hbv_dna', unitKey: 'units.iu_ml', step: 'any' },
  hcv: { value: 'hcv_rna', flag: 'hcv_below_detection', labelKey: 'metrics.hcv_rna', unitKey: 'units.iu_ml', step: 'any' },
};
const TEST_GROUPS = { hiv_viral_load: ['hiv'], cd4: ['cd4'], hbv_dna: ['hbv'], hcv_rna: ['hcv'], full_panel: ['hiv', 'cd4', 'hbv', 'hcv'] };

function resultDialog(r, mode, reload) {
  const groups = TEST_GROUPS[r.test_type].map((g) => GROUPS[g]);
  const existing = r.result || {};
  const fields = groups.flatMap((g) => [
    field({ name: g.value, type: 'number', min: 0, step: g.step, labelKey: g.labelKey, value: existing[g.value] ?? '' }),
    g.flag ? field({ name: g.flag, type: 'checkbox', labelKey: 'metrics.below_detection', value: existing[g.flag] }) : null,
  ]);
  if (mode === 'correct') fields.push(field({ name: 'reason', type: 'textarea', labelKey: 'lab.correction_reason', required: true, minlength: 5, maxlength: 1000 }));
  fields.push(field({ name: 'confirm', type: 'checkbox', labelKey: 'lab.confirm_values', required: true }));
  return formDialog({
    titleKey: mode === 'correct' ? 'lab.correct' : 'lab.enter_results', submitKey: 'common.save', successKey: mode === 'correct' ? 'lab.corrected_ok' : 'lab.results_saved',
    intro: h('div', { class: 'stack' }, h('p', {}, h('strong', {}, `#${r.id} `), ltr(r.patient_code), ' · ', testLabel(r.test_type)),
      mode === 'correct' ? h('p', { class: 'disclaimer', i18n: 'lab.correction_notice' }) : null),
    fields,
    onSubmit: (d) => {
      const body = {};
      for (const g of groups) {
        const below = g.flag && d.get(g.flag) === 'true';
        body[g.value] = below ? null : num(d.get(g.value));
        if (g.flag) body[g.flag] = Boolean(below);
      }
      if (mode === 'correct') { body.reason = d.get('reason'); return api.put(`/api/lab/results/${r.result.id}/correct`, body); }
      return api.post(`/api/lab/requests/${r.id}/results`, body);
    },
  }).then((ok) => ok && reload());
}
function scheduleDialog(r, reload) {
  return formDialog({
    titleKey: 'lab.schedule_title', submitKey: 'lab.schedule', successKey: 'lab.status_updated',
    fields: [field({ name: 'when', type: 'datetime-local', labelKey: 'lab.scheduled_at', required: true })],
    onSubmit: (d) => setStatus(r, 'scheduled', { scheduled_at: toIso(d.get('when')) }),
  }).then((ok) => ok && reload());
}
function detailsDialog(r) {
  const state = !r.result ? null : r.result.transmitted_at ? 'transmitted' : r.result.validated_at ? 'validated' : 'draft';
  return openDialog({ titleKey: 'lab.details', body: h('div', { class: 'stack' },
    h('dl', { class: 'kv' },
      h('dt', { i18n: 'common.code' }), h('dd', {}, ltr(r.patient_code)),
      h('dt', { i18n: 'requests.test' }), h('dd', {}, testLabel(r.test_type)),
      h('dt', { i18n: 'common.status' }), h('dd', {}, statusBadge('request', r.status)),
      h('dt', { i18n: 'lab.requested_at' }), h('dd', {}, formatDateTime(r.requested_at)),
      h('dt', { i18n: 'lab.scheduled_at' }), h('dd', {}, r.scheduled_at ? formatDateTime(r.scheduled_at) : '—')),
    h('h3', { i18n: 'lab.clinical_notes' }), r.clinical_notes ? h('p', { class: 'prewrap' }, r.clinical_notes) : h('p', { class: 'muted' }, '—'),
    h('p', { class: 'muted', i18n: 'lab.notes_notice' }),
    h('h3', { i18n: 'nav.results' }),
    r.result ? h('div', {}, badge(`lab.state.${state}`, state === 'draft' ? 'warning' : 'success', true), resultList(r.result),
      r.revision_count ? h('p', { class: 'muted', i18n: 'lab.revisions', i18nParams: { count: r.revision_count } }) : null)
      : h('p', { class: 'muted', i18n: 'lab.no_result' })) });
}

/** Buttons offered on a request, depending on its status and on who is signed in. */
function requestActions(r, ctx, reload) {
  const main = isMain(ctx);
  const out = [];
  const step = (key, status, iconName, kind = 'primary') => btn(key, act(() => setStatus(r, status), 'lab.status_updated', reload), { kind, iconName });
  if (r.status === 'requested') out.push(step('lab.approve', 'approved_by_lab', 'check'));
  if (r.status === 'approved_by_lab') out.push(btn('lab.schedule', () => scheduleDialog(r, reload), { kind: 'primary', iconName: 'calendar-plus' }));
  if (r.status === 'scheduled') {
    out.push(step('lab.collected', 'sample_collected', 'test-tube'));
    out.push(btn('lab.reschedule', () => scheduleDialog(r, reload), { kind: 'ghost', iconName: 'calendar-clock' }));
  }
  if (r.status === 'sample_collected') out.push(step('lab.start_analysis', 'in_progress', 'play'));
  if (r.status === 'in_progress') {
    out.push(btn(r.result ? 'lab.edit_results' : 'lab.enter_results', () => resultDialog(r, 'enter', reload), { kind: 'primary', iconName: 'clipboard-pen' }));
    if (main && r.result) out.push(btn('lab.validate', async (e) => {
      const button = e.currentTarget;
      if (await confirmDialog({ messageKey: 'lab.validate_confirm', confirmKey: 'lab.validate' })
        && await runAction(button, () => api.put(`/api/lab/results/${r.result.id}/validate`), 'lab.validated_ok')) reload();
    }, { kind: 'teal', iconName: 'badge-check' }));
  }
  if (main && r.status === 'validated') out.push(btn('lab.transmit', async (e) => {
    const button = e.currentTarget;
    if (await confirmDialog({ messageKey: 'lab.transmit_confirm', confirmKey: 'lab.transmit' })
      && await runAction(button, () => api.put(`/api/lab/results/${r.result.id}/transmit`), 'lab.transmitted_ok')) reload();
  }, { kind: 'teal', iconName: 'send' }));
  if (main && ['validated', 'transmitted'].includes(r.status) && r.result) out.push(btn('lab.correct', () => resultDialog(r, 'correct', reload), { kind: 'ghost', iconName: 'pencil' }));
  if (main && ['requested', 'approved_by_lab', 'scheduled', 'sample_collected', 'in_progress'].includes(r.status)) {
    out.push(btn('requests.cancel', async (e) => {
      const button = e.currentTarget;
      if (await confirmDialog({ messageKey: 'requests.cancel_confirm', confirmKey: 'requests.cancel', danger: true })
        && await runAction(button, () => setStatus(r, 'cancelled'), 'requests.cancelled_ok')) reload();
    }, { kind: 'ghost', iconName: 'x' }));
  }
  out.push(threadButton(r, 'lab', reload));
  out.push(btn('common.details', () => detailsDialog(r), { kind: 'ghost', iconName: 'eye' }));
  return h('div', { class: 'actions' }, out);
}

// ================================================================ Kanban
function kanban(rows, ctx, reload) {
  const by = (s) => rows.filter((r) => r.status === s);
  const card = (r) => h('div', { class: 'kanban-card stack', dataset: { request: r.id } },
    h('div', { class: 'card-code' }, h('span', { class: 'patient-code ltr' }, r.patient_code), h('span', { class: 'request-id' }, `#${r.id}`)),
    h('div', { class: 'test-name' }, testLabel(r.test_type)),
    h('div', { class: 'post-meta' }, r.scheduled_at ? `${t('lab.scheduled_at')}: ${formatDateTime(r.scheduled_at)}` : formatDate(r.requested_at)),
    r.result ? badge(`lab.state.${r.result.transmitted_at ? 'transmitted' : r.result.validated_at ? 'validated' : 'draft'}`, r.result.validated_at ? 'success' : 'warning', true) : null,
    r.awaiting ? badge(r.awaiting === 'lab' ? 'thread.your_turn' : 'thread.their_turn', r.awaiting === 'lab' ? 'warning' : 'info', true) : null,
    requestActions(r, ctx, reload));
  const cancelled = by('cancelled');
  return h('div', { class: 'stack' },
    h('div', { class: 'kanban', id: 'kanban' }, COLUMNS.map((s) => h('section', { class: 'kanban-col', dataset: { column: s }, 'aria-label': t(`status.request.${s}`) },
      h('h2', {}, h('span', { i18n: `status.request.${s}` }), h('span', { class: 'badge' }, by(s).length)),
      by(s).map(card)))),
    cancelled.length ? h('details', { class: 'card' }, h('summary', {}, h('span', { i18n: 'status.request.cancelled' }), ` (${cancelled.length})`),
      dataTable({ columns: [{ labelKey: 'common.code', render: (r) => ltr(r.patient_code) }, { labelKey: 'requests.test', render: (r) => testLabel(r.test_type) },
        { labelKey: 'common.date', render: (r) => formatDate(r.requested_at) }], rows: cancelled })) : null);
}
async function requestsSection(container, ctx) {
  const load = () => renderAsync(container, () => api.get('/api/lab/requests'), (rows) => h('div', { class: 'stack' },
    h('p', { class: 'muted', i18n: ctx.user.parent_id ? 'lab.technician_note' : 'lab.main_note' }), kanban(rows, ctx, load)), { emptyKey: 'lab.no_requests' });
  await load();
}

// ================================================================ result entry / validation / transmission lists
function workflow(introKey, filter, emptyKey) {
  return async (container, ctx) => {
    const load = () => renderAsync(container, async () => (await api.get('/api/lab/requests')).filter(filter), (rows) => h('div', { class: 'stack' },
      h('p', { class: 'muted', i18n: introKey }),
      dataTable({ columns: [
        { labelKey: 'common.code', render: (r) => h('span', {}, `#${r.id} `, ltr(r.patient_code)) },
        { labelKey: 'requests.test', render: (r) => testLabel(r.test_type) },
        { labelKey: 'common.status', render: (r) => statusBadge('request', r.status) },
        { labelKey: 'results.values', render: (r) => (r.result ? resultInline(r.result) : '—') },
        { labelKey: 'common.actions', render: (r) => requestActions(r, ctx, load) }], rows })), { emptyKey });
    await load();
  };
}

// ================================================================ overview / appointments / technicians
async function overviewSection(container, ctx) {
  await renderAsync(container, async () => ({ requests: await api.get('/api/lab/requests'), appointments: await api.get('/api/lab/appointments') }), ({ requests, appointments }) => {
    const count = (f) => requests.filter(f).length;
    const reload = () => overviewSection(container, ctx);
    const todo = requests.filter((r) => ['requested', 'approved_by_lab', 'scheduled', 'sample_collected', 'in_progress', 'validated'].includes(r.status));
    return h('div', { class: 'stack' },
      h('div', { class: 'grid cols-4' },
        statCard({ iconName: 'inbox', value: count((r) => r.status === 'requested'), labelKey: 'lab.ov_new' }),
        statCard({ iconName: 'microscope', value: count((r) => r.status === 'in_progress' && !r.result?.validated_at), labelKey: 'lab.ov_analysis', tone: 'teal' }),
        statCard({ iconName: 'send', value: count((r) => r.status === 'validated'), labelKey: 'lab.ov_transmit', tone: 'amber' }),
        statCard({ iconName: 'calendar-check', value: appointments.filter((a) => a.status !== 'cancelled' && a.status !== 'finalized').length, labelKey: 'lab.ov_appointments' }),
        statCard({ iconName: 'messages-square', value: requests.filter((r) => r.awaiting === 'lab' || r.unread_messages > 0).length, labelKey: 'overview.conversations', tone: 'amber' })),
      h('div', { class: 'card' }, h('div', { class: 'card-header' }, h('h2', { i18n: 'lab.ov_todo' })),
        todo.length ? dataTable({ columns: [
          { labelKey: 'common.code', render: (r) => h('span', {}, `#${r.id} `, ltr(r.patient_code)) }, { labelKey: 'requests.test', render: (r) => testLabel(r.test_type) },
          { labelKey: 'common.status', render: (r) => statusBadge('request', r.status) }, { labelKey: 'common.actions', render: (r) => requestActions(r, ctx, reload) }], rows: todo.slice(0, 8) })
          : h('p', { class: 'muted', i18n: 'lab.no_requests' })));
  }, { isEmpty: () => false });
}
async function appointmentsSection(container) {
  const load = () => renderAsync(container, () => api.get('/api/lab/appointments'), (rows) => h('div', { class: 'stack' },
    h('p', { class: 'muted', i18n: 'lab.appointments_intro' }), appointmentFlow(), appointmentsTable(rows, 'lab', load)), { emptyKey: 'appointments.empty' });
  await load();
}
function technicianDialog(reload) {
  return formDialog({
    titleKey: 'lab.tech_new', submitKey: 'common.save', successKey: 'lab.tech_created',
    fields: [field({ name: 'username', labelKey: 'auth.username', required: true, minlength: 3, maxlength: 50, autocomplete: 'off' }),
      field({ name: 'email', type: 'email', labelKey: 'common.email', required: true }),
      field({ name: 'password', type: 'password', labelKey: 'auth.password', required: true, minlength: 10, hintKey: 'auth.password_hint', autocomplete: 'new-password' })],
    onSubmit: (d) => api.post('/api/lab/sub-accounts', { username: d.get('username'), email: d.get('email'), password: d.get('password') }),
  }).then((ok) => ok && reload());
}
async function techniciansSection(container) {
  const list = h('div');
  const load = () => renderAsync(list, () => api.get('/api/lab/sub-accounts'), (rows) => h('div', { class: 'stack' },
    h('p', { class: 'muted', i18n: 'lab.tech_intro' }),
    dataTable({ columns: [
      { labelKey: 'auth.username', render: (u) => ltr(u.username) }, { labelKey: 'common.email', render: (u) => ltr(u.email) },
      { labelKey: 'common.status', render: (u) => statusBadge('account', u.is_active ? 'active' : 'inactive') },
      { labelKey: 'common.created_at', render: (u) => formatDate(u.created_at) },
      { labelKey: 'common.actions', render: (u) => btn(u.is_active ? 'lab.deactivate' : 'lab.activate',
        act(() => api.put(`/api/lab/sub-accounts/${u.id}/status`, { is_active: !u.is_active }), 'lab.tech_status_ok', load),
        { kind: u.is_active ? 'ghost' : 'teal', iconName: u.is_active ? 'user-x' : 'user-check' }) }], rows })), { emptyKey: 'lab.tech_empty' });
  const perm = (key, allowed) => h('li', { class: allowed ? 'perm is-allowed' : 'perm' }, icon(allowed ? 'check' : 'x'), h('span', { i18n: key }));
  const permissions = h('div', { class: 'grid cols-2' },
    h('div', { class: 'card' }, h('h2', { i18n: 'lab.perm_main_title' }), h('ul', { class: 'perm-list' },
      ['lab.perm_advance', 'lab.perm_enter', 'lab.perm_validate', 'lab.perm_transmit', 'lab.perm_correct', 'lab.perm_manage'].map((k) => perm(k, true)))),
    h('div', { class: 'card' }, h('h2', { i18n: 'lab.perm_tech_title' }), h('ul', { class: 'perm-list' },
      [['lab.perm_advance', true], ['lab.perm_enter', true], ['lab.perm_validate', false], ['lab.perm_transmit', false], ['lab.perm_correct', false], ['lab.perm_manage', false]].map(([k, a]) => perm(k, a)))));
  mount(container, h('div', { class: 'stack' }, permissions,
    h('div', { class: 'toolbar' }, btn('lab.tech_new', () => technicianDialog(load), { kind: 'primary', iconName: 'user-plus', small: false })), list));
  await load();
}

document.addEventListener('virocare:open-thread', (e) => openThread(e.detail.requestId, 'lab', () => document.querySelector('.nav a[aria-current="page"]')?.click()));

await initDashboard({ role: 'lab', sections: (user) => [
  { id: 'overview', icon: 'layout-dashboard', labelKey: 'nav.overview', render: overviewSection },
  { id: 'requests', icon: 'kanban', labelKey: 'nav.incoming', render: requestsSection },
  { id: 'entry', icon: 'clipboard-pen', labelKey: 'nav.result_entry', render: workflow('lab.entry_intro', (r) => r.status === 'in_progress', 'lab.entry_empty') },
  { id: 'validation', icon: 'badge-check', labelKey: 'nav.result_validation', render: workflow('lab.validation_intro', (r) => r.status === 'in_progress' && Boolean(r.result), 'lab.validation_empty') },
  { id: 'transmission', icon: 'send', labelKey: 'nav.result_transmission', render: workflow('lab.transmission_intro', (r) => ['validated', 'transmitted'].includes(r.status), 'lab.transmission_empty') },
  { id: 'appointments', icon: 'calendar-check', labelKey: 'nav.appointments', render: appointmentsSection },
  ...(user.parent_id ? [] : [{ id: 'technicians', icon: 'users', labelKey: 'nav.technicians', render: techniciansSection }]),
  { id: 'settings', icon: 'settings', labelKey: 'nav.settings', render: settingsSection },
] });
