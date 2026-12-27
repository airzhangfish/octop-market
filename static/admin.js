/* ===== Octop 市场管理台前端逻辑 ===== */
const state = {
  view: 'overview',
  data: { overview: null, settings: null, skills: [], skillsets: [], plugins: [], experts: [] },
  filter: { skills: '', skillsets: '', plugins: '', experts: '' },
  envText: '',
};

const VIEW_META = {
  overview: { title: '概览', desc: '市场运行状态与 Octop 接入配置' },
  skills: { title: '技能管理', desc: '管理技能市场榜单、搜索条目与 SKILL 安装包' },
  skillsets: { title: '技能包管理', desc: '管理「技能包市场」的技能包与工作流说明' },
  plugins: { title: '插件管理', desc: '管理插件市场目录与插件安装包' },
  experts: { title: '专家管理', desc: '管理专家市场目录、专家内容与快捷提示' },
  import: { title: '导入目录', desc: '从 plugins.json / experts.json 批量导入目录条目' },
  settings: { title: '系统设置', desc: '配置系统名称、对外源站地址、管理员密码与查看服务信息' },
};

// 分类由后台「系统设置 → 分类管理」维护；榜单写死四项
const DEFAULT_CATEGORIES = ['研发设计', '制造生产', '经营分析', '行政综合', '工具'];
const KIND_LABELS = { hot: '热门', featured: '精选', newest: '最新', recommended: '推荐' };
function getCategories() {
  const cats = state.data.settings && state.data.settings.categories;
  return Array.isArray(cats) && cats.length ? cats : DEFAULT_CATEGORIES;
}
function categorySelect(current) {
  const cats = getCategories();
  return {
    value: cats.includes(current) ? current : cats[0],
    options: cats.map(c => ({ value: c, label: c })),
  };
}

/* ---------- 小工具 ---------- */
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

function esc(v) {
  return String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function fmtBytes(n) {
  n = Number(n) || 0;
  if (n < 1024) return n + ' B';
  if (n < 1048576) return (n / 1024).toFixed(1) + ' KB';
  return (n / 1048576).toFixed(2) + ' MB';
}
function fmtTime(s) {
  if (!s) return '—';
  return String(s).replace('T', ' ').replace(/Z$/, '').slice(0, 16);
}
function lines(text) {
  return String(text || '').split('\n').map(x => x.trim()).filter(Boolean);
}

function toast(message, type = 'success') {
  const root = $('#toastRoot');
  const el = document.createElement('div');
  el.className = 'toast ' + type;
  el.textContent = message;
  root.appendChild(el);
  setTimeout(() => { el.style.opacity = '0'; el.style.transform = 'translateX(18px)'; el.style.transition = 'all .25s'; }, 3000);
  setTimeout(() => el.remove(), 3350);
}

async function copyText(text) {
  try {
    if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); return true; }
  } catch (e) { /* fallthrough */ }
  const ta = document.createElement('textarea');
  ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
  document.body.appendChild(ta); ta.select();
  let ok = false;
  try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
  document.body.removeChild(ta);
  return ok;
}
async function copyEnv() {
  const ok = await copyText(state.envText || '');
  toast(ok ? '环境变量已复制' : '复制失败，请手动选择复制', ok ? 'success' : 'error');
}

/* ---------- 接口封装 ---------- */
async function api(path, options = {}) {
  const { method = 'GET', json, formData } = options;
  const init = { method, credentials: 'same-origin', headers: {} };
  if (json !== undefined) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(json); }
  if (formData) init.body = formData;
  let res;
  try { res = await fetch('/admin/api' + path, init); }
  catch (e) { throw new Error('无法连接到服务，请检查服务是否正在运行'); }
  let payload = null;
  try { payload = await res.json(); } catch (e) { payload = null; }
  if (res.status === 401 && path !== '/login') {
    showLogin('登录已过期，请重新登录');
    throw new Error('unauthorized');
  }
  if (!res.ok || !payload || payload.ok === false) {
    throw new Error((payload && payload.error) || ('请求失败（HTTP ' + res.status + '）'));
  }
  return payload.data;
}

function uploadPackage(path, file) {
  const fd = new FormData();
  fd.append('file', file);
  return api(path, { method: 'POST', formData: fd });
}

/* ---------- 登录 ---------- */
function showLogin(message) {
  $('#appView').classList.add('hidden');
  $('#loginView').classList.remove('hidden');
  $('#loginError').textContent = message || '';
  $('#loginPassword').value = '';
  setTimeout(() => { const el = $('#loginPassword'); if (el.offsetParent) el.focus(); }, 50);
}

function enterApp() {
  $('#loginView').classList.add('hidden');
  $('#appView').classList.remove('hidden');
  setView('overview');
}

async function handleLogin(ev) {
  ev.preventDefault();
  const btn = $('#loginBtn');
  const pwd = $('#loginPassword').value;
  $('#loginError').textContent = '';
  if (!pwd) { $('#loginError').textContent = '请输入密码'; return; }
  btn.disabled = true; btn.textContent = '登录中…';
  try {
    await api('/login', { method: 'POST', json: { password: pwd } });
    enterApp();
  } catch (e) {
    $('#loginError').textContent = e.message;
  } finally {
    btn.disabled = false; btn.textContent = '进入管理台';
  }
}

async function handleLogout() {
  try { await api('/logout', { method: 'POST' }); } catch (e) { /* ignore */ }
  showLogin('');
}

/* ---------- 视图切换 ---------- */
function setActiveNav(view) {
  $$('#nav .nav-item').forEach(b => b.classList.toggle('active', b.dataset.view === view));
}

async function setView(view) {
  state.view = view;
  const meta = VIEW_META[view] || { title: view, desc: '' };
  setActiveNav(view);
  $('#pageTitle').textContent = meta.title;
  $('#pageDesc').textContent = meta.desc;
  $('#pageActions').innerHTML = '';
  $('#view').innerHTML = '<div class="loading">加载中…</div>';
  try {
    if (view === 'overview') {
      const [ov, st] = await Promise.all([api('/overview'), api('/settings')]);
      state.data.overview = ov; state.data.settings = st;
    } else if (view === 'skills') {
      state.data.skills = await api('/skills');
    } else if (view === 'skillsets') {
      state.data.skillsets = await api('/skillsets');
    } else if (view === 'plugins') {
      state.data.plugins = await api('/plugins');
    } else if (view === 'experts') {
      state.data.experts = await api('/experts');
    } else if (view === 'settings') {
      state.data.settings = await api('/settings');
    }
    paintCurrent();
  } catch (e) {
    if (e.message !== 'unauthorized') {
      $('#view').innerHTML = '<div class="empty">加载失败：' + esc(e.message) + '</div>';
    }
  }
}

async function reloadCurrent() { await setView(state.view); }

function paintCurrent() {
  switch (state.view) {
    case 'overview': paintOverview(); break;
    case 'skills': paintSkills(); break;
    case 'skillsets': paintSkillsets(); break;
    case 'plugins': paintPlugins(); break;
    case 'experts': paintExperts(); break;
    case 'import': paintImport(); break;
    case 'settings': paintSettings(); break;
  }
}

function onFilter(view, value) {
  state.filter[view] = value;
  paintCurrent();
  const inp = $('#view .search-box input');
  if (inp) { inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); }
}

/* ---------- 表单构件 ---------- */
function field({ label, name, value = '', type = 'text', hint = '', placeholder = '', span = false, required = false, attrs = '' }) {
  return `<div class="field ${span ? 'span-2' : ''}">
    <label for="f_${name}">${label}${required ? ' <span class="req">*</span>' : ''}</label>
    <input class="control" id="f_${name}" name="${name}" type="${type}" value="${esc(value)}" placeholder="${esc(placeholder)}" ${required ? 'required' : ''} ${attrs}>
    ${hint ? `<div class="hint">${hint}</div>` : ''}
  </div>`;
}

function textareaField({ label, name, value = '', rows = 4, hint = '', placeholder = '', span = true, mono = false, attrs = '' }) {
  return `<div class="field ${span ? 'span-2' : ''}">
    <label for="f_${name}">${label}</label>
    <textarea class="control ${mono ? 'mono' : ''}" id="f_${name}" name="${name}" rows="${rows}" placeholder="${esc(placeholder)}" ${attrs}>${esc(value)}</textarea>
    ${hint ? `<div class="hint">${hint}</div>` : ''}
  </div>`;
}

