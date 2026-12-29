import { apiBase, tokenStore } from './api.js';
import { api } from './api.js';
import { badge, confirmDialog, dataTable, h, initDashboard, mount, renderAsync, statCard, statusBadge } from './app.js';
import { field, formDialog, runAction, text } from './ui_forms.js';
import { formatDate, formatDateTime, getLanguage, t } from './i18n.js';
import { act, btn, ltr, settingsSection } from './sections.js';

const PAGE = 50;
const accountState = (u) => (!u.is_active ? 'inactive' : !u.is_approved ? 'pending' : 'active');
const details = (u) => (u.role === 'doctor' ? [u.full_name, u.specialty, u.license_number].filter(Boolean).join(' · ')
  : u.role === 'lab' && !u.parent_id ? [u.lab_name, u.address].filter(Boolean).join(' · ') : u.parent_id ? t('admin.technician') : '');

function userActions(u, ctx, reload) {
  const out = [];
  if (!u.is_approved && u.is_active && ['doctor', 'lab'].includes(u.role) && !u.parent_id) {
    out.push(btn('admin.approve', act(() => api.put(`/api/admin/users/${u.id}/approve`), 'admin.approved_ok', reload), { kind: 'teal', iconName: 'check' }));
  }
  if (u.id !== ctx.user.id) {
    if (u.is_active) {
      out.push(btn(u.is_approved ? 'admin.deactivate' : 'admin.reject', async (e) => {
        const button = e.currentTarget;
        if (await confirmDialog({ messageKey: 'admin.deactivate_confirm', confirmKey: u.is_approved ? 'admin.deactivate' : 'admin.reject', danger: true })
          && await runAction(button, () => api.put(`/api/admin/users/${u.id}/deactivate`), 'admin.deactivated_ok')) reload();
      }, { kind: 'ghost', iconName: 'user-x' }));
    } else out.push(btn('admin.activate', act(() => api.put(`/api/admin/users/${u.id}/activate`), 'admin.activated_ok', reload), { kind: 'secondary', iconName: 'user-check' }));
  }
  return h('div', { class: 'actions' }, out);
}
const usersTable = (rows, ctx, reload) => dataTable({ columns: [
  { labelKey: 'auth.username', render: (u) => ltr(u.username) },
  { labelKey: 'common.email', render: (u) => ltr(u.email) },
  { labelKey: 'auth.role', render: (u) => h('span', { i18n: `roles.${u.role}` }) },
  { labelKey: 'common.details', render: (u) => details(u) || '—' },
  { labelKey: 'common.status', render: (u) => statusBadge('account', accountState(u)) },
  { labelKey: 'common.created_at', render: (u) => formatDate(u.created_at) },
  { labelKey: 'common.actions', render: (u) => userActions(u, ctx, reload) }], rows });

