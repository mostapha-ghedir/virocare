// Developer-only page: renders every shared component with the real UI kit (no medical data).
import { ApiError } from './api.js';
import { badge, confirmDialog, dataTable, h, handleForm, icon, initPublicPage, mount, openDialog, passwordField, renderAsync, stateBox, statCard, statusBadge, toast } from './app.js';
import { confirmationPills, workflowSteps } from './sections.js';
import { t } from './i18n.js';

await initPublicPage();
const root = document.getElementById('main-content');

const buttons = h('div', { class: 'row' },
  h('button', { class: 'btn', type: 'button', i18n: 'common.save', onClick: () => toast(t('auth.register_success'), 'success') }),
  h('button', { class: 'btn btn-secondary', type: 'button', i18n: 'common.cancel' }),
  h('button', { class: 'btn btn-teal', type: 'button', i18n: 'common.search' }, ),
  h('button', { id: 'danger-btn', class: 'btn btn-danger', type: 'button', i18n: 'common.delete',
    onClick: async () => { const ok = await confirmDialog({ messageKey: 'states.empty', danger: true, confirmKey: 'common.delete' }); toast(String(ok), ok ? 'success' : 'warning'); } }));

const form = h('form', { id: 'demo-form', class: 'card', 'aria-label': 'demo' },
  h('div', { class: 'field' },
    h('label', { for: 'f-user', i18n: 'auth.identifier' }),
    h('input', { id: 'f-user', name: 'identifier', required: true, autocomplete: 'username' }),
    h('span', { class: 'error-text', 'data-error-for': 'identifier' })),
  h('div', { class: 'field' },
    h('label', { for: 'f-pass', i18n: 'auth.password' }),
    h('input', { id: 'f-pass', name: 'password', type: 'password', required: true }),
    h('span', { class: 'hint', i18n: 'auth.password_hint' }),
    h('span', { class: 'error-text', 'data-error-for': 'password' })),
  h('div', { class: 'alert alert-error', 'data-form-error': '', hidden: true, role: 'alert' }),
  h('button', { class: 'btn', type: 'submit', i18n: 'auth.submit_login' }));
handleForm(form, async () => { throw new ApiError(401, 'invalid_credentials'); });

const rows = [
  { id: 1, code: 'P-100001', status: 'in_progress', kind: 'request' },
  { id: 2, code: 'P-100002', status: 'transmitted', kind: 'request' },
  { id: 3, code: '<img src=x onerror="window.__xss=1">', status: 'finalized', kind: 'appointment' },
];
const table = dataTable({
  columns: [
    { labelKey: 'common.code', render: (r) => h('span', { class: 'ltr' }, r.code) },
    { labelKey: 'common.status', render: (r) => statusBadge(r.kind, r.status) },
    { labelKey: 'common.actions', render: () => h('button', { class: 'btn btn-secondary btn-sm', type: 'button' }, icon('eye'), h('span', { i18n: 'common.view' })) },
  ],
  rows,
});

const asyncDemo = h('div', { id: 'async-demo' });
renderAsync(asyncDemo, async () => { throw new ApiError(0, 'network_error'); }, () => h('div'));

const section = (title, ...children) => h('section', { class: 'sg-section' }, h('h2', {}, title), ...children);
const swatch = (cls, name) => h('div', { class: 'sg-swatch' }, h('i', { class: cls }), h('code', {}, name));
const pw = h('div', { class: 'field' }, h('label', { for: 'sg-pass', i18n: 'auth.password' }), h('input', { id: 'sg-pass', type: 'password', autocomplete: 'off' }));
passwordField(pw.querySelector('input'));
const sizes = h('div', { class: 'row' },
  h('button', { class: 'btn btn-sm', type: 'button' }, 'Small'), h('button', { class: 'btn', type: 'button' }, 'Default'), h('button', { class: 'btn btn-lg', type: 'button' }, 'Large'),
  h('button', { class: 'btn btn-secondary btn-icon', type: 'button', 'aria-label': 'Icon' }, icon('settings')),
  h('button', { class: 'btn btn-ghost', type: 'button' }, 'Ghost'), h('button', { class: 'btn btn-outline', type: 'button' }, 'Outline'), h('button', { class: 'btn btn-success', type: 'button' }, 'Success'),
  h('button', { class: 'btn is-loading', type: 'button', disabled: true }, 'Loading'), h('button', { class: 'btn sg-disabled', type: 'button', disabled: true }, 'Disabled'));