function selectField({ label, name, value = '', options, hint = '', span = false, required = false }) {
  const opts = options.map(o => `<option value="${esc(o.value)}" ${String(o.value) === String(value) ? 'selected' : ''}>${esc(o.label)}</option>`).join('');
  return `<div class="field ${span ? 'span-2' : ''}">
    <label for="f_${name}">${label}${required ? ' <span class="req">*</span>' : ''}</label>
    <select class="control" id="f_${name}" name="${name}">${opts}</select>
    ${hint ? `<div class="hint">${hint}</div>` : ''}
  </div>`;
}

function checkField({ label, name, checked = false, hint = '', span = true }) {
  return `<div class="field ${span ? 'span-2' : ''}">
    <label class="check-line"><input type="checkbox" name="${name}" ${checked ? 'checked' : ''}><span>${label}</span></label>
    ${hint ? `<div class="hint">${hint}</div>` : ''}
  </div>`;
}

function sectionTitle(text, extra = '') {
  return `<div class="form-section-title"><span>${text}</span>${extra}</div>`;
}

function serializeForm(form) {
  const out = {};
  for (const el of form.elements) {
    if (!el.name) continue;
    if (el.type === 'checkbox') {
      if (el.dataset.multi === '1') {
        if (!Array.isArray(out[el.name])) out[el.name] = [];
        if (el.checked) out[el.name].push(el.value);
      } else {
        out[el.name] = el.checked;
      }
    } else if (el.type === 'file') {
      out[el.name] = el.files[0] || null;
    } else {
      out[el.name] = el.value;
    }
  }
  return out;
}

/* ---------- 弹窗 ---------- */
function openFormModal({ title, body, onSubmit, submitText = '保存', wide = false }) {
  const root = $('#modalRoot');
  root.innerHTML = `<div class="modal-overlay"><div class="modal ${wide ? 'modal-wide' : ''}">
    <div class="modal-head"><h3>${esc(title)}</h3><button type="button" class="icon-btn" id="modalClose" aria-label="关闭">✕</button></div>
    <form id="modalForm" autocomplete="off">
      <div class="modal-body"><div class="form-grid">${body}</div></div>
      <div class="form-error" id="modalError"></div>
      <div class="modal-foot">
        <button type="button" class="btn" id="modalCancel">取消</button>
        <button type="submit" class="btn btn-primary" id="modalSubmit">${esc(submitText)}</button>
      </div>
    </form>
  </div></div>`;
  const close = () => { root.innerHTML = ''; };
  $('#modalClose').onclick = close;
  $('#modalCancel').onclick = close;
  $('#modalForm').onsubmit = async (ev) => {
    ev.preventDefault();
    const errEl = $('#modalError');
    errEl.textContent = '';
    const btn = $('#modalSubmit');
    const orig = btn.textContent;
    btn.disabled = true; btn.textContent = '处理中…';
    try {
      const result = await onSubmit($('#modalForm'));
      if (result === false) { btn.disabled = false; btn.textContent = orig; return; }
      close();
    } catch (e) {
      errEl.textContent = e.message || '操作失败';
      btn.disabled = false; btn.textContent = orig;
    }
  };
}

function confirmDelete(message, onConfirm) {
  const root = $('#modalRoot');
  root.innerHTML = `<div class="modal-overlay"><div class="modal modal-sm">
    <div class="modal-head"><h3>确认删除</h3><button type="button" class="icon-btn" id="modalClose">✕</button></div>
    <div class="modal-body"><p>${esc(message)}</p></div>
    <div class="form-error" id="modalError" style="padding:0 22px 4px"></div>
    <div class="modal-foot">
      <button type="button" class="btn" id="modalCancel">取消</button>
      <button type="button" class="btn btn-danger" id="confirmBtn">确认删除</button>
    </div>
  </div></div>`;
  const close = () => { root.innerHTML = ''; };
  $('#modalClose').onclick = close;
  $('#modalCancel').onclick = close;
  $('#confirmBtn').onclick = async () => {
    const btn = $('#confirmBtn');
    btn.disabled = true; btn.textContent = '删除中…';
    try { await onConfirm(); close(); }
    catch (e) { $('#modalError').textContent = e.message || '删除失败'; btn.disabled = false; btn.textContent = '确认删除'; }
  };
}

/* ---------- 上传（列表行按钮） ---------- */
let pendingUpload = null;
function pickPackage(url, label) {
  pendingUpload = { url, label };
  const input = $('#hiddenFile');
  input.value = '';
  input.click();
}
async function handleHiddenFile(ev) {
  const file = ev.target.files[0];
  if (!file || !pendingUpload) return;
  const job = pendingUpload;
  pendingUpload = null;
  try {
    await uploadPackage(job.url, file);
    toast((job.label || '安装包') + ' 上传成功');
    await reloadCurrent();
  } catch (e) {
    toast('上传失败：' + e.message, 'error');
  }
}

/* =========================================================================
   概览
   ========================================================================= */
function paintOverview() {
  const ov = state.data.overview;
  const st = state.data.settings;
  const origin = st.public_origin || st.effective_origin;
  state.envText = `SKILL_MARKET_ORIGIN=${origin}\nSKILLSET_ORIGIN=${origin}\nOCTOP_PORTAL_ORIGIN=${origin}\nOCTOP_MARKET_REMOTE_ORIGIN=${origin}`;
  $('#pageActions').innerHTML = '<button class="btn" onclick="reloadCurrent()">↻ 刷新数据</button>';

  const cards = [
    { key: 'experts', icon: '👤', label: '专家', view: 'experts', tint: 'amber' },
    { key: 'skills', icon: '🧩', label: '技能', view: 'skills', tint: 'indigo' },
    { key: 'skillsets', icon: '📦', label: '技能包', view: 'skillsets', tint: 'violet' },
    { key: 'plugins', icon: '🔌', label: '插件', view: 'plugins', tint: 'sky' },
  ];
  const statHtml = cards.map(c => {
    const s = ov[c.key];
    return `<div class="stat-card" onclick="setView('${c.view}')">
      <div class="stat-top"><div class="stat-icon ${c.tint}">${c.icon}</div><span class="stat-arrow">→</span></div>
      <div class="stat-label">${c.label}</div>
      <div class="stat-value">${s.total}</div>
      <div class="stat-sub">已发布 <b>${s.published}</b> · 含安装包 <b>${s.with_package}</b></div>
    </div>`;
  }).join('');

  const maxRank = Math.max(1, ...Object.values(ov.rankings));
  const rankHtml = Object.entries(KIND_LABELS).map(([k, label]) =>
    `<div class="bar-row">
      <span class="bar-label">${label} <code>${k}</code></span>
      <div class="bar-track"><div class="bar-fill" style="width:${Math.round((ov.rankings[k] || 0) / maxRank * 100)}%"></div></div>
      <span class="bar-num">${ov.rankings[k] || 0}</span>
    </div>`).join('');

  const endpoints = [
    ['GET', '/api/v1/search?q=&limit=', '技能搜索'],
    ['GET', '/api/v1/showcase/{kind}', '技能榜单（热门 / 精选 / 最新 / 推荐，另兼容 trending / paid 兜底）'],
    ['GET', '/api/v1/download?slug=', '技能安装包 ZIP'],
    ['GET', '/api/v1/skillsets?page=&pageSize=', '技能包分页列表（SKILLSET_ORIGIN）'],
    ['GET', '/api/v1/skillsets/{slug}', '技能包详情 JSON'],
    ['GET', '/api/v1/skillsets/{slug}/download', '技能包压缩包（详情无 skillSlugs 时）'],
    ['GET', '/api/experts/hub?q=&scene=&skillset=', '专家中心卡片（结构同 Octop /api/experts/hub）'],
    ['GET', '/api/experts/hub/{slug}', '专家卡片详情 + content / quick_prompts'],
    ['GET', '/api/market/plugins', '插件目录 JSON'],
    ['GET', '/api/market/experts', '专家目录 JSON'],
    ['GET', '/octop/market/{plugins|experts}/…', '安装包文件（download_url）'],
  ];
  const endpointHtml = endpoints.map(([m, p, d]) =>
    `<div class="endpoint"><div><code>${esc(p)}</code><span class="endpoint-desc">${esc(d)}</span></div><span class="badge badge-green">${m}</span></div>`).join('');

  $('#view').innerHTML = `
    <div class="stat-grid">${statHtml}</div>
    <div class="grid-2" style="margin-top:16px">
      <div class="panel">
        <div class="panel-title">🔗 接入 Octop</div>
        <p class="panel-desc">在运行 <code>octop run</code> 的机器上写入 <code>~/.octop/env</code>（或 systemd 的 <code>Environment=</code>），重启进程后生效。四个变量都指向同一个源站。</p>
        <pre class="code-block" id="envBlock">${esc(state.envText)}</pre>
        <button class="btn btn-primary" style="margin-top:12px" onclick="copyEnv()">复制环境变量</button>
        <p class="panel-desc" style="margin:12px 0 0">当前对外源站：<code>${esc(origin)}</code>${st.public_origin ? '' : '（自动取当前访问地址，可在「系统设置」中固定）'}</p>
      </div>
      <div class="panel">
        <div class="panel-title">📈 榜单分布</div>
        <p class="panel-desc">后台固定写入「热门 / 精选 / 最新 / 推荐」四个榜单；Octop 额外请求的 trending / paid 自动兜底。</p>
        ${rankHtml}
      </div>
    </div>
    <div class="grid-2" style="margin-top:16px">
      <div class="panel">
        <div class="panel-title">🛰️ 市场接口清单</div>
        <p class="panel-desc">只读接口，不带登录态，供内网 Octop 进程调用。</p>
        <div class="endpoint-list">${endpointHtml}</div>
      </div>
      <div class="panel">
        <div class="panel-title">💾 存储与数据</div>
        <p class="panel-desc">SQLite 数据库与安装包均保存在数据目录。</p>
        <div class="kv"><span>数据库大小</span><b>${fmtBytes(ov.storage.db_bytes)}</b></div>
        <div class="kv"><span>安装包文件</span><b>${ov.storage.package_files} 个 · ${fmtBytes(ov.storage.package_bytes)}</b></div>
        <div class="kv"><span>数据目录</span><code>${esc(st.data_dir)}</code></div>
        <div class="kv"><span>管理员密码</span>${st.using_default_password ? '<span class="badge badge-amber">仍为默认密码，请修改</span>' : '<span class="badge badge-green">已自定义</span>'}</div>
      </div>
    </div>`;
}

