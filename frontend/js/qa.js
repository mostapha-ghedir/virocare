// Ask a doctor: composer, tracking stepper and the answered-question archive. Public API only.
import { api } from './api.js';
import { bdi, h, handleForm, icon, refreshIcons, renderAsync, toast } from './app.js';
import { applyTranslations, formatDate, getLanguage, t } from './i18n.js';
import { paginate } from './pager.js';

const $ = (id) => document.getElementById(id);
const put = (el, ...n) => el.replaceChildren(...n.flat().filter(Boolean));
const CATEGORIES = [['', 'qa.all_categories'], ['general', 'qa.cat_general'], ['hiv', 'qa.cat_hiv'], ['hbv', 'qa.cat_hbv'], ['hcv', 'qa.cat_hcv']];

export function initQa() {
  const form = $('ask-form');
  if (!form) return;
  const text = $('q-text');
  const state = { page: 1, category: '', open: null, rows: [], tracked: null };

  // ---- composer: auto-grow and counter states ----
  function sync() {
    const n = text.value.trim().length;
    text.style.height = 'auto';
    text.style.height = `${text.scrollHeight + 2}px`;
    $('q-counter').textContent = String(text.value.length);
    const mode = !n ? 'idle' : n < 10 ? 'short' : text.value.length >= 900 ? 'near' : 'ok';
    $('q-status').dataset.state = mode;
  }
  text.addEventListener('input', sync);
  sync();

  const radios = [...form.querySelectorAll('input[type=radio][name=category]')];
  const select = $('q-cat');
  put(select, radios.map((r) => h('option', { value: r.value }, r.value)));
  form.addEventListener('change', () => { select.value = radios.find((r) => r.checked)?.value || 'general'; });
  select.addEventListener('change', () => { const hit = radios.find((r) => r.value === select.value); if (hit) hit.checked = true; });

  // ---- tracking: three steps driven by the real status ----
  function stepper(status) {
    const rejected = status === 'rejected';
    const reached = status === 'answered' || rejected ? 3 : status === 'pending' ? 2 : 0;
    const keys = ['qa.step_sent', 'qa.step_review', rejected ? 'qa.status_rejected' : 'qa.step_answer'];
    const names = ['inbox', 'stethoscope', rejected ? 'x' : 'check'];
    return h('ol', { class: `ad-steps${rejected ? ' is-rejected' : ''}` }, keys.map((key, i) => {
      const cls = status === 'pending' && i === 1 ? 'is-current' : i < reached ? 'is-done' : '';
      return h('li', { class: cls, ...(cls === 'is-current' ? { 'aria-current': 'step' } : {}) },
        h('span', { 'aria-hidden': 'true' }, icon(names[i])), h('strong', { i18n: key }),
        cls === 'is-current' ? h('small', { i18n: 'qa.status_pending' }) : null);
    }));
  }

  function renderTrack() {
    const q = state.tracked;
    put($('track-result'), stepper(q?.status),
      q?.text ? h('div', { class: 'ad-quote' }, h('strong', { i18n: 'qa.your_question' }), h('p', { class: 'prewrap', dir: 'auto' }, q.text)) : null,
      q?.answer ? h('div', { class: 'ad-quote is-answer' }, h('strong', { i18n: 'qa.answer' }), h('p', { class: 'prewrap', dir: 'auto' }, q.answer),
        h('small', {}, ...byline(q), ' — ', bdi(formatDate(q.answered_at)))) : null);
    applyTranslations($('track-result'));
    refreshIcons();
  }
  const byline = (q) => (q.answered_by_name
    ? [t('qa.answered_by', { name: q.answered_by_name }), q.answered_by_specialty ? [' — ', bdi(q.answered_by_specialty)] : null].flat(2).filter(Boolean)
    : [t('qa.answered_anonymous')]);

  handleForm($('track-form'), async (data) => {
    state.tracked = null; renderTrack(); // never leave a previous code's answer on screen
    state.tracked = await api.publicGet(`/api/public/questions/track/${encodeURIComponent(String(data.get('token')).trim())}`);
    renderTrack();
  });

  handleForm(form, async (data) => {
    const question = String(data.get('text'));
    const result = await api.post('/api/public/questions', { text: question, category: select.value || 'general', language: getLanguage(), website: data.get('website') || null });
    const copy = h('button', { class: 'ad-copy', type: 'button' });
    const label = (done) => { put(copy, icon(done ? 'check' : 'copy'), h('span', { i18n: done ? 'qa.copied' : 'qa.copy' })); copy.classList.toggle('is-done', done); refreshIcons(); };
    copy.addEventListener('click', async () => {
      try { await navigator.clipboard.writeText(result.token); label(true); setTimeout(() => label(false), 2000); } catch { toast(t('errors.generic'), 'error'); }
    });
    label(false);
    const thanks = h('div', { id: 'ask-thanks', class: 'ad-thanks', role: 'status' },
      h('h3', { i18n: 'qa.thanks_title' }), h('p', { i18n: 'qa.thanks_text' }), h('strong', { i18n: 'qa.token_label' }),
      h('div', { class: 'ad-token' }, h('code', { id: 'issued-token', dir: 'ltr' }, result.token), copy),
      
      h('button', { class: 'btn btn-secondary btn-sm', type: 'button', onClick: () => { thanks.remove(); form.hidden = false; form.reset(); select.value = 'general'; sync(); text.focus(); } },
        h('span', { i18n: 'qa.ask_another' })));
    form.hidden = true;
    form.after(thanks);
    applyTranslations(thanks); refreshIcons();
    $('track-form').elements.token.value = result.token;
    state.tracked = { status: result.status, text: question.trim() };
    renderTrack();
  });

  // ---- archive ----
  const search = $('qa-search');
  function reset() { search.value = ''; state.category = ''; state.page = 1; load(); }

  function toggle(id) {
    state.open = state.open === id ? null : id;
    $('qa-list').querySelectorAll('article').forEach((item) => {
      const on = Number(item.dataset.id) === state.open;
      item.classList.toggle('is-open', on);
      item.querySelector('button').setAttribute('aria-expanded', String(on));
      item.querySelector('.ad-body').inert = !on;
    });
  }

  function render() {
    const host = $('qa-list');
    const q = search.value.trim().toLowerCase();
    const rows = state.rows.filter((r) => !q || `${r.text} ${r.answer} ${r.answered_by_name || ''}`.toLowerCase().includes(q));
    if (!rows.length) {
      put(host, h('div', { class: 'ad-empty' }, icon('search-x'), h('p', { i18n: 'states.empty' }),
        q || state.category ? h('button', { class: 'btn btn-secondary btn-sm', type: 'button', onClick: reset }, h('span', { i18n: 'landing.reset_filters' })) : null));
    } else {
      const { slice, nav } = paginate(rows, state, 5, render, 'qa-library');
      put(host, slice.map((r) => {
        const open = state.open === r.id;
        const body = h('div', { class: 'ad-body', id: `qa-answer-${r.id}` }, h('div', {},
          h('p', { class: 'ad-who' }, ...byline(r)), h('p', { class: 'prewrap', dir: 'auto', lang: r.language }, r.answer)));
        body.inert = !open;
        return h('article', { class: open ? 'is-open' : '', dataset: { id: String(r.id) } },
          h('h4', {}, h('button', { type: 'button', 'aria-expanded': String(open), 'aria-controls': `qa-answer-${r.id}`, onClick: () => toggle(r.id) },
            h('span', {}, h('small', {}, h('span', { i18n: `qa.cat_${r.category}` }), bdi(formatDate(r.answered_at))),
              h('span', { dir: 'auto', lang: r.language }, r.text)), icon('chevron-down'))),
          body);
      }), nav);
    }
    applyTranslations(host); refreshIcons();
  }

  function chips() {
    put($('qa-chips'), CATEGORIES.map(([value, key]) => h('button', { type: 'button', 'aria-pressed': String(state.category === value),
      onClick: () => { state.category = value; state.page = 1; load(); } }, h('span', { i18n: key }))));
    applyTranslations($('qa-chips'));
  }

  async function load() {
    chips();
    const category = state.category;
    await renderAsync($('qa-list'), () => api.publicGet('/api/public/questions', { category }),
      (rows) => { if (category === state.category) { state.rows = rows; queueMicrotask(render); } return h('div'); });
  }

  search.addEventListener('input', () => { state.page = 1; render(); });
  document.addEventListener('virocare:languagechange', () => { renderTrack(); load(); });
  renderTrack();
  load();
}
