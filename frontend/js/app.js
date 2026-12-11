// Shared UI kit. All dynamic content is built with DOM APIs / textContent (never innerHTML with data),
// which is the primary XSS defense for backend-provided strings.
import { ApiError, api } from './api.js';
import { currentUser, logout, requireRole } from './auth.js';
import { applyTranslations, formatDateTime, hasTranslation, initI18n, renderLanguageSelector, t } from './i18n.js';

// ---------------------------------------------------------------- DOM builder
const SAFE_URL = /^(https?:\/\/|\/|\.\/|#|[a-z0-9_\-]+\.html)/i;

function appendChildren(node, children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
}

/** h('div', {class:'card', onClick: fn, i18n:'key'}, child1, 'text') */
export function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === 'class') node.className = value;
    else if (key === 'dataset') Object.assign(node.dataset, value);
    else if (key === 'i18n') { node.dataset.i18n = value; node.textContent = t(value, props.i18nParams); }
    else if (key === 'i18nParams') { node.dataset.i18nParams = JSON.stringify(value); }
    else if (key.startsWith('i18n') && key.length > 4) {
      const attr = key.slice(4).replace(/[A-Z]/g, (c, i) => (i ? '-' : '') + c.toLowerCase());   // i18nPlaceholder -> placeholder
      node.dataset[key] = value; node.setAttribute(attr, t(value, props.i18nParams));
    }
    else if (key.startsWith('on') && typeof value === 'function') node.addEventListener(key.slice(2).toLowerCase(), value);
    else if ((key === 'href' || key === 'src') && !SAFE_URL.test(String(value))) continue;   // blocks javascript: URLs
    else if (value === true) node.setAttribute(key, '');
    else node.setAttribute(key, value);
  }
  appendChildren(node, children);
  return node;
}

/** Text that must keep its own direction inside surrounding text (names, dates, codes). */
export const bdi = (value) => h('bdi', {}, value);

export const clear = (node) => { node.textContent = ''; return node; };
export function icon(name, extraClass = '') { return h('i', { 'data-lucide': name, 'aria-hidden': 'true', class: extraClass }); }
export function refreshIcons() { if (window.lucide) window.lucide.createIcons(); }
export function mount(container, ...nodes) { clear(container); appendChildren(container, nodes); refreshIcons(); applyTranslations(container); return container; }

// ---------------------------------------------------------------- errors
/** Translation key describing an error (kept on the element as data-i18n so it follows language changes). */
export function errorKey(error) {
  if (!(error instanceof ApiError)) return 'errors.generic';
  if (error.code === 'validation_error' && error.details.length) return fieldKey(error.details[0]);
  const key = `errors.${error.code}`;
  return hasTranslation(key) ? key : 'errors.generic';
}
export const errorMessage = (error) => t(errorKey(error));
function fieldKey(detail) {
  for (const k of [`validation.${detail.message}`, `validation.${detail.code}`]) if (hasTranslation(k)) return k;
  return 'validation.invalid';
}
/** {fieldName: translation key} for 422 responses; detail.field may be "patient.email" -> "email". */
export function fieldErrorKeys(error) {
  const out = {};
  if (error instanceof ApiError) for (const d of error.details) out[d.field.split('.').pop()] = fieldKey(d);
  return out;
}
// ---------------------------------------------------------------- toasts & dialogs
let toastRegion;
export function toast(message, type = 'info', ms) {
  if (!toastRegion) {
    toastRegion = h('div', { class: 'toast-region', role: 'status', 'aria-live': 'polite' });
    document.body.append(toastRegion);
  }
  const iconName = { success: 'check-circle-2', error: 'alert-circle', warning: 'alert-triangle', info: 'info' }[type] || 'info';
  const node = h('div', { class: `toast ${type}` }, icon(iconName), h('div', {}, message));
  toastRegion.append(node);
  refreshIcons();
  setTimeout(() => node.remove(), ms || (type === 'error' ? 8000 : 4500));
}