/* =========================================================================
   技能
   ========================================================================= */
function filteredSkills() {
  const q = (state.filter.skills || '').trim().toLowerCase();
  return state.data.skills.filter(s => !q || [s.slug, s.display_name, s.name, s.category, s.summary]
    .some(v => String(v || '').toLowerCase().includes(q)));
}

function skillRowHtml(s) {
  const name = s.display_name || s.name || s.slug;
  const iconSrc = s.icon_url || ('/icons/skills/' + encodeURIComponent(s.slug) + '.svg');
  return `<tr>
    <td><div class="item-cell"><div class="avatar"><img src="${esc(iconSrc)}" alt="" onerror="this.src='/icons/skills/${encodeURIComponent(s.slug)}.svg'"></div>
      <div><div class="item-name">${esc(name)}</div><div class="item-sub">${esc(s.slug)}${s.name && s.display_name ? ' · ' + esc(s.name) : ''}</div></div></div></td>
    <td><code>${esc(s.version)}</code></td>
    <td>${s.category ? `<span class="chip">${esc(s.category)}</span>` : '<span class="muted">—</span>'}</td>
    <td class="nowrap">⬇ ${s.downloads} · ⚙ ${s.installs} · ★ ${s.stars}</td>
    <td>${s.has_package ? `<span class="badge badge-green">已上传</span> <span class="muted small">${fmtBytes(s.package_size)}</span>` : '<span class="badge badge-amber">未上传</span>'}</td>
    <td>${s.published ? '<span class="badge badge-green">已发布</span>' : '<span class="badge badge-gray">已下架</span>'}</td>
    <td><div class="row-actions">
      <button class="btn btn-sm" onclick="openSkillModal(${s.id})">编辑</button>
      <button class="btn btn-sm" data-upload="/skills/${s.id}/package" data-upload-label="技能 ${esc(s.slug)} 安装包">上传包</button>
      <button class="btn btn-sm btn-danger-ghost" onclick="deleteSkill(${s.id})">删除</button>
    </div></td>
  </tr>`;
}

function paintSkills() {
  $('#pageActions').innerHTML = '<button class="btn btn-primary" onclick="openSkillModal()">＋ 新增技能</button>';
  const rows = filteredSkills();
  $('#view').innerHTML = `<div class="panel list-panel">
    <div class="list-toolbar">
      <div class="search-box"><span>🔍</span><input class="control" placeholder="搜索名称、slug、分类…" value="${esc(state.filter.skills)}" oninput="onFilter('skills', this.value)"></div>
      <div class="toolbar-meta">共 ${rows.length} 条${state.filter.skills ? '（已筛选）' : ''}</div>
    </div>
    <div class="table-scroll"><table class="data-table">
      <thead><tr><th>技能</th><th>版本</th><th>分类</th><th>下载 / 安装 / 收藏</th><th>安装包</th><th>状态</th><th>操作</th></tr></thead>
      <tbody>${rows.map(skillRowHtml).join('') || '<tr><td colspan="7"><div class="empty">暂无技能，点击右上角「新增技能」创建</div></td></tr>'}</tbody>
    </table></div>
  </div>`;
}

function openSkillModal(id) {
  const s = state.data.skills.find(x => x.id === id) || null;
  const editing = !!s;
  const v = (k, d = '') => (s ? (s[k] ?? d) : d);
  const catSel = categorySelect(v('category'));
  const body = `
    ${sectionTitle('基本信息')}
    ${field({ label: 'slug（唯一标识）', name: 'slug', value: v('slug'), required: true, placeholder: '如 weather', hint: '字母或数字开头，仅含字母、数字、点、下划线、短横线，最长 81 字符' })}
    ${field({ label: '版本 version', name: 'version', value: v('version', '0.1.0'), required: true })}
    ${field({ label: '显示名称 displayName', name: 'display_name', value: v('display_name'), placeholder: '如 天气查询', hint: '英文名称由后台自动保持与显示名称一致' })}
    ${selectField({ label: '分类 category', name: 'category', value: catSel.value, options: catSel.options })}
    ${field({ label: '图标 URL iconUrl', name: 'icon_url', value: v('icon_url'), placeholder: '留空自动生成本地字母头像', hint: '浏览器可直接访问的 http(s) 地址；留空使用本站 /icons 头像' })}
    ${sectionTitle('市场展示')}
    ${textareaField({ label: '简介 summary', name: 'summary', value: v('summary'), rows: 2, hint: '卡片简介优先使用 summary' })}
    ${textareaField({ label: '描述 description', name: 'description', value: v('description'), rows: 3, hint: '中文描述由后台沿用同一份描述数据' })}
    ${field({ label: '下载量 downloads', name: 'downloads', type: 'number', value: v('downloads', 0), attrs: 'min="0"' })}
    ${field({ label: '安装量 installs', name: 'installs', type: 'number', value: v('installs', 0), attrs: 'min="0"' })}
    ${field({ label: '收藏 stars', name: 'stars', type: 'number', value: v('stars', 0), attrs: 'min="0"' })}
    ${textareaField({ label: '标签 labels（JSON 对象）', name: 'labels', value: JSON.stringify(v('labels', {}), null, 2), rows: 3, mono: true, hint: '扩展字段，例如 {"official": true, "tags": ["天气"]}' })}
    <div class="field span-2"><div class="hint">所属榜单由后台固定为「热门、精选、最新、推荐」，无需填写。</div></div>
    ${checkField({ label: '发布到市场（取消勾选则下架，Octop 不再看到该条目）', name: 'published', checked: !s || s.published })}
    ${sectionTitle('安装包')}
    ${field({ label: editing ? '替换安装包（可选）' : '安装包（可稍后上传）', name: 'package_file', type: 'file', span: true, hint: 'ZIP ≤ 32 MiB，根目录或唯一顶层目录需含 SKILL.md；不允许符号链接、加密条目、绝对路径或 ..', attrs: 'accept=".zip"' })}
    ${editing && s.has_package ? `<div class="field span-2"><div class="hint">当前安装包：<code>${esc(s.package_file)}</code>（${fmtBytes(s.package_size)}）</div></div>` : ''}`;

  openFormModal({
    title: editing ? '编辑技能' : '新增技能',
    body,
    submitText: editing ? '保存修改' : '创建技能',
    onSubmit: async (form) => {
      const val = serializeForm(form);
      const payload = {
        slug: val.slug.trim(), display_name: val.display_name, summary: val.summary,
        description: val.description, version: val.version.trim(),
        icon_url: val.icon_url, downloads: Number(val.downloads) || 0, installs: Number(val.installs) || 0,
        stars: Number(val.stars) || 0, category: val.category, labels: val.labels,
        published: !!val.published,
      };
      const saved = editing
        ? await api('/skills/' + s.id, { method: 'PUT', json: payload })
        : await api('/skills', { method: 'POST', json: payload });
      const file = form.querySelector('input[name="package_file"]').files[0];
      let uploadErr = '';
      if (file) { try { await uploadPackage('/skills/' + saved.id + '/package', file); } catch (e) { uploadErr = e.message; } }
      if (uploadErr) { toast('条目已保存，但安装包上传失败：' + uploadErr, 'error'); await reloadCurrent(); return; }
      toast(editing ? '技能已更新' : '技能已创建');
      await reloadCurrent();
    },
  });
}

