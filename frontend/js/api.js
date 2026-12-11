// Centralized API client. Every network call in the app goes through this file.
import config from './config.js';

const TOKEN_KEY = 'virocare_token';
const TIMEOUT_MS = 20000;

// Bearer token lives in sessionStorage only (cleared when the tab closes). Nothing else is stored:
// no medical data and no credentials. Residual XSS risk is documented in docs/security.md.
export const tokenStore = {
  get() { try { return sessionStorage.getItem(TOKEN_KEY); } catch { return null; } },
  set(token) { try { sessionStorage.setItem(TOKEN_KEY, token); } catch { /* storage unavailable */ } },
  clear() { try { sessionStorage.removeItem(TOKEN_KEY); } catch { /* ignore */ } },
};

export function apiBase() {
  if (config.apiBase) return config.apiBase.replace(/\/$/, '');
  const { protocol, hostname, port } = window.location;
  return port === '5500' ? `${protocol}//${hostname}:8000` : '';
}

export class ApiError extends Error {
  constructor(status, code, message, details = []) {
    super(message || code);
    this.name = 'ApiError';
    this.status = status;   // 0 = network error / timeout
    this.code = code;       // stable machine code, translated via i18n "errors.<code>"
    this.details = details; // [{field, code, message}] for 422
  }
}

let unauthorizedHandler = null;
export function setUnauthorizedHandler(fn) { unauthorizedHandler = fn; }

function buildUrl(path, query) {
  const url = new URL(apiBase() + path, window.location.origin);
  for (const [k, v] of Object.entries(query || {})) {
    if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, String(v));
  }
  return apiBase() ? url.toString() : url.pathname + url.search;
}

async function request(method, path, { body, form, query, auth = true } = {}) {
  const headers = { Accept: 'application/json' };
  let payload;
  if (form) { payload = new URLSearchParams(form); }                 // OAuth2 login is form-encoded
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body); }
  const token = tokenStore.get();
  if (auth && token) headers.Authorization = `Bearer ${token}`;

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  let response;
  try {
    response = await fetch(buildUrl(path, query), { method, headers, body: payload, signal: controller.signal });
  } catch {
    throw new ApiError(0, 'network_error', 'Network error');
  } finally {
    clearTimeout(timer);
  }

  if (response.status === 204) return null;
  let data = null;
  try { data = await response.json(); } catch { /* non-JSON body */ }

  if (!response.ok) {
    const err = data && data.error ? data.error : {};
    const apiError = new ApiError(response.status, err.code || 'http_error', err.message, err.details || []);
    if (response.status === 401 && auth && token && unauthorizedHandler) unauthorizedHandler(apiError);
    throw apiError;
  }
  return data;
}

export const api = {
  get: (path, query) => request('GET', path, { query }),
  post: (path, body) => request('POST', path, { body }),
  put: (path, body) => request('PUT', path, { body: body === undefined ? {} : body }),
  del: (path) => request('DELETE', path),
  // unauthenticated / special calls
  login: (username, password) => request('POST', '/api/auth/login', { form: { username, password }, auth: false }),
  register: (payload) => request('POST', '/api/auth/register', { body: payload, auth: false }),
  publicGet: (path, query) => request('GET', path, { query, auth: false }),
};
