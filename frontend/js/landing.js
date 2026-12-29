// Public landing page. Every list comes from the backend; nothing is hard-coded.
//
// Three priority sections, three interaction models (see css/public.css):
//   1. KNOWLEDGE HUB  — a medical journal: masthead tabs, featured study, story rails
//   2. CONSULTATION   — a care desk: composer (writing surface) → journey timeline → answer library
//   3. LAB FINDER     — discovery rail + atelier map + selected-laboratory dossier
// The videos section keeps its in-page theatre (thumbnails → player in the page).
import { api } from './api.js';
import { bdi, h, handleForm, icon, initPublicPage, mount, refreshIcons, renderAsync, toast } from './app.js';
import { paginate } from './pager.js';
import { applyTranslations, formatDate, formatDateTime, getLanguage, t } from './i18n.js';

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

const categoryLabel = (c) => (CATEGORY_KEYS.has(c) ? t(`landing.cat_${c}`) : c);
const CATEGORY_ORDER = ['hiv', 'hbv', 'hcv', 'general', 'monitoring', 'privacy'];
const orderedCategories = (items) => [...new Set(items.map((i) => i.category).filter(Boolean))]
  .sort((a, b) => (CATEGORY_ORDER.indexOf(a) + 1 || 99) - (CATEGORY_ORDER.indexOf(b) + 1 || 99));
const readingMinutes = (text) => Math.max(1, Math.ceil(String(text || '').trim().split(/\s+/).length / 200));
const monogram = (...parts) => [...String(parts.find((p) => p && String(p).trim()) || '•').replace(/[^\p{L}\p{N}]/gu, '')][0]?.toUpperCase() || '•';
const excerpt = (text, max = 150) => {
  const clean = String(text || '').replace(/\s+/g, ' ').trim();
  return clean.length > max ? `${clean.slice(0, max).trimEnd()}…` : clean;
};
const readTime = (text) => t('landing.read_time', { n: readingMinutes(text) });
/** replaceChildren() stringifies null/undefined, so drop empty slots first. */
const fill = (el, ...nodes) => { el.replaceChildren(...nodes.flat().flatMap((n) => (n === null || n === undefined || n === false ? [] : [n]))); return el; };

// ================================================================ 1. KNOWLEDGE HUB (editorial)
const HUB = { items: [], filter: '', page: 1, host: null };

/** A generated scientific figure (inline SVG, no external assets): a pulse trace over a living surface. */
function plateFigure() {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 320 150');
  svg.setAttribute('role', 'presentation');
  svg.setAttribute('aria-hidden', 'true');
  const add = (tag, attrs) => { const el = document.createElementNS('http://www.w3.org/2000/svg', tag); for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v); svg.append(el); return el; };
  add('path', { class: 'plate-ghost', d: 'M0 104 H58 l14-26 16 50 18-40 12 16 H318' });
  add('path', { class: 'plate-trace', d: 'M0 86 H44 l12-30 18 60 20-52 14 22 H206 l12-16 14 26 16-42 16 50 14-28 h42' });
  add('circle', { class: 'plate-dot', cx: '286', cy: '90', r: '4.5' });
  add('circle', { class: 'plate-pulse', cx: '286', cy: '90', r: '9' });
  add('path', { class: 'plate-ghost', d: 'M286 90 V150' });
  return svg;
}

function hubTab(label, count, active, onClick) {
  return h('button', { class: `hub-tab${active ? ' is-active' : ''}`, type: 'button', 'aria-pressed': String(Boolean(active)), onClick },
    h('span', {}, label), h('span', { class: 'tab-count' }, String(count)));
}

function storyCard(a, index, variant) {
  const title = pick(a, 'title');
  const text = pick(a, 'content');
  const open = () => openReader(a);
  const head = h('div', { class: 'story-top' },
    h('span', { class: 'story-cat' }, categoryLabel(a.category)),
    );
  const foot = h('div', { class: 'story-foot' },
    a.created_at ? h('span', {}, bdi(formatDate(a.created_at))) : null,
    h('span', {}, readTime(text)),
    h('span', { class: 'more' }, h('span', {}, t('landing.read_more')), icon('arrow-right')));

  if (variant === 'plate') {
    return h('button', { class: 'story story--plate', type: 'button', onClick: open },
      h('span', { class: 'story-plate', 'aria-hidden': 'true' }, h('span', { class: 'story-glyph' }, categoryLabel(a.category))),
      h('span', { class: 'story-body' }, head, h('span', { class: 'story-title' }, title),
        h('span', { class: 'story-excerpt' }, excerpt(text, 110)), foot));
  }
  if (variant === 'index') {
    return h('button', { class: 'story story--index', type: 'button', onClick: open },
      h('span', { class: 'story-body' },
        h('div', { class: 'story-top' }, h('span', { class: 'story-cat' }, categoryLabel(a.category))),
        h('span', { class: 'story-title' }, title), h('span', { class: 'story-excerpt' }, excerpt(text, 130)), foot));
  }
  return h('button', { class: 'story story--compact', type: 'button', onClick: open },
    head, h('span', { class: 'story-title' }, title), foot);
}

