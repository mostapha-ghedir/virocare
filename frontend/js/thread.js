// Doctor <-> laboratory conversation attached to a laboratory request (messages, issue reports, timeline).
// Everything is rendered with textContent (never HTML); the server enforces who may read or write.
import { api } from './api.js';
import { badge, errorKey, h, icon, mount, openDialog, refreshIcons, setBusy, statusBadge } from './app.js';
import { applyTranslations, formatDateTime, hasTranslation, t } from './i18n.js';
import { btn, ltr, testLabel } from './sections.js';

export const ISSUE_TYPES = ['sample_unsuitable', 'recollection_needed', 'info_missing', 'delay', 'other'];
const POLL_MS = 10000;

/** Localized text of a system event of the timeline. */
function eventText(m) {
  const p = m.params || {};
  switch (m.event) {
    case 'status_changed':
      return p.from === p.to ? t('thread.event.rescheduled')
        : t('thread.event.status_changed', { from: t(`status.request.${p.from}`), to: t(`status.request.${p.to}`) });
    case 'request_created': return t('thread.event.request_created', { test: testLabel(p.test_type) });
    case 'result_corrected': return t('thread.event.result_corrected', { revision: p.revision });
    case 'thread_resolved': return t(`thread.event.resolved_by_${p.by === 'lab' ? 'lab' : 'doctor'}`);
    default: return hasTranslation(`thread.event.${m.event}`) ? t(`thread.event.${m.event}`) : t('thread.event.generic');
  }
}

function renderMessage(m) {
  if (m.kind === 'system') {
    return h('div', { class: 'msg-system', dataset: { message: m.id } }, icon('git-commit-horizontal'), h('span', {}, eventText(m)),
      h('bdi', { class: 'muted' }, formatDateTime(m.created_at)));
  }
  return h('div', { class: `msg ${m.from_my_side ? 'msg-mine' : 'msg-other'} ${m.kind === 'issue' ? 'msg-issue' : ''}`, dataset: { message: m.id } },
    h('div', { class: 'msg-head' }, h('strong', {}, m.sender_label || ''), h('bdi', { class: 'muted' }, formatDateTime(m.created_at))),
    m.kind === 'issue' ? h('div', {}, badge(`thread.issue.${m.issue_type}`, 'warning', true)) : null,
    h('p', { class: 'prewrap' }, m.body));
}

