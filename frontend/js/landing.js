// Public landing page: every list comes from the backend; nothing is hard-coded.
import { api } from './api.js';
import { bdi, h, handleForm, icon, initPublicPage, mount, refreshIcons, renderAsync, toast } from './app.js';
import { applyTranslations, formatDate, getLanguage, t } from './i18n.js';

await initPublicPage();

const CATEGORY_KEYS = new Set(['hiv', 'hbv', 'hcv', 'monitoring', 'privacy']);   // others (admin-defined) are shown as written
const pick = (item, base) => item[`${base}_${getLanguage()}`] || item[`${base}_fr`] || '';
const memo = (loader) => { let p; return () => (p ??= loader().catch((e) => { p = undefined; throw e; })); };
const sections = [];            // re-rendered when the language changes
function section(containerId, loader, render, emptyKey) {
  const el = document.getElementById(containerId);
  const get = memo(loader);
  const run = () => renderAsync(el, get, render, { emptyKey });
  sections.push(run);
  return run();
}
document.addEventListener('virocare:languagechange', () => sections.forEach((run) => run()));

// ---------------------------------------------------------------- articles
const excerpt = (text, max = 150) => { const clean = String(text || '').replace(/\s+/g, ' ').trim(); return clean.length > max ? `${clean.slice(0, max).trimEnd()}…` : clean; };
section('articles-list', () => api.publicGet('/api/public/content').then((rows) => rows.filter((r) => !r.video_url)),
  (items) => h('div', { class: 'grid cols-3' }, items.map((a) => h('article', { class: 'card article-card' },
    h('div', { class: 'card-meta' },
      h('span', { class: 'badge badge-teal', ...(CATEGORY_KEYS.has(a.category) ? { i18n: `landing.cat_${a.category}` } : {}) }, CATEGORY_KEYS.has(a.category) ? null : a.category),
      a.created_at ? h('span', { class: 'post-meta' }, bdi(formatDate(a.created_at))) : null),
    h('h3', {}, pick(a, 'title')),
    h('p', { class: 'excerpt' }, excerpt(pick(a, 'content'))),
    h('button', { class: 'btn btn-secondary btn-sm', type: 'button', onClick: () => openModal(
      h('h2', {}, pick(a, 'title')),
      h('p', { class: 'muted' }, bdi(formatDate(a.created_at)), ` · ⏱ ${Math.max(1, Math.ceil(pick(a, 'content').split(/\s+/).length / 200))} min`),
      pick(a, 'content').split(/\n+/).map((para) => h('p', {}, para))) }, h('span', { i18n: 'landing.read_more' }))))));
function openModal(...children) {
  const d = h('dialog', { class: 'reader' }, h('button', { class: 'btn btn-ghost btn-sm', type: 'button', onClick: () => d.close() }, '✕'), ...children);
  d.addEventListener('close', () => d.remove());
  document.body.append(d); d.showModal(); applyTranslations(d);
}

// ---------------------------------------------------------------- laboratories
const osm = (lat, lon) => `https://www.openstreetmap.org/?mlat=${lat}&mlon=${lon}#map=16/${lat}/${lon}`;
section('labs-list', () => api.publicGet('/api/public/labs'),
  (labs) => {
    const where = (l) => (typeof l.latitude === 'number' && typeof l.longitude === 'number' ? `${l.latitude},${l.longitude}` : l.address);
    const src = (l) => `https://maps.google.com/maps?q=${encodeURIComponent(where(l))}&z=15&output=embed`;
    const map = h('iframe', { class: 'lab-map', title: 'map', loading: 'lazy', src: src(labs[0]) });
    const cards = labs.map((lab) => h('article', { class: 'card stack laboratory-card', tabindex: '0',
      onClick: () => { map.src = src(lab); cards.forEach((c) => c.classList.toggle('selected', c === cards[labs.indexOf(lab)])); },
      onKeydown: (e) => { if (e.key === 'Enter') e.currentTarget.click(); } },
    h('h3', {}, icon('flask-conical'), ' ', lab.lab_name),
    h('div', { class: 'lab-line' }, icon('map-pin'), h('span', {}, h('strong', { i18n: 'landing.address' }), ': ', lab.address)),
    lab.phone ? h('div', { class: 'lab-line' }, icon('phone'), h('span', { class: 'ltr' }, lab.phone)) : null,
    lab.services ? h('div', { class: 'lab-line' }, icon('list-checks'), h('span', {}, h('strong', { i18n: 'landing.services' }), ': ', lab.services)) : null,
    // A map link is shown only when the laboratory registered real coordinates (nothing is invented).
    typeof lab.latitude === 'number' && typeof lab.longitude === 'number'
      ? h('a', { href: osm(lab.latitude, lab.longitude), target: '_blank', rel: 'noopener noreferrer', i18n: 'landing.open_map' }) : null));
    const search = h('input', { type: 'search', class: 'lab-search', placeholder: '🔎', 'aria-label': 'search', onInput: (e) => {
      const q = e.target.value.toLowerCase();
      cards.forEach((c) => { c.hidden = !c.textContent.toLowerCase().includes(q); }); } });
    return h('div', { class: 'lab-explorer' }, h('div', { class: 'stack lab-side' }, search, cards), map);
  });