/** The featured study: the first article of the current selection. */
function featureStudy(a) {
  const title = pick(a, 'title');
  const text = pick(a, 'content');
  return h('article', { class: 'feature-study' },
    h('div', { class: 'feature-copy' },
      h('span', { class: 'feature-flag' }, icon('bookmark'), h('span', {}, categoryLabel(a.category))),
      h('h3', { class: 'feature-title' }, title),
      h('p', { class: 'feature-lead' }, excerpt(text, 210)),
      h('div', { class: 'feature-facts' },
        h('span', {}, icon('tag'), categoryLabel(a.category)),
        a.created_at ? h('span', {}, icon('calendar'), bdi(formatDate(a.created_at))) : null,
        h('span', {}, icon('clock'), readTime(text))),
      h('div', { class: 'feature-actions' },
        h('button', { class: 'btn btn-lg', type: 'button', onClick: () => openReader(a) },
          icon('book-open'), h('span', {}, t('landing.read_more'))))),
    h('div', { class: 'feature-plate' }, plateFigure(),
      h('span', { class: 'plate-caption' }, `VIROCARE · ${categoryLabel(a.category)}`)));
}

function renderHub() {
  const items = HUB.items;
  const visible = items.filter((a) => !HUB.filter || a.category === HUB.filter);
  const medical = (a) => (['hiv', 'hbv', 'hcv'].includes(a.category) ? 0 : 1);
  const { slice, nav } = paginate([...visible].sort((a, b) => medical(a) - medical(b)), HUB, 6, renderHub, 'articles');
  const [lead, ...rest] = slice;
  // balanced magazine split: featured + 2 wide stories, the rest in the journal rail
  const gridCount = rest.length >= 3 ? 2 : rest.length;
  const gridItems = rest.slice(0, gridCount);
  const rail = rest.slice(gridCount);

  const masthead = h('div', { class: 'hub-masthead' },
    h('div', { class: 'hub-filters', role: 'group', 'aria-label': t('landing.articles_title') },
      hubTab(t('qa.all_categories'), items.length, !HUB.filter, () => { HUB.filter = ''; HUB.page = 1; renderHub(); }),
      orderedCategories(items).map((c) => hubTab(categoryLabel(c), items.filter((a) => a.category === c).length,
        HUB.filter === c, () => { HUB.filter = c; HUB.page = 1; renderHub(); }))));

  if (!lead) { fill(HUB.host, masthead, h('div', { class: 'state' }, t('states.empty'))); return; }

  const variants = ['plate', 'index', 'plate', 'index'];
  const grid = gridItems.length
    ? h('div', { class: 'hub-stories' }, gridItems.map((a, i) =>
      h('article', { class: 'story-cell' }, storyCard(a, i + 1, variants[i % variants.length]))))
    : null;

  const railBlock = rail.length
    ? h('aside', { class: 'hub-rail' },
      h('div', { class: 'hub-rail-list' }, rail.map((a, i) =>
        h('article', { class: 'story-cell' }, storyCard(a, i + gridItems.length + 1, 'compact')))),
      h('p', { class: 'disclaimer', i18n: 'landing.disclaimer' }))
    : null;

  fill(HUB.host, masthead,
    h('div', { class: 'hub-grid' },
      h('div', { class: 'hub-main' }, featureStudy(lead), grid),
      railBlock), nav);
  applyTranslations(HUB.host);
  refreshIcons();
}