function deleteSkill(id) {
  const s = state.data.skills.find(x => x.id === id);
  if (!s) return;
  confirmDelete(`确定删除技能「${s.display_name || s.name || s.slug}」吗？将同时删除其安装包，操作不可恢复。`, async () => {
    await api('/skills/' + id, { method: 'DELETE' });
    toast('技能已删除');
    await reloadCurrent();
  });
}

/* =========================================================================
   技能包
   ========================================================================= */
function filteredSkillsets() {
  const q = (state.filter.skillsets || '').trim().toLowerCase();
  return state.data.skillsets.filter(s => !q || [s.slug, s.display_name, s.name, s.scene, s.summary]
    .some(v => String(v || '').toLowerCase().includes(q)));
}

function skillsetRowHtml(s) {
  const name = s.display_name || s.name || s.slug;
  const iconSrc = s.icon_url || ('/icons/skills/' + encodeURIComponent(s.slug) + '.svg');
  const skillChips = s.skill_slugs.length
    ? `<div class="chips">${s.skill_slugs.map(x => `<span class="chip">${esc(x)}</span>`).join('')}</div>`
    : '<span class="badge badge-blue">无 skillSlugs · 压缩包下发</span>';
  return `<tr>
    <td><div class="item-cell"><div class="avatar"><img src="${esc(iconSrc)}" alt=""></div>
      <div><div class="item-name">${esc(name)}</div><div class="item-sub">${esc(s.slug)}</div></div></div></td>
    <td>${s.scene ? `<span class="chip">${esc(s.scene)}</span>` : '<span class="muted">—</span>'}</td>
    <td>${skillChips}</td>
    <td><div class="truncate muted" title="${esc(s.workflow_md)}">${esc((s.workflow_md || '').replace(/\n/g, ' ').slice(0, 40)) || '—'}</div></td>
    <td>${s.has_package ? `<span class="badge badge-green">已上传</span> <span class="muted small">${fmtBytes(s.package_size)}</span>` : '<span class="badge badge-gray">无需 / 未上传</span>'}</td>
    <td>${s.published ? '<span class="badge badge-green">已发布</span>' : '<span class="badge badge-gray">已下架</span>'}</td>
    <td><div class="row-actions">
      <button class="btn btn-sm" onclick="openSkillsetModal(${s.id})">编辑</button>
      <button class="btn btn-sm" data-upload="/skillsets/${s.id}/package" data-upload-label="技能包 ${esc(s.slug)} 压缩包">上传包</button>
      <button class="btn btn-sm btn-danger-ghost" onclick="deleteSkillset(${s.id})">删除</button>
    </div></td>
  </tr>`;
}

function paintSkillsets() {
  $('#pageActions').innerHTML = '<button class="btn btn-primary" onclick="openSkillsetModal()">＋ 新增技能包</button>';
  const rows = filteredSkillsets();
  $('#view').innerHTML = `<div class="panel list-panel">
    <div class="list-toolbar">
      <div class="search-box"><span>🔍</span><input class="control" placeholder="搜索名称、slug、分类…" value="${esc(state.filter.skillsets)}" oninput="onFilter('skillsets', this.value)"></div>
      <div class="toolbar-meta">共 ${rows.length} 条${state.filter.skillsets ? '（已筛选）' : ''}</div>
    </div>
    <div class="table-scroll"><table class="data-table">
      <thead><tr><th>技能包</th><th>分类</th><th>包含技能 skillSlugs</th><th>工作流说明</th><th>压缩包</th><th>状态</th><th>操作</th></tr></thead>
      <tbody>${rows.map(skillsetRowHtml).join('') || '<tr><td colspan="7"><div class="empty">暂无技能包</div></td></tr>'}</tbody>
    </table></div>
  </div>`;
}

function openSkillsetModal(id) {
  const s = state.data.skillsets.find(x => x.id === id) || null;
  const editing = !!s;
  const v = (k, d = '') => (s ? (s[k] ?? d) : d);
  const catSel = categorySelect(v('scene'));
  const body = `
    ${sectionTitle('基本信息')}
    ${field({ label: 'slug（唯一标识）', name: 'slug', value: v('slug'), required: true, placeholder: '如 office-boost', hint: '同 slug 的专家卡片会出现在 /api/experts/hub' })}
    ${field({ label: '显示名称 displayName', name: 'display_name', value: v('display_name'), placeholder: '如 办公效率增强包', hint: '英文名称由后台自动保持与显示名称一致' })}
    ${selectField({ label: '分类 scene', name: 'scene', value: catSel.value, options: catSel.options })}
    ${field({ label: '子场景 subScene', name: 'sub_scene', value: v('sub_scene'), placeholder: '如 office' })}
    ${field({ label: '图标 URL iconUrl', name: 'icon_url', value: v('icon_url'), placeholder: '留空使用本站字母头像', hint: '须为 Octop 可访问的 http(s) 地址，或留空' })}
    ${checkField({ label: '发布到市场', name: 'published', checked: !s || s.published })}
    ${sectionTitle('内容')}
    ${textareaField({ label: '简介 summary', name: 'summary', value: v('summary'), rows: 2, hint: '英文简介由后台沿用同一份简介数据' })}
    ${textareaField({ label: '描述 description', name: 'description', value: v('description'), rows: 3 })}
    ${field({ label: '包含技能 skillSlugs', name: 'skill_slugs', value: (v('skill_slugs', []) || []).join(', '), span: true, placeholder: 'meeting-notes, translate-pro, excel-wizard', hint: '用逗号分隔。留空则详情不返回 skillSlugs，Octop 会改为下载 /api/v1/skillsets/{slug}/download 压缩包' })}
    ${textareaField({ label: '工作流说明 workflow_md', name: 'workflow_md', value: v('workflow_md'), rows: 6, placeholder: '# 技能包名称\n\n1. 第一步…', hint: '写入压缩包的 skillsets/{slug}.md；未上传压缩包时也会用它动态生成 ZIP' })}
    ${sectionTitle('专家中心展示（/api/experts/hub/{slug}）')}
    ${textareaField({ label: '设定 content（Markdown）', name: 'content_zh', value: v('content_zh'), rows: 5, mono: true, hint: '中英文设定只填这一份，后台自动复用；留空时卡片详情回退为工作流说明' })}
    ${sectionTitle('压缩包')}
    ${field({ label: editing ? '替换压缩包（可选）' : '压缩包（可稍后上传）', name: 'package_file', type: 'file', span: true, hint: 'ZIP，需含 manifest.json（用 skillSlugs 或 skillSets[].skillSlugs 列出技能）与工作流说明（skillsets/*.md 或 identify.md）', attrs: 'accept=".zip"' })}
    ${editing && s.has_package ? `<div class="field span-2"><div class="hint">当前压缩包：<code>${esc(s.package_file)}</code>（${fmtBytes(s.package_size)}）</div></div>` : ''}`;

  openFormModal({
    title: editing ? '编辑技能包' : '新增技能包',
    body,
    submitText: editing ? '保存修改' : '创建技能包',
    onSubmit: async (form) => {
      const val = serializeForm(form);
      const payload = {
        slug: val.slug.trim(), display_name: val.display_name,
        summary: val.summary, description: val.description, icon_url: val.icon_url,
        scene: val.scene, sub_scene: val.sub_scene, content_zh: val.content_zh,
        skill_slugs: val.skill_slugs, workflow_md: val.workflow_md, published: !!val.published,
      };
      const saved = editing
        ? await api('/skillsets/' + s.id, { method: 'PUT', json: payload })
        : await api('/skillsets', { method: 'POST', json: payload });
      const file = form.querySelector('input[name="package_file"]').files[0];
      if (file) { await uploadPackage('/skillsets/' + saved.id + '/package', file); }
      toast(editing ? '技能包已更新' : '技能包已创建');
      await reloadCurrent();
    },
  });
}

function deleteSkillset(id) {
  const s = state.data.skillsets.find(x => x.id === id);
  if (!s) return;
  confirmDelete(`确定删除技能包「${s.display_name || s.name || s.slug}」吗？操作不可恢复。`, async () => {
    await api('/skillsets/' + id, { method: 'DELETE' });
    toast('技能包已删除');
    await reloadCurrent();
  });
}

/* =========================================================================
   插件
   ========================================================================= */
function filteredPlugins() {
  const q = (state.filter.plugins || '').trim().toLowerCase();
  return state.data.plugins.filter(p => !q || [p.plugin_id, p.name_zh, p.name_en, p.group_name, p.description_zh]
    .some(v => String(v || '').toLowerCase().includes(q)));
}

