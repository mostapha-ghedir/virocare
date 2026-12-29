// Partner-laboratory explorer: Leaflet map, result list and ONE inspector. Uses only data returned by the API.
import { h, icon, refreshIcons, toast } from './app.js';
import { applyTranslations, formatNumber, t } from './i18n.js';
import { paginate } from './pager.js';

const L = window.L;
const state = { page: 1, query: '', service: '', selected: null, me: null };
let live = null; // { map, observer } of the previous render (language change)
const calm = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const coords = (l) => (typeof l.latitude === 'number' && typeof l.longitude === 'number' ? [l.latitude, l.longitude] : null);
const where = (l) => encodeURIComponent(coords(l)?.join(',') || l.address);
const services = (l) => String(l.services || '').split(/[,;\n]+/).map((s) => s.trim()).filter((s) => s && s !== '—');
const km = (l) => (state.me && coords(l) ? `${formatNumber(L.latLng(state.me).distanceTo(coords(l)) / 1000, { maximumFractionDigits: 0 })} km` : null);
const put = (el, ...n) => el.replaceChildren(...n.flat().filter(Boolean));

function pinIcon() {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', '0 0 32 40');
  for (const [tag, a] of [['path', { d: 'M16 39C16 39 3 25 3 15a13 13 0 0 1 26 0c0 10-13 24-13 24z' }], ['circle', { cx: 16, cy: 15, r: 5 }]]) {
    const el = document.createElementNS(ns, tag);
    Object.entries(a).forEach(([k, v]) => el.setAttribute(k, v));
    svg.append(el);
  }
  return L.divIcon({ className: 'lab-pin-marker', html: svg, iconSize: [32, 40], iconAnchor: [16, 39] });
}

