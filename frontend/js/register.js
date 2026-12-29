import { api } from './api.js';
import { handleForm, initPublicPage } from './app.js';

await initPublicPage();
const form = document.getElementById('register-form');
const groups = [...form.querySelectorAll('[data-roles]')];
const notice = document.getElementById('approval-notice');

/** Shows only the fields of the chosen role and disables the others (disabled fields are neither validated nor sent). */
function applyRole() {
  const role = form.elements.role.value;
  for (const g of groups) {
    const visible = g.dataset.roles.split(' ').includes(role);
    g.hidden = !visible;
    g.querySelectorAll('input, select, textarea').forEach((el) => { el.disabled = !visible; });
  }
  notice.hidden = role === 'patient';
}
form.querySelectorAll('input[name="role"]').forEach((r) => r.addEventListener('change', applyRole));
applyRole();

const optional = (v) => { const s = String(v ?? '').trim(); return s === '' ? undefined : s; };

handleForm(form, async (data) => {
  const role = String(data.get('role'));
  const payload = { role, username: String(data.get('username')), email: String(data.get('email')),
    password: String(data.get('password')), full_name: String(data.get('full_name')) };
  if (role === 'patient') {
    const year = optional(data.get('birth_year'));
    Object.assign(payload, { birth_year: year ? Number(year) : undefined, gender: optional(data.get('gender')), phone: optional(data.get('phone')) });
  } else if (role === 'doctor') {
    Object.assign(payload, { specialty: String(data.get('specialty')), license_number: String(data.get('license_number')) });
  } else {
    Object.assign(payload, { lab_name: String(data.get('lab_name')), address: String(data.get('address')),
      services: optional(data.get('services')), phone: optional(data.get('phone')),
      latitude: optional(data.get('latitude')) && Number(data.get('latitude')), longitude: optional(data.get('longitude')) && Number(data.get('longitude')) });
  }
  const result = await api.register(payload);
  window.location.replace(result.user.is_approved ? 'login.html?registered=1' : 'login.html?pending=1');
});