function pluginRowHtml(p) {
  const name = p.name_zh || p.name_en || p.plugin_id;
  const icon = p.icon || '🧩';
  const isUrl = /^https?:\/\//i.test(icon);
  const iconHtml = isUrl ? `<img src="${esc(icon)}" alt="">` : `<span>${esc(icon)}</span>`;
  const req = p.requires.length
    ? `<div class="chips">${p.requires.map(r => `<span class="chip">${esc(r)}</span>`).join('')}</div>`
    : '<span class="muted">—</span>';
  return `<tr>
    <td><div class="item-cell"><div class="avatar">${iconHtml}</div>
      <div><div class="item-name">${esc(name)}</div><div class="item-sub">${esc(p.plugin_id)}</div></div></div></td>
    <td><code>${esc(p.version)}</code></td>
    <td><span class="chip">${esc(p.group_name || '其他')}</span></td>
    <td>${req}</td>
    <td>${p.has_package ? `<span class="badge badge-green">已上传</span> <span class="muted small">${fmtBytes(p.package_size)}</span>` : '<span class="badge badge-amber">未上传</span>'}</td>
    <td class="nowrap muted small">${fmtTime(p.updated_at)}</td>
    <td>${p.published ? '<span class="badge badge-green">已发布</span>' : '<span class="badge badge-gray">已下架</span>'}</td>
    <td><div class="row-actions">
      <button class="btn btn-sm" onclick="openPluginModal(${p.id})">编辑</button>
      <button class="btn btn-sm" data-upload="/plugins/${p.id}/package" data-upload-label="插件 ${esc(p.plugin_id)} 安装包">上传包</button>
      <button class="btn btn-sm btn-danger-ghost" onclick="deletePlugin(${p.id})">删除</button>
    </div></td>
  </tr>`;
}

function paintPlugins() {
  $('#pageActions').innerHTML = '<button class="btn btn-primary" onclick="openPluginModal()">＋ 新增插件</button>';
  const rows = filteredPlugins();
  $('#view').innerHTML = `<div class="panel list-panel">
    <div class="list-toolbar">
      <div class="search-box"><span>🔍</span><input class="control" placeholder="搜索名称、id、分类…" value="${esc(state.filter.plugins)}" oninput="onFilter('plugins', this.value)"></div>
      <div class="toolbar-meta">共 ${rows.length} 条${state.filter.plugins ? '（已筛选）' : ''}</div>
    </div>
    <div class="table-scroll"><table class="data-table">
      <thead><tr><th>插件</th><th>版本</th><th>分类</th><th>依赖 requires</th><th>安装包</th><th>更新时间</th><th>状态</th><th>操作</th></tr></thead>
      <tbody>${rows.map(pluginRowHtml).join('') || '<tr><td colspan="8"><div class="empty">暂无插件，点击右上角「新增插件」创建</div></td></tr>'}</tbody>
    </table></div>
  </div>`;
}

function openPluginModal(id) {
  const p = state.data.plugins.find(x => x.id === id) || null;
  const editing = !!p;
  const v = (k, d = '') => (p ? (p[k] ?? d) : d);
  const groupSel = categorySelect(v('group_name'));
  const body = `
    ${sectionTitle('基本信息')}
    ${field({ label: '插件 id', name: 'plugin_id', value: v('plugin_id'), required: true, placeholder: '如 weather', hint: '字母或数字开头，仅含字母、数字、点、下划线、短横线，最长 81 字符' })}
    ${field({ label: '版本 version', name: 'version', value: v('version', '0.1.0'), required: true, hint: '必须与压缩包内 plugin.yaml 的 version 逐字一致' })}
    ${field({ label: '类型 kind', name: 'kind', value: v('kind', 'tool'), placeholder: 'tool' })}
    ${selectField({ label: '分类 group', name: 'group_name', value: groupSel.value, options: groupSel.options })}
    ${field({ label: '图标 icon', name: 'icon', value: v('icon', '🧩'), placeholder: 'Emoji 或 http(s) 图片地址' })}
    ${field({ label: '依赖 requires', name: 'requires', value: (v('requires', []) || []).join(', '), span: true, placeholder: 'httpx>=0.27, feedparser>=6.0', hint: '用逗号分隔，可为空' })}
    ${checkField({ label: '发布到市场', name: 'published', checked: !p || p.published })}
    ${sectionTitle('名称与简介')}
    ${field({ label: '显示名称 name', name: 'name_zh', value: v('name_zh'), placeholder: '如 天气', hint: '英文名称由后台自动保持与显示名称一致' })}
    ${textareaField({ label: '简介 description', name: 'description_zh', value: v('description_zh'), rows: 3, hint: '英文简介由后台沿用同一份简介数据' })}
    ${sectionTitle('下载地址')}
    ${field({ label: 'download_url（可选覆盖）', name: 'download_url', value: v('download_url'), span: true, placeholder: '留空自动生成', hint: '留空时自动生成：{源站}/octop/market/plugins/{id}/{version}/{id}-{version}.zip，协议、主机、端口须与 OCTOP_MARKET_REMOTE_ORIGIN 一致' })}
    ${sectionTitle('安装包')}
    ${field({ label: editing ? '替换安装包（可选）' : '安装包（可稍后上传）', name: 'package_file', type: 'file', span: true, hint: 'ZIP ≤ 32 MiB，需含 plugin.yaml，其 id 和 version 必须与上方逐字一致', attrs: 'accept=".zip"' })}
    ${editing && p.has_package ? `<div class="field span-2"><div class="hint">当前安装包：<code>${esc(p.package_file)}</code>（${fmtBytes(p.package_size)}）</div></div>` : ''}`;

  openFormModal({
    title: editing ? '编辑插件' : '新增插件',
    body,
    submitText: editing ? '保存修改' : '创建插件',
    onSubmit: async (form) => {
      const val = serializeForm(form);
      const payload = {
        plugin_id: val.plugin_id.trim(), version: val.version.trim(), kind: val.kind.trim() || 'tool',
        group_name: val.group_name, icon: val.icon, requires: val.requires,
        name_zh: val.name_zh, description_zh: val.description_zh,
        download_url: val.download_url.trim(), published: !!val.published,
      };
      const saved = editing
        ? await api('/plugins/' + p.id, { method: 'PUT', json: payload })
        : await api('/plugins', { method: 'POST', json: payload });
      const file = form.querySelector('input[name="package_file"]').files[0];
      if (file) { await uploadPackage('/plugins/' + saved.id + '/package', file); }
      toast(editing ? '插件已更新' : '插件已创建');
      await reloadCurrent();
    },
  });
}

function deletePlugin(id) {
  const p = state.data.plugins.find(x => x.id === id);
  if (!p) return;
  confirmDelete(`确定删除插件「${p.name_zh || p.name_en || p.plugin_id}」吗？将同时删除其安装包，操作不可恢复。`, async () => {
    await api('/plugins/' + id, { method: 'DELETE' });
    toast('插件已删除');
    await reloadCurrent();
  });
}

/* =========================================================================
   专家
   ========================================================================= */
function filteredExperts() {
  const q = (state.filter.experts || '').trim().toLowerCase();
  return state.data.experts.filter(e => !q || [e.slug, e.label_zh, e.label_en, e.scene, e.sub_scene, e.description_zh]
    .some(v => String(v || '').toLowerCase().includes(q)));
}

function expertRowHtml(e) {
  const name = e.label_zh || e.label_en || e.slug;
  const iconSrc = e.icon_url || ('/icons/experts/' + encodeURIComponent(e.slug) + '.svg');
  const chips = e.skill_slugs.slice(0, 3).map(x => `<span class="chip">${esc(x)}</span>`).join('');
  const more = e.skill_slugs.length > 3 ? `<span class="chip">+${e.skill_slugs.length - 3}</span>` : '';
  return `<tr>
    <td><div class="item-cell"><div class="avatar" style="box-shadow: inset 0 0 0 2px ${esc(e.color || '#e0e7ff')}"><img src="${esc(iconSrc)}" alt="" onerror="this.src='/icons/experts/${encodeURIComponent(e.slug)}.svg'"></div>
      <div><div class="item-name">${esc(name)}</div><div class="item-sub">${esc(e.slug)}</div></div></div></td>
    <td><div class="chips"><span class="chip">${esc(e.scene || '未分类')}</span>${e.sub_scene ? `<span class="chip">${esc(e.sub_scene)}</span>` : ''}</div></td>
    <td><div class="chips"><span class="badge badge-blue">${e.skill_count} 个</span>${chips}${more}</div></td>
    <td>${e.has_package ? `<span class="badge badge-green">已上传</span> <span class="muted small">${fmtBytes(e.package_size)}</span>` : '<span class="badge badge-amber">未上传</span>'}</td>
    <td class="nowrap muted small">${fmtTime(e.updated_at)}</td>
    <td>${e.published ? '<span class="badge badge-green">已发布</span>' : '<span class="badge badge-gray">已下架</span>'}</td>
    <td><div class="row-actions">
      <button class="btn btn-sm" onclick="openExpertModal(${e.id})">编辑</button>
      <button class="btn btn-sm" data-upload="/experts/${e.id}/package" data-upload-label="专家 ${esc(e.slug)} 安装包">上传包</button>
      <button class="btn btn-sm btn-danger-ghost" onclick="deleteExpert(${e.id})">删除</button>
    </div></td>
  </tr>`;
}

