'use strict';
/* نظام الإيرادات اليومية — واجهة المستخدم */

// ======================================================================= أدوات
const $ = (s, el = document) => el.querySelector(s);
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v == null || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'html') el.innerHTML = v; // ثوابت داخلية فقط (أيقونات)
      else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
      else if (['value', 'checked', 'disabled', 'selected', 'type'].includes(k)) el[k] = v;
      else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
      else el.setAttribute(k, v === true ? '' : v);
    }
  }
  append(el, kids);
  return el;
}
function append(el, kids) {
  for (const k of kids.flat(Infinity)) {
    if (k == null || k === false) continue;
    el.appendChild(k instanceof Node ? k : document.createTextNode(String(k)));
  }
  return el;
}
function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }

// عزل التواريخ والأوقات داخل النص العربي حتى لا تنقلب (2026-11-30 لا تظهر 30-11-2026)
const DATE_RE = /(\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?|\d{2}:\d{2}(?::\d{2})?)/;
function bt(str) {
  if (str == null) return '';
  const parts = String(str).split(DATE_RE);
  if (parts.length === 1) return String(str);
  return parts.map((p, i) => (i % 2 ? h('span', { class: 'num' }, p) : p)).filter(p => p !== '');
}
const STATUS = { cash: 'كاش', pending: 'بانتظار التحويل', transferred: 'تم التحويل' };
const ROLES = { admin: 'مدير', accountant: 'محاسب' };
const fmtMoney = v => (v == null ? '—' : (v / 100).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
const fmtInt = v => (v == null ? '—' : Number(v).toLocaleString('en-US'));
function fmtCell(v, type) {
  if (type === 'money') return fmtMoney(v);
  if (type === 'int') return fmtInt(v);
  if (type === 'pct') return v == null ? '—' : v + '%';
  if (type === 'status') return v ? STATUS[v] || v : '—';
  return v == null ? '' : String(v);
}
const isNum = t => ['money', 'int', 'pct'].includes(t);
function statusBadge(s) { return s ? h('span', { class: 'badge s-' + s }, STATUS[s]) : h('span', { class: 'muted' }, '—'); }
const AR_DIGITS = '٠١٢٣٤٥٦٧٨٩';
function parseMoney(s) {
  s = String(s ?? '').trim().replace(/[٠-٩]/g, d => AR_DIGITS.indexOf(d)).replace(/٫/g, '.').replace(/[,٬\s]/g, '');
  if (!s) return 0;
  if (!/^\d+(\.\d{0,2})?$/.test(s)) return NaN;
  const [a, b = ''] = s.split('.');
  return parseInt(a, 10) * 100 + parseInt((b + '00').slice(0, 2), 10);
}
function moneyInputValue(v) { return v ? (v / 100).toFixed(2).replace(/\.00$/, '') : ''; }
function token() {
  if (window.crypto && crypto.getRandomValues) {
    const a = new Uint8Array(16); crypto.getRandomValues(a);
    return Array.from(a, b => b.toString(16).padStart(2, '0')).join('');
  }
  return Date.now().toString(36) + Math.random().toString(36).slice(2);
}
// تواريخ محلية بصيغة YYYY-MM-DD
const pad = n => String(n).padStart(2, '0');
const iso = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const parseISO = s => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d); };
const addDays = (s, n) => { const d = parseISO(s); d.setDate(d.getDate() + n); return iso(d); };
const WEEKDAYS = ['الأحد', 'الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت'];
const MONTHS = ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر'];
const weekday = s => WEEKDAYS[parseISO(s).getDay()];

function toast(msg, type = '') {
  const t = h('div', { class: 'toast ' + type }, msg);
  $('#toasts').appendChild(t);
  setTimeout(() => t.remove(), type === 'err' ? 6000 : 3500);
}

// ======================================================================= الأيقونات
const I = {
  dash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/></svg>',
  plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M12 8v8M8 12h8"/></svg>',
  list: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/></svg>',
  pay: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="5" width="20" height="14" rx="2"/><path d="M2 10h20M6 15h4"/></svg>',
  rep: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 3v18h18"/><path d="M7 15l4-4 3 3 5-6"/></svg>',
  users: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="9" cy="8" r="3.5"/><path d="M2 20c0-3.5 3-6 7-6s7 2.5 7 6"/><path d="M16 4a3.5 3.5 0 0 1 0 7M22 20c0-3-2-5-4.5-5.7"/></svg>',
  audit: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2l8 4v6c0 5-3.5 8.5-8 10-4.5-1.5-8-5-8-10V6z"/><path d="M9 12l2 2 4-4"/></svg>',
  gear: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>',
  cash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="6" width="20" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/><path d="M6 12h.01M18 12h.01"/></svg>',
  pos: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="5" y="2" width="14" height="20" rx="2"/><rect x="8" y="5" width="8" height="5" rx="1"/><path d="M8 14h.01M12 14h.01M16 14h.01M8 18h.01M12 18h.01M16 18h.01"/></svg>',
  menu: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 6h18M3 12h18M3 18h18"/></svg>',
  logo: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="4" y="2" width="16" height="20" rx="2"/><path d="M8 6h8M8 10h8M8 14h3M8 18h3M14 14h2M14 18h2"/></svg>',
  out: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/></svg>',
};

// ======================================================================= الحالة والاتصال
const S = { me: null, settings: {}, today: '', rev: 0, accountants: [], refresh: null, modals: 0, pendingRefresh: false,
  period: { mode: 'today', from: '', to: '' }, rep: null, online: true };
const isAdmin = () => S.me && S.me.role === 'admin';
const logoUrl = () => (S.settings.logo ? '/logo?v=' + encodeURIComponent(S.settings.logo) : null);

class ApiErr extends Error { constructor(m, status, data) { super(m); this.status = status; this.data = data || {}; } }
async function api(method, url, data) {
  const opt = { method, headers: { 'X-Requested-With': 'fetch' }, credentials: 'same-origin' };
  if (data !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(data); }
  let res;
  try { res = await fetch(url, opt); } catch (e) { setOnline(false); throw new ApiErr('تعذر الاتصال بالخادم، تحقق من الشبكة', 0); }
  setOnline(true);
  let j = {};
  try { j = await res.json(); } catch (e) { /* */ }
  if (res.status === 401 && j.auth === false) { S.me = null; renderLogin(); throw new ApiErr(j.error || 'انتهت الجلسة', 401, j); }
  if (res.status === 403 && j.must_change_password) { renderChangePassword(true); throw new ApiErr(j.error, 403, j); }
  if (!res.ok) throw new ApiErr(j.error || 'حدث خطأ غير متوقع', res.status, j);
  return j;
}
const GET = url => api('GET', url);
function qs(obj) { return Object.entries(obj).filter(([, v]) => v !== '' && v != null).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join('&'); }

function setOnline(on) {
  S.online = on;
  const el = $('#live');
  if (el) { el.classList.toggle('off', !on); el.textContent = on ? 'مباشر' : 'غير متصل'; }
}

// تحديث مباشر: كل 4 ثوانٍ نتحقق من رقم المراجعة، وإن تغيّر نعيد تحميل بيانات الشاشة الحالية
setInterval(async () => {
  if (!S.me || S.me.must_change_password || document.hidden) return;
  try {
    const r = await GET('/api/rev');
    if (r.rev !== S.rev) {
      S.rev = r.rev;
      if (S.modals > 0) S.pendingRefresh = true;
      else if (S.refresh) S.refresh(true).catch(() => {});
    }
  } catch (e) { /* */ }
}, 4000);

// ======================================================================= نوافذ منبثقة
const MODALS = new Set();
function modal(title, body, { footer = null, size = '', onClose = null } = {}) {
  S.modals++;
  const bg = h('div', { class: 'modal-bg' });
  const close = () => {
    if (!bg.isConnected) return;
    bg.remove(); S.modals--; document.removeEventListener('keydown', esc); MODALS.delete(close);
    if (onClose) onClose();
    if (S.modals === 0 && S.pendingRefresh && S.refresh) { S.pendingRefresh = false; S.refresh(true).catch(() => {}); }
  };
  const esc = e => { if (e.key === 'Escape') close(); };
  document.addEventListener('keydown', esc);
  const m = h('div', { class: 'modal ' + size, role: 'dialog' },
    h('div', { class: 'modal-h' }, h('h3', null, title), h('button', { onclick: close, 'aria-label': 'إغلاق' }, '×')),
    h('div', { class: 'modal-b' }, body),
    footer ? h('div', { class: 'modal-f' }, footer) : null);
  bg.appendChild(m);
  bg.addEventListener('mousedown', e => { if (e.target === bg) close(); });
  document.body.appendChild(bg);
  MODALS.add(close);
  const f = m.querySelector('input:not([disabled]), select, textarea');
  if (f) setTimeout(() => f.focus(), 50);
  return close;
}
function confirmBox(msg, { ok = 'تأكيد', danger = false } = {}) {
  return new Promise(resolve => {
    let done = false;
    const finish = v => { if (!done) { done = true; resolve(v); close(); } };
    const close = modal('تأكيد', h('p', { style: { margin: 0 } }, msg), {
      size: 'sm',
      onClose: () => finish(false),
      footer: [h('button', { class: 'btn ' + (danger ? 'danger' : ''), onclick: () => finish(true) }, ok),
        h('button', { class: 'btn sec', onclick: () => finish(false) }, 'إلغاء')],
    });
  });
}