// ================================================================ users (all / laboratories / doctors / patients)
function usersSection(fixedRole) {
  return async (container, ctx) => {
    const state = { q: '', status: '', role: fixedRole || '', rows: [], more: false };
    const holder = h('div');
    const moreButton = h('button', { class: 'btn btn-secondary', type: 'button', i18n: 'admin.load_more', hidden: true });
    const query = (offset) => ({ role: state.role, q: state.q, limit: PAGE, offset,
      is_active: state.status === 'inactive' ? 'false' : state.status ? 'true' : '', is_approved: state.status === 'pending' ? 'false' : state.status === 'active' ? 'true' : '' });
    const draw = () => { mount(holder, state.rows.length ? usersTable(state.rows, ctx, load) : h('div', { class: 'state' }, h('div', { i18n: 'admin.no_users' }))); moreButton.hidden = !state.more; };
    async function load() {
      await renderAsync(holder, async () => { const rows = await api.get('/api/admin/users', query(0)); state.rows = rows; state.more = rows.length === PAGE; return rows; },
        () => { const table = usersTable(state.rows, ctx, load); moreButton.hidden = !state.more; return table; }, { emptyKey: 'admin.no_users' });
    }
    moreButton.addEventListener('click', async () => { const rows = await api.get('/api/admin/users', query(state.rows.length)); state.rows.push(...rows); state.more = rows.length === PAGE; draw(); });
    const search = h('input', { id: 'user-search', type: 'search', i18nPlaceholder: 'admin.search_users', autocomplete: 'off' });
    const status = h('select', { id: 'user-status' }, ['', 'active', 'pending', 'inactive'].map((s) => h('option', { value: s, i18n: s ? `status.account.${s}` : 'admin.all_statuses' })));
    const role = fixedRole ? null : h('select', { id: 'user-role' }, ['', 'patient', 'doctor', 'lab', 'admin'].map((r) => h('option', { value: r, i18n: r ? `roles.${r}` : 'admin.all_roles' })));
    let timer;
    search.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => { state.q = search.value.trim(); load(); }, 250); });
    status.addEventListener('change', () => { state.status = status.value; load(); });
    role?.addEventListener('change', () => { state.role = role.value; load(); });
    mount(container, h('div', { class: 'stack' },
      fixedRole === 'patient' ? h('p', { class: 'disclaimer', i18n: 'admin.patients_note' }) : null,
      h('div', { class: 'toolbar' },
        h('div', { class: 'field' }, h('label', { for: 'user-search', i18n: 'common.search' }), search),
        h('div', { class: 'field' }, h('label', { for: 'user-status', i18n: 'common.status' }), status),
        role ? h('div', { class: 'field' }, h('label', { for: 'user-role', i18n: 'auth.role' }), role) : null),
      holder, h('div', { class: 'row' }, moreButton)));
    await load();
  };
}

// ================================================================ approvals
async function approvalsSection(container, ctx) {
  const load = () => renderAsync(container, () => api.get('/api/admin/users/pending'), (rows) => h('div', { class: 'stack' },
    h('p', { class: 'muted', i18n: 'admin.approvals_intro' }), usersTable(rows, ctx, load)), { emptyKey: 'admin.no_pending' });
  await load();
}

// ================================================================ overview
async function overviewSection(container, ctx) {
  await renderAsync(container, async () => ({ stats: await api.get('/api/admin/stats'), logs: await api.get('/api/admin/audit-logs', { limit: 10 }) }), ({ stats, logs }) => h('div', { class: 'stack' },
    h('div', { class: 'grid cols-4' },
      statCard({ iconName: 'users', value: stats.total_patients, labelKey: 'admin.st_patients' }),
      statCard({ iconName: 'stethoscope', value: stats.total_doctors, labelKey: 'admin.st_doctors', tone: 'teal' }),
      statCard({ iconName: 'flask-conical', value: stats.total_labs, labelKey: 'admin.st_labs', tone: 'teal' }),
      statCard({ iconName: 'clipboard-list', value: stats.total_requests, labelKey: 'admin.st_requests' }),
      statCard({ iconName: 'hourglass', value: stats.pending_approvals, labelKey: 'admin.st_pending', tone: 'amber' })),
    stats.pending_approvals ? h('div', { class: 'alert alert-warning' }, h('span', { i18n: 'admin.pending_alert', i18nParams: { count: stats.pending_approvals } }), ' ', h('a', { href: '#approvals', i18n: 'nav.approvals' })) : null,
    h('div', { class: 'card' }, h('div', { class: 'card-header' }, h('h2', { i18n: 'admin.recent_activity' }), h('a', { class: 'btn btn-secondary btn-sm', href: '#audit', i18n: 'nav.audit' })), auditTable(logs))), { isEmpty: () => false });
}

// ================================================================ audit logs
const auditTable = (rows) => dataTable({ columns: [
  { labelKey: 'common.date', render: (l) => formatDateTime(l.timestamp) },
  { labelKey: 'admin.log_user', render: (l) => (l.user_id ?? '—') },
  { labelKey: 'admin.log_action', render: (l) => h('code', {}, l.action) },
  { labelKey: 'admin.log_resource', render: (l) => (l.resource_type ? `${l.resource_type} #${l.resource_id ?? ''}` : '—') },
  { labelKey: 'admin.log_ip', render: (l) => (l.ip_address ? ltr(l.ip_address) : '—') },
  { labelKey: 'common.details', render: (l) => (l.details ? h('code', {}, l.details) : '—') }], rows });