function paintExperts() {
  $('#pageActions').innerHTML = '<button class="btn btn-primary" onclick="openExpertModal()">＋ 新增专家</button>';
  const rows = filteredExperts();
  $('#view').innerHTML = `<div class="panel list-panel">
    <div class="list-toolbar">
      <div class="search-box"><span>🔍</span><input class="control" placeholder="搜索名称、slug、分类…" value="${esc(state.filter.experts)}" oninput="onFilter('experts', this.value)"></div>
      <div class="toolbar-meta">共 ${rows.length} 条${state.filter.experts ? '（已筛选）' : ''}</div>
    </div>
    <div class="table-scroll"><table class="data-table">
      <thead><tr><th>专家</th><th>分类</th><th>配套技能</th><th>安装包</th><th>更新时间</th><th>状态</th><th>操作</th></tr></thead>
      <tbody>${rows.map(expertRowHtml).join('') || '<tr><td colspan="7"><div class="empty">暂无专家，点击右上角「新增专家」创建</div></td></tr>'}</tbody>
    </table></div>
  </div>`;
}

function openExpertModal(id) {
  const e = state.data.experts.find(x => x.id === id) || null;
  const editing = !!e;
  const v = (k, d = '') => (e ? (e[k] ?? d) : d);
  const sceneSel = categorySelect(v('scene'));
  const examples = v('task_examples', { zh: [], en: [] }) || { zh: [], en: [] };
  const body = `
    ${sectionTitle('基本信息')}
    ${field({ label: 'slug（唯一标识）', name: 'slug', value: v('slug'), required: true, placeholder: '如 ops-engineer', hint: '须与压缩包内 manifest.json 的 id 一致' })}
    ${field({ label: '专家 id（可选）', name: 'expert_id', value: v('expert_id'), placeholder: '留空默认等于 slug' })}
    ${field({ label: '版本 version', name: 'version', value: v('version', '1.0.0'), required: true, hint: '用于安装包路径 /octop/market/experts/{slug}/{version}/…' })}
    ${selectField({ label: '分类 scene', name: 'scene', value: sceneSel.value, options: sceneSel.options })}
    ${field({ label: '子场景 sub_scene', name: 'sub_scene', value: v('sub_scene'), placeholder: '如 devops' })}
    ${field({ label: '图标名 icon_name', name: 'icon_name', value: v('icon_name'), placeholder: '如 server / briefcase', hint: 'icon_url 为空时使用内置图标名' })}
    ${field({ label: '主题色 color', name: 'color', value: v('color'), placeholder: '#4f46e5' })}
    ${field({ label: '图标地址 icon_url', name: 'icon_url', value: v('icon_url'), span: true, placeholder: '留空并改用 icon_name（推荐）', hint: 'http(s) 位图地址，须内网可访问；留空时使用 icon_name 或本站字母头像' })}
    ${checkField({ label: '发布到市场', name: 'published', checked: !e || e.published })}
    ${checkField({ label: '推荐 featured（/api/experts/hub 的 featured 标记）', name: 'featured', checked: !!(e && e.featured) })}

    ${sectionTitle('名称与简介')}
    ${field({ label: '显示名称 label', name: 'label_zh', value: v('label_zh'), placeholder: '如 运维工程师', hint: '英文名称由后台自动保持与显示名称一致' })}
    ${textareaField({ label: '简介 description', name: 'description_zh', value: v('description_zh'), rows: 3, hint: '英文简介由后台沿用同一份简介数据' })}
    ${field({ label: '欢迎语 welcome_message', name: 'welcome_message_zh', value: v('welcome_message_zh'), placeholder: '进入对话时的开场白', hint: '中英文欢迎语只填这一份' })}

    ${sectionTitle('专家设定 content（本地搜索与详情页直接读取）')}
    ${textareaField({ label: '设定 content（Markdown）', name: 'content_zh', value: v('content_zh'), rows: 7, mono: true, hint: '中英文设定只填这一份，后台自动复用' })}

    ${sectionTitle('配套技能与示例')}
    ${field({ label: '配套技能 skill_slugs', name: 'skill_slugs', value: (v('skill_slugs', []) || []).join(', '), span: true, placeholder: 'code-review, weekly-report', hint: '用逗号分隔；skill_count 会按数量自动计算' })}
    ${textareaField({ label: '快捷提示 quick_prompts（JSON 数组）', name: 'quick_prompts', value: JSON.stringify(v('quick_prompts', []), null, 2), rows: 8, mono: true, hint: '每个元素含 title / description / prompt（只填一份字符串，后台自动用于中英文）、color、icon_name。三项均为必填展示数据。' })}
    <div class="field span-2"><button type="button" class="link-btn" data-fill-prompts="f_quick_prompts">＋ 插入 quick_prompts 示例模板</button></div>
    ${textareaField({ label: '任务示例 task_examples（每行一条）', name: 'task_examples_zh', value: (examples.zh || []).join('\n'), rows: 3, hint: '中英文任务示例只填这一份，后台自动复用' })}

    ${sectionTitle('安装包')}
    ${field({ label: editing ? '替换安装包（可选）' : '安装包（可稍后上传）', name: 'package_file', type: 'file', span: true, hint: 'ZIP ≤ 32 MiB，需含 manifest.json，其中 id 必须等于上方 slug', attrs: 'accept=".zip"' })}
    ${editing && e.has_package ? `<div class="field span-2"><div class="hint">当前安装包：<code>${esc(e.package_file)}</code>（${fmtBytes(e.package_size)}）</div></div>` : ''}`;

  openFormModal({
    title: editing ? '编辑专家' : '新增专家',
    wide: true,
    body,
    submitText: editing ? '保存修改' : '创建专家',
    onSubmit: async (form) => {
      const val = serializeForm(form);
      const payload = {
        slug: val.slug.trim(), expert_id: val.expert_id.trim(), version: val.version.trim(),
        label_zh: val.label_zh, description_zh: val.description_zh,
        welcome_message_zh: val.welcome_message_zh,
        scene: val.scene, sub_scene: val.sub_scene, icon_name: val.icon_name, color: val.color, icon_url: val.icon_url,
        content_zh: val.content_zh, skill_slugs: val.skill_slugs,
        quick_prompts: val.quick_prompts,
        task_examples: { zh: lines(val.task_examples_zh) },
        featured: !!val.featured,
        published: !!val.published,
      };
      const saved = editing
        ? await api('/experts/' + e.id, { method: 'PUT', json: payload })
        : await api('/experts', { method: 'POST', json: payload });
      const file = form.querySelector('input[name="package_file"]').files[0];
      if (file) { await uploadPackage('/experts/' + saved.id + '/package', file); }
      toast(editing ? '专家已更新' : '专家已创建');
      await reloadCurrent();
    },
  });
}

function deleteExpert(id) {
  const e = state.data.experts.find(x => x.id === id);
  if (!e) return;
  confirmDelete(`确定删除专家「${e.label_zh || e.label_en || e.slug}」吗？将同时删除其安装包，操作不可恢复。`, async () => {
    await api('/experts/' + id, { method: 'DELETE' });
    toast('专家已删除');
    await reloadCurrent();
  });
}

const PROMPT_TEMPLATE = [
  {
    title: '示例任务',
    description: '一句话说明任务产出',
    prompt: '请帮我完成「示例任务」。我的情况/目标/材料是：',
    color: '#eef2ff',
    icon_name: 'sparkles',
  },
];

/* =========================================================================
   导入目录
   ========================================================================= */
