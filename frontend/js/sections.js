// Pieces shared by several dashboards: appointments, result display, settings, small helpers.
import { api } from './api.js';
import { badge, confirmDialog, dataTable, h, handleForm, icon, mount, statusBadge, toast } from './app.js';
import { field, formDialog, runAction } from './ui_forms.js';
import { formatDate, formatDateTime, formatNumber, t } from './i18n.js';

export const toIso = (localValue) => new Date(localValue).toISOString();
export const ltr = (value) => h('span', { class: 'ltr' }, value);
export const testLabel = (type) => t(`test_types.${type}`);
export const person = (name, code) => h('div', { class: 'person' }, name || '—', code ? h('small', { class: 'ltr' }, code) : null);

/** btn('key', handler, {kind, iconName}). The handler receives the click event (use e.currentTarget for the busy state). */
export function btn(labelKey, onClick, { kind = 'secondary', iconName, small = true, disabled = false } = {}) {
  return h('button', { class: `btn ${kind === 'primary' ? '' : `btn-${kind}`} ${small ? 'btn-sm' : ''}`, type: 'button', onClick, disabled },
    iconName ? icon(iconName) : null, h('span', { i18n: labelKey }));
}

/** Runs an API action from a button, then reloads the view on success. */
export const act = (fn, successKey, reload) => async (event) => {
  if (await runAction(event.currentTarget, fn, successKey)) await reload();
};

// ---------------------------------------------------------------- results
const FIELDS = [
  ['viral_load_hiv', 'hiv_below_detection', 'metrics.viral_load_hiv', 'units.copies_ml'],
  ['cd4_count', null, 'metrics.cd4_count', 'units.cells_mm3'],
  ['hbv_dna', 'hbv_below_detection', 'metrics.hbv_dna', 'units.iu_ml'],
  ['hcv_rna', 'hcv_below_detection', 'metrics.hcv_rna', 'units.iu_ml'],
];
export function resultEntries(result) {
  const out = [];
  for (const [field_, flag, labelKey, unitKey] of FIELDS) {
    if (result[field_] !== null && result[field_] !== undefined) out.push({ labelKey, value: `${formatNumber(result[field_])} ${t(unitKey)}` });
    else if (flag && result[flag]) out.push({ labelKey, valueKey: 'metrics.below_detection' });
  }
  return out;
}
export function resultList(result) {
  const entries = resultEntries(result);
  return h('dl', { class: 'result-grid' }, entries.map((e) => h('div', { class: 'result-value' }, h('dt', { i18n: e.labelKey }), h('dd', {}, e.valueKey ? h('span', { i18n: e.valueKey }) : e.value))));
}

/** Ordered workflow explanation. steps: [{titleKey, textKey, state: 'done'|'current'|''}]. */
export function workflowSteps(steps) {
  return h('ol', { class: 'steps' }, steps.map((s, i) => h('li', { class: s.state ? `is-${s.state}` : '' },
    h('span', { class: 'step-mark', 'aria-hidden': 'true' }, s.state === 'done' ? icon('check') : String(i + 1)),
    h('div', {}, h('strong', { i18n: s.titleKey }), h('span', { i18n: s.textKey })))));
}

/** One pill per party showing whether it confirmed the proposed date (icon + text, never colour alone). */
export function confirmationPills(a) {
  const pill = (roleKey, done) => h('span', { class: `confirmation ${done ? 'is-done' : ''}` }, icon(done ? 'check' : 'clock'),
    h('span', { i18n: roleKey }), h('span', { class: 'sr-only' }, ': '), h('span', { class: 'sr-only', i18n: done ? 'appointments.confirmed' : 'appointments.awaiting' }));
  // an appointment is between the patient and ONE provider: a doctor (consultation) or a laboratory (lab visit)
  const provider = a.kind === 'lab_visit' ? ['roles.lab', a.lab_confirmed] : ['roles.doctor', a.doctor_confirmed];
  return h('div', { class: 'confirmations' }, pill('roles.patient', a.patient_confirmed), pill(...provider));
}
export const resultInline = (result) => resultEntries(result).map((e) => `${t(e.labelKey)}: ${e.valueKey ? t(e.valueKey) : e.value}`).join(' · ') || '—';

// ---------------------------------------------------------------- appointments (doctor / laboratory / patient)
export function proposeDialog(appointment, reload) {
  return formDialog({
    titleKey: 'appointments.propose', successKey: 'appointments.proposed_ok', submitKey: 'appointments.propose',
    fields: [field({ name: 'date', type: 'datetime-local', labelKey: 'appointments.proposed_date', required: true })],
    onSubmit: (data) => api.put(`/api/appointments/${appointment.id}/propose`, { proposed_date: toIso(data.get('date')) }),
  }).then((ok) => ok && reload());
}