// ======================================================================= جدول بيانات (بحث، فرز، تصفح)
function dataTable({ columns, rows = [], pageSize = 50, search = true, empty = 'لا توجد بيانات', rowClass, totals, tools = [], onFilter }) {
  const st = { q: '', key: null, dir: 1, page: 0, rows };
  const input = search ? h('input', { type: 'search', placeholder: 'بحث…', oninput: e => { st.q = e.target.value.trim(); st.page = 0; render(); } }) : null;
  const table = h('table', { class: 'dt' });
  const pager = h('div', { class: 'pager' });
  const el = h('div', null, (search || tools.length) ? h('div', { class: 'table-tools' }, input, tools) : null,
    h('div', { class: 'table-wrap' }, table), pager);
  const text = (c, r) => {
    const v = r[c.key];
    return c.searchText ? c.searchText(r) : fmtCell(v, c.type);
  };
  function filtered() {
    let out = st.rows;
    if (st.q) {
      const q = st.q.toLowerCase();
      out = out.filter(r => columns.some(c => String(text(c, r)).toLowerCase().includes(q)));
    }
    if (st.key) {
      const c = columns.find(x => x.key === st.key);
      const val = r => (c.sortValue ? c.sortValue(r) : r[c.key]);
      out = [...out].sort((a, b) => {
        const x = val(a), y = val(b);
        if (x == null && y == null) return 0;
        if (x == null) return 1;
        if (y == null) return -1;
        return (typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), 'ar')) * st.dir;
      });
    }
    return out;
  }
  function render() {
    clear(table);
    const tr = h('tr');
    for (const c of columns) {
      const sortable = c.sortable !== false && c.key && !c.noSort;
      const th = h('th', { class: (isNum(c.type) ? 'n ' : '') + (sortable ? 'sortable' : '') }, c.label,
        st.key === c.key ? h('span', { class: 'arrow' }, st.dir > 0 ? '▲' : '▼') : null);
      if (sortable) th.addEventListener('click', () => { if (st.key === c.key) st.dir *= -1; else { st.key = c.key; st.dir = isNum(c.type) ? -1 : 1; } render(); });
      tr.appendChild(th);
    }
    table.appendChild(h('thead', null, tr));
    const all = filtered();
    if (onFilter) onFilter(all);
    const pages = Math.max(1, Math.ceil(all.length / pageSize));
    if (st.page >= pages) st.page = pages - 1;
    const slice = all.slice(st.page * pageSize, (st.page + 1) * pageSize);
    const tb = h('tbody');
    if (!slice.length) tb.appendChild(h('tr', null, h('td', { colspan: columns.length, class: 'empty' }, empty)));
    for (const r of slice) {
      const row = h('tr', { class: rowClass ? rowClass(r) : null });
      for (const c of columns) {
        const content = c.render ? c.render(r) : (isNum(c.type) ? fmtCell(r[c.key], c.type) : bt(fmtCell(r[c.key], c.type)));
        row.appendChild(h('td', { class: (isNum(c.type) ? 'n ' : '') + (c.type === 'date' ? 'nw ' : '') + (c.cls || '') }, content));
      }
      tb.appendChild(row);
    }
    if (totals && all.length) {
      const t = totals(all);
      if (t) {
        const row = h('tr', { class: 'tot' });
        columns.forEach((c, i) => row.appendChild(h('td', { class: isNum(c.type) ? 'n' : '' },
          c.key in t ? fmtCell(t[c.key], c.type) : (i === 0 ? 'الإجمالي' : ''))));
        tb.appendChild(row);
      }
    }
    table.appendChild(tb);
    clear(pager);
    if (pages > 1) {
      append(pager, [
        h('button', { class: 'btn sec xs', disabled: st.page === 0, onclick: () => { st.page--; render(); } }, 'السابق'),
        h('span', null, `صفحة ${st.page + 1} من ${pages} (${all.length} سجل)`),
        h('button', { class: 'btn sec xs', disabled: st.page >= pages - 1, onclick: () => { st.page++; render(); } }, 'التالي'),
      ]);
    } else if (all.length) pager.appendChild(h('span', { class: 'muted' }, `${all.length} سجل`));
  }
  render();
  return { el, setRows(r) { st.rows = r; render(); }, filtered };
}
function sumKeys(rows, keys) { const t = {}; for (const k of keys) t[k] = rows.reduce((s, r) => s + (r[k] || 0), 0); return t; }

// ======================================================================= عناصر مشتركة
function kpiGrid(kpis, currency) {
  return h('div', { class: 'kpis' }, kpis.map(k => h('div', { class: 'kpi ' + (k.tone ? 't-' + k.tone : '') },
    h('div', { class: 'l' }, bt(k.label)),
    h('div', { class: 'v' }, h('span', { class: 'num' }, fmtCell(k.value, k.type)), k.type === 'money' ? h('small', null, currency || S.settings.currency) : null))));
}

function barChart(labels, values, { average = 0, height = 240, fmtLabel = l => l } = {}) {
  const NS = 'http://www.w3.org/2000/svg';
  const W = Math.max(560, labels.length * 26), H = height;
  const pl = 64, pr = 10, pt = 14, pb = 34, w = W - pl - pr, hh = H - pt - pb;
  const mx = Math.max(...values, 1);
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  svg.style.direction = 'ltr';
  const mk = (tag, attrs, text) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (text != null) e.textContent = text; svg.appendChild(e); return e; };
  for (let i = 0; i <= 4; i++) {
    const y = pt + hh - hh * i / 4;
    mk('line', { x1: pl, x2: W - pr, y1: y, y2: y, stroke: '#e3e9ec' });
    mk('text', { x: pl - 6, y: y + 4, 'font-size': 10.5, 'text-anchor': 'end', fill: '#6b7b85' }, Math.round(mx * i / 4 / 100).toLocaleString('en-US'));
  }
  const n = values.length, bw = w / Math.max(n, 1);
  values.forEach((v, i) => {
    const x = pl + w - (i + 1) * bw; // من اليمين لليسار
    const bh = hh * v / mx;
    const r = mk('rect', { x: x + bw * .15, y: pt + hh - bh, width: Math.max(bw * .7, 1), height: Math.max(bh, 0), rx: 2, class: 'bar' });
    const t = document.createElementNS(NS, 'title'); t.textContent = `${fmtLabel(labels[i])}: ${fmtMoney(v)}`; r.appendChild(t);
    if (n <= 35 || i % Math.ceil(n / 35) === 0)
      mk('text', { x: x + bw / 2, y: H - pb + 15, 'font-size': n > 20 ? 9.5 : 11, 'text-anchor': 'middle', fill: '#4a5a64' }, String(labels[i]).slice(0, 14));
  });
  if (average) {
    const y = pt + hh - hh * average / mx;
    mk('line', { x1: pl, x2: W - pr, y1: y, y2: y, stroke: '#d98a1f', 'stroke-dasharray': '5 4' });
    mk('text', { x: pl + 4, y: y - 5, 'font-size': 11, fill: '#b0700f', stroke: '#fff', 'stroke-width': 4, 'paint-order': 'stroke', 'font-weight': 'bold' }, 'المتوسط ' + fmtMoney(average));
  }
  return h('div', { class: 'chart' }, svg);
}

function accountantSelect(value, { all = true, onlyAccountants = false, label = 'المحاسب' } = {}) {
  const sel = h('select', null, all ? h('option', { value: '' }, 'الكل') : null,
    S.accountants.filter(a => !onlyAccountants || a.role === 'accountant').map(a =>
      h('option', { value: a.id, selected: String(a.id) === String(value) }, a.full_name + (a.active ? '' : ' (موقوف)'))));
  return { sel, el: h('div', { class: 'field' }, h('label', null, label), sel) };
}

function periodRange(mode, from, to) {
  const t = S.today;
  if (mode === 'today') return [t, t];
  if (mode === 'yesterday') { const y = addDays(t, -1); return [y, y]; }
  if (mode === 'week') { const d = parseISO(t); const s = addDays(t, -d.getDay()); return [s, addDays(s, 6)]; }
  if (mode === 'month') { const d = parseISO(t); return [iso(new Date(d.getFullYear(), d.getMonth(), 1)), iso(new Date(d.getFullYear(), d.getMonth() + 1, 0))]; }
  return [from || t, to || from || t];
}
function periodBar(p, onChange) {
  const modes = [['today', 'اليوم'], ['yesterday', 'أمس'], ['week', 'هذا الأسبوع'], ['month', 'هذا الشهر'], ['custom', 'فترة مخصصة']];
  const f = h('input', { type: 'date', value: p.from || S.today });
  const t = h('input', { type: 'date', value: p.to || S.today });
  const custom = h('div', { class: 'custom' + (p.mode === 'custom' ? '' : ' hidden') }, 'من', f, 'إلى', t);
  const label = h('span', { class: 'plabel' });
  const seg = h('div', { class: 'seg' });
  const update = () => {
    const [a, b] = periodRange(p.mode, f.value, t.value);
    p.from = a; p.to = b;
    clear(label); append(label, a === b ? [weekday(a) + ' ', bt(a)] : ['من ', bt(a), ' إلى ', bt(b)]);
    custom.classList.toggle('hidden', p.mode !== 'custom');
    seg.querySelectorAll('button').forEach(x => x.classList.toggle('on', x.dataset.m === p.mode));
    onChange(a, b);
  };
  modes.forEach(([m, l]) => seg.appendChild(h('button', { 'data-m': m, class: p.mode === m ? 'on' : '', onclick: () => { p.mode = m; if (m === 'custom') { f.value = p.from || S.today; t.value = p.to || S.today; } update(); } }, l)));
  f.addEventListener('change', update); t.addEventListener('change', update);
  const el = h('div', { class: 'period' }, seg, custom, label);
  return { el, init: update };
}

