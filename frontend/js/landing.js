// Public landing page. Every list comes from the backend; nothing is hard-coded.
//
// Three priority sections, three interaction models (see css/public.css):
//   1. KNOWLEDGE HUB  — a medical journal: masthead tabs, featured study, story rails
//   2. CONSULTATION   — a care desk: composer (writing surface) → journey timeline → answer library
//   3. LAB FINDER     — discovery rail + atelier map + selected-laboratory dossier
// The videos section keeps its in-page theatre (thumbnails → player in the page).
import { api } from './api.js';
import { bdi, h, icon, initPublicPage, refreshIcons, renderAsync, toast } from './app.js';
import { paginate } from './pager.js';
import { renderLabs } from './labmap.js';
import { initQa } from './qa.js';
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

// ================================================================ 2. ASK A DOCTOR (see qa.js)
initQa();

// ================================================================ 3. LAB EXPLORER (see labmap.js)
section('labs-list', () => api.publicGet('/api/public/labs'), renderLabs);

// ================================================================ 4. VIDEOS — screening room: one stage, paged playlist
const vidState = { page: 1, category: '', current: null };
section('videos-list', () => api.publicGet('/api/public/videos'),
  (videos) => {
    const feature = h('div', { class: 'ms-feature', id: 'ms-feature' });
    const shelf = h('div', { class: 'ms-shelf' });
    const tabs = h('div', { class: 'ms-tabs', role: 'group' });
    const isLocal = (v) => v.video_url.includes('/api/public/media/');

    // Local files show a real frame and duration; external links get a typographic cover, never a fake image.
    function cover(v) {
      const box = h('span', { class: 'ms-cover', dataset: { cat: v.category || '' } }, h('b', {}, categoryLabel(v.category)));
      if (isLocal(v)) {
        const frame = h('video', { src: `${v.video_url}#t=0.5`, preload: 'metadata', tabindex: '-1' });
        const time = h('em', { class: 'ms-time ltr', hidden: '' });
        frame.muted = true;
        frame.addEventListener('loadedmetadata', () => {
          const sec = Math.round(frame.duration);
          if (Number.isFinite(sec)) { time.textContent = `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}`; time.hidden = false; }
        });
        box.append(frame, time);
      }
      box.append(h('i', { class: 'ms-play' }, icon(isLocal(v) ? 'play' : 'external-link')));
      return box;
    }

    function poster(v) {
      const attrs = { class: 'ms-poster', 'aria-label': `${t('landing.watch_video')}: ${pick(v, 'title')}` };
      if (!isLocal(v)) return h('a', { ...attrs, href: v.video_url, target: '_blank', rel: 'noopener noreferrer' }, cover(v));
      const button = h('button', { ...attrs, type: 'button' }, cover(v));
      button.addEventListener('click', () => button.replaceWith(h('video', { class: 'ms-poster', controls: '', autoplay: '', playsinline: '', src: v.video_url })));
      return button;
    }

    function show(v) {
      vidState.current = v.id;
      const related = videos.filter((x) => x.id !== v.id && x.category === v.category).slice(0, 3);
      const description = pick(v, 'content');
      fill(feature, poster(v),
        h('div', { class: 'ms-info' },
          h('p', { class: 'ms-meta' }, h('span', {}, categoryLabel(v.category)), v.created_at ? bdi(formatDate(v.created_at)) : null),
          h('h3', {}, pick(v, 'title')),
          description ? h('p', { class: 'ms-desc' }, excerpt(description, 320)) : null,
          isLocal(v) ? null : h('p', { class: 'ms-note', i18n: 'landing.external_notice' }),
          related.length ? h('div', { class: 'ms-related' }, related.map((x) =>
            h('button', { type: 'button', onClick: () => show(x) }, icon('corner-down-right'), h('span', {}, pick(x, 'title'))))) : null));
      shelf.querySelectorAll('[data-video]').forEach((c) => c.setAttribute('aria-pressed', String(Number(c.dataset.video) === v.id)));
      applyTranslations(feature); refreshIcons();
    }

    function draw() {
      const rows = videos.filter((v) => !vidState.category || v.category === vidState.category);
      fill(tabs, ['', ...orderedCategories(videos)].map((c) => h('button', { type: 'button', 'aria-pressed': String(vidState.category === c),
        onClick: () => { vidState.category = c; vidState.page = 1; vidState.current = null; draw(); } },
        h('span', {}, c ? categoryLabel(c) : t('qa.all_categories')), h('sup', {}, String(c ? videos.filter((v) => v.category === c).length : videos.length)))));
      const { slice, nav } = paginate(rows, vidState, 5, draw, 'videos');
      shelf.dataset.count = String(slice.length);
      fill(shelf, slice.map((v) => h('button', { class: 'card ms-entry', type: 'button', dataset: { video: String(v.id) },
        onClick: () => { show(v); feature.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); } },
        cover(v), h('strong', {}, pick(v, 'title')), h('small', {}, categoryLabel(v.category)))), nav);
      const current = rows.find((v) => v.id === vidState.current) || slice[0];
      if (current) show(current);
      refreshIcons();
    }

    queueMicrotask(draw);
    return h('div', { class: 'ms' }, tabs, feature, shelf);
  });

refreshIcons(); applyTranslations();