/** The reading experience: a focused reader dialog with editorial typography. */
function openReader(a) {
  const title = pick(a, 'title');
  const paragraphs = pick(a, 'content').split(/\n+/).map((p) => p.trim()).filter(Boolean);
  const body = h('div', { class: 'read-surface' },
    h('div', { class: 'read-head' },
      h('span', { class: 'read-mono', 'aria-hidden': 'true' }, monogram(title)),
      h('div', { class: 'read-headtext' },
        h('p', { class: 'read-cat' }, categoryLabel(a.category)),
        h('h2', { id: 'reader-title' }, title))),
    h('p', { class: 'read-facts' },
      a.created_at ? h('span', {}, bdi(formatDate(a.created_at))) : null, h('span', { class: 'dot' }, '·'),
      h('span', {}, readTime(pick(a, 'content')))),
    h('div', { class: 'read-body' }, paragraphs.map((p) => h('p', {}, p))),
    h('p', { class: 'disclaimer', i18n: 'landing.disclaimer' }));

  const dlg = h('dialog', { class: 'dialog wide reader', 'aria-labelledby': 'reader-title' }, body,
    h('button', { class: 'btn btn-ghost btn-sm reader-close', type: 'button', i18nAriaLabel: 'common.close', onClick: () => dlg.close() }, icon('x')));
  dlg.addEventListener('click', (e) => { if (e.target === dlg) dlg.close(); });
  dlg.addEventListener('close', () => dlg.remove());
  document.body.append(dlg);
  refreshIcons(); applyTranslations(dlg);
  dlg.showModal();
}

section('articles-list', () => api.publicGet('/api/public/content').then((rows) => rows.filter((r) => !r.video_url)),
  (items) => {
    HUB.items = items;
    HUB.filter = '';
    HUB.host = h('div', { class: 'hub' });
    queueMicrotask(renderHub);
    return HUB.host;
  });

// ================================================================ 2. CONSULTATION (composer + journey + library)
const QaLibrary = { host: null, filter: null, search: null, chips: null };

// ---- composer: live character meter (the writing surface gives instant feedback) ----
const qText = document.getElementById('q-text');
const qBar = document.getElementById('q-meter-bar');
const qCounter = document.getElementById('q-counter');
function syncMeter() {
  if (!qText || !qBar || !qCounter) return;
  const len = qText.value.length;
  qCounter.textContent = String(len);
  qBar.style.width = `${Math.min(100, (len / 1000) * 100)}%`;
  qBar.parentElement?.classList.toggle('is-full', len >= 1000);
}
qText?.addEventListener('input', syncMeter);
syncMeter();

// the visible control is the radio-card set; #q-cat mirrors it for scripts and query hooks
const qCat = document.getElementById('q-cat');
const askFormEl = document.getElementById('ask-form');
const qRadios = [...(askFormEl?.querySelectorAll('input[type=radio][name=category]') || [])];
if (qCat && qRadios.length) {
  qCat.replaceChildren(...qRadios.map((r) => h('option', { value: r.value }, r.value)));
  const syncCat = () => { qCat.value = qRadios.find((r) => r.checked)?.value || 'general'; };
  askFormEl.addEventListener('change', syncCat);
  qCat.addEventListener('change', () => {
    const hit = qRadios.find((r) => r.value === qCat.value);
    if (hit) hit.checked = true;
  });
  syncCat();
}

// ---- answer library ----
function renderChips() {
  if (!QaLibrary.chips || !QaLibrary.filter) return;
  const value = QaLibrary.filter.value;
  const options = [['', 'qa.all_categories'], ['general', 'qa.cat_general'], ['hiv', 'qa.cat_hiv'], ['hbv', 'qa.cat_hbv'], ['hcv', 'qa.cat_hcv']];
  QaLibrary.chips.replaceChildren(...options.map(([v, key]) => h('button', {
    class: `chip${value === v ? ' is-active' : ''}`, type: 'button', role: 'tab', 'aria-selected': String(value === v),
    onClick: () => { QaLibrary.filter.value = v; qaPage.page = 1; loadAnswered(); },
  }, h('span', { i18n: key }))));
  applyTranslations(QaLibrary.chips);
}

const byline = (q) => (q.answered_by_name
  ? [t('qa.answered_by', { name: q.answered_by_name }), q.answered_by_specialty ? [' · ', bdi(q.answered_by_specialty)] : null]
  : [t('qa.answered_anonymous')]);