function btnBusy(btn, busy, text) {
  if (busy) { btn.dataset.t = btn.textContent; btn.disabled = true; btn.textContent = text || 'جارٍ الحفظ…'; }
  else { btn.disabled = false; if (btn.dataset.t) btn.textContent = btn.dataset.t; }
}

// ======================================================================= الدخول
function renderLogin() {
  S.refresh = null;
  const err = h('div', { class: 'error-box hidden' });
  const u = h('input', { type: 'text', autocomplete: 'username', autocapitalize: 'none', spellcheck: 'false', required: true });
  const p = h('input', { type: 'password', autocomplete: 'current-password', required: true });
  const btn = h('button', { class: 'btn', type: 'submit' }, 'دخول');
  const form = h('form', { class: 'login', onsubmit: async e => {
    e.preventDefault(); err.classList.add('hidden'); btnBusy(btn, true, 'جارٍ الدخول…');
    try { await api('POST', '/api/login', { username: u.value, password: p.value }); await boot(); }
    catch (x) { err.textContent = x.message; err.classList.remove('hidden'); btnBusy(btn, false); }
  } },
  logoUrl() ? h('img', { class: 'login-logo', src: logoUrl(), alt: '' }) : h('div', { class: 'logo', html: I.logo }),
  h('h1', null, S.settings.org_name || 'نظام الإيرادات اليومية'),
  h('p', null, 'نظام إدارة الإيرادات والمصروفات اليومية — سجّل دخولك للمتابعة'),
  h('div', { class: 'field' }, h('label', null, 'اسم المستخدم'), u),
  h('div', { class: 'field' }, h('label', null, 'كلمة المرور'), p),
  err, h('div', { style: { height: '10px' } }), btn);
  clear($('#app')).appendChild(h('div', { class: 'login-wrap' }, form));
  setTimeout(() => u.focus(), 50);
}

function renderChangePassword(forced) {
  const err = h('div', { class: 'error-box hidden' });
  const cur = h('input', { type: 'password', autocomplete: 'current-password' });
  const n1 = h('input', { type: 'password', autocomplete: 'new-password' });
  const n2 = h('input', { type: 'password', autocomplete: 'new-password' });
  const btn = h('button', { class: 'btn', type: 'submit' }, 'حفظ كلمة المرور');
  const submit = async e => {
    e.preventDefault(); err.classList.add('hidden');
    if (n1.value !== n2.value) { err.textContent = 'كلمتا المرور غير متطابقتين'; err.classList.remove('hidden'); return; }
    btnBusy(btn, true);
    try {
      await api('POST', '/api/change-password', { current: cur.value, new: n1.value });
      toast('تم تغيير كلمة المرور', 'ok');
      if (forced) await boot(); else closeM();
    } catch (x) { err.textContent = x.message; err.classList.remove('hidden'); btnBusy(btn, false); }
  };
  const fields = [
    h('div', { class: 'field' }, h('label', null, 'كلمة المرور الحالية'), cur),
    h('div', { class: 'field' }, h('label', null, 'كلمة المرور الجديدة (6 خانات على الأقل)'), n1),
    h('div', { class: 'field' }, h('label', null, 'تأكيد كلمة المرور الجديدة'), n2), err];
  let closeM = () => {};
  if (forced) {
    S.refresh = null;
    const form = h('form', { class: 'login', onsubmit: submit }, h('div', { class: 'logo', html: I.logo }),
      h('h1', null, 'تغيير كلمة المرور'), h('p', null, 'لحماية حسابك يجب تعيين كلمة مرور جديدة قبل المتابعة.'),
      fields, h('div', { style: { height: '10px' } }), btn,
      h('button', { class: 'btn ghost', type: 'button', style: { marginTop: '8px' }, onclick: logout }, 'تسجيل الخروج'));
    clear($('#app')).appendChild(h('div', { class: 'login-wrap' }, form));
  } else {
    const form = h('form', { onsubmit: submit }, h('div', { style: { display: 'grid', gap: '12px' } }, fields), h('div', { style: { height: '12px' } }), btn);
    closeM = modal('تغيير كلمة المرور', form, { size: 'sm' });
  }
}

async function logout() {
  try { await api('POST', '/api/logout'); } catch (e) { /* */ }
  S.me = null; location.hash = ''; renderLogin();
}

// ======================================================================= الهيكل والتنقل
const ROUTES = [
  { id: 'dashboard', title: 'لوحة التحكم', icon: 'dash', view: viewDashboard },
  { id: 'cash', title: 'الكاش', icon: 'cash', view: viewCash },
  { id: 'network', title: 'الشبكة (نقاط البيع)', icon: 'pos', view: viewNetwork },
  { id: 'payments', title: 'المدفوعات والتحويلات', icon: 'pay', view: viewPayments },
  { id: 'reports', title: 'التقارير والتحليلات', icon: 'rep', view: viewReports },
  { id: 'users', title: 'المستخدمون', icon: 'users', view: viewUsers, admin: true, group: 'الإدارة' },
  { id: 'audit', title: 'سجل الرقابة', icon: 'audit', view: viewAudit, admin: true },
  { id: 'settings', title: 'الإعدادات والنسخ', icon: 'gear', view: viewSettings, admin: true },
];

function renderShell() {
  const nav = h('nav', { class: 'nav' });
  for (const r of ROUTES) {
    if (r.admin && !isAdmin()) continue;
    if (r.group) nav.appendChild(h('div', { class: 'sep' }, r.group));
    nav.appendChild(h('a', { href: '#/' + r.id, 'data-r': r.id, onclick: () => closeMenu() }, h('span', { html: I[r.icon] }), r.title));
  }
  const side = h('aside', { class: 'sidebar', id: 'sidebar' },
    h('div', { class: 'brand' }, logoUrl() ? h('img', { class: 'brand-logo', src: logoUrl(), alt: '' }) : null,
      h('div', null, h('div', { class: 'org' }, S.settings.org_name), h('div', { class: 'sys' }, 'نظام الإيرادات اليومية'))),
    nav,
    h('div', { class: 'side-foot' }, h('div', null, S.me.full_name), h('div', { style: { opacity: .7 } }, ROLES[S.me.role] + ' — ' + S.me.username),
      h('div', { class: 'btns', style: { marginTop: '8px' } },
        h('button', { class: 'btn xs sec', onclick: () => renderChangePassword(false) }, 'كلمة المرور'),
        h('button', { class: 'btn xs sec', onclick: logout }, 'خروج'))));
  const overlay = h('div', { class: 'overlay', id: 'overlay', onclick: () => closeMenu() });
  const top = h('header', { class: 'topbar' },
    h('button', { class: 'menu-btn', html: I.menu, 'aria-label': 'القائمة', onclick: () => { $('#sidebar').classList.add('open'); $('#overlay').classList.add('show'); } }),
    logoUrl() ? h('img', { class: 'top-logo', src: logoUrl(), alt: '' }) : null,
    h('h1', { id: 'page-title' }, ''),
    h('span', { class: 'live', id: 'live' }, 'مباشر'),
    h('div', { class: 'user-chip' }, h('span', { class: 'uname' }, S.me.full_name), h('span', { class: 'role-tag' }, ROLES[S.me.role]),
      h('button', { class: 'btn ghost xs', title: 'تسجيل الخروج', html: I.out, style: { width: '34px' }, onclick: logout })));
  const main = h('div', { class: 'main' }, top, h('main', { class: 'content', id: 'content' }));
  clear($('#app')).appendChild(h('div', { class: 'layout' }, side, overlay, main));
}
function closeMenu() { $('#sidebar')?.classList.remove('open'); $('#overlay')?.classList.remove('show'); }