function paintImport() {
  $('#view').innerHTML = `<div class="grid-2">
    <div class="panel">
      <div class="panel-title">🔌 导入插件目录</div>
      <p class="panel-desc">支持 Octop 门户返回的 <code>plugins.json</code>（<code>{"success":true,"data":{"items":[...]}}</code> 或条目数组）。已存在的插件 id 会被更新；公网图标地址会自动替换为 🧩；安装包需随后在插件管理中上传。</p>
      <div class="upload-zone">
        <div class="uz-icon">🔌</div>
        <input type="file" id="importPluginsFile" accept=".json,application/json">
        <button class="btn btn-primary" onclick="doImport('plugins')">开始导入插件</button>
        <div class="hint">示例文件：工作目录下的 plugins.json</div>
      </div>
      <div id="importPluginsResult" class="import-result"></div>
    </div>
    <div class="panel">
      <div class="panel-title">👤 导入专家目录</div>
      <p class="panel-desc">支持 <code>experts.json</code>（完整信封或条目数组）。会保留 label、description、content、quick_prompts、task_examples 等字段；公网图标会被清空并改用 icon_name。</p>
      <div class="upload-zone">
        <div class="uz-icon">👤</div>
        <input type="file" id="importExpertsFile" accept=".json,application/json">
        <button class="btn btn-primary" onclick="doImport('experts')">开始导入专家</button>
        <div class="hint">示例文件：工作目录下的 experts.json</div>
      </div>
      <div id="importExpertsResult" class="import-result"></div>
    </div>
  </div>
  <div class="panel" style="margin-top:16px">
    <div class="panel-title">📌 导入说明</div>
    <ul class="tips">
      <li>导入只写入目录信息（SQLite），不会伪造安装包；未上传对应 ZIP 的条目在 Octop 中可见，但安装时会返回 404。</li>
      <li>导入条目的 <code>download_url</code> 会自动生成为本站地址：<code>/octop/market/plugins/{id}/{version}/{id}-{version}.zip</code> 或 <code>/octop/market/experts/{slug}/{version}/{slug}-{version}.zip</code>。</li>
      <li>导入不会覆盖已有的本地安装包，也不会改动条目的发布状态（新建默认发布）。</li>
      <li>重复导入同一文件会更新已有条目，可安全多次执行。</li>
    </ul>
  </div>`;
}

async function doImport(type) {
  const isPlugins = type === 'plugins';
  const input = document.getElementById(isPlugins ? 'importPluginsFile' : 'importExpertsFile');
  const resultEl = document.getElementById(isPlugins ? 'importPluginsResult' : 'importExpertsResult');
  const file = input && input.files[0];
  if (!file) { toast('请先选择 JSON 文件', 'error'); return; }
  resultEl.innerHTML = '<div class="result-box" style="background:#eef2ff;border-color:#c7d2fe;color:#3730a3">正在导入，请稍候…</div>';
  const fd = new FormData();
  fd.append('type', type);
  fd.append('file', file);
  try {
    const res = await api('/import/catalog', { method: 'POST', formData: fd });
    resultEl.innerHTML = `<div class="result-box"><span>共 <b>${res.total}</b> 条</span><span>新增 <b>${res.created}</b></span><span>更新 <b>${res.updated}</b></span><span>跳过 <b>${res.skipped}</b></span></div>`;
    toast(`导入完成：新增 ${res.created}，更新 ${res.updated}`);
  } catch (e) {
    resultEl.innerHTML = `<div class="result-box error">${esc(e.message)}</div>`;
    toast('导入失败：' + e.message, 'error');
  }
}

/* =========================================================================
   系统设置
   ========================================================================= */
function paintSettings() {
  const st = state.data.settings;
  const origin = st.public_origin || st.effective_origin;
  state.envText = `SKILL_MARKET_ORIGIN=${origin}\nSKILLSET_ORIGIN=${origin}\nOCTOP_PORTAL_ORIGIN=${origin}\nOCTOP_MARKET_REMOTE_ORIGIN=${origin}`;
  const categories = getCategories().map(c => `<span class="chip">${esc(c)}</span>`).join('');
  const usage = st.category_usage || {};
  const maxCatLen = st.max_category_name_length || 20;
  const maxCats = st.max_categories || 30;
  const catRows = getCategories().map((c, i) => {
    const u = usage[c] || { skills: 0, skillsets: 0, plugins: 0, experts: 0, total: 0 };
    return `<div class="cat-row" style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:9px 0;border-bottom:1px dashed #e5e7eb">
      <input class="control" style="max-width:220px" id="cat_${i}" value="${esc(c)}" maxlength="${maxCatLen}">
      <button class="btn btn-sm" onclick="renameCategory(${i})">保存修改</button>
      <button class="btn btn-sm btn-danger-ghost" onclick="deleteCategory(${i})">删除</button>
      <span class="hint" style="margin-left:auto">技能 ${u.skills} · 技能包 ${u.skillsets} · 插件 ${u.plugins} · 专家 ${u.experts}</span>
    </div>`;
  }).join('');
  $('#view').innerHTML = `<div class="panel" style="margin-bottom:16px">
    <div class="panel-title">🏷️ 系统名称</div>
    <p class="panel-desc">显示在后台登录页、侧边栏与公开市场门面页的标题和品牌位置，最长 ${st.max_system_name_length || 60} 个字符。</p>
    <div class="field"><label for="systemNameInput">system_name</label>
      <input class="control" id="systemNameInput" maxlength="${st.max_system_name_length || 60}" value="${esc(st.system_name)}" placeholder="例如：XX公司私有市场"></div>
    <div class="hint" style="margin:8px 0 14px">留空则恢复默认名称；也可通过环境变量 <code>MARKET_SYSTEM_NAME</code> 设置首次初始化的默认值。</div>
    <button class="btn btn-primary" onclick="saveSystemName()">保存系统名称</button>
  </div>
  <div class="panel" style="margin-bottom:16px">
    <div class="panel-title">🏷️ 分类管理</div>
    <p class="panel-desc">技能、技能包、插件、专家共用同一套分类。修改分类名称并保存后，会同步更新该分类下所有专家、技能、技能包、插件的分类配置；删除已被使用的分类时需指定迁移到的目标分类。最多 ${maxCats} 个分类，每个分类名称最长 ${maxCatLen} 个字符。</p>
    <div class="cat-list">${catRows || '<div class="empty">暂无分类，请先添加</div>'}</div>
    <div style="display:flex;align-items:flex-end;gap:8px;flex-wrap:wrap;margin-top:12px">
      <div class="field" style="margin:0;min-width:240px"><label for="newCategoryInput">新增分类</label>
        <input class="control" id="newCategoryInput" maxlength="${maxCatLen}" placeholder="输入新的分类名称"></div>
      <button class="btn btn-primary" onclick="addCategory()">添加分类</button>
    </div>
    <div class="form-error" id="categoryError"></div>
  </div>
  <div class="panel" style="margin-bottom:16px">
    <div class="panel-title">🎨 门面定制</div>
    <p class="panel-desc">定制公开市场门面页顶部 Hero 的图标、品牌文字、主标题与短介绍，以及页面底部文案。留空恢复默认值；主标题留空时跟随系统名称。</p>
    <div class="form-grid">
      ${field({ label: 'hero_icon（图标 emoji 或 http(s) 图片地址）', name: 'hero_icon', value: st.hero_icon, placeholder: '🐙', hint: '例如 🐙 或 https://example.com/logo.png' })}
      ${field({ label: 'hero_brand（品牌文字）', name: 'hero_brand', value: st.hero_brand, placeholder: 'Octop AI Market' })}
      ${field({ label: 'hero_title（主标题）', name: 'hero_title', value: st.hero_title, placeholder: '留空则跟随系统名称', span: true })}
      ${textareaField({ label: 'hero_subtitle（短介绍）', name: 'hero_subtitle', value: st.hero_subtitle, rows: 2, span: true })}
      ${textareaField({ label: 'footer_text（页脚文案）', name: 'footer_text', value: st.footer_text, rows: 2, span: true, placeholder: '留空使用默认：' + (st.default_footer_text || '{system_name} · Flask + SQLite · 仅供内网部署使用 · 点击任意条目标题查看详情'), hint: '支持 <code>{system_name}</code> 占位符（自动替换为系统名称），最长 ' + (st.max_footer_text_length || 300) + ' 个字符；留空保存即恢复默认' })}
    </div>
    <button class="btn btn-primary" onclick="saveStorefrontSettings()">保存门面定制</button>
  </div>
  <div class="grid-2">
    <div class="panel">
      <div class="panel-title">🌐 对外源站地址</div>
      <p class="panel-desc">用于生成目录里的 <code>download_url</code> 与技能 <code>iconUrl</code>，必须与 Octop 的 <code>OCTOP_MARKET_REMOTE_ORIGIN</code> 保持一致。只写协议、主机和端口，不要带路径。</p>
      <div class="field"><label for="publicOriginInput">public_origin</label>
        <input class="control" id="publicOriginInput" value="${esc(st.public_origin)}" placeholder="${esc(st.effective_origin)}"></div>
      <div class="hint" style="margin:8px 0 14px">留空表示自动使用当前访问地址：<code>${esc(st.effective_origin)}</code></div>
      <button class="btn btn-primary" onclick="saveOrigin()">保存源站地址</button>
      <div class="divider"></div>
      <div class="panel-title" style="font-size:14px">Octop 环境变量预览</div>
      <pre class="code-block">${esc(state.envText)}</pre>
      <button class="btn" style="margin-top:12px" onclick="copyEnv()">复制环境变量</button>
    </div>
    <div class="panel">
      <div class="panel-title">🔒 修改管理员密码</div>
      <p class="panel-desc">${st.using_default_password ? '<span class="badge badge-amber">当前仍在使用默认密码 admin123，建议立即修改</span>' : '<span class="badge badge-green">已自定义管理员密码</span>'}</p>
      <div class="field"><label for="curPwd">当前密码</label><input class="control" type="password" id="curPwd" autocomplete="current-password"></div>
      <div class="field" style="margin-top:12px"><label for="newPwd">新密码（至少 4 位）</label><input class="control" type="password" id="newPwd" autocomplete="new-password"></div>
      <div class="field" style="margin-top:12px"><label for="newPwd2">确认新密码</label><input class="control" type="password" id="newPwd2" autocomplete="new-password"></div>
      <div class="form-error" id="pwdError"></div>
      <button class="btn btn-primary" onclick="savePassword()">更新密码</button>
    </div>
  </div>
  <div class="panel" style="margin-top:16px">
    <div class="panel-title">🖥️ 服务信息</div>
    <div class="kv"><span>数据目录</span><code>${esc(st.data_dir)}</code></div>
    <div class="kv"><span>启动方式</span><span><code>python app.py</code>，默认监听 <code>0.0.0.0:9000</code>（<code>MARKET_PORT</code> 可改）</span></div>
    <div class="kv"><span>数据库</span><code>SQLite · data/market.db</code></div>
    <div class="kv"><span>统一分类</span><div class="chips">${categories}</div></div>
    <div class="kv"><span>固定榜单</span><div class="chips">${Object.values(KIND_LABELS).map(x => `<span class="chip">${esc(x)}</span>`).join('')}</div></div>
  </div>`;
}

