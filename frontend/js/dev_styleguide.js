// Developer-only page: renders every shared component with the real UI kit (no medical data).
import { ApiError } from './api.js';
import { badge, confirmDialog, dataTable, h, handleForm, icon, initPublicPage, mount, renderAsync, stateBox, statCard, statusBadge, toast } from './app.js';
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

mount(root, h('div', { class: 'stack' },
  h('h1', { i18n: 'nav.overview' }),
  h('div', { class: 'grid cols-4' },
    statCard({ iconName: 'users', value: '12', labelKey: 'nav.patients' }),
    statCard({ iconName: 'flask-conical', value: '5', labelKey: 'nav.requests', tone: 'teal' }),
    statCard({ iconName: 'hourglass', value: '2', labelKey: 'nav.approvals', tone: 'amber' })),
  buttons,
  h('div', { class: 'row' }, badge('status.account.active', 'success', true), badge('status.account.pending', 'warning', true), badge('status.account.inactive', 'error', true)),
  h('div', { class: 'grid cols-2' }, form, h('div', { class: 'card' }, table)),
  h('div', { class: 'grid cols-3' },
    h('div', { class: 'card', id: 'state-loading' }, stateBox('loading')),
    h('div', { class: 'card', id: 'state-empty' }, stateBox('empty')),
    h('div', { class: 'card', id: 'state-error' }, asyncDemo))));