async function route() {
  if (!S.me) return;
  const id = (location.hash.replace(/^#\/?/, '').split('?')[0]) || 'dashboard';
  let r = ROUTES.find(x => x.id === id && (!x.admin || isAdmin()));
  if (!r) { location.hash = '#/dashboard'; return; }
  closeMenu();
  [...MODALS].forEach(c => c());
  document.querySelectorAll('.nav a').forEach(a => a.classList.toggle('active', a.dataset.r === r.id));
  $('#page-title').textContent = r.title;
  document.title = r.title + ' — ' + (S.settings.org_name || '');
  const c = clear($('#content'));
  S.refresh = null;
  try { await r.view(c); } catch (e) { if (e.status !== 401 && e.status !== 403) c.appendChild(h('div', { class: 'error-box' }, e.message)); }
  window.scrollTo(0, 0);
}
window.addEventListener('hashchange', route);

async function loadAccountants() { S.accountants = (await GET('/api/accountants')).rows; }

async function boot() {
  const r = await GET('/api/me');
  S.settings = r.settings || {};
  if (!r.user) { renderLogin(); return; }
  S.me = r.user; S.today = r.today; S.rev = r.rev;
  if (S.me.must_change_password) { renderChangePassword(true); return; }
  await loadAccountants();
  renderShell();
  route();
}

// ======================================================================= لوحة التحكم
async function viewDashboard(c) {
  const body = h('div');
  const pb = periodBar(S.period, () => load());
  append(c, [pb.el, body]);
  async function load() {
    const d = await GET('/api/dashboard?' + qs({ from: S.period.from, to: S.period.to }));
    clear(body);
    // حالة اليوم
    const st = d.today_status;
    const stItem = (kind, label, route) => {
      const r = st[kind];
      return h('div', { class: 'day-st ' + (r ? 'ok' : 'no') },
        h('div', { class: 'l' }, label + ' اليوم'),
        r ? h('div', null, h('b', { class: 'num' }, fmtMoney(kind === 'cash' ? r.cash : r.network)), ' ', S.settings.currency,
          h('div', { class: 'sub' }, 'سجّله ', r.accountant_name, ' — ', bt(r.created_at.slice(11, 16))))
          : h('div', null, h('span', null, 'لم يُسجَّل بعد'), ' ', h('a', { href: '#/' + route, class: 'btn xs' }, 'سجّل الآن')));
    };
    body.appendChild(h('div', { class: 'day-status' }, stItem('cash', 'الكاش', 'cash'), stItem('network', 'الشبكة', 'network')));
    body.appendChild(kpiGrid(d.kpis));
    if (!isAdmin()) body.appendChild(h('div', { class: 'info-box', style: { marginBottom: '16px' } },
      'إجماليات الكاش والشبكة والمتبقي تشمل الجميع، أما المدفوعات فتظهر لك مدفوعاتك فقط.'));
    if (d.breakdown) body.appendChild(h('div', { class: 'card' }, h('h3', null, 'توضيح الصافي للفترة'), breakdownTable(d.breakdown)));
    if (d.series.labels.length > 1) {
      const avg = d.series.values.filter(v => v > 0);
      body.appendChild(h('div', { class: 'card' }, h('h3', null, 'حركة الإيرادات اليومية'),
        barChart(d.series.labels.map(l => l.slice(8) + '/' + l.slice(5, 7)), d.series.values,
          { average: avg.length ? Math.round(avg.reduce((a, b) => a + b, 0) / avg.length) : 0 })));
    }
    const grid = h('div', { class: 'grid2' });
    const pend = h('div', { class: 'card' }, h('div', { class: 'card-head' },
      h('h3', null, isAdmin() ? 'تحويلات بانتظار الاعتماد' : 'مدفوعاتي بانتظار التحويل', ' ', h('span', { class: 'badge s-pending' }, d.pending.length)),
      h('a', { href: '#/payments', class: 'btn sec sm' }, 'المدفوعات')));
    if (!d.pending.length) pend.appendChild(h('div', { class: 'empty' }, 'لا توجد تحويلات معلقة'));
    for (const p of d.pending.slice(0, 8)) {
      pend.appendChild(h('div', { class: 'list-row' },
        h('div', null, h('div', null, h('b', { class: 'num' }, fmtMoney(p.amount)), ' ', S.settings.currency, ' — ', p.description),
          h('div', { class: 'sub' }, bt(p.op_date), ' — ', p.accountant_name)),
        isAdmin() ? h('button', { class: 'btn ok sm', onclick: e => approve([p.id], e.target) }, 'تم التحويل') : statusBadge('pending')));
    }
    grid.appendChild(pend);
    const rec = h('div', { class: 'card' }, h('h3', null, isAdmin() ? 'آخر المدفوعات المسجلة' : 'آخر مدفوعاتي'));
    if (!d.recent_payments.length) rec.appendChild(h('div', { class: 'empty' }, 'لا توجد مدفوعات بعد'));
    for (const p of d.recent_payments) {
      rec.appendChild(h('div', { class: 'list-row' },
        h('div', null, h('div', null, p.description), h('div', { class: 'sub' }, bt(p.op_date), ' — ', p.accountant_name)),
        h('div', { style: { textAlign: 'left' } }, h('b', { class: 'num' }, fmtMoney(p.amount)), h('div', null, statusBadge(p.status)))));
    }
    grid.appendChild(rec);
    body.appendChild(grid);
    if (d.by_accountant) {
      body.appendChild(h('div', { class: 'card' }, h('h3', null, 'المحاسبون خلال الفترة'),
        dataTable({ search: false, rows: d.by_accountant, columns: [
          { key: 'name', label: 'المحاسب' }, { key: 'cash', label: 'الكاش المسجل', type: 'money' },
          { key: 'network', label: 'الشبكة المسجلة', type: 'money' }, { key: 'remaining', label: 'المتبقي', type: 'money' },
          { key: 'pay_count', label: 'عدد المدفوعات', type: 'int' }, { key: 'payments', label: 'المدفوعات', type: 'money' },
          { key: 'pay_pending', label: 'بانتظار التحويل', type: 'money' }],
        totals: rows => sumKeys(rows, ['cash', 'network', 'remaining', 'pay_count', 'payments', 'pay_pending']) }).el));
    }
  }
  S.refresh = load;
  pb.init();
}

function breakdownTable(sec) {
  const t = h('table', { class: 'dt breakdown' }, h('tbody', null, sec.rows.map(r =>
    h('tr', { class: r._strong ? 'tot' : '' }, h('td', null, r.item), h('td', { class: 'n' }, fmtMoney(r.amount))))));
  return h('div', null, h('div', { class: 'table-wrap' }, t), sec.note ? h('div', { class: 'note' }, sec.note) : null);
}

async function approve(ids, btn) {
  if (!ids.length) return;
  if (btn) btnBusy(btn, true, '…');
  try {
    const r = await api('POST', '/api/payments/approve', { ids });
    toast(r.approved > 1 ? `تم اعتماد ${r.approved} تحويلات` : 'تم اعتماد التحويل', 'ok');
    if (S.refresh) await S.refresh();
  } catch (e) { toast(e.message, 'err'); if (btn) btnBusy(btn, false); }
}

// ======================================================================= أدوات النماذج
const moneyInput = (v, extra = {}) => h('input', Object.assign({ type: 'text', inputmode: 'decimal', class: 'money', placeholder: '0.00', autocomplete: 'off', value: moneyInputValue(v) }, extra));
const fld = (label, input, hint, cls) => h('div', { class: 'field ' + (cls || '') }, h('label', null, label), input, hint ? (hint instanceof Node ? hint : h('div', { class: 'hint' }, hint)) : null);
function showErr(box, msg) { box.textContent = msg; box.classList.toggle('hidden', !msg); }

// ======================================================================= سجلات الكاش والشبكة
const KIND = {
  cash: { title: 'الكاش', route: 'cash', amountKey: 'cash', amountLabel: 'مبلغ الكاش' },
  network: { title: 'الشبكة (نقاط البيع)', route: 'network', amountKey: 'network', amountLabel: 'إجمالي مبلغ الشبكة' },
};

function recordForm(kind, { entry = null, onSaved, dateValue } = {}) {
  const K = KIND[kind];
  const editing = !!entry;
  let tok = token();
  const date = h('input', { type: 'date', value: entry ? entry.op_date : (dateValue || S.today), max: S.today });
  const amount = moneyInput(entry ? entry[K.amountKey] : 0);
  const rem = kind === 'cash' ? moneyInput(entry?.cash_remaining) : null;
  const notes = h('textarea', { placeholder: 'ملاحظات اختيارية…', maxlength: 1000 }, entry?.notes || '');
  const err = h('div', { class: 'error-box hidden' });
  const taken = h('div', { class: 'warn-box hidden' });
  const btn = h('button', { class: 'btn', type: 'submit' }, editing ? 'حفظ التعديلات' : 'حفظ ' + (kind === 'cash' ? 'الكاش' : 'الشبكة'));
  [amount, rem].filter(Boolean).forEach(i => i.addEventListener('input', () => { i.style.borderColor = isNaN(parseMoney(i.value)) ? 'var(--danger)' : ''; }));
  async function checkDay() {
    if (editing) return;
    try {
      const s = await GET('/api/day-status?date=' + date.value);
      const r = s[kind];
      clear(taken);
      if (r) {
        append(taken, ['تم تسجيل ', K.title, ' ليوم ', bt(r.op_date), ' مسبقاً بواسطة ', h('b', null, r.accountant_name), ' (',
          h('span', { class: 'num' }, fmtMoney(r[K.amountKey])), '). لا يمكن تسجيله مرتين في نفس اليوم.',
          r.can_edit ? h('button', { class: 'btn xs sec', type: 'button', style: { marginInlineStart: '8px' }, onclick: () => editRecord(r.id) }, 'تعديل السجل') : null]);
      }
      taken.classList.toggle('hidden', !r);
      btn.disabled = !!r;
      [amount, rem, notes].filter(Boolean).forEach(i => i.disabled = !!r);
    } catch (e) { /* */ }
  }
  date.addEventListener('change', checkDay);
  async function submit(e) {
    e.preventDefault();
    showErr(err, '');
    const a = parseMoney(amount.value), r = rem ? parseMoney(rem.value) : 0;
    if (isNaN(a) || isNaN(r)) return showErr(err, 'تحقق من المبالغ: أرقام فقط وبحد أقصى منزلتين عشريتين.');
    if (!a && !r) return showErr(err, 'أدخل ' + K.amountLabel + '.');
    const payload = { kind, op_date: date.value, notes: notes.value, [K.amountKey]: amount.value };
    if (rem) payload.cash_remaining = rem.value;
    btnBusy(btn, true);
    try {
      if (editing) { payload.version = entry.version; await api('PUT', '/api/entries/' + entry.id, payload); toast('تم حفظ التعديلات', 'ok'); }
      else {
        payload.client_token = tok;
        const res = await api('POST', '/api/entries', payload);
        toast(res.already_saved ? 'هذا السجل محفوظ مسبقاً' : `تم حفظ ${K.title} ليوم ${date.value}`, 'ok');
        tok = token(); amount.value = ''; if (rem) rem.value = ''; notes.value = '';
      }
      btnBusy(btn, false);
      onSaved && onSaved();
      checkDay();
    } catch (x) { btnBusy(btn, false); showErr(err, x.message); if (x.data.day_taken) checkDay(); }
  }
  const form = h('form', { onsubmit: submit, novalidate: true },
    h('div', { class: 'form-grid' },
      fld('التاريخ', date),
      h('div', { class: 'field' }, h('label', null, 'المحاسب'), h('input', { type: 'text', value: editing ? entry.accountant_name : S.me.full_name, disabled: true }),
        h('div', { class: 'hint' }, editing ? bt(`أُدخل في ${entry.created_at}` + (entry.updated_at ? ` — آخر تعديل ${entry.updated_at} (${entry.updated_by_name || ''})` : '')) : 'يُسجَّل اسمك ووقت الإدخال تلقائياً')),
      fld(K.amountLabel, amount),
      rem ? fld('المتبقي من الكاش', rem) : null,
      fld('ملاحظات', notes, null, 'full'),
      h('div', { class: 'full' }, taken), h('div', { class: 'full' }, err),
      h('div', { class: 'full btns' }, btn)));
  checkDay();
  form.refreshDay = checkDay;
  return form;
}

function editRecord(id) {
  GET('/api/entries/' + id).then(r => {
    const close = modal('تعديل سجل ' + KIND[r.entry.kind].title, recordForm(r.entry.kind, { entry: r.entry, onSaved: () => { close(); S.refresh && S.refresh(); } }));
  }).catch(e => toast(e.message, 'err'));
}
async function deleteRecord(row) {
  if (!await confirmBox(`حذف سجل ${KIND[row.kind].title} ليوم ${row.op_date}؟ سيُسجَّل الحذف في سجل الرقابة.`, { ok: 'حذف', danger: true })) return;
  try { await api('DELETE', `/api/entries/${row.id}?version=${row.version}`); toast('تم الحذف', 'ok'); S.refresh && S.refresh(); }
  catch (e) { toast(e.message, 'err'); }
}

function recordsTable(kind, onFilter) {
  const K = KIND[kind];
  const cols = [
    { key: 'op_date', label: 'التاريخ', cls: 'nw', render: r => h('span', null, r.op_date, h('div', { class: 'muted', style: { fontSize: '11.5px' } }, weekday(r.op_date))) },
    { key: K.amountKey, label: K.amountLabel, type: 'money', render: r => h('b', null, fmtMoney(r[K.amountKey])) },
    ...(kind === 'cash' ? [{ key: 'cash_remaining', label: 'المتبقي من الكاش', type: 'money' }] : []),
    { key: 'accountant_name', label: 'سجّله', cls: 'nw' },
    { key: 'notes', label: 'ملاحظات', cls: 'notes', render: r => r.notes || '' },
    { key: 'created_at', label: 'وقت الإدخال', render: r => h('span', { class: 'muted num', style: { fontSize: '12px' } }, r.created_at.slice(0, 16)) },
    { key: '', label: '', noSort: true, cls: 'act', render: r => r.can_edit ? h('span', null,
      h('button', { class: 'btn ghost xs', onclick: () => editRecord(r.id) }, 'تعديل'),
      h('button', { class: 'btn ghost danger xs', onclick: () => deleteRecord(r) }, 'حذف')) : '' },
  ];
  return dataTable({ columns: cols, rows: [], onFilter, rowClass: r => (r.can_edit ? '' : 'other'),
    totals: rs => sumKeys(rs, [K.amountKey, 'cash_remaining']), empty: 'لا توجد سجلات في هذه الفترة' });
}

async function viewRecords(c, kind) {
  const K = KIND[kind];
  const key = kind + 'Period';
  const p = S[key] || (S[key] = { mode: 'month' });
  const table = recordsTable(kind);
  const form = recordForm(kind, { onSaved: () => load() });
  const pb = periodBar(p, () => load());
  append(c, [
    h('div', { class: 'card' }, h('h2', null, 'تسجيل ' + K.title + ' اليومي'),
      h('div', { class: 'info-box', style: { marginBottom: '12px' } }, `يُسجَّل ${K.title} مرة واحدة فقط في اليوم للمنشأة كلها. لتصحيح مبلغ مسجل استخدم (تعديل) من الجدول.`),
      form),
    pb.el,
    h('div', { class: 'card' }, h('h3', null, 'سجلات ' + K.title), table.el)]);
  async function load() {
    const r = await GET('/api/entries?' + qs({ from: p.from, to: p.to, kind }));
    table.setRows(r.rows);
    form.refreshDay();
  }
  S.refresh = load;
  pb.init();
}
function viewCash(c) { return viewRecords(c, 'cash'); }
function viewNetwork(c) { return viewRecords(c, 'network'); }

// ======================================================================= المدفوعات والتحويلات
function paymentForm({ pay = null, onSaved } = {}) {
  const editing = !!pay;
  let tok = token();
  const locked = editing && pay.status === 'transferred' && !isAdmin();
  const date = h('input', { type: 'date', value: pay ? pay.op_date : S.today, max: S.today, disabled: locked });
  const amount = moneyInput(pay?.amount, { disabled: locked });
  const desc = h('input', { type: 'text', value: pay?.description || '', maxlength: 300, placeholder: 'مثال: فاتورة كهرباء، مورد الخضار، صيانة…', disabled: locked, required: true });
  const method = h('select', { disabled: locked || pay?.status === 'transferred' },
    h('option', { value: 'cash', selected: pay?.status === 'cash' }, 'كاش'),
    h('option', { value: 'pending', selected: pay?.status === 'pending' }, 'بانتظار التحويل'),
    pay?.status === 'transferred' ? h('option', { value: 'transferred', selected: true }, 'تم التحويل (معتمد)') : null);
  const hint = h('div', { class: 'hint' });
  const updHint = () => { hint.textContent = method.value === 'pending' ? 'ستظهر للمدير كتحويل معلّق حتى يعتمده.' : ''; };
  method.addEventListener('change', updHint); updHint();
  const err = h('div', { class: 'error-box hidden' });
  const btn = h('button', { class: 'btn', type: 'submit', disabled: locked }, editing ? 'حفظ التعديلات' : 'حفظ الدفعة');
  async function submit(e, confirmDup = false) {
    e && e.preventDefault();
    showErr(err, '');
    const a = parseMoney(amount.value);
    if (isNaN(a) || !a) return showErr(err, 'أدخل مبلغ الدفعة بشكل صحيح.');
    if (!desc.value.trim()) { desc.focus(); return showErr(err, 'البيان إلزامي: اكتب وصف الدفعة.'); }
    const payload = { op_date: date.value, amount: amount.value, description: desc.value, payment_method: method.value };
    btnBusy(btn, true);
    try {
      if (editing) { payload.version = pay.version; await api('PUT', '/api/payments/' + pay.id, payload); toast('تم حفظ التعديلات', 'ok'); }
      else {
        payload.client_token = tok; payload.confirm_duplicate = confirmDup;
        const r = await api('POST', '/api/payments', payload);
        toast(r.already_saved ? 'هذه الدفعة محفوظة مسبقاً' : 'تم حفظ الدفعة', 'ok');
        tok = token(); amount.value = ''; desc.value = ''; method.value = 'cash'; updHint(); amount.focus();
      }
      btnBusy(btn, false);
      onSaved && onSaved();
    } catch (x) {
      btnBusy(btn, false);
      if (x.status === 409 && x.data.duplicate) { if (await confirmBox(x.message, { ok: 'نعم، سجّلها مرة أخرى' })) submit(null, true); return; }
      showErr(err, x.message);
    }
  }
  return h('form', { onsubmit: submit, novalidate: true },
    h('div', { class: 'form-grid' },
      fld('التاريخ', date),
      fld('مبلغ المدفوعات', amount),
      fld('البيان (إلزامي)', desc, null, 'full'),
      h('div', { class: 'field' }, h('label', null, 'طريقة الدفع'), method, hint),
      h('div', { class: 'field' }, h('label', null, 'المحاسب'), h('input', { type: 'text', value: editing ? pay.accountant_name : S.me.full_name, disabled: true })),
      locked ? h('div', { class: 'full warn-box' }, bt(`هذه الدفعة معتمدة (تم التحويل) بواسطة ${pay.approved_by_name || 'المدير'} في ${pay.approved_at}، ولا يعدّلها إلا المدير.`)) : null,
      editing && pay.status === 'transferred' && isAdmin() ? h('div', { class: 'full info-box' }, bt(`معتمدة بواسطة ${pay.approved_by_name} في ${pay.approved_at}. لإعادتها للانتظار استخدم (إلغاء الاعتماد).`)) : null,
      h('div', { class: 'full' }, err),
      h('div', { class: 'full btns' }, btn)));
}
function editPayment(id) {
  GET('/api/payments/' + id).then(r => {
    const close = modal('تعديل دفعة', paymentForm({ pay: r.payment, onSaved: () => { close(); S.refresh && S.refresh(); } }));
  }).catch(e => toast(e.message, 'err'));
}
async function deletePayment(row) {
  if (!await confirmBox(`حذف الدفعة (${row.description}) بمبلغ ${fmtMoney(row.amount)}؟ سيُسجَّل الحذف في سجل الرقابة.`, { ok: 'حذف', danger: true })) return;
  try { await api('DELETE', `/api/payments/${row.id}?version=${row.version}`); toast('تم الحذف', 'ok'); S.refresh && S.refresh(); }
  catch (e) { toast(e.message, 'err'); }
}

async function viewPayments(c) {
  const p = S.payPeriod || (S.payPeriod = { mode: 'month' });
  let status = S.payStatus ?? '';
  const tabs = h('div', { class: 'tabs' });
  const acc = accountantSelect('');
  const cards = h('div');
  const selected = new Set();
  const bulkBtn = h('button', { class: 'btn ok sm hidden', onclick: e => approve([...selected], e.target) }, 'اعتماد المحدد');
  const cols = [
    ...(isAdmin() ? [{ key: '', label: '', noSort: true, render: r => r.status === 'pending' ? h('input', { type: 'checkbox', checked: selected.has(r.id),
      onchange: e => { e.target.checked ? selected.add(r.id) : selected.delete(r.id); updBulk(); } }) : '' }] : []),
    { key: 'op_date', label: 'التاريخ', cls: 'nw' },
    { key: 'description', label: 'البيان', render: r => h('b', null, r.description) },
    { key: 'amount', label: 'المبلغ', type: 'money', render: r => h('b', null, fmtMoney(r.amount)) },
    { key: 'status', label: 'الحالة', render: r => statusBadge(r.status), searchText: r => STATUS[r.status] },
    { key: 'accountant_name', label: 'المحاسب', cls: 'nw' },
    { key: 'approved_by_name', label: 'اعتمد التحويل', render: r => r.approved_by_name ? h('span', null, r.approved_by_name, h('div', { class: 'muted num', style: { fontSize: '11.5px' } }, r.approved_at)) : '—' },
    { key: 'created_at', label: 'وقت الإدخال', render: r => h('span', { class: 'muted num', style: { fontSize: '12px' } }, r.created_at.slice(0, 16)) },
    { key: '', label: '', noSort: true, cls: 'act', render: r => h('span', null,
      isAdmin() && r.status === 'pending' ? h('button', { class: 'btn ok xs', onclick: e => approve([r.id], e.target) }, 'تم التحويل') : null,
      isAdmin() && r.status === 'transferred' ? h('button', { class: 'btn ghost xs', onclick: () => unapprove(r) }, 'إلغاء الاعتماد') : null,
      r.can_edit ? h('button', { class: 'btn ghost xs', onclick: () => editPayment(r.id) }, 'تعديل') : null,
      r.can_edit ? h('button', { class: 'btn ghost danger xs', onclick: () => deletePayment(r) }, 'حذف') : null) },
  ];
  const table = dataTable({ columns: cols, rows: [], totals: rs => sumKeys(rs, ['amount']), empty: 'لا توجد مدفوعات' });
  const updBulk = () => { bulkBtn.classList.toggle('hidden', !selected.size); bulkBtn.textContent = `اعتماد المحدد (${selected.size})`; };
  const pb = periodBar(p, () => load());
  acc.sel.addEventListener('change', () => load());
  const filters = h('div', { class: 'filters' }, isAdmin() ? acc.el : null, h('div', { style: { flex: 1 } }), bulkBtn);
  append(c, [
    h('div', { class: 'card' }, h('h2', null, 'تسجيل دفعة'), paymentForm({ onSaved: () => load() })),
    pb.el, cards,
    h('div', { class: 'card' }, tabs, filters, table.el,
      !isAdmin() ? h('div', { class: 'note' }, 'تظهر هنا مدفوعاتك فقط. اعتماد التحويلات من صلاحية المدير.') : null)]);
  const TABS = [['', 'الكل'], ['pending', 'بانتظار التحويل'], ['transferred', 'تم التحويل'], ['cash', 'كاش']];
  async function load() {
    const r = await GET('/api/payments?' + qs({ from: p.from, to: p.to, accountant: acc.sel.value }));
    selected.clear(); updBulk();
    clear(cards).appendChild(kpiGrid([
      { label: 'إجمالي المدفوعات (الفترة)', value: r.summary.cash + r.summary.pending + r.summary.transferred, type: 'money', tone: 'primary' },
      { label: 'مدفوعات نقدية', value: r.summary.cash, type: 'money' },
      { label: 'بانتظار التحويل', value: r.summary.pending, type: 'money', tone: 'pending' },
      { label: 'تم التحويل', value: r.summary.transferred, type: 'money', tone: 'done' },
      { label: `كل المعلّق حتى الآن (${r.all_pending.count} دفعة)`, value: r.all_pending.amount, type: 'money', tone: 'warn' },
    ]));
    const counts = { pending: 0, transferred: 0, cash: 0, '': r.rows.length };
    r.rows.forEach(x => counts[x.status]++);
    clear(tabs);
    TABS.forEach(([k, l]) => tabs.appendChild(h('button', { class: status === k ? 'on' : '', onclick: () => { status = k; S.payStatus = k; load(); } },
      l, k === 'pending' && counts.pending ? h('span', { class: 'count' }, counts.pending) : ` (${counts[k]})`)));
    table.setRows(status ? r.rows.filter(x => x.status === status) : r.rows);
  }
  S.refresh = load;
  pb.init();
}
async function unapprove(r) {
  if (!await confirmBox(`إلغاء اعتماد التحويل بمبلغ ${fmtMoney(r.amount)} وإعادته إلى (بانتظار التحويل)؟`, { ok: 'إلغاء الاعتماد', danger: true })) return;
  try { await api('POST', `/api/payments/${r.id}/unapprove`); toast('تم إلغاء الاعتماد', 'ok'); S.refresh && S.refresh(); }
  catch (e) { toast(e.message, 'err'); }
}

// ======================================================================= التقارير
function renderReport(rep) {
  const el = h('div');
  el.appendChild(h('div', { class: 'report-head' },
    h('div', null, h('div', { class: 'org' }, rep.org), h('div', { class: 'title' }, rep.title)),
    h('div', { class: 'meta' }, h('div', null, 'الفترة: ', bt(rep.subtitle)), h('div', null, 'تاريخ الإصدار: ', bt(rep.generated_at), ' — ' + rep.generated_by))));
  if (rep.kpis.length) el.appendChild(kpiGrid(rep.kpis, rep.currency));
  for (const sec of rep.sections) {
    const s = h('div', { class: 'report-sec' }, h('h4', null, sec.title));
    if (sec.kind === 'chart') {
      s.appendChild(sec.values.length ? barChart(sec.labels, sec.values, { average: sec.average }) : h('div', { class: 'empty' }, 'لا توجد بيانات'));
    } else {
      const cols = sec.columns.map(c => ({ ...c, render: c.type === 'status' ? r => statusBadge(r[c.key]) : undefined, cls: c.key === 'notes' ? 'notes' : '' }));
      s.appendChild(dataTable({ columns: cols, rows: sec.rows, search: sec.rows.length > 15, pageSize: 100, rowClass: r => (r._strong ? 'tot' : ''),
        totals: sec.totals ? () => sec.totals : null }).el);
      if (sec.note) s.appendChild(h('div', { class: 'note' }, sec.note));
    }
    el.appendChild(s);
  }
  el.appendChild(h('div', { class: 'note' }, 'الإيرادات = الكاش + الشبكة. المتبقي من الكاش والمدفوعات تُعرض مستقلة ولا تُحتسب مرتين.'));
  return el;
}

async function viewReports(c) {
  const t = S.today;
  const R = S.rep || (S.rep = { kind: 'daily', date: t, year: +t.slice(0, 4), month: +t.slice(5, 7),
    from: t.slice(0, 8) + '01', to: t, user_id: String(S.me.id) });
  const KINDS = [['daily', 'التقرير اليومي'], ['monthly', 'التقرير الشهري وتحليل الأيام'], ['remaining', 'المبالغ المتبقية والتحويلات'],
    ['summary', 'ملخص الإيرادات والمتبقي'], ['accountant', 'كشف تفصيلي لمحاسب'], ...(isAdmin() ? [['performance', 'أداء المحاسبين']] : [])];
  const tabs = h('div', { class: 'tabs' });
  const params = h('div', { class: 'filters' });
  const out = h('div', { class: 'card' });
  const url = fmt => `/api/reports/${R.kind}?` + qs(Object.assign(paramObj(), { format: fmt }));
  const paramObj = () => {
    if (R.kind === 'daily') return { date: R.date };
    if (R.kind === 'monthly') return { year: R.year, month: R.month };
    const o = { from: R.from, to: R.to };
    if (R.kind === 'accountant') o.user_id = R.user_id;
    return o;
  };
  const actions = h('div', { class: 'btns no-print' },
    h('button', { class: 'btn sec sm', onclick: () => window.open(url('html') + '&print=1', '_blank') }, 'طباعة'),
    h('a', { class: 'btn sec sm', onclick: e => { e.currentTarget.href = url('xlsx'); } , href: '#' }, 'تصدير Excel'),
    h('a', { class: 'btn sec sm', onclick: e => { e.currentTarget.href = url('pdf'); }, href: '#' }, 'تصدير PDF'));
  append(c, [tabs, h('div', { class: 'card no-print' }, h('div', { class: 'card-head' }, h('div', { style: { flex: 1 } }, params), actions)), out]);
  const field = (label, input) => h('div', { class: 'field' }, h('label', null, label), input);
  function buildParams() {
    clear(tabs);
    KINDS.forEach(([k, l]) => tabs.appendChild(h('button', { class: R.kind === k ? 'on' : '', onclick: () => { R.kind = k; buildParams(); load(); } }, l)));
    clear(params);
    if (R.kind === 'daily') {
      const d = h('input', { type: 'date', value: R.date, onchange: e => { R.date = e.target.value; load(); } });
      append(params, [field('اليوم', d),
        h('button', { class: 'btn sec sm', onclick: () => { R.date = addDays(R.date, -1); d.value = R.date; load(); } }, '◀ اليوم السابق'),
        h('button', { class: 'btn sec sm', onclick: () => { R.date = addDays(R.date, 1); d.value = R.date; load(); } }, 'اليوم التالي ▶')]);
    } else if (R.kind === 'monthly') {
      const m = h('select', { onchange: e => { R.month = +e.target.value; load(); } }, MONTHS.map((n, i) => h('option', { value: i + 1, selected: R.month === i + 1 }, n)));
      const y = h('select', { onchange: e => { R.year = +e.target.value; load(); } });
      const cy = +t.slice(0, 4);
      for (let yy = cy; yy >= cy - 6; yy--) y.appendChild(h('option', { value: yy, selected: R.year === yy }, yy));
      append(params, [field('الشهر', m), field('السنة', y)]);
    } else {
      const f = h('input', { type: 'date', value: R.from, onchange: e => { R.from = e.target.value; load(); } });
      const to = h('input', { type: 'date', value: R.to, onchange: e => { R.to = e.target.value; load(); } });
      append(params, [field('من', f), field('إلى', to)]);
      if (R.kind === 'accountant') {
        if (isAdmin()) {
          const a = accountantSelect(R.user_id, { all: false });
          a.sel.addEventListener('change', () => { R.user_id = a.sel.value; load(); });
          params.appendChild(a.el);
        } else R.user_id = String(S.me.id);
      }
      const quick = (label, fn) => h('button', { class: 'btn ghost sm', onclick: () => { [R.from, R.to] = fn(); f.value = R.from; to.value = R.to; load(); } }, label);
      append(params, [quick('هذا الشهر', () => periodRange('month')), quick('هذا الأسبوع', () => periodRange('week')), quick('اليوم', () => periodRange('today'))]);
    }
  }
  async function load() {
    clear(out).appendChild(h('div', { class: 'empty' }, 'جارٍ إعداد التقرير…'));
    try { const rep = await GET(url('json')); clear(out).appendChild(renderReport(rep)); }
    catch (e) { clear(out).appendChild(h('div', { class: 'error-box' }, e.message)); }
  }
  S.refresh = load;
  buildParams();
  await load();
}

// ======================================================================= المستخدمون
async function viewUsers(c) {
  const table = dataTable({ columns: [
    { key: 'full_name', label: 'الاسم', render: r => h('b', null, r.full_name) },
    { key: 'username', label: 'اسم المستخدم', render: r => h('span', { class: 'num' }, r.username) },
    { key: 'role', label: 'الصلاحية', render: r => h('span', { class: 'badge r-' + r.role }, ROLES[r.role]), searchText: r => ROLES[r.role] },
    { key: 'active', label: 'الحالة', render: r => h('span', { class: 'badge ' + (r.active ? 'on' : 'off') }, r.active ? 'نشط' : 'موقوف'), searchText: r => r.active ? 'نشط' : 'موقوف' },
    { key: 'entries_count', label: 'العمليات', type: 'int' },
    { key: 'last_login', label: 'آخر دخول', render: r => r.last_login ? bt(r.last_login.slice(0, 16)) : h('span', { class: 'muted' }, 'لم يدخل بعد') },
    { key: 'created_at', label: 'تاريخ الإنشاء', render: r => (r.created_at || '').slice(0, 10) },
    { key: '', label: '', noSort: true, cls: 'act', render: r => h('span', null,
      h('button', { class: 'btn ghost xs', onclick: () => userForm(r) }, 'تعديل'),
      h('button', { class: 'btn ghost xs', onclick: () => resetPw(r) }, 'كلمة المرور'),
      r.id !== S.me.id ? h('button', { class: 'btn ghost xs ' + (r.active ? 'danger' : ''), onclick: () => toggleUser(r) }, r.active ? 'إيقاف' : 'تفعيل') : null) },
  ], rows: [], rowClass: r => (r.active ? '' : 'other') });
  append(c, [h('div', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', null, 'حسابات المستخدمين'),
    h('button', { class: 'btn', onclick: () => userForm(null) }, '+ مستخدم جديد')), table.el,
  h('div', { class: 'note' }, 'لا يمكن حذف المستخدمين حفاظاً على سجل العمليات؛ استخدم الإيقاف لمنع الدخول فوراً.'))]);
  async function load() { table.setRows((await GET('/api/users')).rows); await loadAccountants(); }
  S.refresh = load;
  await load();
}
function userForm(u) {
  const name = h('input', { type: 'text', value: u?.full_name || '' });
  const uname = h('input', { type: 'text', value: u?.username || '', disabled: !!u, autocapitalize: 'none', class: 'num' });
  const role = h('select', { disabled: u && u.id === S.me.id }, h('option', { value: 'accountant', selected: !u || u.role === 'accountant' }, 'محاسب'),
    h('option', { value: 'admin', selected: u?.role === 'admin' }, 'مدير'));
  const pw = h('input', { type: 'text', autocomplete: 'off', placeholder: '6 خانات على الأقل' });
  const err = h('div', { class: 'error-box hidden' });
  const btn = h('button', { class: 'btn' }, 'حفظ');
  const f = (l, i, hint) => h('div', { class: 'field' }, h('label', null, l), i, hint ? h('div', { class: 'hint' }, hint) : null);
  const body = h('div', { style: { display: 'grid', gap: '12px' } }, f('الاسم الكامل', name), f('اسم المستخدم (للدخول)', uname, u ? 'لا يمكن تغيير اسم المستخدم' : 'حروف وأرقام بدون مسافات'),
    f('الصلاحية', role), u ? null : f('كلمة المرور المؤقتة', pw, 'سيُطلب من المستخدم تغييرها عند أول دخول'), err);
  const close = modal(u ? 'تعديل مستخدم' : 'إضافة مستخدم جديد', body, { size: 'sm', footer: [btn] });
  btn.onclick = async () => {
    err.classList.add('hidden'); btnBusy(btn, true);
    try {
      if (u) await api('PUT', '/api/users/' + u.id, { full_name: name.value, role: role.value });
      else await api('POST', '/api/users', { full_name: name.value, username: uname.value, role: role.value, password: pw.value });
      toast('تم الحفظ', 'ok'); close(); S.refresh && S.refresh();
    } catch (e) { err.textContent = e.message; err.classList.remove('hidden'); btnBusy(btn, false); }
  };
}
function resetPw(u) {
  const pw = h('input', { type: 'text', autocomplete: 'off', placeholder: '6 خانات على الأقل' });
  const err = h('div', { class: 'error-box hidden' });
  const btn = h('button', { class: 'btn' }, 'تعيين');
  const close = modal('تعيين كلمة مرور: ' + u.full_name, h('div', { style: { display: 'grid', gap: '12px' } },
    h('div', { class: 'field' }, h('label', null, 'كلمة المرور الجديدة'), pw, h('div', { class: 'hint' }, 'سيتم تسجيل خروج المستخدم ويُطلب منه تغييرها عند الدخول')), err),
  { size: 'sm', footer: [btn] });
  btn.onclick = async () => {
    btnBusy(btn, true);
    try { await api('POST', `/api/users/${u.id}/password`, { password: pw.value }); toast('تم تعيين كلمة المرور', 'ok'); close();
      if (u.id === S.me.id) boot(); }
    catch (e) { err.textContent = e.message; err.classList.remove('hidden'); btnBusy(btn, false); }
  };
}
async function toggleUser(u) {
  const msg = u.active ? `إيقاف حساب ${u.full_name}؟ سيتم تسجيل خروجه فوراً ولن يستطيع الدخول.` : `إعادة تفعيل حساب ${u.full_name}؟`;
  if (!await confirmBox(msg, { ok: u.active ? 'إيقاف' : 'تفعيل', danger: u.active })) return;
  try { await api('PUT', '/api/users/' + u.id, { active: u.active ? 0 : 1 }); toast('تم', 'ok'); S.refresh && S.refresh(); }
  catch (e) { toast(e.message, 'err'); }
}

// ======================================================================= سجل الرقابة
const ACTIONS = { create: 'إضافة', update: 'تعديل', delete: 'حذف', restore: 'استرجاع', approve: 'اعتماد تحويل', unapprove: 'إلغاء اعتماد',
  login: 'تسجيل دخول', logout: 'تسجيل خروج', login_failed: 'محاولة دخول فاشلة', password: 'تغيير كلمة المرور', activate: 'تفعيل حساب',
  deactivate: 'إيقاف حساب', backup: 'نسخة احتياطية', migrate: 'ترقية النظام' };
const ENTITIES = { cash: 'سجل كاش', network: 'سجل شبكة', entry: 'عملية (النسخة السابقة)', payment: 'دفعة', user: 'مستخدم', settings: 'الإعدادات', session: 'جلسة', system: 'النظام' };
const FIELDS = { kind: 'النوع', description: 'البيان', logo: 'الشعار', op_date: 'التاريخ', cash: 'الكاش', cash_remaining: 'المتبقي من الكاش', network: 'الشبكة', notes: 'ملاحظات',
  created_by: 'المحاسب', entry_id: 'رقم العملية', owner_id: 'المحاسب', amount: 'المبلغ', status: 'الحالة', approved_by: 'اعتمده',
  approved_at: 'وقت الاعتماد', username: 'اسم المستخدم', full_name: 'الاسم', role: 'الصلاحية', active: 'الحالة',
  org_name: 'اسم المنشأة', currency: 'العملة', org_subtitle: 'وصف المنشأة' };
function auditValue(k, v, names) {
  if (v == null || v === '') return '—';
  if (['cash', 'cash_remaining', 'network', 'amount'].includes(k)) return fmtMoney(v);
  if (['created_by', 'owner_id', 'approved_by'].includes(k)) return names[v] || ('#' + v);
  if (k === 'status') return STATUS[v] || v;
  if (k === 'role') return ROLES[v] || v;
  if (k === 'active') return v ? 'نشط' : 'موقوف';
  if (k === 'kind') return v === 'cash' ? 'كاش' : v === 'network' ? 'شبكة' : v;
  if (k === 'logo') return v ? 'تم تغيير الشعار' : 'بدون شعار';
  return String(v);
}
async function viewAudit(c) {
  const p = S.auditPeriod || (S.auditPeriod = { mode: 'week' });
  const user = accountantSelect('', { label: 'المستخدم' });
  const ent = h('select', null, h('option', { value: '' }, 'الكل'), Object.entries(ENTITIES).map(([k, v]) => h('option', { value: k }, v)));
  const act = h('select', null, h('option', { value: '' }, 'الكل'), Object.entries(ACTIONS).map(([k, v]) => h('option', { value: k }, v)));
  const hide = h('input', { type: 'checkbox', checked: true });
  const list = h('div');
  const pb = periodBar(p, () => load());
  [user.sel, ent, act, hide].forEach(x => x.addEventListener('change', () => load()));
  append(c, [pb.el, h('div', { class: 'card' },
    h('div', { class: 'filters' }, user.el, h('div', { class: 'field' }, h('label', null, 'النوع'), ent), h('div', { class: 'field' }, h('label', null, 'الإجراء'), act),
      h('label', { class: 'check' }, hide, 'إخفاء الدخول والخروج')),
    h('div', { class: 'info-box', style: { marginBottom: '12px' } }, 'السجل يُكتب تلقائياً من قاعدة البيانات عند كل إضافة أو تعديل أو حذف أو اعتماد، ولا يمكن تعديله أو حذفه من أي مستخدم.'),
    list)]);
  async function load() {
    const r = await GET('/api/audit?' + qs({ from: p.from, to: p.to, user: user.sel.value, entity: ent.value, action: act.value, hide_sessions: hide.checked ? 1 : '' }));
    clear(list);
    if (!r.rows.length) { list.appendChild(h('div', { class: 'empty' }, 'لا توجد سجلات')); return; }
    for (const l of r.rows.slice(0, 500)) {
      const o = l.old_json ? JSON.parse(l.old_json) : null, n = l.new_json ? JSON.parse(l.new_json) : null;
      let diff = null;
      const keys = [...new Set([...Object.keys(o || {}), ...Object.keys(n || {})])];
      if (o && n && keys.length) {
        const changed = keys.filter(k => JSON.stringify(o[k]) !== JSON.stringify(n[k]));
        if (changed.length) diff = h('table', { class: 'diff' }, h('tr', null, h('th', null, 'الحقل'), h('th', null, 'القيمة القديمة'), h('th', null, 'القيمة الجديدة')),
          changed.map(k => h('tr', null, h('td', null, FIELDS[k] || k), h('td', { class: 'old' }, auditValue(k, o[k], r.names)), h('td', { class: 'new' }, auditValue(k, n[k], r.names)))));
      } else if (o || n) {
        const src = n || o;
        diff = h('table', { class: 'diff' }, Object.keys(src).filter(k => src[k] != null && src[k] !== '').map(k =>
          h('tr', null, h('th', null, FIELDS[k] || k), h('td', { class: l.action === 'delete' ? 'old' : '' }, auditValue(k, src[k], r.names)))));
      }
      list.appendChild(h('div', { class: 'audit-item' },
        h('div', { class: 'audit-top' },
          h('span', { class: 'act a-' + l.action }, ACTIONS[l.action] || l.action),
          h('span', null, (ENTITIES[l.entity] || l.entity) + (l.entity_id ? ' #' + l.entity_id : '')),
          h('span', { class: 'muted' }, 'بواسطة: ', h('b', null, l.user_name || 'النظام')),
          h('span', { class: 'muted num' }, l.at),
          l.note ? h('span', { class: 'muted' }, bt(l.note)) : null,
          l.action === 'delete' && ['cash', 'network', 'payment'].includes(l.entity) ? h('button', { class: 'btn ghost xs', onclick: async () => {
            if (!await confirmBox('استرجاع هذا السجل المحذوف؟')) return;
            const url = l.entity === 'payment' ? `/api/payments/${l.entity_id}/restore` : `/api/entries/${l.entity_id}/restore`;
            try { await api('POST', url); toast('تم الاسترجاع', 'ok'); load(); } catch (e) { toast(e.message, 'err'); }
          } }, 'استرجاع') : null),
        diff));
    }
    if (r.rows.length > 500) list.appendChild(h('div', { class: 'note' }, 'يتم عرض أحدث 500 سجل؛ ضيّق الفترة لرؤية المزيد.'));
  }
  S.refresh = load;
  pb.init();
}

// ======================================================================= الإعدادات والنسخ الاحتياطي
async function viewSettings(c) {
  const s = S.settings;
  const org = h('input', { type: 'text', value: s.org_name || '' });
  const sub = h('input', { type: 'text', value: s.org_subtitle || '', placeholder: 'مثال: الفرع الرئيسي — سجل تجاري ...' });
  const cur = h('input', { type: 'text', value: s.currency || '' });
  const btn = h('button', { class: 'btn' }, 'حفظ الإعدادات');
  btn.onclick = async () => {
    btnBusy(btn, true);
    try { const r = await api('PUT', '/api/settings', { org_name: org.value, org_subtitle: sub.value, currency: cur.value });
      S.settings = r.settings; toast('تم حفظ الإعدادات', 'ok'); $('.brand .org').textContent = r.settings.org_name; }
    catch (e) { toast(e.message, 'err'); }
    btnBusy(btn, false);
  };
  const backups = h('div');
  const mk = h('button', { class: 'btn sec', onclick: async e => { btnBusy(e.target, true, 'جارٍ النسخ…'); try { await api('POST', '/api/backups'); toast('تم إنشاء نسخة احتياطية', 'ok'); await loadB(); } catch (x) { toast(x.message, 'err'); } btnBusy(e.target, false); } }, 'إنشاء نسخة الآن');
  append(c, [
    h('div', { class: 'card' }, h('h2', null, 'بيانات المنشأة (تظهر في رأس التقارير)'),
      h('div', { class: 'form-grid' },
        h('div', { class: 'field' }, h('label', null, 'اسم المنشأة'), org),
        h('div', { class: 'field' }, h('label', null, 'العملة'), cur),
        h('div', { class: 'field full' }, h('label', null, 'سطر وصفي (اختياري)'), sub),
        h('div', { class: 'full' }, btn))),
    logoCard(),
    h('div', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', null, 'النسخ الاحتياطية'), mk), backups)]);
  async function loadB() {
    const r = await GET('/api/backups');
    clear(backups);
    backups.appendChild(h('div', { class: 'info-box', style: { marginBottom: '10px' } },
      `يتم إنشاء نسخة احتياطية تلقائياً كل ${r.every_hours} ساعات، ويُحتفظ بآخر ${r.keep} نسخة في المجلد: `, h('span', { class: 'num' }, r.folder)));
    backups.appendChild(dataTable({ search: false, pageSize: 20, rows: r.rows, empty: 'لا توجد نسخ بعد', columns: [
      { key: 'name', label: 'الملف', render: x => h('span', { class: 'num' }, x.name) },
      { key: 'at', label: 'الوقت', cls: 'nw' },
      { key: 'size', label: 'الحجم', type: 'int', render: x => (x.size / 1024).toFixed(0) + ' KB' },
      { key: '', label: '', noSort: true, cls: 'act', render: x => h('a', { class: 'btn ghost xs', href: '/api/backups/' + encodeURIComponent(x.name) }, 'تنزيل') }] }).el);
  }
  await loadB();
}

function logoCard() {
  const preview = h('div', { class: 'logo-preview' });
  const file = h('input', { type: 'file', accept: 'image/png,image/jpeg,image/webp' });
  const up = h('button', { class: 'btn sec' }, 'رفع الشعار');
  const rm = h('button', { class: 'btn ghost danger' }, 'إزالة الشعار');
  const render = () => {
    clear(preview).appendChild(logoUrl() ? h('img', { src: logoUrl(), alt: 'الشعار' }) : h('span', { class: 'muted' }, 'لا يوجد شعار'));
    rm.classList.toggle('hidden', !logoUrl());
  };
  const apply = settings => { S.settings = settings; renderShell(); route(); };
  up.onclick = async () => {
    if (!file.files.length) return toast('اختر صورة أولاً', 'err');
    if (file.files[0].size > 4 * 1024 * 1024) return toast('حجم الصورة كبير (الحد 4 ميجا)', 'err');
    const fd = new FormData(); fd.append('logo', file.files[0]);
    btnBusy(up, true, 'جارٍ الرفع…');
    try {
      const res = await fetch('/api/settings/logo', { method: 'POST', body: fd, headers: { 'X-Requested-With': 'fetch' }, credentials: 'same-origin' });
      const j = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(j.error || 'تعذر رفع الشعار');
      toast('تم رفع الشعار', 'ok'); apply(j.settings);
    } catch (e) { toast(e.message, 'err'); btnBusy(up, false); }
  };
  rm.onclick = async () => {
    if (!await confirmBox('إزالة الشعار؟')) return;
    try { const j = await api('DELETE', '/api/settings/logo'); toast('تمت إزالة الشعار', 'ok'); apply(j.settings); } catch (e) { toast(e.message, 'err'); }
  };
  render();
  return h('div', { class: 'card' }, h('h2', null, 'شعار المنشأة'),
    h('div', { class: 'logo-row' }, preview, h('div', null,
      h('div', { class: 'hint', style: { marginBottom: '8px' } }, 'يظهر في أعلى يمين الشاشة وفي رأس التقارير المطبوعة وملفات PDF وExcel. يفضّل PNG بخلفية شفافة.'),
      file, h('div', { class: 'btns', style: { marginTop: '10px' } }, up, rm))));
}

boot().catch(e => { clear($('#app')).appendChild(h('div', { class: 'boot' }, e.message || 'تعذر تشغيل النظام')); });