/** Opens the conversation of a request. side = 'doctor' | 'lab'. onChange() is called on close (to refresh badges). */
export function openThread(requestId, side, onChange = () => {}) {
  const state = { lastId: 0, messages: [], meta: null, timer: null };
  const log = h('div', { class: 'thread-log', role: 'log', 'aria-live': 'polite', tabindex: '0' });
  const header = h('div', { class: 'thread-head' });
  const banner = h('div', { class: 'alert alert-error', hidden: true, role: 'alert' });
  const text = h('textarea', { name: 'body', rows: 3, maxlength: 4000, required: true, i18nPlaceholder: 'thread.placeholder', 'aria-label': t('thread.write') });
  const kind = side === 'lab' ? h('select', { name: 'issue', 'aria-label': t('thread.type') },
    h('option', { value: '', i18n: 'thread.plain_message' }), ISSUE_TYPES.map((i) => h('option', { value: i, i18n: `thread.issue.${i}` }))) : null;
  const recollectionNote = h('p', { class: 'disclaimer', hidden: true, i18n: 'thread.recollection_note' });
  const send = h('button', { class: 'btn', type: 'submit' }, icon('send'), h('span', { i18n: 'thread.send' }));
  const resolveBtn = btn('thread.resolve', async (e) => {
    const button = e.currentTarget; setBusy(button, true);
    try { await api.put(`/api/requests/${requestId}/thread/resolve`); await refresh(); } catch (err) { showError(err); } finally { setBusy(button, false); }
  }, { kind: 'teal', iconName: 'check-check' });
  const form = h('form', { class: 'thread-composer', novalidate: true },
    h('p', { class: 'disclaimer', i18n: side === 'doctor' ? 'thread.doctor_notice' : 'thread.lab_notice' }),
    kind ? h('div', { class: 'field' }, h('label', { i18n: 'thread.type' }), kind) : null, recollectionNote,
    h('div', { class: 'field' }, text), banner, h('div', { class: 'row between' }, send, resolveBtn));

  const { dialog, close } = openDialog({ titleKey: 'thread.title', wide: true, body: h('div', { class: 'stack' }, header, log, form) });

  function showError(err) {
    const key = errorKey(err);
    banner.dataset.i18n = key; banner.textContent = t(key); banner.hidden = false;
  }
  function drawHeader() {
    const m = state.meta; if (!m) return;
    const turn = m.awaiting ? (m.awaiting === side ? 'mine' : 'theirs') : null;
    mount(header, h('div', { class: 'row between' },
      h('div', { class: 'row' }, h('strong', {}, `#${m.request_id}`), ltr(m.patient_code), h('span', {}, testLabel(m.test_type)), statusBadge('request', m.request_status)),
      turn ? badge(turn === 'mine' ? 'thread.your_turn' : 'thread.their_turn', turn === 'mine' ? 'warning' : 'info', true) : badge('thread.nothing_pending', 'success', true)));
    resolveBtn.hidden = !m.awaiting;
    const closed = m.request_status === 'cancelled';
    text.disabled = send.disabled = closed; if (closed) { banner.dataset.i18n = 'errors.thread_closed'; banner.textContent = t('errors.thread_closed'); banner.hidden = false; }
  }
  function drawLog(scroll) {
    const nearBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 80;
    log.replaceChildren(...(state.messages.length ? state.messages.map(renderMessage) : [h('p', { class: 'muted', i18n: 'thread.empty' })]));
    applyTranslations(log); refreshIcons();
    if (scroll || nearBottom) log.scrollTop = log.scrollHeight;
  }
  async function refresh(first = false) {
    try {
      const data = await api.get(`/api/requests/${requestId}/thread`, { after_id: state.lastId });
      state.meta = data;
      if (data.messages.length) {
        state.messages.push(...data.messages);
        state.lastId = data.messages[data.messages.length - 1].id;
        drawLog(first || data.messages.some((m) => m.from_my_side));
        if (data.messages.some((m) => !m.from_my_side && m.kind !== 'system')) api.put(`/api/requests/${requestId}/thread/read`, { last_message_id: state.lastId }).catch(() => {});
      } else if (first) drawLog(true);
      drawHeader();
    } catch (err) { if (first) showError(err); }
  }
  async function submit(event) {
    event.preventDefault(); banner.hidden = true;
    if (!text.value.trim()) { text.focus(); return; }
    setBusy(send, true);
    try {
      const issue = kind ? kind.value : '';
      await api.post(`/api/requests/${requestId}/thread/messages`, { body: text.value, kind: issue ? 'issue' : 'message', issue_type: issue || null });
      text.value = ''; if (kind) { kind.value = ''; recollectionNote.hidden = true; }
      await refresh();
    } catch (err) { showError(err); } finally { setBusy(send, false); }
  }
  form.addEventListener('submit', submit);
  text.addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) form.requestSubmit(); });
  kind?.addEventListener('change', () => { recollectionNote.hidden = kind.value !== 'recollection_needed'; });
  const rerender = () => { if (dialog.isConnected) { drawLog(false); drawHeader(); } };
  document.addEventListener('virocare:languagechange', rerender);
  state.timer = setInterval(() => { if (!document.hidden) refresh(); }, POLL_MS);
  dialog.addEventListener('close', () => { clearInterval(state.timer); document.removeEventListener('virocare:languagechange', rerender); onChange(); });
  refresh(true).then(() => text.focus());
  return { close };
}

/** Button shown on requests: opens the conversation, with an unread counter and a 'your turn' dot. */
export function threadButton(r, side, reload) {
  const mine = r.awaiting === side;
  const unread = r.unread_messages || 0;
  return h('button', { class: `btn btn-sm btn-secondary thread-btn ${mine ? 'is-turn' : ''}`, type: 'button', dataset: { thread: r.id },
    onClick: () => openThread(r.id, side, reload) },
  icon('messages-square'), h('span', { i18n: 'thread.open' }),
  unread ? h('span', { class: 'count-pill', 'aria-label': t('thread.unread', { count: unread }) }, unread) : null,
  mine ? h('span', { class: 'turn-dot', title: t('thread.your_turn'), role: 'img', 'aria-label': t('thread.your_turn') }) : null);
}
