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
    return h('div', { class: 'state', role: 'status' }, h('div', { class: 'spinner' }), h('span', { i18n: 'states.loading' }),
      h('div', { class: 'skeleton-block', 'aria-hidden': 'true' }, h('div', { class: 'skeleton' }), h('div', { class: 'skeleton' }), h('div', { class: 'skeleton', style: null })));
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
/** Wraps a password <input> with a show/hide control (keyboard accessible, label follows the language). */
export function passwordField(input) {
  const toggle = h('button', { class: 'password-toggle', type: 'button', 'aria-pressed': 'false', i18nAriaLabel: 'auth.show_password' }, icon('eye'));
  toggle.addEventListener('click', () => {
    const show = input.type === 'password';
    input.type = show ? 'text' : 'password';
    toggle.setAttribute('aria-pressed', String(show));
    toggle.dataset.i18nAriaLabel = show ? 'auth.hide_password' : 'auth.show_password';
    toggle.setAttribute('aria-label', t(toggle.dataset.i18nAriaLabel));
    clear(toggle).append(icon(show ? 'eye-off' : 'eye'));
    refreshIcons();
  });
  const wrap = h('div', { class: 'password-wrap' });
  input.replaceWith(wrap);
  wrap.append(input, toggle);
  return wrap;
}
function enhancePasswordInputs(root = document) {
  root.querySelectorAll('.field input[type="password"]').forEach((input) => { if (!input.closest('.password-wrap')) passwordField(input); });
}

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
  enhancePasswordInputs();
  initSiteHeader();
  refreshIcons();
  applyTranslations();
}