let qaRows = [];
const qaPage = { page: 1 };
function renderAnswers() {
  const host = document.getElementById('qa-list');
  if (!host) return;
  const query = (QaLibrary.search?.value || '').trim().toLowerCase();
  const rows = qaRows.filter((q) => !query || `${q.text} ${q.answer} ${q.answered_by_name || ''}`.toLowerCase().includes(query));
  if (!rows.length) { host.replaceChildren(h('div', { class: 'state' }, t('states.empty'))); return; }
  const { slice, nav } = paginate(rows, qaPage, 5, renderAnswers, 'qa-library');
  fill(host, slice.map((q) => {
    const open = QaLibrary.open === q.id;
    const dir = q.language === 'ar' ? 'rtl' : 'ltr';
    return h('article', { class: `qx-item${open ? ' is-open' : ''}` },
      h('button', { class: 'qx-q', type: 'button', 'aria-expanded': String(open), 'aria-controls': `qa-answer-${q.id}`,
        onClick: () => { QaLibrary.open = open ? null : q.id; renderAnswers(); } },
        h('span', { class: 'qx-main' },
          h('span', { class: 'qx-tags' }, h('span', { i18n: `qa.cat_${q.category}` }), bdi(formatDate(q.answered_at))),
          h('span', { class: 'qx-text', lang: q.language, dir }, q.text)),
        icon(open ? 'minus' : 'plus')),
      h('div', { class: 'qx-a', id: `qa-answer-${q.id}`, ...(open ? {} : { hidden: '' }) },
        h('span', { class: 'qx-doc', 'aria-hidden': 'true' }, icon('stethoscope')),
        h('div', {}, h('p', { class: 'qx-who' }, ...byline(q)), h('p', { class: 'prewrap', lang: q.language, dir }, q.answer))));
  }), nav);
  refreshIcons();
  applyTranslations(host);
}

async function loadAnswered() {
  const host = document.getElementById('qa-list');
  if (!host || !QaLibrary.filter) return;
  renderChips();
  await renderAsync(host, () => api.publicGet('/api/public/questions', { category: QaLibrary.filter.value }),
    (rows) => { qaRows = rows; queueMicrotask(renderAnswers); return h('div', { class: 'stack' }); });
}

QaLibrary.host = document.getElementById('qa-list');
QaLibrary.filter = document.getElementById('qa-filter');
QaLibrary.search = document.getElementById('qa-search');
QaLibrary.chips = document.getElementById('qa-chips');
QaLibrary.filter?.addEventListener('change', loadAnswered);
QaLibrary.search?.addEventListener('input', () => { qaPage.page = 1; renderAnswers(); });
document.addEventListener('virocare:languagechange', () => { loadAnswered(); });
loadAnswered();

// ---- ask a question ----
const askForm = document.getElementById('ask-form');
const askCard = document.getElementById('ask-card');
const trackCard = document.getElementById('track-card');
handleForm(askForm, async (data) => {
  const result = await api.post('/api/public/questions', {
    text: data.get('text'), category: qCat?.value || data.get('category') || 'general', language: getLanguage(), website: data.get('website') || null });
  const code = h('div', { class: 'code-box', id: 'issued-token' }, result.token);
  const copy = h('button', { class: 'btn btn-secondary btn-sm', type: 'button', onClick: async () => {
    try { await navigator.clipboard.writeText(result.token); toast(t('qa.copied'), 'success'); } catch { toast(t('errors.generic'), 'error'); } } },
    icon('copy'), h('span', { i18n: 'qa.copy' }));
  mount(askCard, h('div', { class: 'stack', id: 'ask-thanks', role: 'status' },
    h('h3', {}, icon('check-circle-2'), ' ', h('span', { i18n: 'qa.thanks_title' })),
    h('p', { i18n: 'qa.thanks_text' }),
    h('div', {}, h('strong', { i18n: 'qa.token_label' })), code, copy,
    h('p', { class: 'disclaimer', i18n: 'qa.token_hint' })));
  const tokenField = document.getElementById('track-form')?.elements?.token;
  if (tokenField) tokenField.value = result.token;
  trackCard?.classList.add('is-next');
  trackCard?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
});

