// Result charts. ONE chart per metric: measurements with different units are never drawn on the same axis.
// Only real data from the API is plotted; "below detection limit" results are counted but never given an invented value.
import { clear, h } from './app.js';
import { formatDate, formatNumber, t } from './i18n.js';

const METRICS = [
  { field: 'viral_load_hiv', flag: 'hiv_below_detection', labelKey: 'metrics.viral_load_hiv', unitKey: 'units.copies_ml', color: '#14427d', log: true },
  { field: 'cd4_count', flag: null, labelKey: 'metrics.cd4_count', unitKey: 'units.cells_mm3', color: '#0e7c86', log: false },
  { field: 'hbv_dna', flag: 'hbv_below_detection', labelKey: 'metrics.hbv_dna', unitKey: 'units.iu_ml', color: '#2f6fb5', log: true },
  { field: 'hcv_rna', flag: 'hcv_below_detection', labelKey: 'metrics.hcv_rna', unitKey: 'units.iu_ml', color: '#5b7fb0', log: true },
];

const REDUCED_MOTION = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
if (window.Chart) { window.Chart.defaults.font.family = '"Inter Variable", "Noto Sans Arabic Variable", system-ui, sans-serif'; window.Chart.defaults.color = '#4f607a'; }
const live = new WeakMap();   // container -> Chart instances (destroyed on re-render to avoid leaks)

/** results: transmitted results (ResultContextOut[]) sorted or not. Returns the number of charts drawn. */
export function renderResultCharts(container, results) {
  (live.get(container) || []).forEach((c) => c.destroy());
  const charts = [];
  clear(container);
  const sorted = [...results].sort((a, b) => new Date(a.transmitted_at) - new Date(b.transmitted_at));
  let drawn = 0;

  for (const m of METRICS) {
    const points = sorted.filter((r) => r[m.field] !== null && r[m.field] !== undefined)
      .map((r) => ({ date: r.transmitted_at, value: r[m.field] }));
    const below = m.flag ? sorted.filter((r) => r[m.flag]).length : 0;
    if (!points.length && !below) continue;
    drawn += 1;

    const title = `${t(m.labelKey)} (${t(m.unitKey)})`;
    const card = h('div', { class: 'card chart-card', dataset: { metric: m.field } }, h('h3', {}, title));
    if (points.length) {
      const canvas = h('canvas', { role: 'img', 'aria-label': `${title} — ${points.length}` });
      card.append(h('div', { class: 'chart-box' }, canvas));
      const useLog = m.log && points.every((p) => p.value > 0);
      if (window.Chart) {
        charts.push(new window.Chart(canvas, {
          type: 'line',
          data: { labels: points.map((p) => formatDate(p.date)),
                  datasets: [{ label: title, data: points.map((p) => p.value), borderColor: m.color, backgroundColor: m.color,
                               pointRadius: 4, pointHoverRadius: 6, borderWidth: 2, tension: 0.15 }] },
          options: { responsive: true, maintainAspectRatio: false,
            animation: REDUCED_MOTION ? false : { duration: 450 },
            interaction: { mode: 'nearest', intersect: false },
            plugins: {
              legend: { display: true, position: 'bottom', labels: { boxWidth: 10, boxHeight: 10, usePointStyle: true, color: '#4f607a' } },
              tooltip: { backgroundColor: '#0b2545', titleColor: '#ffffff', bodyColor: '#dde8f6', borderColor: '#10335e', borderWidth: 1, padding: 10, callbacks: { label: (c) => `${formatNumber(c.parsed.y)} ${t(m.unitKey)}` } } },
            scales: {
              x: { grid: { display: false }, ticks: { color: '#4f607a', maxRotation: 0, autoSkip: true } },
              y: { type: useLog ? 'logarithmic' : 'linear', beginAtZero: !useLog, title: { display: true, text: t(m.unitKey), color: '#4f607a' }, grid: { color: '#e4eaf2' }, ticks: { color: '#4f607a', callback: (v) => formatNumber(v) } } } },
        }));
      }
      // Accessible / exact values alternative to the canvas
      card.append(h('details', { class: 'chart-data' }, h('summary', { i18n: 'common.show_values' }),
        h('table', { class: 'table' }, h('tbody', {}, points.map((p) =>
          h('tr', {}, h('td', {}, formatDate(p.date)), h('td', { class: 'num' }, `${formatNumber(p.value)} ${t(m.unitKey)}`)))))));
    }
    if (below) card.append(h('p', { class: 'muted chart-note', i18n: 'metrics.below_detection_note', i18nParams: { count: below } }));
    container.append(card);
  }
  live.set(container, charts);
  return drawn;
}