// ---------------------------------------------------------------- videos (official external pages)
section('videos-list', () => api.publicGet('/api/public/videos'),
  (videos) => h('div', { class: 'grid cols-3 videos-grid' }, videos.map((v) => h('article', { class: 'card link-card video-card' },
    h('div', { class: 'video-thumb', 'aria-hidden': 'true' }, icon('play-circle')),
    h('h3', {}, pick(v, 'title')),
    h('span', { class: 'muted ltr' }, new URL(v.video_url).hostname),
    v.video_url.includes('/api/public/media/') ? h('button', { class: 'btn btn-primary btn-sm', type: 'button',
      onClick: () => openModal(h('h2', {}, pick(v, 'title')), h('video', { controls: '', autoplay: '', src: v.video_url })) },
      icon('play-circle'), h('span', { i18n: 'landing.watch_video' })) :
    h('a', { class: 'btn btn-secondary btn-sm', href: v.video_url, target: '_blank', rel: 'noopener noreferrer' },
      icon('external-link'), h('span', { i18n: 'landing.watch_video' })),
    v.video_url.includes('/api/public/media/') ? null : h('span', { class: 'muted', i18n: 'landing.external_notice' })))));

// ---------------------------------------------------------------- public questions: answered list
const filter = document.getElementById('qa-filter');
const qaList = document.getElementById('qa-list');
const byline = (q) => (q.answered_by_name
  ? [t('qa.answered_by', { name: q.answered_by_name }), q.answered_by_specialty ? [' · ', bdi(q.answered_by_specialty)] : null]
  : [t('qa.answered_anonymous')]);
async function loadAnswered() {
  await renderAsync(qaList, () => api.publicGet('/api/public/questions', { category: filter.value }),
    // Return cards directly. An unnecessary wrapper here used to combine with the
    // generic section-card sizing rule and made the vertical flow dependent on a
    // nested grid item's intrinsic height.
    (rows) => rows.map((q) => h('article', { class: 'card qa-card' },
      h('div', { class: 'qa-card-topline' },
        h('span', { class: 'badge badge-teal', i18n: `qa.cat_${q.category}` }),
        h('span', { class: 'badge' }, q.language.toUpperCase())),
      h('h4', { class: 'qa-card-question prewrap', lang: q.language, dir: q.language === 'ar' ? 'rtl' : 'ltr' }, q.text),
      h('p', { class: 'qa-card-answer prewrap', lang: q.language, dir: q.language === 'ar' ? 'rtl' : 'ltr' }, q.answer),
      h('footer', { class: 'qa-card-meta muted' }, ...byline(q), ' · ', bdi(formatDate(q.answered_at))))));
}
filter.addEventListener('change', loadAnswered);
document.addEventListener('virocare:languagechange', loadAnswered);
loadAnswered();

// ---------------------------------------------------------------- ask a question
const askForm = document.getElementById('ask-form');
const askCard = document.getElementById('ask-card');
handleForm(askForm, async (data) => {
  const result = await api.post('/api/public/questions', {
    text: data.get('text'), category: data.get('category'), language: getLanguage(), website: data.get('website') || null });
  const code = h('div', { class: 'code-box', id: 'issued-token' }, result.token);
  const copy = h('button', { class: 'btn btn-secondary btn-sm', type: 'button', onClick: async () => {
    try { await navigator.clipboard.writeText(result.token); toast(t('qa.copied'), 'success'); } catch { toast(t('errors.generic'), 'error'); } } },
    icon('copy'), h('span', { i18n: 'qa.copy' }));
  mount(askCard, h('div', { class: 'stack', id: 'ask-thanks', role: 'status' },
    h('h3', {}, icon('check-circle-2'), ' ', h('span', { i18n: 'qa.thanks_title' })),
    h('p', { i18n: 'qa.thanks_text' }),
    h('div', {}, h('strong', { i18n: 'qa.token_label' })), code, copy,
    h('p', { class: 'disclaimer', i18n: 'qa.token_hint' })));
  document.getElementById('track-form').elements.token.value = result.token;
});

// ---------------------------------------------------------------- follow a question
const trackResult = document.getElementById('track-result');
handleForm(document.getElementById('track-form'), async (data) => {
  const q = await api.publicGet(`/api/public/questions/track/${encodeURIComponent(String(data.get('token')).trim())}`);
  const statusKey = { pending: 'qa.status_pending', answered: 'qa.status_answered', rejected: 'qa.status_rejected' }[q.status];
  mount(trackResult, h('div', { class: 'stack' },
    h('div', { class: `alert ${q.status === 'answered' ? 'alert-success' : q.status === 'rejected' ? 'alert-error' : 'alert-info'}` },
      h('span', { i18n: statusKey })),
    h('div', {}, h('strong', { i18n: 'qa.your_question' })), h('p', { class: 'prewrap' }, q.text),
    q.answer ? [h('div', {}, h('strong', { i18n: 'qa.answer' })), h('p', { class: 'prewrap' }, q.answer),
      h('p', { class: 'muted' }, q.answered_by_name ? t('qa.answered_by', { name: q.answered_by_name }) : t('qa.answered_anonymous'), ' · ', bdi(formatDate(q.answered_at)))] : null));
});
refreshIcons(); applyTranslations();