export function appointmentActions(a, party, reload) {
  const mine = { patient: a.patient_confirmed, doctor: a.doctor_confirmed, lab: a.lab_confirmed }[party];
  const open = a.status !== 'cancelled' && a.status !== 'finalized';
  const buttons = [];
  if (open) buttons.push(btn('appointments.propose', () => proposeDialog(a, reload), { iconName: 'calendar-plus' }));       // every party may suggest another date
  if (open && a.proposed_date && !mine) {
    buttons.push(btn('appointments.confirm', act(() => api.put(`/api/appointments/${a.id}/confirm`, { proposed_date: a.proposed_date }), 'appointments.confirmed_ok', reload), { kind: 'teal', iconName: 'check' }));
  }
  if (a.status !== 'cancelled') {
    buttons.push(btn('appointments.cancel', async (event) => {
      const button = event.currentTarget;
      if (await confirmDialog({ messageKey: 'appointments.cancel_confirm', confirmKey: 'appointments.cancel', danger: true })) {
        if (await runAction(button, () => api.put(`/api/appointments/${a.id}/cancel`), 'appointments.cancelled_ok')) await reload();
      }
    }, { kind: 'ghost', iconName: 'x' }));
  }
  return h('div', { class: 'actions' }, buttons);
}

export function appointmentsTable(rows, party, reload) {
  const kindLine = (a) => [t(`appointments.kind.${a.kind}`), a.request_test_type ? testLabel(a.request_test_type) : null].filter(Boolean).join(' · ');
  const counterpart = {
    patient: (a) => h('div', { class: 'person' }, a.kind === 'lab_visit' ? a.lab_name : a.doctor_name, h('small', {}, kindLine(a))),
    doctor: (a) => person(a.patient_name, a.patient_code),
    lab: (a) => h('div', { class: 'person' }, h('span', { class: 'ltr' }, a.patient_code), h('small', {}, kindLine(a))),
  }[party];
  return dataTable({
    columns: [
      { labelKey: party === 'patient' ? 'appointments.with' : 'nav.patients', render: counterpart },
      { labelKey: 'appointments.requested_date', render: (a) => formatDateTime(a.requested_date) },
      { labelKey: 'appointments.proposed_date', render: (a) => (a.proposed_date ? formatDateTime(a.proposed_date) : '—') },
      { labelKey: 'appointments.confirmations', render: (a) => confirmationPills(a) },
      { labelKey: 'common.status', render: (a) => h('span', { title: t(`appointments.help.${a.status}`) }, statusBadge('appointment', a.status)) },
      { labelKey: 'common.actions', render: (a) => appointmentActions(a, party, reload) },
    ],
    rows,
  });
}

// ---------------------------------------------------------------- settings (all roles)
export function settingsSection(container, ctx) {
  const user = ctx.user;
  const form = h('form', { class: 'stack', novalidate: true },
    field({ name: 'current_password', type: 'password', labelKey: 'settings.current_password', required: true, autocomplete: 'current-password' }),
    field({ name: 'new_password', type: 'password', labelKey: 'settings.new_password', required: true, autocomplete: 'new-password', hintKey: 'auth.password_hint', minlength: 10 }),
    field({ name: 'confirm_password', type: 'password', labelKey: 'settings.confirm_password', required: true, autocomplete: 'new-password' }),
    h('div', { class: 'alert alert-error', 'data-form-error': '', hidden: true, role: 'alert' }),
    h('button', { class: 'btn', type: 'submit', i18n: 'settings.change_password' }));
  handleForm(form, async (data) => {
    if (data.get('new_password') !== data.get('confirm_password')) {
      form.querySelector('[data-error-for="confirm_password"]').dataset.i18n = 'settings.passwords_differ';
      form.querySelector('[data-error-for="confirm_password"]').textContent = t('settings.passwords_differ');
      return;
    }
    await api.put('/api/auth/password', { current_password: data.get('current_password'), new_password: data.get('new_password') });
    form.reset();
    toast(t('settings.password_changed'), 'success');
  });
  mount(container, h('div', { class: 'grid cols-2' },
    h('div', { class: 'card' }, h('h2', { i18n: 'settings.account' }),
      h('dl', { class: 'kv' },
        h('dt', { i18n: 'auth.username' }), h('dd', {}, ltr(user.username)),
        h('dt', { i18n: 'common.email' }), h('dd', {}, ltr(user.email)),
        h('dt', { i18n: 'auth.role' }), h('dd', {}, h('span', { i18n: `roles.${user.role}` })),
        h('dt', { i18n: 'common.created_at' }), h('dd', {}, formatDate(user.created_at))),
      h('p', { class: 'disclaimer', i18n: 'settings.session_note' })),
    h('div', { class: 'card' }, h('h2', { i18n: 'settings.change_password' }), form)));
}

export const appointmentFlow = () => workflowSteps([
  { titleKey: 'appointments.flow_1', textKey: 'appointments.flow_1_text' },
  { titleKey: 'appointments.flow_2', textKey: 'appointments.flow_2_text' },
  { titleKey: 'appointments.flow_3', textKey: 'appointments.flow_3_text' }]);

const APPOINTMENT_STATUSES = ['pending', 'confirmed_by_lab', 'confirmed_by_doctor', 'finalized', 'cancelled'];
export const statusGuide = () => h('div', { class: 'card' }, h('h2', { i18n: 'appointments.status_guide' }),
  h('dl', { class: 'kv' }, APPOINTMENT_STATUSES.map((st) => [h('dt', {}, statusBadge('appointment', st)), h('dd', { class: 'muted', i18n: `appointments.help.${st}` })])));