async function auditSection(container) {
  const state = { action: '', rows: [], more: false };
  const holder = h('div');
  const more = h('button', { class: 'btn btn-secondary', type: 'button', i18n: 'admin.load_more', hidden: true });
  const fetchPage = (offset) => api.get('/api/admin/audit-logs', { action: state.action, limit: PAGE, offset });
  const load = () => renderAsync(holder, async () => { state.rows = await fetchPage(0); state.more = state.rows.length === PAGE; return state.rows; },
    () => { more.hidden = !state.more; return auditTable(state.rows); }, { emptyKey: 'admin.no_logs' });
  more.addEventListener('click', async () => { const rows = await fetchPage(state.rows.length); state.rows.push(...rows); state.more = rows.length === PAGE; mount(holder, auditTable(state.rows)); more.hidden = !state.more; });
  const actions = ['', 'login_success', 'login_failed', 'login_denied', 'user_registered', 'account_approved', 'account_deactivated', 'account_activated', 'password_changed', 'medical_record_accessed',
    'lab_request_created', 'lab_result_created', 'lab_result_validated', 'lab_result_transmitted', 'lab_result_corrected', 'appointment_confirmed', 'subaccount_created',
    'doctor_post_created', 'doctor_post_hidden', 'public_question_submitted', 'public_question_answered'];
  const filter = h('select', { id: 'audit-action' }, actions.map((a) => h('option', { value: a, ...(a ? {} : { i18n: 'admin.all_actions' }) }, a || null)));
  filter.addEventListener('change', () => { state.action = filter.value; load(); });
  mount(container, h('div', { class: 'stack' }, h('p', { class: 'muted', i18n: 'admin.audit_intro' }),
    h('div', { class: 'toolbar' }, h('div', { class: 'field' }, h('label', { for: 'audit-action', i18n: 'admin.log_action' }), filter)), holder, h('div', { class: 'row' }, more)));
  await load();
}

// ================================================================ public content (landing page)
const CONTENT_FIELDS = ['title_fr', 'title_ar', 'title_en', 'content_fr', 'content_ar', 'content_en'];
function contentDialog(item, reload) {
  const f = (name, type = 'text') => field({ name, type, rows: 4, labelKey: `admin.cf_${name}`, required: true, maxlength: type === 'textarea' ? 20000 : 200, value: item?.[name] });
  return formDialog({
    titleKey: item ? 'admin.edit_content' : 'admin.new_content', successKey: 'admin.content_saved',
    fields: [f('title_fr'), f('content_fr', 'textarea'), f('title_ar'), f('content_ar', 'textarea'), f('title_en'), f('content_en', 'textarea'),
      field({ name: 'category', labelKey: 'space.category', required: true, maxlength: 50, value: item?.category, hintKey: 'admin.category_hint' }),
      field({ name: 'video_url', type: 'url', labelKey: 'admin.video_url', hintKey: 'admin.video_hint', value: item?.video_url || '' }),
      field({ name: 'is_published', type: 'checkbox', labelKey: 'admin.published', value: item?.is_published })],
    onSubmit: (d) => {
      const body = Object.fromEntries(CONTENT_FIELDS.map((k) => [k, d.get(k)]));
      Object.assign(body, { category: d.get('category'), video_url: text(d.get('video_url')), is_published: d.get('is_published') === 'true' });
      return item ? api.put(`/api/admin/content/${item.id}`, body) : api.post('/api/admin/content', body);
    },
  }).then((ok) => ok && reload());
}
async function contentSection(container) {
  const holder = h('div');
  const load = () => renderAsync(holder, () => api.get('/api/admin/content'), (rows) => dataTable({ columns: [
    { labelKey: 'space.title', render: (c) => c[`title_${getLanguage()}`] || c.title_fr },
    { labelKey: 'space.category', render: (c) => badge(c.category, 'teal') },
    { labelKey: 'admin.type', render: (c) => h('span', { i18n: c.video_url ? 'admin.type_video' : 'admin.type_article' }) },
    { labelKey: 'common.status', render: (c) => (c.is_published ? badge('admin.published', 'success', true) : badge('admin.draft', 'warning', true)) },
    { labelKey: 'common.actions', render: (c) => h('div', { class: 'actions' },
      btn('common.edit', () => contentDialog(c, load), { iconName: 'pencil' }),
      btn(c.is_published ? 'admin.unpublish' : 'admin.publish', act(() => api.put(`/api/admin/content/${c.id}`, { ...Object.fromEntries([...CONTENT_FIELDS, 'category'].map((k) => [k, c[k]])), video_url: c.video_url, is_published: !c.is_published }), 'admin.content_saved', load), { kind: c.is_published ? 'ghost' : 'teal', iconName: c.is_published ? 'eye-off' : 'eye' }),
      btn('common.delete', async (e) => {
        const button = e.currentTarget;
        if (await confirmDialog({ messageKey: 'admin.delete_content_confirm', confirmKey: 'common.delete', danger: true })
          && await runAction(button, () => api.del(`/api/admin/content/${c.id}`), 'admin.content_deleted')) load();
      }, { kind: 'ghost', iconName: 'trash-2' })) }], rows }), { emptyKey: 'admin.no_content' });
  mount(container, h('div', { class: 'stack' }, h('p', { class: 'muted', i18n: 'admin.content_intro' }),
    h('div', { class: 'toolbar' }, btn('admin.new_content', () => contentDialog(null, load), { kind: 'primary', iconName: 'plus', small: false })), holder));
  await load();
}