export function openDialog({ titleKey, title, body, footer, wide = false }) {
  const dialog = h('dialog', { class: wide ? 'dialog wide' : 'dialog', 'aria-labelledby': 'dialog-title' },
    h('div', { class: 'dialog-head' },
      h('h2', { id: 'dialog-title', ...(titleKey ? { i18n: titleKey } : {}) }, title),
      h('button', { class: 'btn btn-ghost btn-sm', type: 'button', i18nAriaLabel: 'common.close', onClick: () => dialog.close() }, icon('x'))),
    h('div', { class: 'dialog-body' }, body),
    footer ? h('div', { class: 'dialog-foot' }, footer) : null);
  dialog.addEventListener('close', () => dialog.remove());
  document.body.append(dialog);
  refreshIcons(); applyTranslations(dialog);
  dialog.showModal();
  return { dialog, close: () => dialog.close() };
}

export function confirmDialog({ titleKey = 'common.confirm', messageKey, messageParams, confirmKey = 'common.confirm', danger = false }) {
  return new Promise((resolve) => {
    let answer = false;
    const { dialog, close } = openDialog({
      titleKey,
      body: h('p', { i18n: messageKey, i18nParams: messageParams }),
      footer: [
        h('button', { class: 'btn btn-secondary', type: 'button', i18n: 'common.cancel', onClick: () => close() }),
        h('button', { class: `btn ${danger ? 'btn-danger' : ''}`, type: 'button', i18n: confirmKey, onClick: () => { answer = true; close(); } }),
      ],
    });
    dialog.addEventListener('close', () => resolve(answer));
  });
}

// ---------------------------------------------------------------- states (loading / empty / error / content)
export function stateBox(kind, { messageKey, error, onRetry } = {}) {
  if (kind === 'loading') {
    return h('div', { class: 'state', role: 'status' }, h('div', { class: 'spinner' }), h('span', { i18n: 'states.loading' }));
  }
  if (kind === 'empty') {
    return h('div', { class: 'state' }, icon('inbox'), h('div', { i18n: messageKey || 'states.empty' }));
  }
  return h('div', { class: 'state error', role: 'alert' }, icon('alert-circle'),
    h('div', { i18n: errorKey(error) }),
    onRetry ? h('button', { class: 'btn btn-secondary btn-sm', type: 'button', i18n: 'common.retry', onClick: onRetry }) : null);
}

/** Runs loader(), shows loading -> (empty | error with retry | rendered content). Used by every data view. */
export async function renderAsync(container, loader, render, { emptyKey, isEmpty = (d) => Array.isArray(d) && d.length === 0 } = {}) {
  const run = async () => {
    mount(container, stateBox('loading'));
    try {
      const data = await loader();
      if (isEmpty(data)) { mount(container, stateBox('empty', { messageKey: emptyKey })); return; }
      mount(container, render(data));
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return;   // session handler redirects
      mount(container, stateBox('error', { error, onRetry: run }));
    }
  };
  await run();
}

// ---------------------------------------------------------------- tables & badges
const STATUS_KIND = {
  request: { requested: 'info', approved_by_lab: 'info', scheduled: 'teal', sample_collected: 'teal', in_progress: 'warning', validated: 'success', transmitted: 'success', cancelled: 'error' },
  appointment: { pending: 'warning', confirmed_by_lab: 'info', confirmed_by_doctor: 'info', finalized: 'success', cancelled: 'error' },
  account: { active: 'success', pending: 'warning', inactive: 'error' },
};
export function badge(textNodeOrKey, kind = '', isKey = false) {
  return h('span', { class: `badge ${kind ? 'badge-' + kind : ''}` }, isKey ? h('span', { i18n: textNodeOrKey }) : textNodeOrKey);
}
export const statusBadge = (group, value) => badge(`status.${group}.${value}`, STATUS_KIND[group]?.[value] || '', true);

/** columns: [{labelKey, key?, render?(row)}] */
export function dataTable({ columns, rows }) {
  return h('div', { class: 'table-wrap' }, h('table', { class: 'table stack-mobile' },
    h('thead', {}, h('tr', {}, columns.map((c) => h('th', { scope: 'col', i18n: c.labelKey })))),
    h('tbody', {}, rows.map((row) => h('tr', {}, columns.map((c) => {
      const value = c.render ? c.render(row) : row[c.key];
      return h('td', { 'data-label': t(c.labelKey), 'data-i18n-data-label': c.labelKey }, value === null || value === undefined ? '—' : value);
    }))))));
}

