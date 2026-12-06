/* ============================================================
   课程学习播放器
   左视频 / 右字幕同步 / 总结 / 导图 / 卡片 / 笔记
   ============================================================ */
(() => {
'use strict';

const S = {
  data: null,
  ep: -1,
  cues: [],
  cueIdx: -1,
  tab: 'subs',
  map: null,
  mapLib: null,
  mapMode: 'graph',
  demo: false,
  srcQueue: [],
};

const $  = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

const el = {
  banner:    $('#banner'),
  mask:      $('#drawerMask'),
  sidebar:   $('#sidebar'),
  courseName:$('#courseName'),
  courseSub: $('#courseSub'),
  epFilter:  $('#epFilter'),
  epList:    $('#epList'),
  video:     $('#video'),
  noVideo:   $('#noVideo'),
  epTitle:   $('#epTitle'),
  btnMenu:   $('#btnMenu'),
  btnCloseDrawer: $('#btnCloseDrawer'),
  btnPrev:   $('#btnPrev'),
  btnNext:   $('#btnNext'),
  btnPlay:   $('#btnPlay'),
  rate:      $('#rate'),
  btnStatus: $('#btnStatus'),
  btnCsv:    $('#btnCsv'),
  btnReload: $('#btnReload'),
  subsSearch:$('#subsSearch'),
  follow:    $('#follow'),
  subsList:  $('#subsList'),
  tabSum:    $('#tab-sum'),
  tabCards:  $('#tab-cards'),
  mapBox:    $('#mapBox'),
  btnMapFit: $('#btnMapFit'),
  btnMapOutline: $('#btnMapOutline'),
  noteArea:  $('#noteArea'),
  btnNoteDownload: $('#btnNoteDownload'),
  tabs:      $('#tabs'),
  filePicker: $('#filePicker'),
  folderPicker: $('#folderPicker'),
  btnPickLocal:  $('#btnPickLocal'),
  btnPickLocal2: $('#btnPickLocal2'),
  btnPickFolder: $('#btnPickFolder'),
  btnPickFolder2: $('#btnPickFolder2'),
  btnDownload:   $('#btnDownload'),
  btnDownload2:  $('#btnDownload2'),
  btnRestore:    $('#btnRestore'),
  nvTitle:       $('#nvTitle'),
  nvHint:        $('#nvHint'),
};

const LS = {
  get: (k, d = '') => { try { return localStorage.getItem(k) ?? d; } catch { return d; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch {} },
};

const isNarrow = () => window.matchMedia('(max-width: 900px)').matches;

/* ---------------- 小工具 ---------------- */
function fmt(t) {
  if (!isFinite(t) || t < 0) t = 0;
  t = Math.floor(t);
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = t % 60;
  const mm = String(m).padStart(2, '0'), ss = String(s).padStart(2, '0');
  return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

function esc(s) {
  return String(s ?? '').replace(/[&<>"]/g,
    c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
}

function stripMd(s) {
  return String(s ?? '').replace(/^#{1,6}\s*/, '').replace(/\*\*/g, '').trim();
}

function seek(t, play = false) {
  const v = el.video;
  if (!v.getAttribute('src')) return;
  try { v.currentTime = Math.max(0, t || 0); } catch {}
  if (play) v.play().catch(() => {});
}

/* ---------------- 抽屉（窄屏） ---------------- */
function openDrawer() {
  document.body.classList.add('drawer-open');
  el.mask.hidden = false;
}
function closeDrawer() {
  document.body.classList.remove('drawer-open');
  el.mask.hidden = true;
}
el.btnMenu.onclick = openDrawer;
el.btnCloseDrawer.onclick = closeDrawer;
el.mask.onclick = closeDrawer;

/* ---------------- 数据加载 ---------------- */
async function loadData() {
  let raw = null, demo = false;

  // 走统一的取数入口：会处理明文 / 加密 / 单文件内联三种情况
  if (window.CPLock) {
    try {
      raw = await window.CPLock.load();
    } catch (e) {
      console.error(e);
    }
  }

  if (!raw) {
    // 兜底：没有密码系统时按老办法取
    if (window.__COURSE_DATA__ && window.__COURSE_DATA__.episodes) {
      raw = window.__COURSE_DATA__;
    } else {
      try {
        const r = await fetch('data.json', { cache: 'no-store' });
        if (!r.ok) throw new Error(r.status);
        raw = await r.json();
        if (!raw.episodes || !raw.episodes.length) throw new Error('empty');
      } catch {
        const r2 = await fetch('data.demo.json', { cache: 'no-store' });
        raw = await r2.json();
        demo = true;
      }
    }
  }
  if (!raw || !raw.episodes) throw new Error('课程数据为空');

  S.data = raw;
  S.demo = demo;

  el.courseName.textContent = raw.course || '课程库';
  updateCourseSub();

  document.body.classList.toggle('has-banner', demo);
  if (demo) {
    el.banner.hidden = false;
    el.banner.textContent = '这是演示数据 —— 把视频放进 课程/ 目录后运行 python build.py';
  }

  renderSidebar();
  const last = +LS.get('cp.last', 0);
  select(Math.min(Math.max(0, last), raw.episodes.length - 1));
}

function updateCourseSub() {
  const n = S.data.episodes.length;
  const done = S.data.episodes.filter((e, i) => +LS.get('cp.status.' + epId(e, i), 0) === 2).length;
  el.courseSub.textContent = `${n} 集 · 已掌握 ${done}`;
}

function epId(e, i) { return e.id || String(i + 1).padStart(2, '0'); }
function cur() { return S.data?.episodes?.[S.ep] || null; }

// 本地视频相关状态（放前面，因为 renderSidebar 要用）
let localBlobUrl = null;      // 当前正在用的那个本地文件
const LOCAL = new Map();      // 集号 → {url,name,dur}   一次选多个时都存这里

/* ---------------- 左侧列表 ---------------- */
const NO_CHAP = '（未分章节）';
const foldedChaps = new Set();      // 折叠起来的章节

function chapterOf(e) {
  return (e.chapter || '').trim() || NO_CHAP;
}

function renderSidebar() {
  const q = el.epFilter.value.trim().toLowerCase();
  el.epList.innerHTML = '';

  // 先按出现顺序收集章节，再分两层渲染
  const order = [];
  S.data.episodes.forEach(e => {
    const c = chapterOf(e);
    if (!order.includes(c)) order.push(c);
  });
  const onlyOne = order.length <= 1 && order[0] === NO_CHAP;

  order.forEach(ch => {
    const items = [];
    S.data.episodes.forEach((e, i) => {
      if (chapterOf(e) !== ch) return;
      const id = epId(e, i);
      const title = e.title || `第 ${id} 集`;
      // 搜索时章节也参与匹配，搜"微客"能带出整章
      if (q && !(`${id} ${title} ${ch}`.toLowerCase().includes(q))) return;
      items.push([e, i, id, title]);
    });
    if (!items.length) return;

    // 只有一个「未分章节」时不用画章节头，保持干净
    if (!onlyOne) {
      const closed = foldedChaps.has(ch);
      const head = document.createElement('li');
      head.className = 'chap-head';
      head.innerHTML =
        `<span class="caret">${closed ? '▸' : '▾'}</span>` +
        `<span class="chap-name">${esc(ch)}</span>` +
        `<span class="chap-n">${items.length}</span>`;
      head.onclick = () => {
        if (foldedChaps.has(ch)) foldedChaps.delete(ch);
        else foldedChaps.add(ch);
        renderSidebar();
      };
      el.epList.appendChild(head);
      if (closed) return;
    }

    items.forEach(([e, i, id, title]) => {
      const st = +LS.get('cp.status.' + id, 0);
      const li = document.createElement('li');
      li.className = `st-${st}` + (i === S.ep ? ' active' : '') +
        (onlyOne ? '' : ' ep-item');
      li.dataset.i = i;
      const hasLocal = LOCAL.has(i);
      li.innerHTML =
        `<span class="dot"></span>` +
        `<span class="num">${esc(id)}</span>` +
        `<span class="t">${esc(title)}</span>` +
        (hasLocal ? `<span class="loc" title="已有本地视频">📁</span>` : '');
      li.onclick = () => select(i);
      el.epList.appendChild(li);
    });
  });
}

/* ---------------- 视频源切换（自动降级） ---------------- */
function releaseLocal() {
  // 只清指针，不 revoke —— LOCAL 里存着的以后切回来还要用
  localBlobUrl = null;
  if (el.btnPickLocal) el.btnPickLocal.textContent = '📁';
}

function dropLocalFor(idx) {
  const old = LOCAL.get(idx);
  if (old) {
    try { URL.revokeObjectURL(old.url); } catch {}
    LOCAL.delete(idx);
  }
}

/* ---------------- 认出这个文件是第几集 ---------------- */
function probeDuration(url, timeout) {
  return new Promise(resolve => {
    const v = document.createElement('video');
    let done = false;
    const fin = d => {
      if (done) return;
      done = true;
      try { v.removeAttribute('src'); v.load(); } catch {}
      resolve(d || 0);
    };
    v.preload = 'metadata';
    v.onloadedmetadata = () => fin(v.duration);
    v.onerror = () => fin(0);
    setTimeout(() => fin(0), timeout || 8000);
    v.src = url;
  });
}

function matchEpisode(file, dur) {
  const name = (file.name || '').toLowerCase();
  const eps = S.data.episodes;

  // ① 时长匹配最可靠 —— data.json 里的时长是 ffprobe 精确值，
  //    浏览器读到的差一般在 1 秒内。同一个课程不会有同样长的两集。
  if (dur > 0) {
    let best = -1, bestDiff = 1e9;
    eps.forEach((e, i) => {
      if (!e.duration) return;
      const d = Math.abs(e.duration - dur);
      if (d < bestDiff) { bestDiff = d; best = i; }
    });
    if (best >= 0 && bestDiff <= 3) return best;
  }

  // ② 文件名里带集号：「第03集」「03-」「03_」
  for (let i = 0; i < eps.length; i++) {
    const n = parseInt(epId(eps[i], i), 10);
    if (!n) continue;
    if (new RegExp('(^|[^0-9])0*' + n + '([^0-9]|$)').test(name)) return i;
  }

  // ③ 文件名里带标题关键词
  for (let i = 0; i < eps.length; i++) {
    const t = String(eps[i].title || '').replace(/^第\s*\d+\s*集\s*[·\-]?\s*/, '').trim().toLowerCase();
    if (t.length >= 2 && name.includes(t)) return i;
  }

  return -1;
}

let toastTimer = null;
function showToast(msg) {
  let t = document.getElementById('toast');
  if (!t) {
    t = document.createElement('div');
    t.id = 'toast';
    document.body.appendChild(t);
  }
  t.textContent = msg;
  requestAnimationFrame(() => t.classList.add('show'));
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove('show'), 4200);
}

const RISKY_EXT = ['mov', 'mkv', 'avi', 'flv', 'wmv', 'ts', 'rmvb'];

function extOf(name) {
  return (String(name).match(/\.([a-z0-9]+)$/i) || [, ''])[1].toLowerCase();
}

const VIDEO_EXT = new Set([
  'mp4', 'm4v', 'mov', 'mkv', 'webm', 'avi', 'flv', 'wmv',
  'ts', 'mpg', 'mpeg', 'rmvb', '3gp', 'ogv', 'm2ts', 'vob',
]);

// 明确不是视频的扩展名 —— 就算浏览器说 MIME 是 video 也不收
const NOT_VIDEO_EXT = new Set([
  'txt', 'srt', 'ass', 'vtt', 'md', 'json', 'html', 'htm', 'css', 'js',
  'png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'svg', 'ico',
  'pdf', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx',
  'zip', 'rar', '7z', 'tar', 'gz', 'exe', 'msi', 'dll', 'bat', 'ps1',
  'mp3', 'wav', 'flac', 'm4a', 'aac', 'ogg', 'wma',
]);

function isVideo(file) {
  const e = extOf(file.name);
  if (VIDEO_EXT.has(e)) return true;        // 扩展名是视频 → 收
  if (NOT_VIDEO_EXT.has(e)) return false;   // 扩展名明确不是视频 → 拒
  return (file.type || '').startsWith('video/');   // 其它才看 MIME
}

/* 一次处理一批文件：逐个认出是第几集，存进 LOCAL */
async function ingestFiles(fileList, silent) {
  const files = [...fileList].filter(isVideo);
  if (!files.length) {
    if (!silent) showToast('这个文件夹里没找到视频文件');
    return;
  }

  if (!silent) {
    showToast(files.length > 1 ? `正在识别 ${files.length} 个视频…` : '正在识别…');
  }

  let matched = 0;
  const unmatched = [];
  const riskyExt = new Set();
  const probeMs = files.length > 5 ? 3000 : 8000;   // 文件多就快点过

  for (let k = 0; k < files.length; k++) {
    const f = files[k];
    if (!silent && files.length > 1) {
      showToast(`正在识别 ${k + 1}/${files.length}  ${f.name.slice(0, 20)}`);
    }

    const url = URL.createObjectURL(f);
    const dur = await probeDuration(url, probeMs);
    let idx = matchEpisode(f, dur);

    // 只选了一个文件、又没认出来 → 就当成当前这一集
    if (idx < 0 && files.length === 1) idx = S.ep;

    // 格式风险
    const ex = extOf(f.name);
    if (RISKY_EXT.includes(ex)
        && !el.video.canPlayType(f.type || '')
        && !el.video.canPlayType('video/' + ex)) {
      riskyExt.add(ex.toUpperCase());
    }

    if (idx >= 0) {
      dropLocalFor(idx);
      LOCAL.set(idx, { url, name: f.name, dur, rel: f.webkitRelativePath || '' });
      matched++;
    } else {
      try { URL.revokeObjectURL(url); } catch {}
      unmatched.push(f.name);
    }
  }

  renderSidebar();          // 刷新 📁 标记
  select(S.ep);             // 重新加载当前集（会用上 LOCAL）

  let msg;
  if (matched === 1) {
    const [i] = [...LOCAL.keys()].slice(-1);
    msg = `✓ 已认出第 ${epId(S.data.episodes[i], i)} 集，字幕就位`;
  } else if (matched > 1) {
    msg = `✓ 已匹配 ${matched} 集，左边目录里带 📁 的就是`;
  } else {
    msg = '这个视频没对上任何一集';
  }
  if (unmatched.length) {
    const show = unmatched.slice(0, 3)
      .map(n => (n.length > 16 ? n.slice(0, 16) + '…' : n))
      .join('、');
    msg += `\n${unmatched.length} 个没认出来：${show}${unmatched.length > 3 ? ' 等' : ''}`;
  }
  if (riskyExt.size) msg += `\n⚠ ${[...riskyExt].join('/')} 在安卓和 Windows 浏览器里放不了`;
  if (!silent) showToast(msg);
  else if (matched) console.log('[课程] 自动恢复本地视频：', matched, '集');
}

/* 兼容旧调用：单个文件 */
async function useLocalFileSmart(file) {
  return ingestFiles([file]);
}

/* ---------------- 记住上次选的文件夹（Chrome / Edge） ---------------- */
// 浏览器给的 file:// blob 地址一刷新就失效，但「文件夹句柄」可以存进 IndexedDB，
// 下次打开页面还能接着用 —— 前提是浏览器支持 File System Access API。
const FS_OK = 'showDirectoryPicker' in window;
const IDB_NAME = 'cp-fs';
const IDB_STORE = 'kv';

function idbOpen() {
  return new Promise((res, rej) => {
    const r = indexedDB.open(IDB_NAME, 1);
    r.onupgradeneeded = () => { if (!r.result.objectStoreNames.contains(IDB_STORE)) r.result.createObjectStore(IDB_STORE); };
    r.onsuccess = () => res(r.result);
    r.onerror = () => rej(r.error);
  });
}
async function idbSet(k, v) {
  const db = await idbOpen();
  return new Promise((res, rej) => {
    const tx = db.transaction(IDB_STORE, 'readwrite');
    tx.objectStore(IDB_STORE).put(v, k);
    tx.oncomplete = () => res(true);
    tx.onerror = () => rej(tx.error);
  });
}
async function idbGet(k) {
  const db = await idbOpen();
  return new Promise((res, rej) => {
    const q = db.transaction(IDB_STORE, 'readonly').objectStore(IDB_STORE).get(k);
    q.onsuccess = () => res(q.result);
    q.onerror = () => rej(q.error);
  });
}

/* 递归扫文件夹（含所有下级子目录） */
const SKIP_DIRS = new Set([
  'node_modules', '__pycache__', '.git', '.svn', '$recycle.bin',
  'system volume information', 'windows', 'program files',
  'program files (x86)', 'appdata', '.cache', 'temp', 'tmp',
]);
const MAX_DEPTH = 6;        // 最多往下载 6 层
const MAX_FILES = 400;      // 最多收 400 个视频，防止误选整个硬盘

async function scanDir(dir, depth = 0, out = []) {
  if (depth > MAX_DEPTH || out.length >= MAX_FILES) return out;

  // 先把这一层的读出来（不能在遍历时递归，否则迭代器行为不确定）
  const files = [];
  const dirs = [];
  try {
    for await (const ent of dir.values()) {
      if (ent.kind === 'file') files.push(ent);
      else if (ent.kind === 'directory') dirs.push(ent);
    }
  } catch { return out; }

  // 这一层的视频
  for (const ent of files) {
    if (out.length >= MAX_FILES) break;
    try {
      const f = await ent.getFile();
      if (isVideo(f)) out.push(f);
    } catch {}
  }

  // 再往下钻
  for (const ent of dirs) {
    if (out.length >= MAX_FILES) break;
    const n = ent.name.toLowerCase();
    if (SKIP_DIRS.has(n) || n.startsWith('.')) continue;
    try { await scanDir(ent, depth + 1, out); } catch {}
  }
  return out;
}

async function pickFolderFS() {
  try {
    const dir = await window.showDirectoryPicker({ mode: 'read', id: 'course-videos' });
    await idbSet('dir', dir);
    const files = await scanDir(dir);
    if (!files.length) { showToast('这个文件夹里没找到视频'); return; }
    await ingestFiles(files);
  } catch (e) {
    if (e && e.name !== 'AbortError') showToast('选文件夹失败：' + (e.message || e));
  }
}

async function restoreFolderFS() {
  if (!FS_OK) return false;
  let dir;
  try { dir = await idbGet('dir'); } catch { return false; }
  if (!dir || !dir.queryPermission) return false;

  try {
    const perm = await dir.queryPermission({ mode: 'read' });
    if (perm !== 'granted') {
      // 浏览器要求用户点一下才能重新授权
      if (el.btnRestore) el.btnRestore.hidden = false;
      return false;
    }
    const files = await scanDir(dir);
    if (!files.length) return false;
    await ingestFiles(files, true);
    return true;
  } catch { return false; }
}

async function reGrantFolder() {
  try {
    const dir = await idbGet('dir');
    if (!dir) return;
    const perm = await dir.requestPermission({ mode: 'read' });
    if (perm !== 'granted') { showToast('没有授权，请重新选文件夹'); return; }
    if (el.btnRestore) el.btnRestore.hidden = true;
    const files = await scanDir(dir);
    if (files.length) await ingestFiles(files, true);
  } catch (e) {
    showToast('恢复失败：' + (e.message || e));
  }
}

function loadVideo(e) {
  releaseLocal();             // 换集就清掉指针
  S.srcQueue = [];
  S.localTried = false;       // 换集重置格式提示
  S.localExt = '';

  // 这一集之前批量选过视频 → 直接用
  const hit = LOCAL.get(S.ep);
  if (hit) {
    localBlobUrl = hit.url;
    S.srcQueue = [hit.url];
    S.hadSource = true;
    S.localTried = true;
    S.localExt = extOf(hit.name).toUpperCase();
    playNextSource();
    el.btnPickLocal.textContent = '📁✓';
    el.epTitle.textContent = (e?.title || '') + '  ·  本地播放';
    return;
  }

  // videoMode=local：视频不在服务器上，等用户选文件
  if (S.data && S.data.videoMode === 'local') {
    S.hadSource = false;
    playNextSource();
    return;
  }

  if (e.videoWeb) S.srcQueue.push(e.videoWeb);
  if (e.video) S.srcQueue.push(e.video);
  S.hadSource = S.srcQueue.length > 0;
  playNextSource();
}

/* ---------------- 网盘下载按钮 ---------------- */
function syncDownloadBtn(e) {
  const url = e && e.downloadUrl;
  [el.btnDownload, el.btnDownload2].forEach(a => {
    if (!a) return;
    if (url) {
      a.href = url;
      a.hidden = false;
      const bits = [];
      if (e.downloadName) bits.push(e.downloadName);
      if (e.downloadSize) bits.push(e.downloadSize);
      a.title = '从网盘下载本集视频' + (bits.length ? '（' + bits.join(' · ') + '）' : '');
      if (e.downloadCode) {
        a.textContent = a === el.btnDownload2
          ? '⬇'
          : `⬇ 从网盘下载（提取码 ${e.downloadCode}）`;
      }
    } else {
      a.hidden = true;
      a.removeAttribute('href');
    }
  });
}

function playNextSource() {
  const src = S.srcQueue.shift();
  if (!src) {
    el.video.removeAttribute('src');
    el.video.style.display = 'none';
    el.noVideo.hidden = false;

    const p = el.nvTitle || el.noVideo.querySelector('p');
    const hint = el.nvHint || el.noVideo.querySelector('.nv-hint');

    if (S.localTried) {
      // 用户选过本地文件，但放不出来 —— 多半是格式问题
      p.textContent = `这个 ${S.localExt || ''} 视频播不了`;
      hint.innerHTML = '安卓和 Windows 浏览器放不了 mov / mkv，'
        + '请下载 <b>mp4 版本</b>再试，或者换 iPad 打开';
    } else if (S.data && S.data.videoMode === 'local') {
      // 视频不在服务器上，就等用户自己选文件
      p.textContent = '选择这一集的视频';
      hint.innerHTML = '视频自己下载到本机，点下面按钮选进来，字幕会自动对上';
    } else if (S.hadSource) {
      p.textContent = '这个格式浏览器播不了';
      hint.innerHTML = '跑一次 <code>python build.py</code> 自动转成 mp4';
    } else {
      p.textContent = '这一集还没有视频';
      hint.innerHTML = '把视频放进 <code>课程/</code>，跑 <code>python build.py</code>';
    }
    return;
  }
  el.noVideo.hidden = true;
  el.video.style.display = '';
  el.video.src = src;
  el.video.load();
  el.video.playbackRate = +el.rate.value || 1;
}

el.video.addEventListener('error', () => {
  if (!el.video.getAttribute('src')) return;
  playNextSource();          // 第一个源放不了，自动换下一个
});

/* ---------------- 选设备里的视频 ---------------- */
function openPicker() {
  if (el.filePicker) el.filePicker.click();
}
function openFolderPicker() {
  // Chrome / Edge：能记住文件夹，刷新后不用重选
  if (FS_OK) return pickFolderFS();
  // 其它浏览器：退回普通文件夹选择（一次性）
  if (el.folderPicker) el.folderPicker.click();
  else showToast('这个浏览器不支持选文件夹，用 📁 一次多选几个吧');
}
if (el.btnPickLocal) el.btnPickLocal.onclick = openPicker;
if (el.btnPickLocal2) el.btnPickLocal2.onclick = openPicker;
if (el.btnPickFolder) el.btnPickFolder.onclick = openFolderPicker;
if (el.btnPickFolder2) el.btnPickFolder2.onclick = openFolderPicker;

if (el.filePicker) {
  el.filePicker.onchange = () => {
    const files = [...(el.filePicker.files || [])];
    el.filePicker.value = '';          // 允许重复选同一批文件
    if (files.length) ingestFiles(files);
  };
}

if (el.folderPicker) {
  el.folderPicker.onchange = () => {
    const files = [...(el.folderPicker.files || [])];
    el.folderPicker.value = '';
    if (files.length) ingestFiles(files);
  };
}

// 电脑上还能直接把文件（或一批文件）拖进窗口
document.addEventListener('dragover', e => e.preventDefault());
document.addEventListener('drop', e => {
  const files = [...((e.dataTransfer && e.dataTransfer.files) || [])];
  const vids = files.filter(isVideo);
  if (!vids.length) return;
  e.preventDefault();
  ingestFiles(vids);
});

/* ---------------- 切换集数 ---------------- */
function select(i) {
  const e = S.data.episodes[i];
  if (!e) return;
  S.ep = i;
  S.cueIdx = -1;
  LS.set('cp.last', i);

  const id = epId(e, i);
  el.epTitle.textContent = e.title || `第 ${id} 集`;
  el.subsSearch.value = '';
  el.epFilter.value = '';
  renderSidebar();
  setStatusBadge(+LS.get('cp.status.' + id, 0));

  loadVideo(e);
  syncDownloadBtn(e);

  S.cues = Array.isArray(e.cues) ? e.cues : [];
  renderSubs();
  renderSummary();
  renderCards();
  el.noteArea.value = LS.get('cp.note.' + id, '');

  if (S.tab === 'map') renderMap(); else { S.map = null; el.mapBox.innerHTML = ''; }
  setTab(S.tab);

  if (isNarrow()) closeDrawer();
}

/* ---------------- 状态徽章 ---------------- */
const ST_NAME = ['初学', '复习中', '已掌握'];
function setStatusBadge(v) {
  el.btnStatus.className = 'status-badge' + (v ? ' s' + v : '');
  el.btnStatus.textContent = '状态：' + (ST_NAME[v] || ST_NAME[0]);
}
el.btnStatus.onclick = () => {
  const e = cur(); if (!e) return;
  const id = epId(e, S.ep);
  const v = (+LS.get('cp.status.' + id, 0) + 1) % 3;
  LS.set('cp.status.' + id, v);
  setStatusBadge(v);
  renderSidebar();
  updateCourseSub();
};

/* ---------------- 字幕 ---------------- */
function renderSubs() {
  const q = el.subsSearch.value.trim();
  const list = el.subsList;
  list.innerHTML = '';

  if (!S.cues.length) {
    list.innerHTML = `<div class="empty">这一集还没有字幕<br>
      <span style="font-size:12px">跑 <code>build.py --transcribe</code> 自动生成</span></div>`;
    return;
  }

  const ql = q.toLowerCase();
  S.cues.forEach((c, idx) => {
    const text = c.text || '';
    const hit = q && text.toLowerCase().includes(ql);
    if (q && !hit) return;

    const li = document.createElement('li');
    li.dataset.i = idx;
    if (hit) li.classList.add('hit');
    if (idx === S.cueIdx) li.classList.add('cur');

    let html = esc(text);
    if (hit) {
      const re = new RegExp(q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi');
      html = html.replace(re, m => `<mark>${m}</mark>`);
    }
    li.innerHTML = `<span class="ts">${fmt(c.s)}</span><span class="tx">${html}</span>`;
    li.onclick = () => {
      seek(c.s + 0.01);
      if (el.video.paused) el.video.play().catch(() => {});
    };
    list.appendChild(li);
  });

  if (q && !list.children.length) {
    list.innerHTML = `<div class="empty">没找到 “${esc(q)}”</div>`;
  }
  if (S.cueIdx >= 0) scrollToCue(S.cueIdx, true);
}

function indexAt(t) {
  const c = S.cues;
  if (!c.length) return -1;
  let i = S.cueIdx < 0 ? 0 : S.cueIdx;
  while (i > 0 && c[i].s > t) i--;
  while (i < c.length - 1 && c[i + 1].s <= t) i++;
  if (c[i].s <= t && (i === c.length - 1 || t < c[i + 1].s)) return i;

  let lo = 0, hi = c.length - 1, ans = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (c[mid].s <= t) { ans = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return ans;
}

function scrollToCue(idx, force = false) {
  if (!force && !el.follow.checked) return;
  const node = el.subsList.querySelector(`li[data-i="${idx}"]`);
  if (!node) return;
  const box = el.subsList;
  const nb = node.offsetTop, nh = node.offsetHeight;
  const top = box.scrollTop, h = box.clientHeight;
  if (force || nb < top + 10 || nb + nh > top + h - 10) {
    box.scrollTop = nb - h * 0.38;
  }
}

el.subsSearch.oninput = () => renderSubs();

function onTime() {
  if (!S.cues.length) return;
  const idx = indexAt(el.video.currentTime);
  if (idx === S.cueIdx) return;

  const prev = el.subsList.querySelector('li.cur');
  if (prev) prev.classList.remove('cur');
  S.cueIdx = idx;
  if (idx >= 0) {
    const node = el.subsList.querySelector(`li[data-i="${idx}"]`);
    if (node) { node.classList.add('cur'); scrollToCue(idx); }
  }
}

/* ---------------- 视频事件 ---------------- */
el.video.addEventListener('timeupdate', onTime);
el.video.addEventListener('seeked', onTime);
el.video.addEventListener('play', () => { el.btnPlay.textContent = '❚❚'; });
el.video.addEventListener('pause', () => { el.btnPlay.textContent = '▶'; });

el.btnPlay.onclick = () => {
  if (!el.video.getAttribute('src')) return;
  el.video.paused ? el.video.play().catch(() => {}) : el.video.pause();
};
el.btnPrev.onclick = () => select(Math.max(0, S.ep - 1));
el.btnNext.onclick = () => select(Math.min(S.data.episodes.length - 1, S.ep + 1));
el.rate.onchange = () => { el.video.playbackRate = +el.rate.value || 1; };

el.btnReload.onclick = () => location.reload();
el.epFilter.oninput = renderSidebar;

document.addEventListener('keydown', ev => {
  const tag = (ev.target.tagName || '').toLowerCase();
  if (tag === 'input' || tag === 'textarea' || tag === 'select') return;

  if (ev.altKey && ev.key === 'ArrowLeft') {
    ev.preventDefault(); select(Math.max(0, S.ep - 1)); return;
  }
  if (ev.altKey && ev.key === 'ArrowRight') {
    ev.preventDefault(); select(Math.min(S.data.episodes.length - 1, S.ep + 1)); return;
  }
  if (ev.code === 'Space') { ev.preventDefault(); el.btnPlay.click(); }
});

/* ---------------- 标签切换 ---------------- */
function setTab(name) {
  S.tab = name;
  $$('#tabs button').forEach(b => b.classList.toggle('active', b.dataset.tab === name));
  ['subs', 'sum', 'map', 'cards', 'note'].forEach(k => {
    const t = $('#tab-' + k);
    if (t) t.hidden = k !== name;
  });
  if (name === 'map') renderMap();
  if (name === 'cards') renderCards();
}

el.tabs.onclick = ev => {
  const b = ev.target.closest('button[data-tab]');
  if (b) setTab(b.dataset.tab);
};

/* ---------------- 总结 ---------------- */
function renderSummary() {
  const e = cur();
  const box = el.tabSum;
  const ai = e?.ai;

  if (!ai || (!ai.oneLine && !(ai.sections || []).length)) {
    box.innerHTML = `<div class="empty">
      这一集还没有 AI 总结<br>
      <span style="font-size:12px">跑 <code>python build.py --summarize</code><br>
      或把 <code>prompt.md</code> 里的提示词连字幕发给任意模型</span>
    </div>`;
    return;
  }

  let h = '';
  if (ai.oneLine) {
    h += `<div class="oneliner"><span class="lbl">一句话总结</span>${esc(ai.oneLine)}</div>`;
  }
  if ((ai.keywords || []).length) {
    h += `<div class="kw">${ai.keywords.map(k => `<span>${esc(k)}</span>`).join('')}</div>`;
  }

  if ((ai.playbook || []).length) {
    h += `<div class="sec-h">照着做</div><ol class="playbook">`;
    for (const step of ai.playbook) h += `<li>${esc(step)}</li>`;
    h += `</ol>`;
  }

  if ((ai.sections || []).length) {
    h += `<div class="sec-h">分段要点</div>`;
    for (const s of ai.sections) {
      h += `<div class="point-block">
        <div class="pt">
          ${s.t !== undefined && s.t !== null
            ? `<button class="ts-btn" data-t="${+s.t}">${fmt(+s.t)}</button>` : ''}
          <strong>${esc(s.title || '')}</strong>
        </div>
        ${(s.points || []).length
          ? `<ul>${s.points.map(p => `<li>${esc(p)}</li>`).join('')}</ul>` : ''}
      </div>`;
    }
  }

  if ((ai.quotes || []).length) {
    h += `<div class="sec-h">老师原话</div><div class="quotes">`;
    for (const q of ai.quotes) {
      h += `<div class="quote-row">` +
        (q.t !== undefined && q.t !== null
          ? `<button class="ts-btn" data-t="${+q.t}">${fmt(+q.t)}</button>`
          : '') +
        `<span class="qt">${esc(q.text)}</span></div>`;
    }
    h += `</div>`;
  }

  if ((ai.pitfalls || []).length) {
    h += `<div class="sec-h">易错点</div>
      <div class="pitfall"><ul>${ai.pitfalls.map(p => `<li>${esc(p)}</li>`).join('')}</ul></div>`;
  }

  box.innerHTML = h;
  box.scrollTop = 0;
  box.querySelectorAll('.ts-btn').forEach(b => {
    b.onclick = () => seek(+b.dataset.t + 0.01, true);
  });
}

/* ---------------- 导图 ---------------- */
const withTimeout = (p, ms) =>
  Promise.race([p, new Promise((_, rej) => setTimeout(() => rej(new Error('timeout')), ms))]);

async function loadMapLib() {
  if (S.mapLib) return S.mapLib;
  const [lib, view] = await withTimeout(Promise.all([
    import('https://cdn.jsdelivr.net/npm/markmap-lib@0.18/+esm'),
    import('https://cdn.jsdelivr.net/npm/markmap-view@0.18/+esm'),
  ]), 7000);
  S.mapLib = { Transformer: lib.Transformer, Markmap: view.Markmap };
  return S.mapLib;
}

function outlineFrom(e) {
  if (e?.ai?.mindmap) return e.ai.mindmap;
  const ai = e?.ai;
  if (!ai) return '';
  let out = `# ${e.title || '本集'}\n`;
  if (ai.oneLine) out += `## ${ai.oneLine}\n`;
  for (const s of ai.sections || []) {
    out += `## ${s.title}\n`;
    for (const p of s.points || []) out += `### ${p}\n`;
  }
  return out;
}

async function renderMap() {
  const md = outlineFrom(cur());
  const box = el.mapBox;

  if (!md) {
    box.innerHTML = `<div class="empty">还没有导图<br>
      <span style="font-size:12px">跑 <code>build.py --summarize</code> 生成</span></div>`;
    return;
  }
  if (S.mapMode === 'outline') { renderOutline(md); return; }

  box.innerHTML = '<div class="empty" style="padding-top:40px">导图加载中…</div>';
  try {
    const { Transformer, Markmap } = await loadMapLib();
    box.innerHTML = '';
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('style', 'width:100%;height:100%;display:block');
    box.appendChild(svg);

    const { root } = new Transformer().transform(md);
    if (S.map && S.map.destroy) S.map.destroy();
    S.map = Markmap.create(svg,
      { autoFit: true, duration: 320, spacingVertical: 12, paddingX: 12 }, root);
  } catch {
    renderOutline(md, '导图库没加载上（可能没网），已切成大纲视图');
  }
}

function renderOutline(md, note) {
  const box = el.mapBox;
  const lines = String(md).split(/\r?\n/);
  const stack = [];
  let html = '<div class="outline">';

  for (const raw of lines) {
    const t = raw.trim();
    if (!t) continue;
    const m = /^(#{1,6})\s+(.*)$/.exec(t);
    let lv, text;
    if (m) { lv = Math.min(m[1].length, 4); text = m[2]; }
    else if (t.startsWith('- ')) { lv = 4; text = t.slice(2); }
    else { lv = 4; text = t; }

    while (stack.length && stack[stack.length - 1] >= lv) { html += '</li></ul>'; stack.pop(); }
    html += `<li class="lv${lv}"><span>${esc(stripMd(text))}</span><ul>`;
    stack.push(lv);
  }
  while (stack.length) { html += '</li></ul>'; stack.pop(); }
  html += '</div>';

  box.innerHTML =
    (note ? `<div style="padding:8px 14px;font-size:12px;color:#8b98a9">${esc(note)}</div>` : '')
    + html;
}

el.btnMapFit.onclick = () => {
  if (S.mapMode === 'outline') { renderMap(); return; }
  try { S.map?.fit?.(); } catch {}
};
el.btnMapOutline.onclick = () => {
  S.mapMode = S.mapMode === 'outline' ? 'graph' : 'outline';
  el.btnMapOutline.textContent = S.mapMode === 'outline' ? '切导图视图' : '切大纲视图';
  renderMap();
};

/* ---------------- 卡片 ---------------- */
function renderCards() {
  const qs = cur()?.ai?.questions || [];
  const box = el.tabCards;

  if (!qs.length) {
    box.innerHTML = `<div class="empty">还没有问答卡片<br>
      <span style="font-size:12px">跑 <code>build.py --summarize</code> 生成</span></div>`;
    return;
  }

  box.innerHTML = qs.map((c, i) => `
    <div class="card">
      <div class="q"><span class="n">${i + 1}.</span><span>${esc(c.q)}</span></div>
      <div class="a">
        <span class="txt">${esc(c.a)}</span>
        ${c.t !== undefined && c.t !== null
          ? `<button class="ts-btn" data-t="${+c.t}">${fmt(+c.t)}</button>` : ''}
      </div>
    </div>`).join('');

  box.querySelectorAll('.ts-btn').forEach(b => {
    b.onclick = () => seek(+b.dataset.t + 0.01, true);
  });
}

/* ---------------- 导出 Anki CSV ---------------- */
function csvCell(s) {
  return '"' + String(s ?? '').replace(/\r?\n/g, ' / ').replace(/"/g, '""') + '"';
}

el.btnCsv.onclick = () => {
  const rows = [];
  S.data.episodes.forEach((e, i) => {
    const id = epId(e, i);
    for (const c of (e.ai?.questions || [])) {
      const where = `〔第${id}集 ${c.t !== undefined ? fmt(+c.t) : ''}〕`;
      rows.push([csvCell(c.q), csvCell(`${c.a}  ${where}`)].join(','));
    }
  });
  if (!rows.length) { alert('还没有卡片，先跑 build.py --summarize'); return; }

  const blob = new Blob([rows.join('\r\n')], { type: 'text/csv;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `卡片_${S.data.course || 'course'}.csv`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
};

/* ---------------- 笔记 ---------------- */
el.noteArea.oninput = () => {
  const e = cur(); if (!e) return;
  LS.set('cp.note.' + epId(e, S.ep), el.noteArea.value);
};

el.btnNoteDownload.onclick = () => {
  const e = cur(); if (!e) return;
  const id = epId(e, S.ep);
  const md = `# ${e.title || '第' + id + '集'}\n\n`
    + `- 课程：${S.data.course || ''}\n- 集数：${id}\n`
    + `- 状态：${ST_NAME[+LS.get('cp.status.' + id, 0)] || '初学'}\n\n`
    + (e.ai?.oneLine ? `## 一句话总结\n\n${e.ai.oneLine}\n\n` : '')
    + `## 我的笔记\n\n${el.noteArea.value || ''}\n`;

  const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `${id}_${(e.title || '笔记').replace(/[\\/:*?"<>|]/g, '_')}.md`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
};

if (el.btnRestore) el.btnRestore.onclick = reGrantFolder;

// 调试用：在控制台能手动调
window.__CP__ = { ingestFiles, LOCAL, matchEpisode, probeDuration, scanDir, get S() { return S; } };

/* ---------------- 启动 ---------------- */
loadData()
  .then(() => restoreFolderFS())     // 上次选过的文件夹自动接上
  .catch(err => {
    el.courseName.textContent = '加载失败';
    el.courseSub.textContent = String(err.message || err);
    console.error(err);
  });

})();