async function saveSystemName() {
  const value = $('#systemNameInput').value.trim();
  try {
    await api('/settings', { method: 'PUT', json: { system_name: value } });
    toast('系统名称已保存，页面即将刷新');
    setTimeout(() => location.reload(), 500);
  } catch (e) { toast(e.message, 'error'); }
}

async function addCategory() {
  const input = $('#newCategoryInput');
  const name = (input ? input.value : '').trim();
  const errEl = $('#categoryError');
  if (errEl) errEl.textContent = '';
  try {
    const res = await api('/categories', { method: 'POST', json: { name } });
    toast(res.message || '分类已添加');
    await reloadCurrent();
  } catch (e) {
    if (errEl) errEl.textContent = e.message;
    toast(e.message, 'error');
  }
}

async function renameCategory(idx) {
  const cats = getCategories();
  const oldName = cats[idx];
  if (oldName === undefined) return;
  const input = $('#cat_' + idx);
  const newName = (input ? input.value : '').trim();
  const errEl = $('#categoryError');
  if (errEl) errEl.textContent = '';
  if (newName === oldName) { toast('分类名称未变化'); return; }
  try {
    const res = await api('/categories', { method: 'PUT', json: { old_name: oldName, new_name: newName } });
    toast(res.message || '分类已更新');
    await reloadCurrent();
  } catch (e) {
    if (errEl) errEl.textContent = e.message;
    toast(e.message, 'error');
  }
}

function openCategoryDeleteModal(name, moveOptions) {
  const root = $('#modalRoot');
  root.innerHTML = `<div class="modal-overlay"><div class="modal modal-sm">
    <div class="modal-head"><h3>删除分类</h3><button type="button" class="icon-btn" id="catModalClose">✕</button></div>
    <div class="modal-body">
      <p>分类「${esc(name)}」下仍有条目，删除前请选择要迁移到的分类：</p>
      <div class="field"><label for="catMoveTarget">迁移到</label>
        <select class="control" id="catMoveTarget">${moveOptions.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join('')}</select>
      </div>
    </div>
    <div class="form-error" id="catModalError" style="padding:0 22px 4px"></div>
    <div class="modal-foot">
      <button type="button" class="btn" id="catModalCancel">取消</button>
      <button type="button" class="btn btn-danger" id="catModalConfirm">迁移并删除</button>
    </div>
  </div></div>`;
  const close = () => { root.innerHTML = ''; };
  $('#catModalClose').onclick = close;
  $('#catModalCancel').onclick = close;
  $('#catModalConfirm').onclick = async () => {
    const moveTo = $('#catMoveTarget').value;
    const btn = $('#catModalConfirm');
    btn.disabled = true; btn.textContent = '处理中…';
    try {
      const res = await api('/categories', { method: 'DELETE', json: { name, move_to: moveTo } });
      close();
      toast(res.message || '分类已删除');
      await reloadCurrent();
    } catch (e) {
      $('#catModalError').textContent = e.message;
      btn.disabled = false; btn.textContent = '迁移并删除';
    }
  };
}

async function deleteCategory(idx) {
  const cats = getCategories();
  const name = cats[idx];
  if (name === undefined) return;
  if (cats.length <= 1) { toast('至少需要保留一个分类', 'error'); return; }
  const u = (state.data.settings.category_usage || {})[name] || { total: 0 };
  if (u.total > 0) { openCategoryDeleteModal(name, cats.filter(c => c !== name)); return; }
  const errEl = $('#categoryError');
  if (errEl) errEl.textContent = '';
  try {
    const res = await api('/categories', { method: 'DELETE', json: { name } });
    toast(res.message || '分类已删除');
    await reloadCurrent();
  } catch (e) {
    if (errEl) errEl.textContent = e.message;
    toast(e.message, 'error');
  }
}

async function saveOrigin() {
  const value = $('#publicOriginInput').value.trim();
  try {
    await api('/settings', { method: 'PUT', json: { public_origin: value } });
    toast('对外源站地址已保存');
    await reloadCurrent();
  } catch (e) { toast(e.message, 'error'); }
}

async function savePassword() {
  const cur = $('#curPwd').value;
  const p1 = $('#newPwd').value;
  const p2 = $('#newPwd2').value;
  const errEl = $('#pwdError');
  errEl.textContent = '';
  if (!cur) { errEl.textContent = '请输入当前密码'; return; }
  if (p1.length < 4) { errEl.textContent = '新密码长度至少 4 位'; return; }
  if (p1 !== p2) { errEl.textContent = '两次输入的新密码不一致'; return; }
  try {
    await api('/settings', { method: 'PUT', json: { current_password: cur, new_password: p1 } });
    toast('管理员密码已更新');
    await reloadCurrent();
  } catch (e) { errEl.textContent = e.message; }
}

async function saveStorefrontSettings() {
  const payload = {
    hero_icon: ($('#f_hero_icon')?.value || '').trim(),
    hero_brand: ($('#f_hero_brand')?.value || '').trim(),
    hero_title: ($('#f_hero_title')?.value || '').trim(),
    hero_subtitle: ($('#f_hero_subtitle')?.value || '').trim(),
    footer_text: ($('#f_footer_text')?.value || '').trim(),
  };
  try {
    await api('/settings', { method: 'PUT', json: payload });
    toast('门面定制已保存，刷新市场门面页即可生效');
    await reloadCurrent();
  } catch (e) { toast('保存失败：' + e.message, 'error'); }
}

/* =========================================================================
   启动
   ========================================================================= */
async function init() {
  $('#loginForm').addEventListener('submit', handleLogin);
  $('#logoutBtn').addEventListener('click', handleLogout);
  $$('#nav .nav-item').forEach(btn => btn.addEventListener('click', () => setView(btn.dataset.view)));
  $('#hiddenFile').addEventListener('change', handleHiddenFile);
  document.addEventListener('click', (ev) => {
    const up = ev.target.closest('[data-upload]');
    if (up) { pickPackage(up.dataset.upload, up.dataset.uploadLabel); return; }
    const tpl = ev.target.closest('[data-fill-prompts]');
    if (tpl) {
      const ta = document.getElementById(tpl.dataset.fillPrompts);
      if (ta) { ta.value = JSON.stringify(PROMPT_TEMPLATE, null, 2); ta.focus(); }
    }
  });
  try {
    const me = await api('/me');
    if (me && me.authenticated) enterApp(); else showLogin('');
  } catch (e) { showLogin('无法连接到服务：' + e.message); }
}

document.addEventListener('DOMContentLoaded', init);