export function statCard({ iconName, value, labelKey, tone = '' }) {
  return h('div', { class: 'card stat' },
    h('div', { class: `stat-icon ${tone}` }, icon(iconName)),
    h('div', {}, h('div', { class: 'stat-value' }, value), h('div', { class: 'stat-label', i18n: labelKey })));
}

// ---------------------------------------------------------------- forms
export function setBusy(button, busy) { button.classList.toggle('is-loading', busy); button.disabled = busy; }

export function showFieldErrors(form, errorKeys) {
  form.querySelectorAll('[aria-invalid]').forEach((el) => el.removeAttribute('aria-invalid'));
  form.querySelectorAll('.error-text').forEach((el) => { el.textContent = ''; delete el.dataset.i18n; });
  for (const [name, key] of Object.entries(errorKeys)) {
    const input = form.elements[name];
    const holder = form.querySelector(`[data-error-for="${name}"]`);
    if (input && 'setAttribute' in input) input.setAttribute('aria-invalid', 'true');
    if (holder) { holder.dataset.i18n = key; holder.textContent = t(key); }
  }
}

/** Wires a form: prevents default, runs HTML5 validation, shows busy state, maps API errors onto fields. */
export function handleForm(form, onSubmit) {
  const submit = form.querySelector('button[type="submit"]');
  const banner = form.querySelector('[data-form-error]');
  form.noValidate = true;
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    showFieldErrors(form, {});
    if (banner) { banner.hidden = true; banner.textContent = ''; delete banner.dataset.i18n; }
    if (!form.checkValidity()) {
      const bad = {};
      for (const el of form.elements) if (el.name && !el.checkValidity()) bad[el.name] = el.validity.valueMissing ? 'validation.required' : el.validity.typeMismatch ? 'validation.email_invalid' : el.validity.tooShort ? 'validation.string_too_short' : el.validity.tooLong ? 'validation.string_too_long' : el.validity.rangeUnderflow ? 'validation.greater_than_equal' : el.validity.rangeOverflow ? 'validation.less_than_equal' : 'validation.invalid';
      showFieldErrors(form, bad);
      form.querySelector('[aria-invalid="true"]')?.focus();
      return;
    }
    if (submit) setBusy(submit, true);
    try {
      await onSubmit(new FormData(form));
    } catch (error) {
      const fields = fieldErrorKeys(error);
      showFieldErrors(form, fields);
      const unmatched = Object.entries(fields).filter(([name]) => !form.querySelector(`[data-error-for="${name}"]`));
      const bannerKey = Object.keys(fields).length ? unmatched[0]?.[1] : errorKey(error);   // form-level or unknown-field errors
      if (bannerKey && banner) { banner.dataset.i18n = bannerKey; banner.textContent = t(bannerKey); banner.hidden = false; }
      else if (bannerKey) toast(t(bannerKey), 'error');
      form.querySelector('[aria-invalid="true"]')?.focus();
    } finally {
      if (submit) setBusy(submit, false);
    }
  });
}

// ---------------------------------------------------------------- page init
export async function initPublicPage() {
  await initI18n();
  refreshIcons();
}

/** Builds the authenticated dashboard shell and a hash router over `sections`:
 *  [{id, icon, labelKey, render: async (container, ctx) => void}] */