// ---- track a question: a journey timeline over the real backend states ----
function journey(q) {
  const answered = q.status === 'answered';
  const rejected = q.status === 'rejected';
  const steps = [
    { state: 'done', icon: 'send', title: 'qa.step_sent' },
    { state: answered || rejected ? 'done' : 'current', icon: answered || rejected ? 'check' : 'hourglass', title: 'qa.step_review' },
    rejected ? { state: 'failed', icon: 'x', title: 'qa.status_rejected' }
      : { state: answered ? 'done' : 'todo', icon: 'message-square-text', title: 'qa.step_answer' },
  ];

  return h('div', { class: 'stack' },
    h('ol', { class: 'journey' }, steps.map((s) => h('li', { class: `journey-item is-${s.state}` },
      h('span', { class: 'journey-node', 'aria-hidden': 'true' }, icon(s.icon)),
      h('div', { class: 'journey-copy' },
        h('strong', { i18n: s.title }),
        s.state === 'current' ? h('p', { i18n: 'qa.status_pending' }) : null)))),
    h('div', { class: 'journey-question' }, h('strong', { i18n: 'qa.your_question' }), h('p', { class: 'prewrap', dir: 'auto' }, q.text),
      q.status === 'answered' && q.answered_at ? h('span', { class: 'journey-when' }, bdi(formatDateTime(q.answered_at))) : null),
    q.answer ? h('div', { class: 'journey-answer' },
      h('strong', { i18n: 'qa.answer' }), h('p', { class: 'prewrap', dir: 'auto' }, q.answer),
      h('p', { class: 'who' }, q.answered_by_name ? t('qa.answered_by', { name: q.answered_by_name }) : t('qa.answered_anonymous'),
        ' · ', bdi(formatDate(q.answered_at)))) : null);
}

const trackResult = document.getElementById('track-result');
handleForm(document.getElementById('track-form'), async (data) => {
  const q = await api.publicGet(`/api/public/questions/track/${encodeURIComponent(String(data.get('token')).trim())}`);
  mount(trackResult, journey(q));
});

// ================================================================ 3. LAB FINDER (discovery + atelier map + dossier)
const mapLink = (l) => `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(labWhere(l))}`;
const hasCoords = (l) => typeof l.latitude === 'number' && typeof l.longitude === 'number';
const labWhere = (l) => (hasCoords(l) ? `${l.latitude},${l.longitude}` : l.address);
const labMapSrc = (l) => `https://maps.google.com/maps?q=${encodeURIComponent(labWhere(l))}&z=15&output=embed`;
const servicesOf = (lab) => String(lab.services || '').split(/[,;\n]+/).map((s) => s.trim()).filter(Boolean);

const labState = { page: 1, query: '', service: '', selected: null };
section('labs-list', () => api.publicGet('/api/public/labs'),
  (labs) => {
    const list = h('div', { class: 'lx-list' });
    const chips = h('div', { class: 'lx-chips' });
    const map = h('iframe', { class: 'lab-map', title: t('landing.labs_title'), loading: 'lazy' });
    const info = h('div', { class: 'lx-info', 'aria-live': 'polite' });
    const search = h('input', { type: 'search', class: 'lx-search', value: labState.query, i18nPlaceholder: 'common.search', i18nAriaLabel: 'common.search' });
    search.addEventListener('input', () => { labState.query = search.value; labState.page = 1; draw(); });
    const services = [...new Set(labs.flatMap(servicesOf))];

    function select(lab) {
      labState.selected = lab.id;
      if (map.getAttribute('src') !== labMapSrc(lab)) map.src = labMapSrc(lab);
      const copy = async () => { try { await navigator.clipboard.writeText(lab.address); toast(t('qa.copied'), 'success'); } catch { toast(t('errors.generic'), 'error'); } };
      const link = (href, name, key, cls = 'btn-secondary') => h('a', { class: `btn btn-sm ${cls}`, href, target: '_blank', rel: 'noopener noreferrer' }, icon(name), h('span', { i18n: key }));
      fill(info,
        h('div', {}, h('h3', {}, lab.lab_name), h('p', {}, lab.address || '—'),
          lab.phone ? h('a', { class: 'ltr', href: `tel:${lab.phone.replace(/[^+\d]/g, '')}` }, lab.phone) : null),
        h('div', { class: 'lx-tags' }, servicesOf(lab).map((x) => h('span', {}, x))),
        h('div', { class: 'lx-actions' },
          link(`https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(labWhere(lab))}`, 'navigation', 'landing.directions', ''),
          link(mapLink(lab), 'map', 'landing.open_map'),
          h('button', { class: 'btn btn-sm btn-secondary', type: 'button', onClick: copy }, icon('copy'), h('span', { i18n: 'landing.copy_address' }))));
      list.querySelectorAll('[data-lab]').forEach((c) => c.setAttribute('aria-pressed', String(Number(c.dataset.lab) === lab.id)));
      applyTranslations(info); refreshIcons();
    }

    function draw() {
      const q = labState.query.trim().toLowerCase();
      const rows = labs.filter((l) => (!labState.service || servicesOf(l).includes(labState.service))
        && (!q || `${l.lab_name} ${l.address} ${l.services || ''}`.toLowerCase().includes(q)));
      fill(chips, ['', ...services].map((x) => h('button', { class: 'lx-chip', type: 'button', 'aria-pressed': String(labState.service === x),
        onClick: () => { labState.service = x; labState.page = 1; draw(); } }, x || t('landing.all_services'))));
      const { slice, nav } = paginate(rows, labState, 4, draw, 'labs');
      fill(list, slice.map((lab) => h('button', { class: 'card lx-card', type: 'button', dataset: { lab: String(lab.id) }, onClick: () => { select(lab); if (window.matchMedia('(max-width: 900px)').matches) info.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); } },
        icon('map-pin'), h('span', {}, h('strong', {}, lab.lab_name), h('small', {}, lab.address || '')))),
        rows.length ? null : h('p', { class: 'state' }, t('states.empty')), nav);
      const current = rows.find((l) => l.id === labState.selected) || slice[0];
      if (current) select(current);
      refreshIcons(); applyTranslations(list);
    }

    queueMicrotask(draw);
    return h('div', { class: 'lx' },
      h('div', { class: 'lx-side' }, search, chips, list),
      h('div', { class: 'lx-view' }, h('div', { class: 'map-frame' }, h('p', { class: 'map-fallback', i18n: 'landing.map_fallback' }), map), info));
  });

