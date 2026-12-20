'use strict';
const $ = (s) => document.querySelector(s),
  esc = (v) =>
    String(v ?? '').replace(
      /[&<>"']/g,
      (x) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[x],
    );
const icons = {
  home: 'M3 10l9-7 9 7v11H3z M9 21v-7h6v7',
  calendar: 'M3 5h18v16H3z M7 3v4 M17 3v4 M3 10h18',
  users:
    'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2 M16 4a4 4 0 0 1 0 8 M22 21v-2a4 4 0 0 0-3-4 M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
  service: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  bell: 'M18 8a6 6 0 0 0-12 0c0 7-3 7-3 10h18c0-3-3-3-3-10 M10 21h4',
  settings: 'M4 6h16 M4 12h16 M4 18h16 M8 4v4 M16 10v4 M10 16v4',
  clock: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18 M12 7v5l3 2',
  check: 'M5 12l4 4L19 6',
  logout: 'M9 3H3v18h6 M9 12h12 M17 8l4 4-4 4',
  menu: 'M3 6h18 M3 12h18 M3 18h18',
};
const icon = (k) =>
  `<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[k] || icons.calendar}"/></svg>`;
const brand = () =>
  `<a class="brand" href="#home"><span class="mark">✓</span><span>موعد<span style="color:#83ad6e">.</span><small>MAWID</small></span></a>`;
let me = null,
  catalog = null,
  appts = [],
  people = [],
  staff = [],
  services = [],
  notices = [],
  page = 'home',
  weekShift = 0,
  renderVersion = 0,
  toastTimer;
const statuses = {
  pending: 'بانتظار التأكيد',
  confirmed: 'مؤكد',
  completed: 'مكتمل',
  cancelled: 'ملغى',
};
const roleNames = { admin: 'مدير النظام', staff: 'موظف', customer: 'عميل' };
const money = (n) =>
  new Intl.NumberFormat('ar-SA', {
    style: 'currency',
    currency: catalog?.settings.currency || 'SAR',
    maximumFractionDigits: 2,
  }).format(n / 100);
const daykey = (d) =>
  new Intl.DateTimeFormat('en-CA', {
    timeZone: catalog?.settings.timezone || 'Asia/Riyadh',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(d);
const datetime = (s) =>
  new Date(s).toLocaleString('ar-SA-u-ca-gregory', {
    timeZone: catalog.settings.timezone,
    dateStyle: 'medium',
    timeStyle: 'short',
  });
const today = () => daykey(new Date());
const badge = (s) => `<span class="tag ${esc(s)}">${statuses[s] || esc(s)}</span>`;
async function api(url, method = 'GET', body) {
  let r = await fetch('/api' + url, {
    method,
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  let j = await r.json();
  if (!r.ok) {
    let msg = Array.isArray(j.detail)
      ? j.detail.map((x) => `${x.loc.at(-1)}: ${x.msg}`).join('\n')
      : j.detail;
    throw Error(msg || 'تعذر تنفيذ الطلب');
  }
  return j;
}
function toast(s) {
  $('#toast').textContent = s;
  $('#toast').style.display = 'block';
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($('#toast').style.display = 'none'), 3500);
}
function navigate(p) {
  if (location.hash === '#' + p) render();
  else location.hash = p;
}
window.addEventListener('hashchange', () => {
  weekShift = 0;
  render();
});
function modal(title, body) {
  let d = $('#modal');
  if (d.open) d.close();
  d.innerHTML = `<div class="modal-body"><div class="row between modal-head"><h2>${esc(title)}</h2><button class="close" onclick="closeModal()" aria-label="إغلاق">×</button></div>${body}</div>`;
  d.showModal();
}
function closeModal() {
  $('#modal').close();
}
const field = (label, name, value = '', type = 'text', extra = '') =>
  `<label class="field">${label}<input name="${name}" type="${type}" value="${esc(value)}" ${extra}></label>`;
const textarea = (label, name, value = '') =>
  `<label class="field full">${label}<textarea name="${name}" maxlength="1000">${esc(value)}</textarea></label>`;
const options = (items, val) =>
  items
    .map(
      ([id, label]) =>
        `<option value="${esc(id)}" ${String(id) === String(val) ? 'selected' : ''}>${esc(label)}</option>`,
    )
    .join('');
const select = (label, name, items, val) =>
  `<label class="field">${label}<select name="${name}" required>${options(items, val)}</select></label>`;
const actions = (label = 'حفظ التغييرات') =>
  `<div class="error" id="formError" role="alert"></div><div class="form-actions"><button type="button" class="btn" onclick="closeModal()">إلغاء</button><button class="btn primary" type="submit">${label}</button></div>`;
function bindForm(fn) {
  let f = $('#modal form');
  f.onsubmit = async (e) => {
    e.preventDefault();
    let b = f.querySelector('button[type=submit]');
    b.disabled = true;
    $('#formError').textContent = '';
    try {
      await fn(Object.fromEntries(new FormData(f)), f);
      closeModal();
      toast('تمت العملية بنجاح');
      await render();
    } catch (err) {
      $('#formError').textContent = err.message;
    } finally {
      b.disabled = false;
    }
  };
}
function auth(register = false, after = null) {
  modal(
    register ? 'إنشاء حساب' : 'تسجيل الدخول',
    `<p class="auth-intro">${register ? 'انضم إلى موعد واحجز خدماتك بسهولة.' : 'مرحباً بعودتك إلى مساحة موعد.'}</p><form><div class="form-grid">${register ? field('الاسم الكامل', 'name', '', 'text', 'required minlength="2" maxlength="100"') + field('رقم الهاتف', 'phone', '', 'tel', 'maxlength="40"') : ''}${field('البريد الإلكتروني', 'email', '', 'email', 'required autocomplete="email"')}${field('كلمة المرور', 'password', '', 'password', `required ${register ? 'minlength="12" autocomplete="new-password"' : 'autocomplete="current-password"'}`)}</div>${actions(register ? 'إنشاء الحساب' : 'دخول')}</form><p>${register ? 'لديك حساب؟' : 'ليس لديك حساب؟'} <button class="link" id="authSwitch">${register ? 'تسجيل الدخول' : 'أنشئ حساباً'}</button></p>`,
  );
  $('#authSwitch').onclick = () => auth(!register, after);
  let f = $('#modal form');
  f.onsubmit = async (e) => {
    e.preventDefault();
    let b = f.querySelector('[type=submit]');
    b.disabled = true;
    try {
      me = await api(
        '/auth/' + (register ? 'register' : 'login'),
        'POST',
        Object.fromEntries(new FormData(f)),
      );
      closeModal();
      toast('أهلاً ' + me.name);
      if (after && me.role === 'customer') await after();
      else navigate('dashboard');
    } catch (e) {
      $('#formError').textContent = e.message;
    } finally {
      b.disabled = false;
    }
  };
}
async function logout() {
  try {
    await api('/auth/logout', 'POST');
    me = null;
    navigate('home');
  } catch (e) {
    toast(e.message);
  }
}
function publicHeader() {
  return `<header class="public-header"><div class="wrap row between">${brand()}<nav class="row public-nav"><a href="#home">الرئيسية</a><a href="#services">الخدمات</a><a href="#team">فريقنا</a>${me ? '<button class="btn primary" onclick="navigate(\'dashboard\')">لوحة حسابي</button>' : '<button class="btn" onclick="auth()">دخول</button><button class="btn primary" onclick="auth(true)">إنشاء حساب</button>'}</nav></div></header>`;
}
function serviceCards() {
  return catalog.services.length
    ? catalog.services
        .map(
          (s) =>
            `<article class="card service-card"><div class="row between"><span class="service-icon">${icon('service')}</span><span class="tag">${esc(s.category)}</span></div><h3>${esc(s.name)}</h3><p>${esc(s.description)}</p><div class="row between"><span class="muted">${icon('clock')} ${s.duration} دقيقة</span><span class="price">${money(s.price)}</span></div><button class="btn primary" onclick="booking(${s.id})">احجز الخدمة ←</button></article>`,
        )
        .join('')
    : '<div class="empty">لا توجد خدمات متاحة حالياً.</div>';
}
function publicPage(p) {
  let c = catalog.settings;
  return `${publicHeader()}<main class="wrap">${
    p === 'home'
      ? `<section class="hero"><div class="hero-card"><div><div class="eyebrow">${esc(c.name)} / حجوزات إلكترونية</div><h1>وقتك ثمين.<br>خلّ موعدك <span>أسهل.</span></h1><p>اختر خدمتك، تعرّف على فريقنا واحجز الوقت الذي يناسبك، من أي مكان وفي أي وقت. كل تفاصيل موعدك في مكان واحد.</p><div class="row"><button class="btn lime" onclick="navigate('services')">استكشف الخدمات ←</button><button class="btn" onclick="${me ? "navigate('dashboard')" : 'auth()'}">متابعة حجوزاتي</button></div></div><div class="preview"><div class="row between"><b>رحلة حجز بسيطة</b><span class="tag">متاح أونلاين</span></div>${[
          ['01', 'اختر الخدمة', 'تصفح الخدمات والأسعار'],
          ['02', 'حدد الوقت', 'الأوقات المتاحة مباشرة'],
          ['03', 'أكد حجزك', 'تابع الموعد من حسابك'],
        ]
          .map(
            ([n, t, d]) =>
              `<div class="mini"><span class="mini-time">${n}</span><div><b>${t}</b><small>${d}</small></div></div>`,
          )
          .join('')}</div></div></section>`
      : ''
  }${p !== 'team' ? `<section class="section"><div class="row between section-title"><div><div class="eyebrow">خدماتنا</div><h2>اختر ما يناسب احتياجك</h2></div><span class="muted">${catalog.services.length} خدمات متاحة</span></div><div class="grid">${serviceCards()}</div></section>` : ''}${p !== 'services' ? `<section class="section"><div class="section-title"><div class="eyebrow">فريق العمل</div><h2>معك في كل خطوة</h2></div><div class="grid">${catalog.staff.map((s) => `<div class="card row"><span class="avatar">${esc(s.name[0])}</span><div><h3>${esc(s.name)}</h3><p>${esc(s.title)}</p><p>${esc(s.bio)}</p></div></div>`).join('') || '<p>سيتم إضافة الفريق قريباً.</p>'}</div></section>` : ''}<footer class="footer row between">${brand()}<div><p>${esc(c.email)} · ${esc(c.phone)}</p><p>ساعات العمل ${esc(c.open_time)} – ${esc(c.close_time)} (${esc(c.timezone)})</p></div></footer></main>`;
}
const navs = [
  ['dashboard', 'نظرة عامة', 'home'],
  ['appointments', 'المواعيد', 'clock'],
  ['calendar', 'التقويم', 'calendar'],
  ['customers', 'العملاء', 'users'],
  ['staff', 'الموظفون', 'users'],
  ['manage-services', 'إدارة الخدمات', 'service'],
  ['notifications', 'الإشعارات', 'bell'],
  ['settings', 'الإعدادات', 'settings'],
  ['audit', 'سجل العمليات', 'check'],
  ['account', 'حسابي', 'settings'],
];
function permitted(p) {
  return (
    ['dashboard', 'appointments', 'calendar', 'notifications', 'account'].includes(p) ||
    me?.role === 'admin' ||
    (me?.role === 'staff' && p === 'customers')
  );
}
function shell(body) {
  let unread = notices.filter((x) => !x.is_read).length;
  return `<div class="shell"><aside class="sidebar" id="sidebar">${brand()}<div class="navlabel">مساحة العمل</div>${navs
    .filter(([p]) => permitted(p))
    .map(
      ([p, t, i]) =>
        `<button class="navbtn ${page === p ? 'active' : ''}" onclick="navigate('${p}')">${icon(i)} ${t}${p === 'notifications' && unread ? ` (${unread})` : ''}</button>`,
    )
    .join(
      '',
    )}<div class="sidebar-bottom"><div class="row"><span class="avatar" style="color:#19392f">${esc(me.name[0])}</span><div><b>${esc(me.name)}</b><small style="display:block">${roleNames[me.role]}</small></div></div><button class="btn" onclick="navigate('home')">زيارة موقع الحجز ↗</button><button class="btn" onclick="logout()">${icon('logout')} تسجيل الخروج</button></div></aside><main class="main"><header class="topbar row between"><div class="row"><button class="btn small mobile-toggle" onclick="$('#sidebar').classList.toggle('open')">${icon('menu')}</button><span class="muted">مساحة العمل /</span><b>${navs.find((n) => n[0] === page)?.[1] || ''}</b></div><div class="row"><span class="user-label muted">${esc(catalog.settings.name)}</span><button class="btn small" onclick="navigate('notifications')">${icon('bell')} ${unread || ''}</button><button class="btn primary small" onclick="booking()">＋ موعد جديد</button></div></header><div class="content">${body}</div></main></div>`;
}
function heading(t, d, extra = '') {
  return `<div class="heading row between"><div><h1>${t}</h1><p>${d}</p></div>${extra}</div>`;
}
function table(headers, items) {
  return items.length
    ? `<div class="table-wrap"><table class="table"><thead><tr>${headers.map((x) => `<th>${x}</th>`).join('')}</tr></thead><tbody>${items.join('')}</tbody></table></div>`
    : '<div class="empty">لا توجد بيانات لعرضها حالياً.</div>';
}
function apTable(list) {
  return table(
    ['العميل / الخدمة', 'الموظف', 'الموعد', 'الحالة', 'الإجراءات'],
    list.map(
      (a) =>
        `<tr><td><b>${esc(a.customer_name)}</b><br><span class="muted">${esc(a.service_name)}</span></td><td>${esc(a.staff_name)}</td><td>${datetime(a.start_at)}</td><td>${badge(a.status)}</td><td><div class="row">${['pending', 'confirmed'].includes(a.status) ? `<button class="btn small" onclick="booking(${a.service_id},${a.id})">تعديل</button><button class="btn small danger" onclick="changeStatus(${a.id},'cancelled')">إلغاء</button>` : ''}${me.role !== 'customer' && a.status === 'pending' ? `<button class="btn small" onclick="changeStatus(${a.id},'confirmed')">تأكيد</button>` : ''}${me.role !== 'customer' && a.status === 'confirmed' && new Date(a.end_at) <= new Date() ? `<button class="btn small" onclick="changeStatus(${a.id},'completed')">إكمال</button>` : ''}</div></td></tr>`,
    ),
  );
}
async function changeStatus(id, status) {
  if (!confirm('هل تريد ' + statuses[status] + ' الموعد؟')) return;
  try {
    await api(`/appointments/${id}/status`, 'PATCH', { status });
    toast('تم تحديث الموعد');
    render();
  } catch (e) {
    toast(e.message);
  }
}
function dashboard() {
  let done = appts.filter((a) => a.status === 'completed'),
    up = appts
      .filter(
        (a) => ['pending', 'confirmed'].includes(a.status) && new Date(a.start_at) > new Date(),
      )
      .sort((a, b) => a.start_at.localeCompare(b.start_at));
  let stats = [
    ['إجمالي المواعيد', appts.length, 'calendar'],
    ['المواعيد القادمة', up.length, 'clock'],
    ['بانتظار التأكيد', appts.filter((a) => a.status === 'pending').length, 'bell'],
    [
      me.role === 'customer' ? 'المواعيد المكتملة' : 'قيمة الخدمات المكتملة',
      me.role === 'customer' ? done.length : money(done.reduce((s, a) => s + a.price, 0)),
      'check',
    ],
  ];
  let counts = Object.keys(statuses).map((s) => [
    statuses[s],
    appts.filter((a) => a.status === s).length,
  ]);
  let max = Math.max(1, ...counts.map((x) => x[1]));
  return (
    heading('أهلاً، ' + esc(me.name.split(' ')[0]), 'نظرة واضحة على مواعيدك ونشاطك اليوم.') +
    `<div class="banner row between"><div><div class="eyebrow" style="color:#d8f39a">مساحة وقتك</div><h2>يوم منظم يبدأ بموعد.</h2><p>لديك ${up.length} مواعيد قادمة في جدولك.</p></div><button class="btn lime" onclick="booking()">＋ حجز جديد</button></div><div class="grid stat-grid">${stats.map(([t, v, i]) => `<div class="card stat"><span class="service-icon">${icon(i)}</span><p>${t}</p><strong>${v}</strong></div>`).join('')}</div><div class="grid" style="margin-top:17px;grid-template-columns:repeat(auto-fit,minmax(min(100%,360px),1fr))"><div class="card"><h3>توزيع حالات الحجوزات</h3><div class="chart">${counts.map(([t, n]) => `<div class="bar-group"><strong>${n}</strong><div class="bar" style="height:${Math.max(3, (110 * n) / max)}px"></div>${t}</div>`).join('')}</div></div><div class="card"><h3>أقرب موعد</h3>${up.length ? `<div style="margin-top:17px"><span class="tag">${esc(up[0].service_name)}</span><h2 style="margin-top:10px">${datetime(up[0].start_at)}</h2><p>${esc(up[0].staff_name)} · ${esc(up[0].customer_name)}</p></div>` : '<div class="empty">ليس لديك مواعيد قادمة.</div>'}</div></div><div class="card" style="margin-top:17px"><div class="row between toolbar"><h3>المواعيد القادمة</h3><button class="btn small" onclick="navigate('appointments')">عرض الكل</button></div>${apTable(up.slice(0, 6))}</div>`
  );
}
function appointmentPage() {
  return (
    heading(
      'المواعيد',
      'إدارة الحجوزات ومتابعة حالاتها.',
      `<button class="btn primary" onclick="booking()">＋ موعد جديد</button><button class="btn" onclick="exportCSV()">تصدير CSV</button>`,
    ) +
    `<div class="card"><div class="row toolbar"><input class="search" id="apSearch" placeholder="ابحث عن اسم أو خدمة" oninput="filterAppointments()"><select class="search" id="apStatus" onchange="filterAppointments()">${options([['', 'كل الحالات'], ...Object.entries(statuses)], '')}</select></div><div id="apList">${apTable(appts)}</div></div>`
  );
}
function filterAppointments() {
  let q = $('#apSearch').value.toLowerCase(),
    s = $('#apStatus').value;
  $('#apList').innerHTML = apTable(
    appts.filter(
      (a) =>
        (!s || a.status === s) &&
        [a.customer_name, a.service_name, a.staff_name].join(' ').toLowerCase().includes(q),
    ),
  );
}
function exportCSV() {
  let csv = [
    ['العميل', 'الموظف', 'الخدمة', 'الموعد', 'الحالة', 'السعر'],
    ...appts.map((a) => [
      a.customer_name,
      a.staff_name,
      a.service_name,
      datetime(a.start_at),
      statuses[a.status],
      a.price / 100,
    ]),
  ]
    .map((r) =>
      r
        .map(
          (v) =>
            '"' +
            String(v)
              .replace(/^[=+\-@\t\r]/, "'$&")
              .replaceAll('"', '""') +
            '"',
        )
        .join(','),
    )
    .join('\n');
  let u = URL.createObjectURL(new Blob(['\ufeff' + csv], { type: 'text/csv;charset=utf-8' }));
  let a = document.createElement('a');
  a.href = u;
  a.download = 'mawid-appointments.csv';
  a.click();
  URL.revokeObjectURL(u);
}
function calendarPage() {
  let base = new Date(today() + 'T12:00:00Z');
  base.setUTCDate(base.getUTCDate() - base.getUTCDay() + weekShift * 7);
  let days = Array.from({ length: 7 }, (_, i) => {
    let d = new Date(base);
    d.setUTCDate(d.getUTCDate() + i);
    return d.toISOString().slice(0, 10);
  });
  return (
    heading(
      'التقويم',
      'جدول أسبوعي لمواعيدك.',
      `<button class="btn" onclick="weekShift--;drawCalendar()">السابق</button><button class="btn" onclick="weekShift=0;drawCalendar()">اليوم</button><button class="btn" onclick="weekShift++;drawCalendar()">التالي</button>`,
    ) +
    `<div class="card"><div class="row between toolbar"><h3>${days[0]} — ${days[6]}</h3><span class="muted">${esc(catalog.settings.timezone)}</span></div><div class="table-wrap"><div class="calendar">${days
      .map(
        (d) =>
          `<div class="day"><b>${new Date(d + 'T12:00:00Z').toLocaleDateString('ar-SA-u-ca-gregory', { weekday: 'long', day: 'numeric', month: 'short', timeZone: 'UTC' })}</b>${appts
            .filter((a) => daykey(new Date(a.start_at)) === d && a.status !== 'cancelled')
            .sort((a, b) => a.start_at.localeCompare(b.start_at))
            .map(
              (a) =>
                `<span class="event">${esc(a.service_name)}<br>${esc(a.customer_name)}<br>${new Date(a.start_at).toLocaleTimeString('ar-SA', { timeZone: catalog.settings.timezone, hour: '2-digit', minute: '2-digit' })}</span>`,
            )
            .join('')}</div>`,
      )
      .join('')}</div></div></div>`
  );
}
function drawCalendar() {
  $('.content').innerHTML = calendarPage();
}
function personPage(kind) {
  let list = kind === 'staff' ? staff : people;
  return (
    heading(
      kind === 'staff' ? 'الموظفون' : 'العملاء',
      kind === 'staff' ? 'إدارة الفريق وربط الخدمات بالموظفين.' : 'بيانات العملاء وسجل حساباتهم.',
      me.role === 'admin'
        ? `<button class="btn primary" onclick="personModal('${kind}')">＋ إضافة ${kind === 'staff' ? 'موظف' : 'عميل'}</button>`
        : '',
    ) +
    `<div class="card">${table(
      ['الاسم', 'البريد الإلكتروني', 'الهاتف', 'الحالة', 'الإجراءات'],
      list.map(
        (p) =>
          `<tr><td><div class="row"><span class="avatar">${esc(p.name[0])}</span><div><b>${esc(p.name)}</b>${p.title ? `<br><span class="muted">${esc(p.title)}</span>` : ''}</div></div></td><td>${esc(p.email)}</td><td>${esc(p.phone || '—')}</td><td><span class="tag ${p.active ? '' : 'cancelled'}">${p.active ? 'نشط' : 'معطل'}</span></td><td>${me.role === 'admin' ? `<button class="btn small" onclick="personModal('${kind}',${p.id})">تعديل</button>` : '—'}</td></tr>`,
      ),
    )}</div>`
  );
}
function personModal(kind, id) {
  let p = (kind === 'staff' ? staff : people).find((x) => x.id === id) || {};
  modal(
    id ? 'تعديل الحساب' : 'إضافة حساب',
    `<form><div class="form-grid">${field('الاسم', 'name', p.name, 'text', 'required minlength="2" maxlength="100"')}${field('البريد الإلكتروني', 'email', p.email, 'email', 'required')}${field('الهاتف', 'phone', p.phone, 'tel', 'maxlength="40"')}${field(id ? 'كلمة مرور جديدة (اختياري)' : 'كلمة المرور', 'password', '', 'password', `${id ? '' : 'required'} minlength="12" autocomplete="new-password"`)}${select(
      'الحالة',
      'active',
      [
        ['1', 'نشط'],
        ['0', 'معطل'],
      ],
      p.active ?? 1,
    )}${kind === 'staff' ? field('المسمى الوظيفي', 'title', p.title) + textarea('نبذة', 'bio', p.bio) + `<div class="field full">الخدمات المسندة<div class="checks">${services.map((s) => `<label><input type="checkbox" name="service_ids" value="${s.id}" ${p.service_ids?.includes(s.id) ? 'checked' : ''}> ${esc(s.name)}</label>`).join('')}</div></div>` : ''}</div>${actions()}</form>`,
  );
  bindForm(async (v, f) => {
    v.active = v.active === '1';
    if (!v.password) delete v.password;
    v.service_ids = new FormData(f).getAll('service_ids').map(Number);
    await api('/' + kind + (id ? '/' + id : ''), id ? 'PUT' : 'POST', v);
  });
}
function manageServices() {
  return (
    heading(
      'إدارة الخدمات',
      'خصص الخدمات ومددها وأسعارها وحالتها.',
      `<button class="btn primary" onclick="serviceModal()">＋ خدمة جديدة</button>`,
    ) +
    `<div class="grid">${services.map((s) => `<div class="card service-card"><div class="row between"><span class="service-icon">${icon('service')}</span><span class="tag ${s.active ? '' : 'cancelled'}">${s.active ? 'منشورة' : 'موقوفة'}</span></div><h3>${esc(s.name)}</h3><span class="chip">${esc(s.category)}</span><p>${esc(s.description)}</p><div class="row between"><b>${money(s.price)}</b><span>${s.duration} دقيقة</span></div><button class="btn" onclick="serviceModal(${s.id})">تعديل الخدمة</button></div>`).join('')}</div>`
  );
}
function serviceModal(id) {
  let s = services.find((x) => x.id === id) || {};
  modal(
    id ? 'تعديل الخدمة' : 'خدمة جديدة',
    `<form><div class="form-grid">${field('اسم الخدمة', 'name', s.name, 'text', 'required minlength="2"')}${field('التصنيف', 'category', s.category, 'text', 'required')}${field('المدة بالدقائق', 'duration', s.duration ?? 30, 'number', 'required min="15" max="480"')}${field('السعر', 'price', s.price === undefined ? 0 : s.price / 100, 'number', 'required min="0" max="1000000" step="0.01"')}${textarea('وصف الخدمة', 'description', s.description)}${select(
      'حالة النشر',
      'active',
      [
        ['1', 'منشورة'],
        ['0', 'موقوفة'],
      ],
      s.active ?? 1,
    )}</div><p>بعد إنشاء الخدمة اربطها بموظف واحد على الأقل من صفحة الموظفين لتصبح قابلة للحجز.</p>${actions()}</form>`,
  );
  bindForm(async (v) => {
    v.duration = Number(v.duration);
    v.price = Math.round(Number(v.price) * 100);
    v.active = v.active === '1';
    await api('/services' + (id ? '/' + id : ''), id ? 'PUT' : 'POST', v);
  });
}
function settingsPage() {
  let s = catalog.settings;
  return (
    heading('الإعدادات', 'إعدادات المنشأة وساعات العمل والتذكيرات.') +
    `<div class="card"><form id="settingsForm"><div class="form-grid">${field('اسم المنشأة', 'name', s.name, 'text', 'required')}${field('البريد الإلكتروني', 'email', s.email, 'email', 'required')}${field('رقم الهاتف', 'phone', s.phone, 'tel')}${field('المنطقة الزمنية (IANA)', 'timezone', s.timezone, 'text', 'required')}${select(
      'العملة',
      'currency',
      [
        ['SAR', 'ريال سعودي'],
        ['EUR', 'يورو'],
        ['USD', 'دولار'],
        ['AED', 'درهم إماراتي'],
      ],
      s.currency,
    )}${field('التذكير قبل (ساعة)', 'reminder_hours', s.reminder_hours, 'number', 'required min="1" max="168"')}${field('بداية العمل', 'open_time', s.open_time, 'time', 'required')}${field('نهاية العمل', 'close_time', s.close_time, 'time', 'required')}<div class="field full">أيام العمل<div class="checks">${['الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت', 'الأحد'].map((d, i) => `<label><input type="checkbox" name="days" value="${i}" ${s.days.split(',').includes(String(i)) ? 'checked' : ''}> ${d}</label>`).join('')}</div></div></div><p>الأسعار تُخزن بوحدة الجزء من مئة من العملة. تغيير العملة لا يحوّل قيمة الأسعار تلقائياً.</p><div class="error" id="settingsError"></div><button class="btn primary" type="submit">حفظ الإعدادات</button></form></div>`
  );
}
function bindSettings() {
  let f = $('#settingsForm');
  if (!f) return;
  f.onsubmit = async (e) => {
    e.preventDefault();
    let fd = new FormData(f),
      v = Object.fromEntries(fd);
    v.days = fd.getAll('days').join(',');
    v.reminder_hours = Number(v.reminder_hours);
    try {
      await api('/settings', 'PUT', v);
      toast('تم حفظ الإعدادات');
      render();
    } catch (e) {
      $('#settingsError').textContent = e.message;
    }
  };
}
function notificationPage() {
  return (
    heading(
      'الإشعارات',
      'تحديثات الحجوزات والتذكيرات الآلية.',
      `<button class="btn" onclick="markRead()">تحديد الكل كمقروء</button>`,
    ) +
    `<div class="card">${notices.map((n) => `<div class="notice ${n.is_read ? '' : 'unread'}"><span class="service-icon">${icon('bell')}</span><div><h3>${esc(n.title)}</h3><p>${esc(n.body)}</p><small class="muted">${datetime(n.created_at.replace(' ', 'T') + 'Z')}</small></div></div>`).join('') || '<div class="empty">لا توجد إشعارات جديدة.</div>'}</div>`
  );
}
async function markRead() {
  try {
    await api('/notifications/read', 'POST');
    render();
  } catch (e) {
    toast(e.message);
  }
}
function account() {
  return (
    heading('حسابي', 'معلومات الحساب والأمان.') +
    `<div class="card"><h3>${esc(me.name)}</h3><p>${esc(me.email)} · ${roleNames[me.role]}</p><button class="btn" style="margin-top:15px" onclick="passwordModal()">تغيير كلمة المرور</button></div>`
  );
}
function passwordModal() {
  modal(
    'تغيير كلمة المرور',
    `<form><div class="form-grid">${field('كلمة المرور الحالية', 'old_password', '', 'password', 'required autocomplete="current-password"')}${field('كلمة المرور الجديدة', 'new_password', '', 'password', 'required minlength="12" autocomplete="new-password"')}</div>${actions()}</form>`,
  );
  bindForm((v) => api('/auth/password', 'POST', v));
}
async function booking(serviceId = null, editId = null) {
  try {
    if (!me) {
      auth(false, () => booking(serviceId));
      return;
    }
    catalog = await api('/catalog');
    if (me.role !== 'customer') people = await api('/customers');
    let a = appts.find((x) => x.id === editId);
    if (editId && !a) throw Error('الموعد غير موجود');
    let initialService = serviceId || catalog.services[0]?.id;
    modal(
      editId ? 'إعادة جدولة الموعد' : 'احجز موعدك',
      `<form id="bookingForm"><div class="form-grid">${
        me.role !== 'customer'
          ? select(
              'العميل',
              'customer_id',
              people.filter((x) => x.active).map((x) => [x.id, x.name]),
              a?.customer_id,
            )
          : ''
      }${select(
        'الخدمة',
        'service_id',
        catalog.services.map((x) => [x.id, x.name + ' · ' + x.duration + ' دقيقة']),
        initialService,
      )}${select('الموظف', 'staff_id', [], a?.staff_id)}${field('اليوم', 'day', a ? daykey(new Date(a.start_at)) : today(), 'date', `required min="${today()}" max="${daykey(new Date(Date.now() + 365 * 86400000))}"`)}<div class="field full">الأوقات المتاحة <span class="muted" style="font-weight:normal">${esc(catalog.settings.timezone)}</span><div class="slots" id="slots"></div></div>${textarea('ملاحظات اختيارية', 'notes', a?.notes)}</div>${actions(editId ? 'حفظ الموعد' : 'تأكيد الحجز')}</form>`,
    );
    let f = $('#bookingForm'),
      chosen = null,
      request = 0;
    async function refreshSlots() {
      chosen = null;
      let current = ++request;
      let sid = f.elements.service_id.value,
        stid = f.elements.staff_id.value,
        day = f.elements.day.value;
      $('#slots').innerHTML = '<p>جارٍ جلب الأوقات…</p>';
      if (!sid || !stid || !day) {
        $('#slots').innerHTML = '<p>لا يوجد موظف أو خدمة متاحة.</p>';
        return;
      }
      try {
        let out = await api(`/slots?service_id=${sid}&staff_id=${stid}&day=${day}`);
        if (current !== request || !$('#slots')) return;
        $('#slots').innerHTML =
          out.slots
            .map(
              (x, i) =>
                `<button type="button" class="slot" data-index="${i}">${esc(x.label)}</button>`,
            )
            .join('') || '<p>لا توجد أوقات متاحة في هذا اليوم.</p>';
        $('#slots')
          .querySelectorAll('button')
          .forEach(
            (b) =>
              (b.onclick = () => {
                chosen = out.slots[Number(b.dataset.index)].start_at;
                $('#slots')
                  .querySelectorAll('button')
                  .forEach((x) => x.classList.toggle('selected', x === b));
              }),
          );
      } catch (e) {
        if (current === request && $('#slots')) $('#slots').textContent = e.message;
      }
    }
    function refreshStaff() {
      let sid = Number(f.elements.service_id.value),
        old = f.elements.staff_id.value || a?.staff_id;
      f.elements.staff_id.innerHTML = options(
        catalog.staff
          .filter(
            (x) =>
              catalog.assignments.some((y) => y.staff_id === x.id && y.service_id === sid) &&
              (me.role !== 'staff' || x.id === me.id),
          )
          .map((x) => [x.id, x.name]),
        old,
      );
      refreshSlots();
    }
    f.elements.service_id.onchange = refreshStaff;
    f.elements.staff_id.onchange = refreshSlots;
    f.elements.day.onchange = refreshSlots;
    refreshStaff();
    bindForm(async (v) => {
      if (!chosen) throw Error('اختر وقتاً متاحاً');
      await api('/appointments' + (editId ? '/' + editId : ''), editId ? 'PUT' : 'POST', {
        service_id: Number(v.service_id),
        staff_id: Number(v.staff_id),
        customer_id: v.customer_id ? Number(v.customer_id) : null,
        start_at: chosen,
        notes: v.notes,
      });
      if (page === 'home' || page === 'services' || page === 'team') location.hash = 'appointments';
    });
  } catch (e) {
    toast(e.message);
  }
}
async function render() {
  let ver = ++renderVersion;
  page = location.hash.slice(1) || 'home';
  try {
    catalog = await api('/catalog');
    if (ver !== renderVersion) return;
    if (['home', 'services', 'team'].includes(page)) {
      $('#app').innerHTML = publicPage(page);
      return;
    }
    if (!me || !permitted(page) || !navs.some((n) => n[0] === page)) {
      navigate('home');
      return;
    }
    let jobs = [api('/appointments'), api('/notifications')];
    if (page === 'staff') jobs.push(api('/staff'), api('/services'));
    if (page === 'customers') jobs.push(api('/customers'));
    if (page === 'manage-services') jobs.push(api('/services'));
    if (page === 'audit') jobs.push(api('/admin/audit'));
    let out = await Promise.all(jobs);
    if (ver !== renderVersion) return;
    [appts, notices] = out;
    if (page === 'staff') {
      staff = out[2];
      services = out[3];
    }
    if (page === 'customers') people = out[2];
    if (page === 'manage-services') services = out[2];
    let views = {
      dashboard,
      appointments: appointmentPage,
      calendar: calendarPage,
      customers: () => personPage('customers'),
      staff: () => personPage('staff'),
      'manage-services': manageServices,
      notifications: notificationPage,
      settings: settingsPage,
      account,
      audit: () =>
        heading('سجل العمليات', 'متابعة تغييرات الحجوزات.') +
        `<div class="card">${table(
          ['المستخدم', 'العملية', 'الموعد', 'التاريخ'],
          out[2].map(
            (a) =>
              `<tr><td>${esc(a.actor)}</td><td>${esc(a.action)}</td><td>#${a.entity_id}</td><td>${esc(a.created_at)} UTC</td></tr>`,
          ),
        )}</div>`,
    };
    $('#app').innerHTML = shell(views[page]());
    bindSettings();
  } catch (e) {
    if (ver === renderVersion)
      $('#app').innerHTML =
        `<div class="wrap loading"><h2>تعذر تحميل الصفحة</h2><p>${esc(e.message)}</p><button class="btn" onclick="location.reload()">إعادة المحاولة</button></div>`;
  }
}
(async () => {
  $('#app').innerHTML = '<div class="loading">موعد. · جارٍ التحميل</div>';
  try {
    me = await api('/auth/me');
  } catch {}
  await render();
})();
