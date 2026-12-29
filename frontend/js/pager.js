// Client-side pagination shared by every public list.
import { h, icon } from './app.js';
import { t } from './i18n.js';

/** Returns the rows of the current page plus the navigation bar (null when one page is enough). */
export function paginate(rows, state, size, rerender, anchor) {
  const pages = Math.max(1, Math.ceil(rows.length / size));
  state.page = Math.min(Math.max(1, state.page || 1), pages);
  const slice = rows.slice((state.page - 1) * size, state.page * size);
  if (pages === 1) return { slice, nav: null };
  const go = (p) => { state.page = p; rerender(); document.getElementById(anchor)?.scrollIntoView({ behavior: 'smooth' }); };
  const button = (content, p, extra = {}) => h('button', { class: 'pg-btn', type: 'button', onClick: () => go(p), ...extra }, content);
  const nums = [];
  for (let p = 1; p <= pages; p += 1) {
    if (p === 1 || p === pages || Math.abs(p - state.page) <= 1) {
      nums.push(button(String(p), p, p === state.page ? { 'aria-current': 'page' } : {}));
    } else if (Math.abs(p - state.page) === 2) nums.push(h('span', { class: 'pg-gap' }, '…'));
  }
  const arrow = (name, p, label) => button(icon(name), p, { 'aria-label': t(label), ...(p < 1 || p > pages ? { disabled: '' } : {}) });
  const nav = h('nav', { class: 'pg' }, arrow('chevron-left', state.page - 1, 'common.prev_page'), nums, arrow('chevron-right', state.page + 1, 'common.next_page'));
  return { slice, nav };
}