export function renderLabs(labs) {
  live?.observer.disconnect(); live?.map.remove(); live = null;
  const canvas = h('div', { class: 'lm-canvas', dir: 'ltr', role: 'region', 'aria-label': t('landing.labs_title') });
  const list = h('div', { class: 'lm-list' });
  const chips = h('div', { class: 'lm-chips' });
  const inspector = h('aside', { class: 'lm-inspector', 'aria-live': 'polite', hidden: '' });
  const search = h('input', { type: 'search', value: state.query, i18nPlaceholder: 'common.search', i18nAriaLabel: 'common.search' });
  const tool = (name, key, onClick) => h('button', { type: 'button', i18nAriaLabel: key, i18nTitle: key, onClick }, icon(name));
  const tools = h('div', { class: 'lm-tools' }, tool('maximize', 'landing.fit_labs', () => fit()), tool('locate-fixed', 'landing.my_location', locate));
  let map; let rows = [];
  const pins = new Map();

  search.addEventListener('input', () => { state.query = search.value; state.page = 1; draw(true); });

  function fit() {
    const points = rows.map(coords).filter(Boolean);
    const wide = window.innerWidth > 900;
    const rtl = document.documentElement.dir === 'rtl';
    const panel = wide ? 390 : 30;
    if (!points.length) map.setView([35.6, 4.0], 6); // northern Algeria: fallback only
    else map.fitBounds(points, { maxZoom: 13, animate: !calm(), paddingTopLeft: [rtl ? 40 : panel, 60], paddingBottomRight: [rtl ? panel : 40, wide ? 220 : 40] });
  }

  function locate() {
    if (!navigator.geolocation) { toast(t('landing.location_failed'), 'error'); return; }
    navigator.geolocation.getCurrentPosition((p) => {
      state.me = [p.coords.latitude, p.coords.longitude];
      L.circleMarker(state.me, { radius: 7, className: 'lm-me' }).addTo(map);
      map.setView(state.me, 11, { animate: !calm() });
      draw(false);
    }, () => toast(t('landing.location_failed'), 'error'));
  }

  function mark(id, cls, on) { pins.get(id)?.getElement()?.classList.toggle(cls, on); }

  function select(lab, fromMap) {
    state.selected = lab.id;
    const index = rows.findIndex((l) => l.id === lab.id);
    if (fromMap && Math.floor(index / 4) + 1 !== state.page) { state.page = Math.floor(index / 4) + 1; draw(false); return; }
    pins.forEach((pin, id) => { mark(id, 'is-active', id === lab.id); pin.setZIndexOffset(id === lab.id ? 1000 : 0); });
    list.querySelectorAll('[data-lab]').forEach((c) => c.setAttribute('aria-pressed', String(Number(c.dataset.lab) === lab.id)));
    if (coords(lab)) map.flyTo(coords(lab), Math.max(map.getZoom(), 12), { animate: !calm(), duration: 0.8 });
    if (fromMap) { // scroll only the panel, never the page
      const card = list.querySelector(`[data-lab="${lab.id}"]`);
      const panel = list.parentElement;
      if (card) panel.scrollTop += card.getBoundingClientRect().top - panel.getBoundingClientRect().top - 120;
    }
    const link = (href, name, key, cls) => h('a', { class: cls, href, target: '_blank', rel: 'noopener noreferrer' }, icon(name), h('span', { i18n: key }));
    const copy = async () => { try { await navigator.clipboard.writeText(lab.address); toast(t('qa.copied'), 'success'); } catch { toast(t('errors.generic'), 'error'); } };
    inspector.hidden = false;
    put(inspector,
      h('h3', {}, lab.lab_name), h('p', { dir: 'auto' }, lab.address || '—'),
      lab.phone ? h('a', { class: 'ltr', href: `tel:${lab.phone.replace(/[^+\d]/g, '')}` }, lab.phone) : null,
      coords(lab) ? null : h('p', { class: 'lm-warn', i18n: 'landing.no_location' }),
      h('ul', {}, services(lab).map((s) => h('li', { dir: 'auto' }, s))),
      h('div', { class: 'lm-actions' },
        link(`https://www.google.com/maps/dir/?api=1&destination=${where(lab)}`, 'navigation', 'landing.directions', 'is-main'),
        h('button', { type: 'button', onClick: copy }, icon('copy'), h('span', { i18n: 'landing.copy_address' })),
        link(`https://www.google.com/maps/search/?api=1&query=${where(lab)}`, 'external-link', 'landing.open_map')));
    applyTranslations(inspector); refreshIcons();
  }

  function reset() { state.query = ''; state.service = ''; state.page = 1; search.value = ''; draw(true); }

  function draw(refit) {
    const q = state.query.trim().toLowerCase();
    rows = labs.filter((l) => (!state.service || services(l).includes(state.service))
      && (!q || `${l.lab_name} ${l.address} ${l.services || ''}`.toLowerCase().includes(q)));
    put(chips, ['', ...new Set(labs.flatMap(services))].map((s) => h('button', { type: 'button', 'aria-pressed': String(state.service === s),
      onClick: () => { state.service = s; state.page = 1; draw(true); } }, s || t('landing.all_services'))));
    pins.forEach((p) => p.remove()); pins.clear();
    rows.filter(coords).forEach((lab) => {
      const pin = L.marker(coords(lab), { icon: pinIcon(), title: lab.lab_name, alt: lab.lab_name }).addTo(map);
      pin.on('click', () => select(lab, true));
      pins.set(lab.id, pin);
    });
    const { slice, nav } = paginate(rows, state, 4, () => draw(false), 'labs');
    put(list, slice.map((lab) => h('button', { class: 'card lm-item', type: 'button', dataset: { lab: String(lab.id) },
      onClick: () => select(lab), onMouseenter: () => mark(lab.id, 'is-hover', true), onMouseleave: () => mark(lab.id, 'is-hover', false) },
      h('strong', {}, lab.lab_name), h('small', { dir: 'auto' }, [lab.address, km(lab)].filter(Boolean).join(' — ')),
      h('span', {}, services(lab).slice(0, 2).map((s) => h('em', {}, s)), services(lab).length > 2 ? h('em', { dir: 'ltr' }, `+${services(lab).length - 2}`) : null))),
      rows.length ? null : h('div', { class: 'lm-empty' }, icon('search-x'), h('p', { i18n: 'states.empty' }),
        h('button', { class: 'btn btn-sm', type: 'button', onClick: reset }, h('span', { i18n: 'landing.reset_filters' }))), nav);
    applyTranslations(list); refreshIcons();
    const current = slice.find((l) => l.id === state.selected) || slice[0];
    if (refit) fit();
    if (current) select(current);
    else inspector.hidden = true;
    if (refit) fit(); // overview first; the camera flies in only on an explicit choice
  }

  const root = h('div', { class: 'lm' }, canvas,
    h('div', { class: 'lm-panel' }, search, chips, list), tools, inspector);

  requestAnimationFrame(() => {
    const rtl = document.documentElement.dir === 'rtl';
    map = L.map(canvas, { zoomControl: false, scrollWheelZoom: false, zoomAnimation: !calm() }).setView([35.6, 4.0], 6);
    L.control.zoom({ position: rtl ? 'topleft' : 'topright', zoomInTitle: t('landing.zoom_in'), zoomOutTitle: t('landing.zoom_out') }).addTo(map);
    // OSM requires a Referer; send the origin only, for tiles only.
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, referrerPolicy: 'strict-origin-when-cross-origin',
      attribution: '&copy; OpenStreetMap contributors' }).addTo(map);
    const observer = new ResizeObserver(() => map.invalidateSize());
    observer.observe(canvas);
    live = { map, observer };
    draw(true);
    applyTranslations(root); refreshIcons();
  });
  return root;
}