// ================================================================ moderation (doctors' space + public questions)
async function moderationSection(container) {
  const posts = h('div'); const questions = h('div');
  const remove = (url, successKey, reload) => async (e) => {
    const button = e.currentTarget;
    if (await confirmDialog({ messageKey: 'admin.delete_confirm', confirmKey: 'common.delete', danger: true }) && await runAction(button, () => api.del(url), successKey)) reload();
  };
  const loadPosts = () => renderAsync(posts, () => api.get('/api/doctor-space/posts'), (rows) => dataTable({ columns: [
    { labelKey: 'space.title', render: (p) => h('div', {}, h('strong', {}, p.title), h('div', { class: 'post-meta' }, p.author_name || t('roles.admin'))) },
    { labelKey: 'space.category', render: (p) => h('span', { i18n: `space.cat.${p.category}` }) },
    { labelKey: 'common.status', render: (p) => (p.is_hidden ? badge('admin.hidden', 'error', true) : badge('admin.visible', 'success', true)) },
    { labelKey: 'common.actions', render: (p) => h('div', { class: 'actions' },
      btn(p.is_hidden ? 'admin.unhide' : 'admin.hide', act(() => api.put(`/api/doctor-space/posts/${p.id}/${p.is_hidden ? 'unhide' : 'hide'}`), 'admin.moderated_ok', loadPosts), { iconName: p.is_hidden ? 'eye' : 'eye-off' }),
      btn('common.delete', remove(`/api/doctor-space/posts/${p.id}`, 'space.deleted', loadPosts), { kind: 'ghost', iconName: 'trash-2' })) }], rows }), { emptyKey: 'space.empty' });
  const loadQuestions = () => renderAsync(questions, () => api.get('/api/doctor-space/questions'), (rows) => dataTable({ columns: [
    { labelKey: 'qa.your_question', render: (q) => h('div', { class: 'prewrap', lang: q.language }, q.text) },
    { labelKey: 'common.status', render: (q) => h('div', { class: 'badge-row' }, h('span', { class: 'badge', i18n: `questions.status.${q.status}` }), q.is_hidden ? badge('admin.hidden', 'error', true) : null) },
    { labelKey: 'common.actions', render: (q) => h('div', { class: 'actions' },
      btn(q.is_hidden ? 'admin.unhide' : 'admin.hide', act(() => api.put(`/api/doctor-space/questions/${q.id}/${q.is_hidden ? 'unhide' : 'hide'}`), 'admin.moderated_ok', loadQuestions), { iconName: q.is_hidden ? 'eye' : 'eye-off' }),
      btn('common.delete', remove(`/api/doctor-space/questions/${q.id}`, 'admin.content_deleted', loadQuestions), { kind: 'ghost', iconName: 'trash-2' })) }], rows }), { emptyKey: 'questions.empty' });
  mount(container, h('div', { class: 'stack' }, h('p', { class: 'muted', i18n: 'admin.moderation_intro' }),
    h('h2', { i18n: 'nav.doctor_space' }), posts, h('h2', { i18n: 'nav.qa_queue' }), questions));
  await Promise.all([loadPosts(), loadQuestions()]);
}

