import { api, tokenStore, setUnauthorizedHandler } from './api.js';

export const ROLE_HOME = {
  patient: 'patient_dashboard.html', doctor: 'doctor_dashboard.html',
  lab: 'lab_dashboard.html', admin: 'admin_dashboard.html',
};
const ALLOWED_NEXT = new Set(Object.values(ROLE_HOME));

let cachedUser = null;

/** Only same-site dashboard file names are accepted as redirect targets (prevents open redirects). */
export function safeNext(value) {
  return typeof value === 'string' && ALLOWED_NEXT.has(value) ? value : null;
}

export async function login(identifier, password) {
  const { access_token: token } = await api.login(identifier, password);
  tokenStore.set(token);
  cachedUser = null;
  return currentUser();
}

export async function currentUser(force = false) {
  if (!tokenStore.get()) return null;
  if (!cachedUser || force) cachedUser = await api.get('/api/auth/me');
  return cachedUser;
}

export function logout(reason) {
  tokenStore.clear();
  cachedUser = null;
  window.location.replace(reason ? `login.html?${reason}=1` : 'login.html');
}

/** Guard for protected pages. Redirects (and never resolves) when access is not allowed. */
export async function requireRole(roles) {
  const here = window.location.pathname.split('/').pop();
  let user = null;
  try { user = await currentUser(); } catch { user = null; }
  if (!user) {
    window.location.replace(`login.html?next=${encodeURIComponent(here)}`);
    return new Promise(() => {});
  }
  if (!roles.includes(user.role)) {
    window.location.replace(ROLE_HOME[user.role] || 'login.html');
    return new Promise(() => {});
  }
  return user;
}

// Any 401 on an authenticated call (expired token, deactivated account) ends the session.
setUnauthorizedHandler(() => {
  if (!window.location.pathname.endsWith('login.html')) logout('expired');
});
