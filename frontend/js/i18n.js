// Internationalization: FR (default), AR (RTL), EN. JSON dictionaries, dotted keys, {param} interpolation.
export const SUPPORTED = ['fr', 'ar', 'en'];
const DEFAULT_LANG = 'fr';
const STORAGE_KEY = 'virocare_lang';
const LOCALE_TAG = { fr: 'fr-FR', ar: 'ar-u-nu-latn', en: 'en-GB' };   // Latin digits for medical values in Arabic
const NATIVE_NAME = { fr: 'Français', ar: 'العربية', en: 'English' };

let currentLang = DEFAULT_LANG;
let dictionary = {};
const warned = new Set();

export function getLanguage() { return currentLang; }
export function isRtl() { return currentLang === 'ar'; }

function storedLanguage() {
  try { const v = localStorage.getItem(STORAGE_KEY); return SUPPORTED.includes(v) ? v : DEFAULT_LANG; }
  catch { return DEFAULT_LANG; }
}

export async function loadTranslations(lang) {
  const url = new URL(`../locales/${lang}.json`, import.meta.url);
  const response = await fetch(url);
  if (!response.ok) throw new Error(`Cannot load translations for ${lang}`);
  return response.json();
}

/** Silent lookup (no warning): lets code probe for an optional translation. */
export function hasTranslation(key) {
  return typeof key.split('.').reduce((node, part) => (node && typeof node === 'object' ? node[part] : undefined), dictionary) === 'string';
}

export function translate(key, params) {
  let value = key.split('.').reduce((node, part) => (node && typeof node === 'object' ? node[part] : undefined), dictionary);
  if (typeof value !== 'string') {
    if (!warned.has(key)) { warned.add(key); console.warn(`[i18n] missing key: ${key}`); }
    return key;
  }
  // Interpolated values are wrapped in Unicode bidi isolates (FSI ... PDI) so a Latin name or a number
  // inside an Arabic sentence cannot reorder the surrounding text.
  if (params) value = value.replace(/\{(\w+)\}/g, (m, name) => (name in params ? `\u2068${params[name]}\u2069` : m));
  return value;
}
export const t = translate;

export function applyTranslations(root = document) {
  const paramsOf = (el) => { try { return el.dataset.i18nParams ? JSON.parse(el.dataset.i18nParams) : undefined; } catch { return undefined; } };
  root.querySelectorAll('[data-i18n]').forEach((el) => { el.textContent = translate(el.dataset.i18n, paramsOf(el)); });
  for (const attr of ['placeholder', 'title', 'aria-label', 'alt', 'content', 'data-label']) {
    const dataName = `i18n${attr.replace(/(^|-)(\w)/g, (m, d, c) => c.toUpperCase())}`;  // placeholder -> i18nPlaceholder
    root.querySelectorAll(`[data-i18n-${attr}]`).forEach((el) => el.setAttribute(attr, translate(el.dataset[dataName], paramsOf(el))));
  }
}

function applyDocumentSettings() {
  document.documentElement.lang = currentLang;
  document.documentElement.dir = isRtl() ? 'rtl' : 'ltr';
}

export async function setLanguage(lang) {
  if (!SUPPORTED.includes(lang)) lang = DEFAULT_LANG;
  dictionary = await loadTranslations(lang);
  currentLang = lang;
  try { localStorage.setItem(STORAGE_KEY, lang); } catch { /* ignore */ }
  applyDocumentSettings();
  applyTranslations();
  document.dispatchEvent(new CustomEvent('virocare:languagechange', { detail: { lang } }));
}

export async function initI18n() {
  await setLanguage(storedLanguage());
  document.querySelectorAll('[data-lang-select]').forEach(renderLanguageSelector);
}

export function renderLanguageSelector(container) {
  container.textContent = '';
  const label = document.createElement('label');
  label.className = 'sr-only';
  label.htmlFor = 'lang-select-' + Math.random().toString(36).slice(2, 7);
  label.dataset.i18n = 'common.language';
  label.textContent = translate('common.language');
  const select = document.createElement('select');
  select.id = label.htmlFor;
  select.className = 'lang-select-input';
  for (const code of SUPPORTED) {
    const option = new Option(NATIVE_NAME[code], code, false, code === currentLang);
    option.lang = code;
    select.add(option);
  }
  select.addEventListener('change', () => setLanguage(select.value));
  document.addEventListener('virocare:languagechange', () => { select.value = currentLang; });
  container.classList.add('lang-select');
  container.append(label, select);
}

// ---- locale-aware formatting ----
const tag = () => LOCALE_TAG[currentLang];
export function formatNumber(value, options) {
  return value === null || value === undefined ? '—' : new Intl.NumberFormat(tag(), options).format(value);
}
export function formatDate(value) {
  return value ? new Intl.DateTimeFormat(tag(), { dateStyle: 'medium' }).format(new Date(value)) : '—';
}
export function formatDateTime(value) {
  return value ? new Intl.DateTimeFormat(tag(), { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value)) : '—';
}
