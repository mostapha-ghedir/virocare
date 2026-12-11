import { currentUser, login, ROLE_HOME, safeNext } from './auth.js';
import { handleForm, initPublicPage } from './app.js';
import { t } from './i18n.js';

await initPublicPage();
const params = new URLSearchParams(window.location.search);
const notice = document.getElementById('notice');
const messages = { expired: 'auth.session_expired', registered: 'auth.register_success', pending: 'auth.register_pending_approval' };
for (const [param, key] of Object.entries(messages)) {
  if (params.has(param)) { notice.dataset.i18n = key; notice.textContent = t(key); notice.hidden = false; }
}

// Already signed in? go straight to the right dashboard.
try { const user = await currentUser(); if (user) window.location.replace(ROLE_HOME[user.role]); } catch { /* not signed in */ }

handleForm(document.getElementById('login-form'), async (data) => {
  const user = await login(String(data.get('identifier')), String(data.get('password')));
  window.location.replace(safeNext(params.get('next')) || ROLE_HOME[user.role]);
});