const kanbanSample = h('div', { class: 'kanban-card' }, h('div', { class: 'card-code' }, h('span', { class: 'patient-code ltr' }, 'P-100001'), h('span', { class: 'request-id' }, '#10')),
  h('div', { class: 'test-name', i18n: 'test_types.cd4' }), statusBadge('request', 'in_progress'));
const dialogButton = h('button', { class: 'btn btn-secondary', type: 'button', i18n: 'common.details', onClick: () => openDialog({ titleKey: 'common.details', body: h('p', { i18n: 'states.empty' }) }) });

mount(root, h('div', { class: 'stack' },
  h('h1', { i18n: 'nav.overview' }),
  h('div', { class: 'grid cols-4' },
    statCard({ iconName: 'users', value: '12', labelKey: 'nav.patients' }),
    statCard({ iconName: 'flask-conical', value: '5', labelKey: 'nav.requests', tone: 'teal' }),
    statCard({ iconName: 'hourglass', value: '2', labelKey: 'nav.approvals', tone: 'amber' })),
  section('Colour tokens', h('div', { class: 'sg-swatches' }, swatch('sg-primary', '--color-primary'), swatch('sg-secondary', '--color-secondary'), swatch('sg-accent', '--color-accent'),
    swatch('sg-bg', '--color-bg'), swatch('sg-surface', '--color-surface'), swatch('sg-border', '--color-border'), swatch('sg-text', '--color-text'), swatch('sg-muted', '--color-text-muted'),
    swatch('sg-success', '--color-success'), swatch('sg-warning', '--color-warning'), swatch('sg-danger', '--color-danger'))),
  section('Typography', h('div', { class: 'sg-type stack' }, h('p', { class: 'sg-d' }, 'VIROCARE — الرعاية'), h('p', { class: 'sg-xl' }, 'Section heading · عنوان القسم'), h('p', { class: 'sg-md' }, 'Body text · نص أساسي · 0123456789'), h('p', { class: 'sg-sm muted' }, 'Label and metadata'), h('p', { class: 'sg-xs muted' }, 'Caption'))),
  section('Buttons', buttons, sizes, dialogButton),
  section('Badges and states', h('div', { class: 'row' }, badge('status.account.active', 'success', true), badge('status.account.pending', 'warning', true), badge('status.account.inactive', 'error', true),
    statusBadge('request', 'requested'), statusBadge('request', 'transmitted'), statusBadge('appointment', 'finalized')),
    h('div', { class: 'alert alert-info' }, 'Info'), h('div', { class: 'alert alert-warning' }, 'Warning'), h('div', { class: 'alert alert-success' }, 'Success')),
  section('Forms and data', h('div', { class: 'grid cols-2' }, form, h('div', { class: 'card' }, table)),
    h('div', { class: 'grid cols-2' }, h('div', { class: 'card' }, pw, h('div', { class: 'field' }, h('label', { for: 'sg-search', i18n: 'common.search' }), h('input', { id: 'sg-search', type: 'search' }))), h('div', { class: 'card stack' }, kanbanSample, confirmationPills({ doctor_confirmed: true, lab_confirmed: false })))),
  section('Medical workflow', workflowSteps([{ titleKey: 'results.flow_1', textKey: 'results.flow_1_text', state: 'done' }, { titleKey: 'results.flow_2', textKey: 'results.flow_2_text', state: 'current' }, { titleKey: 'results.flow_3', textKey: 'results.flow_3_text' }])),
  section('Loading, empty and error', h('div', { class: 'grid cols-3' },
    h('div', { class: 'card', id: 'state-loading' }, stateBox('loading')),
    h('div', { class: 'card', id: 'state-empty' }, stateBox('empty')),
    h('div', { class: 'card', id: 'state-error' }, asyncDemo)))));