// ================================================================ 4. VIDEOS — screening room: one stage, paged playlist
const vidState = { page: 1, category: '', current: null };
section('videos-list', () => api.publicGet('/api/public/videos'),
  (videos) => {
    const stage = h('div', { class: 'vx-stage' });
    const list = h('div', { class: 'vx-list' });
    const chips = h('div', { class: 'vx-chips' });
    const isLocal = (v) => v.video_url.includes('/api/public/media/');
    const label = (c) => categoryLabel(c);

    function show(v, autoplay) {
      vidState.current = v.id;
      const title = pick(v, 'title');
      fill(stage,
        isLocal(v) ? h('video', { class: 'vx-screen', controls: '', playsinline: '', preload: 'metadata', src: v.video_url, ...(autoplay ? { autoplay: '' } : {}) })
          : h('a', { class: 'vx-screen vx-external', 'aria-label': pick(v, 'title'), href: v.video_url, target: '_blank', rel: 'noopener noreferrer' }, icon('external-link'), h('span', { i18n: 'landing.watch_video' })),
        h('h3', {}, title), h('p', {}, label(v.category)),
        isLocal(v) ? null : h('p', { i18n: 'landing.external_notice' }));
      list.querySelectorAll('[data-video]').forEach((c) => c.setAttribute('aria-pressed', String(Number(c.dataset.video) === v.id)));
      applyTranslations(stage); refreshIcons();
    }

    function draw() {
      const rows = videos.filter((v) => !vidState.category || v.category === vidState.category);
      fill(chips, ['', ...orderedCategories(videos)].map((c) => h('button', { class: 'vx-chip', type: 'button', 'aria-pressed': String(vidState.category === c),
        onClick: () => { vidState.category = c; vidState.page = 1; draw(); } }, c ? label(c) : t('qa.all_categories'))));
      const { slice, nav } = paginate(rows, vidState, 4, draw, 'videos');
      fill(list, slice.map((v) => h('button', { class: 'card vx-card', type: 'button', dataset: { video: String(v.id) }, onClick: () => show(v, true) },
        h('span', { class: 'vx-thumb' }, isLocal(v) ? h('video', { src: `${v.video_url}#t=0.5`, preload: 'metadata', muted: '', tabindex: '-1' }) : null, icon(isLocal(v) ? 'play' : 'external-link')),
        h('span', {}, h('strong', {}, pick(v, 'title')), h('small', {}, label(v.category))))), nav);
      const current = rows.find((v) => v.id === vidState.current) || slice[0];
      if (current) show(current, false);
      refreshIcons();
    }

    queueMicrotask(draw);
    return h('div', { class: 'vx' }, chips, h('div', { class: 'vx-body' }, stage, list));
  });

refreshIcons(); applyTranslations();