export async function initDashboard({ role, sections }) {
  await initI18n();
  const user = await requireRole([role]);
  sections = typeof sections === 'function' ? sections(user) : sections;
  const root = document.getElementById('app');
  const ctx = { user, reload: () => show(current, true) };
  let current = sections[0].id;

  const navLinks = sections.map((s) => h('li', {}, h('a', { href: `#${s.id}`, dataset: { section: s.id } }, icon(s.icon), h('span', { i18n: s.labelKey }))));
  const main = h('main', { id: 'main-content', class: 'content', tabindex: '-1' });
  const title = h('h1', { class: 'title' });
  const shell = h('div', { class: 'shell' },
    h('aside', { class: 'sidebar', id: 'sidebar' },
      h('a', { class: 'brand', href: 'index.html' }, icon('shield-plus'), 'VIROCARE'),
      h('nav', { i18nAriaLabel: 'common.navigation' }, h('ul', { class: 'nav' }, navLinks)),
      h('div', { class: 'sidebar-foot', i18n: 'common.prototype_notice' })),
    h('div', { class: 'main' },
      h('header', { class: 'topbar' },
        h('button', { class: 'btn btn-ghost menu-toggle', type: 'button', i18nAriaLabel: 'common.menu', onClick: () => shell.classList.toggle('nav-open') }, icon('menu')),
        title, h('div', { class: 'spacer' }),
        h('div', { 'data-lang-select': '' }),
        notificationBell(),
        h('span', { class: 'muted ltr user-name', title: user.email }, user.username),
        h('button', { class: 'btn btn-secondary btn-sm', type: 'button', i18nAriaLabel: 'nav.logout', onClick: () => logout() }, icon('log-out'), h('span', { class: 'logout-label', i18n: 'nav.logout' }))),
      main));
  root.replaceChildren(shell);
  shell.querySelectorAll('[data-lang-select]').forEach(renderLanguageSelector);

  async function show(id, force = false) {
    const section = sections.find((s) => s.id === id) || sections[0];
    if (!force && section.id === current && main.dataset.loaded === section.id) return;
    current = section.id; main.dataset.loaded = section.id;
    navLinks.forEach((li) => { const a = li.firstChild; a.toggleAttribute('aria-current', a.dataset.section === current); if (a.hasAttribute('aria-current')) a.setAttribute('aria-current', 'page'); });
    title.dataset.i18n = section.labelKey; title.textContent = t(section.labelKey);
    shell.classList.remove('nav-open');
    clear(main);
    const container = h('section', { 'aria-labelledby': 'main-content' });
    main.append(container);
    try { await section.render(container, ctx); } catch (error) { mount(container, stateBox('error', { error, onRetry: () => show(current, true) })); }
    refreshIcons(); applyTranslations(main);
  }
  window.addEventListener('hashchange', () => show(location.hash.slice(1)));
  // Clicking the section you are already on refreshes it (the hash does not change, so no hashchange event fires).
  navLinks.forEach((li) => li.firstChild.addEventListener('click', (event) => {
    if (li.firstChild.dataset.section === current) { event.preventDefault(); show(current, true); }
  }));
  document.addEventListener('virocare:languagechange', () => { show(current, true); });
  refreshIcons(); applyTranslations(root);
  await show(location.hash.slice(1) || sections[0].id, true);
  return ctx;
}

// ---------------------------------------------------------------- notifications bell
function notificationBell() {
  const count = h('span', { class: 'count', hidden: true });
  const list = h('div', { class: 'dropdown', hidden: true, role: 'region', i18nAriaLabel: 'notifications.title' });
  const button = h('button', { class: 'btn btn-ghost bell', type: 'button', 'aria-expanded': 'false', i18nAriaLabel: 'notifications.title' }, icon('bell'), count);
  const wrap = h('div', { class: 'bell' }, button, list);

  async function refresh() {
    let items = [];
    try { items = await api.get('/api/notifications'); } catch { return; }
    const unread = items.filter((n) => !n.is_read).length;
    count.hidden = unread === 0; count.textContent = unread;
    clear(list);
    if (!items.length) list.append(h('div', { class: 'item muted', i18n: 'notifications.none' }));
    for (const n of items) {
      const known = hasTranslation(`notifications.${n.message_key}`);
      list.append(h('div', { class: `item ${n.is_read ? '' : 'unread'}` },
        h('div', { i18n: known ? `notifications.${n.message_key}` : 'notifications.generic', i18nParams: n.params || undefined }),
        h('div', { class: 'muted' }, formatDateTime(n.created_at)),
        n.is_read ? null : h('button', { class: 'btn btn-ghost btn-sm', type: 'button', i18n: 'notifications.mark_read',
          onClick: async () => { try { await api.put(`/api/notifications/${n.id}/read`); await refresh(); } catch (e) { toast(errorMessage(e), 'error'); } } })));
    }
    applyTranslations(list);
  }
  button.addEventListener('click', () => {
    list.hidden = !list.hidden; button.setAttribute('aria-expanded', String(!list.hidden));
  });
  document.addEventListener('click', (e) => { if (!wrap.contains(e.target)) { list.hidden = true; button.setAttribute('aria-expanded', 'false'); } });
  document.addEventListener('virocare:languagechange', refresh);
  refresh();
  setInterval(refresh, 60000);
  return wrap;
}

export { currentUser };