function broadcastSection(container) {
  const L = (fr, ar, en) => ({ fr, ar, en })[getLanguage()];
  const audience = h('select', {}, [['doctor', L('Médecins', 'الأطباء', 'Doctors')], ['lab', L('Laboratoires', 'المخابر', 'Laboratories')],
    ['patient', L('Patients', 'المرضى', 'Patients')], ['all', L('Tous', 'الجميع', 'Everyone')]].map(([value, label]) => h('option', { value }, label)));
  const message = h('textarea', { rows: 4, maxlength: 2000 });
  const post = h('input', { type: 'checkbox' });
  const title = h('input', { type: 'text', maxlength: 200, placeholder: L('Titre de la vidéo', 'عنوان الفيديو', 'Video title') });
  const file = h('input', { type: 'file', accept: 'video/mp4,video/webm' });
  const button = (label, fn) => h('button', { class: 'btn btn-primary', type: 'button', onClick: async (e) => {
    const b = e.currentTarget; b.disabled = true;
    try { await fn(); toast(L('Terminé', 'تم بنجاح', 'Done'), 'success'); } catch { toast(t('errors.generic'), 'error'); }
    b.disabled = false; } }, label);
  mount(container, h('div', { class: 'stack' },
    h('div', { class: 'card stack' }, h('h2', {}, L('Envoyer une annonce', 'إرسال إشعار', 'Send an announcement')), audience, message,
      h('label', {}, post, ' ', L('Publier aussi dans l’espace médecins', 'النشر أيضاً في فضاء الأطباء', 'Also post in the doctors’ space')),
      button(L('Envoyer', 'إرسال', 'Send'), async () => {
        await api.post('/api/admin/broadcast', { audience: audience.value, message: message.value.trim(), post_to_doctors: post.checked });
        message.value = ''; })),
    h('div', { class: 'card stack' }, h('h2', {}, L('Téléverser une vidéo (MP4/WebM, 200 Mo)', 'رفع فيديو (MP4/WebM، بحد 200 ميغا)', 'Upload a video (MP4/WebM, 200 MB)')), title, file,
      button(L('Téléverser', 'رفع', 'Upload'), async () => {
        const video = file.files[0];
        const res = await fetch(`${apiBase()}/api/admin/videos?title=${encodeURIComponent(title.value.trim())}`, {
          method: 'POST', body: video, headers: { 'Content-Type': video.type, Authorization: `Bearer ${tokenStore.get()}` } });
        if (!res.ok) throw new Error('upload');
        title.value = ''; file.value = ''; }))));
}

await initDashboard({ role: 'admin', sections: [
  { id: 'overview', icon: 'layout-dashboard', labelKey: 'nav.overview', render: overviewSection },
  { id: 'approvals', icon: 'user-round-check', labelKey: 'nav.approvals', render: approvalsSection },
  { id: 'users', icon: 'users', labelKey: 'nav.users', render: usersSection('') },
  { id: 'labs', icon: 'flask-conical', labelKey: 'nav.laboratories_admin', render: usersSection('lab') },
  { id: 'doctors', icon: 'stethoscope', labelKey: 'nav.doctors', render: usersSection('doctor') },
  { id: 'patients', icon: 'user-round', labelKey: 'nav.patients', render: usersSection('patient') },
  { id: 'content', icon: 'newspaper', labelKey: 'nav.content', render: contentSection },
  { id: 'broadcast', icon: 'megaphone', labelKey: 'nav.broadcast', render: broadcastSection },
  { id: 'moderation', icon: 'shield-alert', labelKey: 'nav.moderation', render: moderationSection },
  { id: 'audit', icon: 'scroll-text', labelKey: 'nav.audit', render: auditSection },
  { id: 'settings', icon: 'settings', labelKey: 'nav.settings', render: settingsSection },
] });
