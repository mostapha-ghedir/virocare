// Form building blocks shared by all dashboards.
import { api } from './api.js';
import { errorKey, fieldErrorKeys, h, handleForm, icon, openDialog, passwordField, refreshIcons, setBusy, showFieldErrors, toast } from './app.js';
import { applyTranslations, t } from './i18n.js';

let counter = 0;

/** field({name, labelKey, type, required, options:[{value,label|labelKey}], hintKey, min, max, step, rows}) */
export function field(spec) {
  const id = `f-${spec.name}-${++counter}`;
  const common = { id, name: spec.name, required: spec.required, min: spec.min, max: spec.max, step: spec.step,
                   maxlength: spec.maxlength, minlength: spec.minlength, autocomplete: spec.autocomplete, value: spec.type === 'textarea' || spec.type === 'select' ? null : spec.value };
  let control;
  if (spec.type === 'select') {
    control = h('select', common, spec.placeholderKey ? h('option', { value: '', i18n: spec.placeholderKey }) : null,
      (spec.options || []).map((o) => h('option', { value: o.value, ...(o.labelKey ? { i18n: o.labelKey } : {}) }, o.label)));
    if (spec.value !== undefined) control.value = spec.value;
  } else if (spec.type === 'textarea') {
    control = h('textarea', { ...common, rows: spec.rows || 3 }, spec.value || '');
  } else if (spec.type === 'checkbox') {
    control = h('input', { ...common, type: 'checkbox', value: 'true' });
    if (spec.value) control.checked = true;
    return h('div', { class: 'field field-check' }, h('label', { for: id, class: 'row' }, control, h('span', { i18n: spec.labelKey })),
      h('span', { class: 'error-text', 'data-error-for': spec.name }));
  } else {
    control = h('input', { ...common, type: spec.type || 'text' });
  }
  const wrapper = h('div', { class: 'field', hidden: spec.hidden }, h('label', { for: id, i18n: spec.labelKey }), control,
    spec.hintKey ? h('span', { class: 'hint', i18n: spec.hintKey }) : null,
    h('span', { class: 'error-text', 'data-error-for': spec.name }));
  if (spec.type === 'password') passwordField(control);      // show/hide control
  return wrapper;
}

/** Opens a dialog containing a validated form. onSubmit(formData) may throw ApiError (shown on fields / banner).
 *  Resolves true if submitted successfully, false if dismissed. */
export function formDialog({ titleKey, fields, submitKey = 'common.save', intro, onSubmit, successKey }) {
  return new Promise((resolve) => {
    let done = false;
    const form = h('form', { class: 'stack', novalidate: true },
      intro || null,
      fields,
      h('div', { class: 'alert alert-error', 'data-form-error': '', hidden: true, role: 'alert' }),
      h('div', { class: 'row', style: null },
        h('button', { class: 'btn', type: 'submit', i18n: submitKey }),
        h('button', { class: 'btn btn-secondary', type: 'button', i18n: 'common.cancel', onClick: () => close() })));
    const { dialog, close } = openDialog({ titleKey, body: form });
    handleForm(form, async (data) => {
      await onSubmit(data);
      done = true;
      if (successKey) toast(t(successKey), 'success');
      close();
    });
    dialog.addEventListener('close', () => resolve(done));
    form.querySelector('input, select, textarea')?.focus();
  });
}

/** Runs an API action from a button: busy state, success toast, error toast. Returns true on success. */
export async function runAction(button, fn, successKey) {
  if (button) setBusy(button, true);
  try {
    await fn();
    if (successKey) toast(t(successKey), 'success');
    return true;
  } catch (error) {
    toast(t(errorKey(error)), 'error');
    return false;
  } finally {
    if (button) setBusy(button, false);
  }
}

export const num = (v) => (v === '' || v === null || v === undefined ? null : Number(v));
export const text = (v) => { const s = String(v ?? '').trim(); return s === '' ? null : s; };
export { api, applyTranslations, fieldErrorKeys, icon, refreshIcons, showFieldErrors };