/** Public header: disclosure menu on small screens (Escape / link click closes it) and current-section highlight. */
function initSiteHeader() {
  const header = document.querySelector('.site-header');
  const toggle = header?.querySelector('.nav-toggle');
  if (!header || !toggle) return;
  const setOpen = (open) => { header.classList.toggle('nav-open', open); toggle.setAttribute('aria-expanded', String(open)); };
  toggle.addEventListener('click', () => setOpen(!header.classList.contains('nav-open')));
  header.querySelectorAll('.site-nav a').forEach((a) => a.addEventListener('click', () => setOpen(false)));
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && header.classList.contains('nav-open')) { setOpen(false); toggle.focus(); } });
  const links = [...header.querySelectorAll('.site-nav a[href^="#"]')];
  const targets = links.map((a) => document.querySelector(a.getAttribute('href'))).filter(Boolean);
  if (!('IntersectionObserver' in window) || !targets.length) return;
  const seen = new Map();
  const observer = new IntersectionObserver((entries) => {
    entries.forEach((e) => seen.set(e.target.id, e.isIntersecting ? e.intersectionRatio : 0));
    const best = [...seen.entries()].sort((a, b) => b[1] - a[1])[0];
    links.forEach((a) => { const on = best && best[1] > 0 && a.getAttribute('href') === `#${best[0]}`; a.classList.toggle('is-active', on); if (on) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current'); });
  }, { rootMargin: '-30% 0px -55% 0px', threshold: [0, .1, .5] });
  targets.forEach((el) => observer.observe(el));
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
  const main = h('div', { class: 'content' });
  const title = h('h1', { id: 'page-title', class: 'title' });
  const crumbCurrent = h('span', { 'aria-current': 'page' });
  const ROLE_ICON = { doctor: 'stethoscope', lab: 'flask-conical', patient: 'user-round', admin: 'shield-check' };
  let menuButton;
  const isDrawer = () => window.matchMedia('(max-width: 1100px)').matches;
  const setNav = (open, { restoreFocus = false } = {}) => {
    shell.classList.toggle('nav-open', open);
    menuButton.setAttribute('aria-expanded', String(open));
    if (open && isDrawer()) requestAnimationFrame(() => (sidebar.querySelector('.nav a[aria-current]') || sidebar.querySelector('.nav a'))?.focus());
    if (!open && restoreFocus) menuButton.focus();
  };
  const sidebar = h('aside', { class: 'sidebar', id: 'workspace-navigation' },
    h('a', { class: 'brand', href: 'index.html', i18nAriaLabel: 'landing.title' }, h('span', { class: 'brand-mark' }, icon('shield-plus')), 'VIROCARE'),
    h('div', { class: 'sidebar-role' }, icon(ROLE_ICON[role] || 'user-round'), h('span', { i18n: `roles.${role}` })),
    h('nav', { class: 'workspace-nav', i18nAriaLabel: 'common.navigation' }, h('ul', { class: 'nav' }, navLinks)),
    h('div', { class: 'sidebar-foot' },
      h('div', { class: 'user-chip', title: user.email },
        h('span', { class: 'avatar', 'aria-hidden': 'true' }, String(user.username || '?').slice(0, 1)),
        h('div', { class: 'user-meta' }, h('span', { class: 'user-name ltr' }, bdi(user.username)), h('span', { class: 'user-role', i18n: `roles.${role}` }))),
      h('button', { class: 'btn btn-ghost btn-sm', type: 'button', onClick: () => logout() }, icon('log-out'), h('span', { class: 'logout-label', i18n: 'nav.logout' }))));
  const scrim = h('button', { class: 'scrim', type: 'button', tabindex: '-1', 'aria-hidden': 'true', onClick: () => setNav(false, { restoreFocus: true }) });
  const shell = h('div', { class: 'shell', dataset: { role } },
    sidebar, scrim,
    h('div', { class: 'workspace' },
      h('header', { class: 'topbar' },
        menuButton = h('button', { class: 'btn btn-ghost btn-icon menu-toggle', type: 'button', i18nAriaLabel: 'common.menu', 'aria-controls': 'workspace-navigation', 'aria-expanded': 'false', onClick: () => setNav(!shell.classList.contains('nav-open')) }, icon('menu')),
        h('nav', { class: 'crumbs', i18nAriaLabel: 'common.breadcrumb' },
          h('a', { class: 'crumb-root', href: 'index.html' }, 'VIROCARE'), icon('chevron-right'),
          h('span', { i18n: `roles.${role}` }), icon('chevron-right'), crumbCurrent),
        h('div', { class: 'topbar-actions' }, h('div', { 'data-lang-select': '' }), notificationBell())),
      h('main', { id: 'main-content', class: 'main', tabindex: '-1', 'aria-labelledby': 'page-title' }, h('div', { class: 'page-heading' }, title), main),
      h('footer', { class: 'workspace-foot', i18n: 'common.prototype_notice' })));
  root.replaceChildren(shell);
  shell.querySelectorAll('[data-lang-select]').forEach(renderLanguageSelector);
  enhancePasswordInputs(shell);
  document.addEventListener('keydown', (event) => {
    if (!shell.classList.contains('nav-open') || !isDrawer()) return;
    if (event.key === 'Escape') { setNav(false, { restoreFocus: true }); return; }
    if (event.key !== 'Tab') return;                       // keep keyboard focus inside the open drawer
    const items = [...sidebar.querySelectorAll('a[href], button:not([disabled])')];
    const first = items[0]; const last = items[items.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  });
  window.matchMedia('(min-width: 1101px)').addEventListener('change', (e) => { if (e.matches) setNav(false); });

  async function show(id, force = false) {
    const section = sections.find((s) => s.id === id) || sections[0];
    if (!force && section.id === current && main.dataset.loaded === section.id) return;
    current = section.id; main.dataset.loaded = section.id;
    navLinks.forEach((li) => { const a = li.firstChild; a.toggleAttribute('aria-current', a.dataset.section === current); if (a.hasAttribute('aria-current')) a.setAttribute('aria-current', 'page'); });
    title.dataset.i18n = section.labelKey; title.textContent = t(section.labelKey);
    crumbCurrent.dataset.i18n = section.labelKey; crumbCurrent.textContent = t(section.labelKey);
    setNav(false);
    clear(main);
    const container = h('section', { 'aria-labelledby': 'page-title' });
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
        n.params?.request_id && n.message_key.startsWith('notif_thread_')
          ? h('button', { class: 'btn btn-secondary btn-sm', type: 'button', i18n: 'notifications.open_thread', onClick: async () => {
            list.hidden = true; button.setAttribute('aria-expanded', 'false');
            try { await api.put(`/api/notifications/${n.id}/read`); await refresh(); } catch { /* opening the thread matters more */ }
            document.dispatchEvent(new CustomEvent('virocare:open-thread', { detail: { requestId: n.params.request_id } }));
          } }) : null,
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
