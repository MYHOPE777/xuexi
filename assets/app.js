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
  btnReload: $('#btnReload'),
  subsSearch:$('#subsSearch'),
  follow:    $('#follow'),
  subsList:  $('#subsList'),
  btnFold:   $('#btnFold'),
  btnStudyLog: $('#btnStudyLog'),
  tabSum:    $('#tab-sum'),
  tabCards:  $('#tab-cards'),
  tabMats:   $('#tab-mats'),
  tabMatsBtn: $('#tabMatsBtn'),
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
  btnLockOut:    $('#btnLockOut'),
  foldTip:       $('#foldTip'),
  btnRestore2:   $('#btnRestore2'),
  nvRestore:     $('#nvRestore'),
  nvDirName:     $('#nvDirName'),
  nvTitle:       $('#nvTitle'),
  nvHint:        $('#nvHint'),
};

/* 课程命名空间
   多门课共用一个域名，如果 localStorage / IndexedDB 的键都一样，
   换课就会串：微客的「04」和扫地僧的「04」共用一个键，
   文件夹句柄也共用 —— 结果在扫地僧里放出了微客的视频。
   所以所有「跟某门课绑定」的键前面都要加课程标识。 */
let NS = 'cp.';
let CKEY = '';

function courseKey() {
  const d = S.data || {};
  const raw = String(d.courseId || d.course || '').trim();
  // 只留安全字符，避免中文/标点把键搞乱
  return raw ? raw.replace(/[^\w\u4e00-\u9fa5-]/g, '').slice(0, 32) : '';
}

function initNS() {
  CKEY = courseKey();
  NS = CKEY ? 'cp.' + CKEY + '.' : 'cp.';
}

/** 跟课程绑定的键（进度、笔记、文件映射、折叠、视角） */
const K = (k) => NS + k;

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
  PAGE_T.dataMs = Date.now() - PAGE_T.start;      // 数据到手（含解密）

  S.data = raw;
  S.demo = demo;
  initNS();          // 后面的键都要带课程标识

  el.courseName.textContent = raw.course || '课程库';
  updateCourseSub();

  document.body.classList.toggle('has-banner', demo);
  if (demo) {
    el.banner.hidden = false;
    el.banner.textContent = '这是演示数据 —— 把视频放进 课程/ 目录后运行 python build.py';
  }

  renderSidebar();
  const last = +LS.get(K('last'), 0);
  select(Math.min(Math.max(0, last), raw.episodes.length - 1));

  PAGE_T.firstEpMs = Date.now() - PAGE_T.start;   // 首屏第一集就绪
  try { reportPageTiming(); } catch (e) {}
}

function updateCourseSub() {
  const n = S.data.episodes.length;
  const done = S.data.episodes.filter((e, i) => +LS.get(K('status.' + epId(e, i)), 0) === 2).length;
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
      const st = +LS.get(K('status.' + id), 0);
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
  // 每次重新判，别把上一个文件的残留带过来
  S._looseNum = -1;
  S._contradicted = false;

  // ══════════ ⓪ 上次手动指定过的文件名，直接认 ══════════
  const raw = (file.name || '').trim();
  for (let i = 0; i < eps.length; i++) {
    const saved = LS.get(K('raw.' + epId(eps[i], i)), '');
    if (saved && saved === raw) return i;
  }

  // ══════════ ① 文件名以「NN 标题」开头 ══════════
  //
  // 两门课都是 retitle.py 改出来的「NN 标题.mp4」，集号会撞。
  // 微客的第 04 集和扫地僧的第 04 集集号一模一样，
  // 光看数字就会把 A 课的视频塞进 B 课 —— 真的串过。
  //
  // 所以这里先按集号找到候选，再拿标题比对：
  //   标题对得上  → 就是它
  //   标题对不上  → 判为「这不是这门课的视频」，后面所有模糊规则都不许翻案
  const clean = name.replace(/[（(]\s*\d+\s*[)）]/g, '');
  const m = clean.match(/^\s*0*(\d{1,3})\s*[\s\u3000.·\-_、]+([\s\S]+)$/);
  if (m) {
    const num = parseInt(m[1], 10);
    // 去掉扩展名。注意「03.mp4」这种，正则吃进去的 rest 就是 "mp4"，
    // 不带点，所以扩展名要连点一起可选地去掉。
    let rest = m[2].trim()
      .replace(/[.．]?(mp4|mov|m4v|mkv|avi|flv|ts|wmv|webm)$/i, '')
      .trim();
    // 剩下的如果还是很像个扩展名（纯字母数字、很短），当作没标题
    if (/^[a-z0-9]{1,5}$/i.test(rest)) rest = '';
    const idx = eps.findIndex((e, i) => parseInt(epId(e, i), 10) === num);
    if (idx >= 0) {
      const title = String(eps[idx].title || '');
      // rest 是空或者只剩下扩展名 → 没有标题可对，交给后面的规则
      const hasTitle = rest.replace(/[^\w\u4e00-\u9fa5]/g, '').length >= 2;
      if (!hasTitle) {
        S._looseNum = idx;
      } else {
        const sim = titleSim(rest, title);
        if (sim >= 0.34) return idx;          // 对得上，认
        S._contradicted = true;               // 集号对但标题差太远 → 判为别的课
      }
    }
  }

  // ══════════ ② 时长匹配 ══════════
  // data.json 里的时长是 ffprobe 精确值，浏览器读到的差一般在 1 秒内。
  // 同一门课不会有同样长的两集。但别的课可能有，所以若前一步已经
  // 判定「标题对不上」，就不给时长翻案的机会。
  if (!S._contradicted && dur > 0) {
    let best = -1, bestDiff = 1e9;
    eps.forEach((e, i) => {
      if (!e.duration) return;
      const d = Math.abs(e.duration - dur);
      if (d < bestDiff) { bestDiff = d; best = i; }
    });
    if (best >= 0 && bestDiff <= 3) return best;
  }

  // ══════════ ③ 文件名里带着完整标题 ══════════
  if (!S._contradicted) {
    for (let i = 0; i < eps.length; i++) {
      const t = String(eps[i].title || '')
        .replace(/^第\s*\d+\s*集\s*[·\-]?\s*/, '').trim().toLowerCase();
      if (t.length >= 2 && name.includes(t)) return i;
    }
  }

  // ══════════ ④ 模糊比对 ══════════
  // 有的文件叫「框架憋单 2(1).mov」或「框架憋单2-高清版.mov」，
  // 上面几条都过不了，但明显是同一集。
  if (!S._contradicted) {
    const bag = bigrams(name);
    if (bag.size) {
      let best = -1, bestScore = 0;
      eps.forEach((e, i) => {
        const t = String(e.title || '').replace(/^第\s*\d+\s*集\s*[·\-]?\s*/, '');
        const b = bigrams(t);
        if (!b.size) return;
        let same = 0;
        for (const g of bag) if (b.has(g)) same++;
        const score = same / Math.min(bag.size, b.size);
        if (score > bestScore) { bestScore = score; best = i; }
      });
      // 门槛从 0.5 提到 0.62：两门课讲的都是千川投放，
      // 术语高度重合，0.5 太松会把别的课判成同一集。
      if (best >= 0 && bestScore >= 0.62) return best;
    }
  }

  // ══════════ ⑤ 兜底：只有集号没有标题的文件 ══════════
  if (S._looseNum >= 0 && !S._contradicted) return S._looseNum;

  return -1;
}

/** 两个标题有多像：两字一组的重合率，取较短那边的比例 */
function titleSim(a, b) {
  const x = bigrams(a), y = bigrams(b);
  if (!x.size || !y.size) return 0;
  let same = 0;
  for (const g of x) if (y.has(g)) same++;
  return same / Math.min(x.size, y.size);
}

// 去掉后缀和标点，切成两字一组，用来算「像不像」
function bigrams(s) {
  const t = String(s || '').toLowerCase()
    .replace(/\.(mov|mp4|m4v|mkv|avi|flv|ts|wmv|webm|m2ts|mpg|mpeg)$/i, '')
    .replace(/[\s\-_.·、,，。()（）\[\]【】+]/g, '');
  const out = new Set();
  for (let i = 0; i < t.length - 1; i++) out.add(t.slice(i, i + 2));
  if (t.length === 1) out.add(t);
  return out;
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

/* 一次处理一批文件：逐个认出是第几集，存进 LOCAL
   opts.fast=true（自动接上上次的文件夹时用）：探时长少等一点，快点进正题 */
async function ingestFiles(fileList, silent, opts) {
  const fast = !!(opts && opts.fast);
  const files = [...fileList].filter(isVideo);
  if (!files.length) {
    if (!silent) showToast('这个文件夹里没找到视频文件');
    return;
  }

  if (!silent) {
    showToast(files.length > 1 ? `正在识别 ${files.length} 个视频…` : '正在识别…');
  }

  let matched = 0;
  let unplayable = null;
  const unmatched = [];
  const unmatchedFiles = [];
  const riskyExt = new Set();
  const probeMs = fast ? 1200 : (files.length > 5 ? 3000 : 8000);

  for (let k = 0; k < files.length; k++) {
    const f = files[k];
    if (!silent && files.length > 1) {
      showToast(`正在识别 ${k + 1}/${files.length}  ${f.name.slice(0, 20)}`);
    }

    const url = URL.createObjectURL(f);

    // 浏览器自己都说播不了的格式（比如安卓/Windows 上的 HEVC 的 mov），
    // 就别浪费 3~8 秒等它超时了 —— 直接按「时长未知」去匹配。
    const ex0 = extOf(f.name);
    const mime = f.type || ('video/' + ex0);
    const canPlay = !!el.video.canPlayType(mime)
      || !!el.video.canPlayType('video/' + ex0);

    let dur = 0;
    if (canPlay) {
      dur = await probeDuration(url, probeMs);
    } else if (unplayable === null) {
      unplayable = ex0.toUpperCase();
    }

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
      unmatched.push(f.name);
      unmatchedFiles.push({ file: f, url, dur });
    }
  }

  // ── 有没认出来的，让用户指一下是第几集 ──
  if (unmatchedFiles.length && !silent) {
    const picked = await askAssign(unmatchedFiles);
    const keep = [];
    unmatchedFiles.forEach((it, k) => {
      const epIdx = picked.get(k);
      if (epIdx === undefined || epIdx < 0) { keep.push(it); return; }
      dropLocalFor(epIdx);
      LOCAL.set(epIdx, {
        url: it.url, name: it.file.name, dur: it.dur,
        rel: it.file.webkitRelativePath || '',
      });
      // 记住「这个文件名 = 这一集」，下次导入同一个名字直接认
      LS.set(K('raw.' + epId(S.data.episodes[epIdx], epIdx)),
             it.file.name.trim());
      matched++;
      const pos = unmatched.indexOf(it.file.name);
      if (pos >= 0) unmatched.splice(pos, 1);
    });
    keep.forEach(it => { try { URL.revokeObjectURL(it.url); } catch {} });
  } else if (unmatchedFiles.length) {
    unmatchedFiles.forEach(it => { try { URL.revokeObjectURL(it.url); } catch {} });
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
  if (unplayable) {
    msg += `\n浏览器打不开 ${unplayable}（HEVC 编码），读不到时长，只能靠文件名认`;
  }
  if (!silent) showToast(msg);
  else if (matched) console.log('[课程] 自动恢复本地视频：', matched, '集');
}

/* ---------------- 没认出来？让用户指一下 ---------------- */
const ASSIGN_CSS = `
#cpAssign{position:fixed;inset:0;z-index:99998;display:flex;align-items:center;
  justify-content:center;background:rgba(4,7,12,.78);padding:20px}
#cpAssign[hidden]{display:none!important}
#cpAssign .ca-card{width:min(94vw,560px);max-height:88vh;display:flex;flex-direction:column;
  background:#151b26;border:1px solid #253044;border-radius:14px;
  box-shadow:0 24px 64px rgba(0,0,0,.6);color:#e6edf3;
  font-family:system-ui,-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
#cpAssign .ca-head{padding:18px 20px 10px}
#cpAssign .ca-title{font-size:16px;font-weight:600;margin-bottom:6px}
#cpAssign .ca-sub{font-size:12.5px;color:#8b98ab;line-height:1.6}
#cpAssign .ca-list{overflow:auto;padding:6px 20px;flex:1;min-height:0}
#cpAssign .ca-row{display:flex;gap:10px;align-items:center;padding:8px 0;
  border-bottom:1px solid #1e2634}
#cpAssign .ca-name{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;
  white-space:nowrap;font:12px ui-monospace,monospace;color:#c7d2de}
#cpAssign select{flex:none;width:132px;padding:6px 8px;font-size:12.5px;
  background:#0e1420;color:#e6edf3;border:1px solid #2a3547;border-radius:7px}
#cpAssign .ca-btns{display:flex;gap:10px;justify-content:flex-end;padding:14px 20px 18px}
#cpAssign button{padding:9px 18px;font-size:13.5px;font-weight:600;border:0;
  border-radius:8px;cursor:pointer}
#cpAssign .ca-ok{background:#444CFF;color:#fff}
#cpAssign .ca-ok:hover{background:#5760ff}
#cpAssign .ca-cancel{background:#222c3c;color:#c7d2de}
`;

/* 返回 Map<未匹配列表下标, 集下标>；用户取消就返回空 Map */
function askAssign(list) {
  return new Promise(resolve => {
    if (!document.getElementById('cpAssignCss')) {
      const st = document.createElement('style');
      st.id = 'cpAssignCss';
      st.textContent = ASSIGN_CSS;
      document.head.appendChild(st);
    }
    const eps = S.data.episodes;
    const box = document.createElement('div');
    box.id = 'cpAssign';
    box.innerHTML =
      '<div class="ca-card">' +
      '  <div class="ca-head">' +
      `    <div class="ca-title">有 ${list.length} 个视频没认出来</div>` +
      '    <div class="ca-sub">告诉它每个是第几集，定好一次以后就记住了。' +
      '不确定的留「跳过」。<br>' +
      '（浏览器打不开 HEVC 编码的 mov，读不到时长，只能靠名字认）</div>' +
      '  </div>' +
      '  <div class="ca-list"></div>' +
      '  <div class="ca-btns">' +
      '    <button class="ca-cancel">跳过</button>' +
      '    <button class="ca-ok">确定</button>' +
      '  </div>' +
      '</div>';
    const ul = box.querySelector('.ca-list');
    const selects = [];
    list.forEach((it, k) => {
      const row = document.createElement('div');
      row.className = 'ca-row';
      const opts = eps.map((e, i) =>
        `<option value="${i}">第 ${esc(epId(e, i))} 集 ${esc(shortTitle(e))}</option>`
      ).join('');
      row.innerHTML =
        `<span class="ca-name" title="${esc(it.file.name)}">${esc(it.file.name)}</span>` +
        `<select><option value="-1">跳过</option>${opts}</select>`;
      const sel = row.querySelector('select');
      // 只有一个文件、正好当前集还没视频 → 默认选它
      if (list.length === 1 && !LOCAL.has(S.ep)) sel.value = String(S.ep);
      selects.push(sel);
      ul.appendChild(row);
    });

    box.querySelector('.ca-cancel').onclick = () => { box.remove(); resolve(new Map()); };
    box.querySelector('.ca-ok').onclick = () => {
      const m = new Map();
      selects.forEach((sel, k) => {
        const v = parseInt(sel.value, 10);
        if (v >= 0) m.set(k, v);
      });
      box.remove();
      resolve(m);
    };
    document.body.appendChild(box);
  });
}

function shortTitle(e) {
  return String(e.title || '')
    .replace(/^第\s*\d+\s*集\s*[·\-]?\s*/, '')
    .slice(0, 12);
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

// 上次选的文件夹句柄。启动时先读出来放这儿 ——
// 「重新授权」必须在用户点下去的那一下立刻调用 requestPermission，
// 中间夹一个 await（读数据库）浏览器会认为不是用户操作，直接拒。
let dirHandleCache = null;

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

/* 记住文件夹名字，好写在按钮上（读名字本身不用授权） */
function dirName() {
  return (dirHandleCache && dirHandleCache.name) || LS.get(K('dirname'), '');
}

/* 没视频那一块的文字：有没有「上次那个文件夹」，说法不一样。
   两处都会调用它（面板初次显示 / 句柄读出来之后），保持一致，别自相矛盾。 */
function refreshNvLocalText() {
  if (!S.data || S.data.videoMode !== 'local') return;
  if (S.localTried) return;                       // 选过文件但播不了，那是格式问题
  if (!el.noVideo || el.noVideo.hidden) return;   // 面板没显示就别动
  const p = el.nvTitle || el.noVideo.querySelector('p');
  const hint = el.nvHint || el.noVideo.querySelector('.nv-hint');
  if (!p) return;
  if (dirHandleCache) {
    p.textContent = '接着用上次那个文件夹就行';
    if (hint) hint.innerHTML = '点下面<b>蓝色按钮</b>，不用再翻文件夹';
  } else {
    p.textContent = '选择这一集的视频';
    if (hint) hint.innerHTML = '视频自己下载到本机，点下面按钮选进来，字幕会自动对上';
  }
}

/* 把「继续用上次的文件夹」同步到界面两处：
   中间那块（没视频时显示的面板）+ 左边抽屉底部 */
function updateRestoreUI() {
  const nm = dirName();
  const has = !!dirHandleCache;
  if (el.nvRestore) el.nvRestore.hidden = !has;
  if (el.nvDirName) el.nvDirName.textContent = nm || '上次那个文件夹';
  if (el.btnRestore) {
    el.btnRestore.hidden = !has;
    el.btnRestore.textContent = nm ? '📂 继续用「' + nm + '」' : '📂 继续用上次的文件夹';
  }
  refreshNvLocalText();
}

/* 启动时把句柄读进内存，但不问权限 —— 问权限必须等用户点 */
async function preloadDirHandle() {
  if (!FS_OK) return;
  try {
    const h = await idbGet('dir:' + CKEY);
    if (h && typeof h.queryPermission === 'function') {
      dirHandleCache = h;
      if (h.name) LS.set(K('dirname'), h.name);
    }
  } catch {}
  updateRestoreUI();
}

/* 扫一遍句柄对应的文件夹，把视频认到各集上 */
async function ingestFromHandle(dir, silent) {
  const files = await scanDir(dir);
  if (!files.length) {
    if (!silent) showToast('这个文件夹里没找到视频');
    return false;
  }
  await ingestFiles(files, silent, { fast: true });
  return true;
}

/* 每门课一个选择器编号：Chrome 会记住各编号上次待的目录，
   这样 微客 的对话框下次直接开在 微客 的文件夹，不会开到别的课去。
   编号只能是 [A-Za-z0-9_-]，中文要换成数字。 */
function pickerId() {
  let h = 0;
  for (const ch of String(CKEY || 'x')) {
    h = (h * 31 + (ch.codePointAt(0) || 0)) % 1000003;
  }
  return 'course-videos-' + h.toString(36);
}

async function pickFolderFS() {
  try {
    const dir = await window.showDirectoryPicker({ mode: 'read', id: pickerId() });
    dirHandleCache = dir;
    await idbSet('dir:' + CKEY, dir);
    if (dir.name) LS.set(K('dirname'), dir.name);
    updateRestoreUI();
    await ingestFromHandle(dir, false);
  } catch (e) {
    if (e && e.name !== 'AbortError') showToast('选文件夹失败：' + (e.message || e));
  }
}

/* 刷新页面后自动接上（浏览器有时候还留着授权，这时候完全无感） */
async function restoreFolderFS() {
  if (!FS_OK) return false;
  await preloadDirHandle();
  if (!dirHandleCache) return false;
  let perm = 'prompt';
  try { perm = await dirHandleCache.queryPermission({ mode: 'read' }); } catch { return false; }
  if (perm !== 'granted') { updateRestoreUI(); return false; }   // 等用户点一下那个按钮
  return ingestFromHandle(dirHandleCache, true);
}

/* 用户点「继续用这个文件夹」→ 浏览器弹一句「允许查看文件吗」，点允许就接上了。
   注意：requestPermission 必须在这下点击里立刻调，前面不能有 await，
   所以句柄是启动时就读好的（dirHandleCache）。 */
async function reGrantFolder() {
  if (!FS_OK) return;
  try {
    let dir = dirHandleCache;
    if (!dir) dir = await idbGet('dir:' + CKEY);     // 罕见：启动时还没读出来
    if (!dir) { showToast('没记住上次的文件夹，麻烦再选一次'); return; }
    const perm = await dir.requestPermission({ mode: 'read' });
    if (perm !== 'granted') {
      showToast('浏览器没给出权限 —— 再点一次那个蓝色按钮试试');
      return;
    }
    dirHandleCache = dir;
    if (dir.name) LS.set(K('dirname'), dir.name);
    updateRestoreUI();
    const ok = await ingestFromHandle(dir, true);
    if (ok) showToast(`✓ 接上了「${dir.name}」，这次不用再选`);
  } catch (e) {
    showToast('恢复失败：' + (e.message || e));
  }
}

/* ---------------- 媒体签名 ----------------
   桶里 media/ 下的视频音频设成了「私有读」：直接拼地址会被 403 挡住。
   这里向云函数要一份带签名的地址（有效期 6 小时），存在内存里重复用。
   没配云函数、或者签名失败 → 退回原地址（会 403，但页面不会崩）。 */
// 注入的网址在页面最末尾，app.js 先执行 —— 不能在这里取值，用的时候现读。
// 只认 http(s) 开头：万一注入的是别的垃圾（曾经误写成一段 JSON），
// 就当没配，别让签名请求打到奇怪的地址上。
const signBase = () => {
  const v = window.__STUDY_LOG_URL__ || '';
  return /^https?:\/\//i.test(v) ? v : '';
};
const SIGN_CACHE = new Map();      // key → {url, exp}

/** 从 https://域名/media/weike/01%20xx.mp4 里取出 media/weike/01 xx.mp4 */
function mediaKey(u) {
  try {
    const x = new URL(u, location.href);
    if (!x.pathname.includes('/media/')) return '';
    return decodeURIComponent(x.pathname.replace(/^\/+/, ''));
  } catch { return ''; }
}

async function signKeys(keys) {
  const base = signBase();
  if (!base || !keys.length) return;
  const r = await fetch(base, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action: 'sign', keys }),
  });
  const j = await r.json();
  if (!j || !j.ok) throw new Error((j && j.error) || '签名失败');
  for (const [k, u] of Object.entries(j.urls || {})) {
    SIGN_CACHE.set(k, { url: u, exp: j.exp || 0 });
  }
}

/** 原始地址 → 带签名的地址。不需要签名的（网盘、课件图）原样返回 */
async function mediaUrl(raw) {
  if (!raw) return raw;
  const k = mediaKey(raw);
  if (!k) return raw;
  const now = Date.now() / 1000;
  const hit = SIGN_CACHE.get(k);
  if (hit && (!hit.exp || hit.exp - now > 600)) return hit.url;   // 提前 10 分钟换新的
  try {
    await signKeys([k]);
    const h2 = SIGN_CACHE.get(k);
    return h2 ? h2.url : raw;
  } catch (e) {
    console.warn('[签名]', e && e.message ? e.message : e);
    return raw;
  }
}

/* ---------------- 只给播放，不给"另存为" ----------------
   说清楚：网页没法真的禁止下载（录屏挡不住）。
   但下面这些能挡住最常见的几种：右键另存、拖拽出去、
   Chrome 播放器菜单里的下载、图片长按存图。
   真正的"流式不可存"要靠 HLS 切片，那是下一步。 */
(function hardenVideo() {
  const v = el.video;
  if (!v) return;
  v.setAttribute('controlsList', 'nodownload noremoteplayback');
  v.setAttribute('disablePictureInPicture', '');
  v.draggable = false;
  v.addEventListener('contextmenu', e => e.preventDefault());
  v.addEventListener('dragstart', e => e.preventDefault());
  // 手机上长按视频弹系统菜单
  document.addEventListener('contextmenu', e => {
    if (e.target && (e.target.id === 'video' || e.target.tagName === 'VIDEO')) {
      e.preventDefault();
    }
  });
})();

/* ---------------- 页面级计时 ----------------
   切一门课要等几十秒，问题可能出在"取课程数据"这一步（几 MB），
   而不是切集。这里把整条链路都记下来，超过 4 秒就上报。 */
const PAGE_T = { start: Date.now() };

function reportPageTiming() {
  const first = PAGE_T.firstEpMs || 0;
  if (first < 4000) return;
  let nav = null, res = null;
  try {
    nav = (performance.getEntriesByType('navigation') || [])[0] || null;
    res = (performance.getEntriesByType('resource') || [])
      .filter(e => /data\.(enc|json)/.test(e.name))[0] || null;
  } catch (e) {}
  sendDiag('page-timing', {
    firstEpMs: first,
    dataMs: PAGE_T.dataMs || -1,
    dataKB: res ? Math.round((res.decodedBodySize || 0) / 1024) : -1,
    dataTransferKB: res ? Math.round((res.transferSize || 0) / 1024) : -1,  // 0 = 命中缓存
    dataDur: res ? Math.round(res.duration) : -1,
    ttfbMs: nav ? Math.round(nav.responseStart) : -1,
    htmlMs: nav ? Math.round(nav.responseEnd) : -1,
    dclMs: nav ? Math.round(nav.domContentLoadedEventEnd) : -1,
    nav: (navigator.connection && navigator.connection.effectiveType) || '',
    viewport: window.innerWidth + 'x' + window.innerHeight,
  });
}

/* ---------------- 起播耗时上报 ----------------
   "切一集要等几十秒才出画面"这种问题，光看代码猜不出来。
   这里记下每一段的耗时，超过 4 秒就自动传一份，直接看是哪一段慢。 */
function sendDiag(state, extra) {
  const base = signBase();
  if (!base) return;
  let sid = '';
  try {
    sid = localStorage.getItem('cp.sid') || '';
    if (!sid) {
      sid = 'd' + Math.random().toString(36).slice(2, 10);
      localStorage.setItem('cp.sid', sid);
    }
  } catch (e) {}
  const body = Object.assign({
    action: 'diag', state: state, sid: sid || 'd000',
    course: S.data ? S.data.course : '', ep: S.ep,
    ua: navigator.userAgent,
    build: window.__BUILD__ || '',
  }, extra || {});
  fetch(base, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }).catch(() => {});
}

function reportStartTiming() {
  const t = S.t || {};
  if (!t.t0) return;
  const now = Date.now();
  const total = now - t.t0;
  if (total < 4000) return;                 // 不慢就别打扰
  sendDiag('start-timing', {
    totalMs: total,
    signMs: t.t1 ? t.t1 - t.t0 : -1,        // 清单签名
    playlistMs: t.t2 && t.t1 ? t.t2 - t.t1 : -1,   // 取清单
    rewriteMs: t.t3 && t.t2 ? t.t3 - t.t2 : -1,    // 改清单
    manifestMs: t.t4 && t.t3 ? t.t4 - t.t3 : -1,   // 解析清单
    fragMs: t.t5 && t.t4 ? t.t5 - t.t4 : -1,       // 第一片到手
    playMs: t.t5 ? now - t.t5 : -1,                // 到出声
    isHls: !!S.hlsSrc,
    lazy: !!t.canLazy,
    ios: IS_IOS,
    segs: t.segs || 0,
    net: (navigator.connection && navigator.connection.effectiveType) || '',
    viewport: (window.innerWidth + 'x' + window.innerHeight),
  });
}

async function loadVideo(e) {
  S.t = { t0: Date.now() };   // 计时起点：分段的耗时都记在 S.t 里
  S.retriedSignAll = false;
  releaseLocal();             // 换集就清掉指针
  S.srcQueue = [];
  S.localTried = false;       // 换集重置格式提示
  S.localExt = '';
  S.audioMode = false;
  S.resigned = false;         // 换集重置「已换过一次签名」

  // 服务器上有音频（纯音频课）→ 直接放，不用选文件。
  // 手机上也能听，不用先把几百 MB 下载下来。
  if (e && e.audio) {
    S.audioMode = true;
    destroyHls();
    S.hlsSrc = '';                       // HLS 撤了，直接播 m4a
    S.srcQueue = [await mediaUrl(e.audio)];
    S.hadSource = true;
    document.getElementById('app').classList.add('audio-mode');
    const face = document.getElementById('audioFace');
    const ft = document.getElementById('audioFaceTitle');
    if (ft) ft.textContent = e.title || '';
    if (face) face.hidden = false;
    el.epTitle.textContent = (e.title || '') + '  ·  音频';
    playNextSource();
    return;
  }
  document.getElementById('app').classList.remove('audio-mode');
  { const face = document.getElementById('audioFace'); if (face) face.hidden = true; }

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

  // HLS 已撤（见上面的说明）：直接走签名后的 mp4，点开就播
  if (false && e.hls) {
    try {
      const src = await hlsSource(e);
      if (src) {
        destroyHls();
        S.hlsSrc = src;
        S.srcQueue = [src];
        // 兜底：HLS 万一放不出来，队列里还有原来的 mp4 可以接上
        if (e.videoWeb) S.srcQueue.push(await mediaUrl(e.videoWeb));
        S.hadSource = true;
        playNextSource();
        return;
      }
    } catch (err) {
      console.warn('[HLS] 用不了，退回 mp4：', err && err.message ? err.message : err);
    }
  }

  if (e.videoWeb) S.srcQueue.push(await mediaUrl(e.videoWeb));
  if (e.video) S.srcQueue.push(e.video);
  S.hadSource = S.srcQueue.length > 0;
  playNextSource();
}

/* ---------------- HLS：把播放清单里的分片逐个签名 ---------------- */
let hlsInst = null;

function destroyHls() {
  if (hlsInst) {
    try { hlsInst.destroy(); } catch {}
    hlsInst = null;
  }
  S.hlsSrc = '';
}

/* ---------------- 播放策略：只走原文件 ----------------
   试过 HLS（切片）来防下载，结论是**不值得**：
     · iOS Safari 上 hls.js 起不来，白签几百个片段再报错退回 mp4，实测 49 秒
     · 安卓也要为一集多跑好几趟签名，起播明显变慢
   播放丝滑是第一优先级，所以 HLS 整条路撤掉了，直接播签名后的 mp4 / m4a。
   （防下载现在只剩：对象私有 + 6 小时签名 + Referer 白名单，不挡"边播边存"。） */
const IS_IOS = /iPad|iPhone|iPod/.test(navigator.userAgent)
  || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);

/** 把 m3u8 里的分片地址补成绝对地址（先不签名，播放时再逐片签），返回 blob 地址 */
async function hlsSource(ep) {
  // HLS 已整条撤销（见文件上方说明）。这里留个空实现，
  // 万一哪条旧路径还调用它，也不会炸。
  return '';
}

/** 旧实现（保留备查：以后真要再做"防下载"，从这里恢复） */
async function hlsSourceLegacy(ep) {
  if (!ep || !ep.hls) return '';
  const Hls = window.Hls;
  if (!Hls || !Hls.isSupported()) return '';
  const plUrl = ep.hls;
  S.t = S.t || {};
  S.t.t0 = S.t.t0 || Date.now();

  const signed = await mediaUrl(plUrl);
  if (!signed) return '';
  S.t.t1 = Date.now();                    // 清单签名好了
  const r = await fetch(signed);
  if (!r.ok) throw new Error('播放清单 ' + r.status);
  const text = await r.text();
  S.t.t2 = Date.now();                    // 清单取回来了

  const base = plUrl.slice(0, plUrl.lastIndexOf('/') + 1);
  const lines = text.split(/\r?\n/);
  const abs = (n) => (/^https?:/i.test(n) ? n : base + n);

  // 能不能"边播边签"取决于 hls.js 有没有暴露默认加载器。
  // 没有的话必须现在就把所有分片签好 —— 慢一点，但保证能播。
  const canLazy = !window.__FORCE_SIGNALL__
    && !!(Hls.DefaultConfig && Hls.DefaultConfig.loader);
  S.t.canLazy = canLazy;

  let signAll = null;
  if (!canLazy) {
    const names = [];
    for (const ln of lines) {
      const m = ln.match(/URI="([^"]+)"/);
      if (m && !/^https?:/i.test(m[1])) names.push(m[1]);
      else if (ln && !ln.startsWith('#') && !/^https?:/i.test(ln)) names.push(ln.trim());
    }
    const keys = [...new Set(names)].map(n => mediaKey(abs(n))).filter(Boolean);
    S.t.segs = keys.length;
    for (let i = 0; i < keys.length; i += 1500) {
      await signKeys(keys.slice(i, i + 1500));
    }
    signAll = (n) => {
      const k = mediaKey(abs(n));
      const hit = k ? SIGN_CACHE.get(k) : null;
      return hit ? hit.url : abs(n);
    };
  }

  const outText = lines.map(ln => {
    if (ln.startsWith('#EXT-X-MAP:')) {
      return ln.replace(/URI="([^"]+)"/, (s, n) => 'URI="' + (signAll ? signAll(n) : abs(n)) + '"');
    }
    if (ln && !ln.startsWith('#')) return (signAll ? signAll(ln.trim()) : abs(ln.trim()));
    return ln;
  }).join('\n');
  S.t.t3 = Date.now();                    // 清单改完

  return URL.createObjectURL(
    new Blob([outText], { type: 'application/vnd.apple.mpegurl' }));
}

/** 边播边签的加载器：只有真要拉的那一片才去要签名 */
function makeSignLoader() {
  const Hls = window.Hls;
  const Base = Hls && Hls.DefaultConfig && Hls.DefaultConfig.loader;
  if (!Base) return undefined;
  return class SignLoader extends Base {
    load(context, config, callbacks) {
      const raw = context.url || '';
      const k = mediaKey(raw);
      if (!k) return super.load(context, config, callbacks);
      const now = Date.now() / 1000;
      const hit = SIGN_CACHE.get(k);
      // 缓存里有：必须把地址换成带签名的再请求。
      // （这里以前直接放行，结果 hls.js 重试时会拿未签名地址 403 —— 视频就起不来）
      if (hit && hit.url && (!hit.exp || hit.exp - now > 120)) {
        context.url = hit.url;
        return super.load(context, config, callbacks);
      }
      signKeys([k]).then(() => {
        const h2 = SIGN_CACHE.get(k);
        context.url = (h2 && h2.url) ? h2.url : raw;
        super.load(context, config, callbacks);
      }).catch(() => super.load(context, config, callbacks));
    }
  };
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
      refreshNvLocalText();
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

  // HLS：不能直接把 blob 地址塞给 src（Chrome 不认），要交给 hls.js 用 MSE 播
  if (S.hlsSrc && src === S.hlsSrc && window.Hls) {
    destroyHls();
    try {
      hlsInst = new window.Hls({
        enableWorker: false,
        lowLatencyMode: false,
        loader: makeSignLoader(),        // 边播边签，别一次签几百个
      });
      hlsInst.on(window.Hls.Events.ERROR, (ev, data) => {
        if (!data || !data.fatal) return;
        console.warn('[HLS] 播放出错：', data.type, data.details);
        try { (window.__hlsErr = window.__hlsErr || []).push(data.type + '/' + data.details); } catch (e) {}
        // 自愈：如果刚才用的是"边播边签"，先退回"全部先签"重来一次
        if (S.t && S.t.canLazy && !S.retriedSignAll) {
          S.retriedSignAll = true;
          window.__FORCE_SIGNALL__ = true;
          destroyHls();
          loadVideo(cur());
          return;
        }
        destroyHls();
        playNextSource();          // 退回队列里的下一个（通常是 mp4）
      });
      const mark = (k) => { S.t = S.t || {}; if (!S.t[k]) S.t[k] = Date.now(); };
      const H = window.Hls;
      hlsInst.on(H.Events.MANIFEST_PARSED, () => mark('t4'));
      hlsInst.on(H.Events.FRAG_LOADED, () => mark('t5'));
      const onFirstPlay = () => {
        el.video.removeEventListener('playing', onFirstPlay);
        reportStartTiming();
      };
      el.video.addEventListener('playing', onFirstPlay);
      hlsInst.loadSource(src);
      hlsInst.attachMedia(el.video);
      mark('t3');
      el.video.playbackRate = +el.rate.value || 1;
      return;
    } catch (err) {
      console.warn('[HLS] 初始化失败，退回 mp4：', err && err.message ? err.message : err);
      destroyHls();
    }
  }

  el.video.src = src;
  el.video.load();
  el.video.playbackRate = +el.rate.value || 1;
}

el.video.addEventListener('error', async () => {
  const src = el.video.getAttribute('src') || '';
  if (!src) return;

  // 签名过期了？换一个新的再试一次。
  // 场景：晚上看到一半暂停，第二天接着看 —— 6 小时的签名早就失效了。
  const k = mediaKey(src);
  if (k && !S.resigned) {
    S.resigned = true;
    SIGN_CACHE.delete(k);
    const fresh = await mediaUrl(src.split('?')[0]);
    if (fresh && fresh !== src) {
      el.video.src = fresh;
      el.video.load();
      return;
    }
  }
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
  LS.set(K('last'), i);

  const id = epId(e, i);
  if (window.CpTerm) window.CpTerm.setEpisode(id);
  el.epTitle.textContent = e.title || `第 ${id} 集`;
  el.subsSearch.value = '';
  el.epFilter.value = '';
  renderSidebar();
  setStatusBadge(+LS.get(K('status.' + id), 0));

  loadVideo(e);
  syncDownloadBtn(e);

  S.cues = Array.isArray(e.cues) ? e.cues : [];
  renderSubs();
  renderSummary();
  renderCards();
  el.noteArea.value = LS.get(K('note.' + id), '');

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
  const v = (+LS.get(K('status.' + id), 0) + 1) % 3;
  LS.set(K('status.' + id), v);
  setStatusBadge(v);
  renderSidebar();
  updateCourseSub();
};

/* ---------------- 字幕 ---------------- */
/* 手机端：收起视频只听声音。选择记在本地，下次进来还是收起的。 */
function applyFold(on) {
  const app = document.getElementById('app');
  if (!app) return;
  app.classList.toggle('vid-fold', !!on);
  if (el.btnFold) el.btnFold.textContent = on ? '🎬' : '📻';
  if (el.foldTip) el.foldTip.hidden = !on;
  // 键名加了 v2：以前存下的"折叠"是一次误触，一次性作废，别让人一直看不到画面
  LS.set(K('foldv2'), on ? '1' : '0');
}

function initFold() {
  if (!el.btnFold) return;
  // 纯音频课（data.json 里 audioOnly:true）：画面没什么可看的，
  // 默认就收起来，让字幕和总结占满屏。学员自己想看再点开。
  // 给 #app 打个标记，CSS 就能按课程换提示语
  const app = document.getElementById('app');
  const isAudioCourse = !!(S.data && S.data.audioOnly);
  if (app && S.data) {
    app.dataset.audiotrack = isAudioCourse ? '1' : '0';
    // 纯音频课：没有画面可收可展，整块视频区都不要，只留一条播放条
    app.classList.toggle('audio-course', isAudioCourse);
  }
  if (isAudioCourse && el.btnFold) {
    el.btnFold.hidden = true;   // 没画面了，收起/展开没意义
    return;
  }
  const saved = LS.get(K('foldv2'), null);
  let on = saved === '1';
  if (saved === null && S.data && S.data.audioOnly) on = true;
  applyFold(on);
  el.btnFold.onclick = () => {
    const cur = !document.getElementById('app').classList.contains('vid-fold');
    applyFold(cur);
  };
  if (el.foldTip) el.foldTip.onclick = () => applyFold(false);
}


async function bootExtras() {
  initFold();

  // 倍速按课程记住：音频课程设成 1.5x 听完一集，下一集、下次进来都还是 1.5x
  const savedRate = LS.get(K('rate'), '');
  if (savedRate && [...el.rate.options].some(o => o.value === savedRate)) {
    el.rate.value = savedRate;
    el.video.playbackRate = +savedRate || 1;
  }

  if (window.CpTerm) {
    const ok = await window.CpTerm.load();
    console.log('[术语表]', ok ? `${window.CpTerm.count()} 个词` : '没加载上');
    // 加载完把当前这集重画一遍，字幕上就有标记了
    if (ok && S.data) {
      renderSubs();
      renderSummary();     // 不管当前在哪个 tab，都重画一遍备着
    }
  }
}


let WIN_BACK = 120, WIN_FWD = 260;   // 当前位置前后各渲染多少句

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

  // ── 只画「附近这一截」字幕 ──
  // 扫地僧那门一集 5746 句。全画出来的话字幕区九千多个节点，
  // 每一帧的绘制、命中测试、样式重算都在九千个节点上做 —— 越用越卡。
  // 这里只渲染当前位置前后几百句，跟着播放往前走时再滚动窗口。
  let from = 0, to = S.cues.length;
  if (!q) {
    const cur = S.cueIdx >= 0 ? S.cueIdx : 0;
    from = Math.max(0, cur - WIN_BACK);
    to = Math.min(S.cues.length, cur + WIN_FWD);
  } else {
    from = 0; to = S.cues.length;
  }

  const frag = document.createDocumentFragment();
  for (let idx = from; idx < to; idx++) {
    const c = S.cues[idx];
    const text = c.text || '';
    const hit = q && text.toLowerCase().includes(ql);
    if (q && !hit) continue;

    const li = document.createElement('li');
    li.dataset.i = idx;
    if (hit) li.classList.add('hit');
    if (idx === S.cueIdx) li.classList.add('cur');

    // 先把专业词标出来，再叠搜索高亮。
    // 术语标记只在纯文本上做，不碰已有的标签。
    let html = (window.CpTerm && window.CpTerm.markup(text)) || esc(text);
    if (hit) {
      const re = new RegExp(q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi');
      html = html.replace(re, m => `<mark>${m}</mark>`);
    }
    li.innerHTML = `<span class="ts">${fmt(c.s)}</span><span class="tx">${html}</span>`;
    li.onclick = () => {
      seek(c.s + 0.01);
      if (el.video.paused) el.video.play().catch(() => {});
    };
    frag.appendChild(li);
  }

  // 前后还有就放个提示条，点一下把窗口拉大
  if (!q && from > 0) {
    const top = document.createElement('li');
    top.className = 'win-more';
    top.textContent = `↑ 前面还有 ${from} 句，点这里往前看`;
    top.onclick = () => {
      S.cueWinBack = Math.min(S.cueWinBack + 400, 6000);
      renderSubs();
    };
    frag.insertBefore(top, frag.firstChild);
  }
  if (!q && to < S.cues.length) {
    const bot = document.createElement('li');
    bot.className = 'win-more';
    bot.textContent = `↓ 后面还有 ${S.cues.length - to} 句，点这里往后看`;
    bot.onclick = () => {
      S.cueWinFwd = Math.min(S.cueWinFwd + 400, 6000);
      renderSubs();
    };
    frag.appendChild(bot);
  }

  list.appendChild(frag);
  S.winFrom = from;
  S.winTo = to;

  if (q && !list.children.length) {
    list.innerHTML = `<div class="empty">没找到 “${esc(q)}”</div>`;
  }
  // 缓存节点引用。扫地僧那门一集 5700 句，字幕区九千多个节点，
  // 原来每次 timeupdate 都在里面 querySelector 三次 + 一次强制布局，
  // 一秒好几遍 —— 鼠标发卡就是这么来的。
  // cueNodes 的下标是「绝对句序号 - winFrom」
  S.cueNodes = q ? [] : Array.from(list.children)
    .filter(li => !li.classList.contains('win-more'));
  S.curNode = null;
  // 把每行的位置和高度量一次存起来。
  // 不这么做的话，跟随滚动每一拍都要读一次 offsetTop，
  // 读 offsetTop 会强制浏览器立刻把所有布局算完 —— 九千个节点，
  // 一秒好几遍，这才是持续发卡的根源（长任务看不出来，因为每次都不到 50ms）。
  S.cueTops = null;
  S.cueHeights = null;
  if (S.cueNodes.length && S.cues.length) {
    S.cueTops = new Array(S.cueNodes.length);
    S.cueHeights = new Array(S.cueNodes.length);
    for (let i = 0; i < S.cueNodes.length; i++) {
      S.cueTops[i] = S.cueNodes[i].offsetTop;
      S.cueHeights[i] = S.cueNodes[i].offsetHeight;
    }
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
  const local = idx - (S.winFrom || 0);
  const node = (S.cueNodes && S.cueNodes[local]) ||
    el.subsList.querySelector(`li[data-i="${idx}"]`);
  if (!node) return;
  const box = el.subsList;
  // 位置优先用缓存，实在没有才现量
  const nb = (S.cueTops && S.cueTops[local] != null)
    ? S.cueTops[local] : node.offsetTop;
  const nh = (S.cueHeights && S.cueHeights[local] != null)
    ? S.cueHeights[local] : node.offsetHeight;
  const top = box.scrollTop, h = box.clientHeight;
  if (force || nb < top + 10 || nb + nh > top + h - 10) {
    box.scrollTop = nb - h * 0.38;
  }
}

el.subsSearch.oninput = () => renderSubs();

// 窗口宽度变了，文字换行就变了，缓存的位置全作废
let _rzTimer = null;
window.addEventListener('resize', () => {
  if (_rzTimer) clearTimeout(_rzTimer);
  _rzTimer = setTimeout(() => {
    S.cueTops = null;
    S.cueHeights = null;
    renderSubs();
  }, 400);
});

function onTime() {
  if (!S.cues.length) return;
  const idx = indexAt(el.video.currentTime);
  if (idx === S.cueIdx) return;

  // 用缓存的节点，不再每次去 DOM 里翻
  if (S.curNode) S.curNode.classList.remove('cur');
  S.cueIdx = idx;
  if (idx >= 0) {
    // 走出窗口了就重画一截（留余量，别每句都重画）
    const local = idx - (S.winFrom || 0);
    if (!S.cueNodes || !S.cueNodes[local]
        || idx < (S.winFrom || 0) + 10
        || idx > (S.winTo || 0) - 40) {
      if (!el.subsSearch.value.trim()) {
        renderSubs(true);
        return;
      }
    }
    const node = S.cueNodes && S.cueNodes[local];
    if (node) {
      node.classList.add('cur');
      S.curNode = node;
      scrollToCue(idx);
    }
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
el.rate.onchange = () => {
  el.video.playbackRate = +el.rate.value || 1;
  LS.set(K('rate'), el.rate.value);        // 记在这门课名下，下次还是这个速度
};

el.btnReload.onclick = () => location.reload();
el.epFilter.oninput = renderSidebar;

document.addEventListener('keydown', ev => {
  const tag = (ev.target.tagName || '').toLowerCase();
  if (tag === 'input' || tag === 'textarea' || tag === 'select') return;

  // 大图查看器开着的时候，方向键翻图、Esc 关掉，
  // 别的快捷键（空格暂停、Alt+方向切集）先让开
  if (!$('#matView')?.hidden) {
    if (ev.key === 'ArrowLeft') { ev.preventDefault(); stepMat(-1); return; }
    if (ev.key === 'ArrowRight') { ev.preventDefault(); stepMat(1); return; }
    if (ev.key === 'Escape') { ev.preventDefault(); closeMat(); return; }
    if (ev.code === 'Space') { ev.preventDefault(); return; }
    return;
  }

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
  ['subs', 'sum', 'map', 'cards', 'mats', 'note'].forEach(k => {
    const t = $('#tab-' + k);
    if (t) t.hidden = k !== name;
  });
  // 总结每次切过去都重画 —— 术语表是异步加载的，
  // 只在 select() 时画一次的话，那时候还没加载完，词就标不上。
  if (name === 'sum') renderSummary();
  if (name === 'map') renderMap();
  if (name === 'cards') renderCards();
  if (name === 'mats') renderMats();
  else unloadMats();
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

  // 两个视角：运营看数据，主播看话术。老数据没有 views 就用顶层的。
  const views = ai.views || {};
  const POV = [
    ['operator', '运营视角', '管流量和数据'],
    ['host', '主播视角', '管节奏和话术'],
  ].filter(([k]) => views[k]);
  const wantPov = S.pov || LS.get(K('pov'), 'operator');
  let v = views[wantPov] ? wantPov : (POV[0] ? POV[0][0] : '');
  const povData = views[v] || ai;

  let h = '';
  if (POV.length > 1) {
    h += '<div class="pov-bar">' + POV.map(([k, label, hint]) =>
      `<button class="pov${k === v ? ' on' : ''}" data-pov="${k}"
               title="${esc(hint)}">${label}</button>`).join('') + '</div>';
  }
  if (povData.oneLine) {
    const _ol = (window.CpTerm && window.CpTerm.markup(povData.oneLine))
      || esc(povData.oneLine);
    h += `<div class="oneliner"><span class="lbl">一句话总结</span>${_ol}</div>`;
  }
  if ((ai.keywords || []).length) {
    h += `<div class="kw">${ai.keywords.map(k => `<span>${esc(k)}</span>`).join('')}</div>`;
  }

  if ((povData.playbook || []).length) {
    h += `<div class="sec-h">照着做</div><ol class="playbook">`;
    for (const step of povData.playbook) h += `<li>${esc(step)}</li>`;
    h += `</ol>`;
  }

  if ((povData.sections || []).length) {
    h += `<div class="sec-h">分段要点</div>`;
    for (const s of povData.sections) {
      h += `<div class="point-block">
        <div class="pt">
          ${s.t !== undefined && s.t !== null
            ? `<button class="ts-btn" data-t="${+s.t}">${fmt(+s.t)}</button>` : ''}
          <strong>${esc(s.title || '')}</strong>
        </div>
        ${(s.points || []).length
          ? `<ul>${s.points.map(p => {
              if (typeof p === 'string') return `<li>${esc(p)}</li>`;
              const ts = (+p.t > 0)
                ? `<button class="ts-btn" data-t="${+p.t}">${fmt(+p.t)}</button>`
                : '';
              const body = (window.CpTerm && window.CpTerm.markup(p.text || ''))
                || esc(p.text || '');
              return `<li>${ts}${body}</li>`;
            }).join('')}</ul>` : ''}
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

  if ((povData.pitfalls || []).length) {
    h += `<div class="sec-h">易错点</div>
      <div class="pitfall"><ul>${povData.pitfalls.map(p => `<li>${esc(p)}</li>`).join('')}</ul></div>`;
  }

  box.innerHTML = h;
  box.scrollTop = 0;
  box.querySelectorAll('.ts-btn').forEach(b => {
    b.onclick = () => seek(+b.dataset.t + 0.01, true);
  });
  box.querySelectorAll('.pov').forEach(b => {
    b.onclick = () => {
      S.pov = b.dataset.pov;
      LS.set(K('pov'), S.pov);
      renderSummary();
    };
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
  ]), 20000);   // 首次要从 CDN 拉两个包，国内冷启动常超 7 秒，给足 20 秒
  S.mapLib = {
    Transformer: lib.Transformer,
    Markmap: view.Markmap,
    // color 如果直接传数组，markmap 会把它当函数调用，报 "i is not a function"。
    // deriveOptions 负责把数组转成真正的 colorFn。
    deriveOptions: view.deriveOptions,
  };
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
    for (const p of s.points || []) {
      out += `### ${typeof p === 'string' ? p : (p.text || '')}\n`;
    }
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

  box.innerHTML = '<div class="empty" style="padding-top:40px">导图加载中…<br>' +
    '<span style="font-size:12px">第一次要联网拉导图库，稍等一下</span></div>';
  try {
    const { Transformer, Markmap, deriveOptions } = await loadMapLib();
    box.innerHTML = '';
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('style', 'width:100%;height:100%;display:block');
    box.appendChild(svg);

    const { root } = new Transformer().transform(md);
    if (S.map && S.map.destroy) S.map.destroy();
    // markmap 默认是 d3 的深色调色板（深绿/深蓝/深红），
    // 在深色背景上几乎看不见。换一组浅色，到第 2 层固定，不然太花。
    const PALETTE = ['#8ab4ff', '#5ad1a5', '#ffc45c', '#ff8b82',
                     '#c9a2ff', '#4dd8e6', '#ffd166', '#a8dadc',
                     '#f4a261', '#90be6d'];
    const derived = deriveOptions
      ? deriveOptions({ color: PALETTE, colorFreezeLevel: 2 })
      : {};
    S.map = Markmap.create(svg, {
      autoFit: true, duration: 320, spacingVertical: 12, paddingX: 12,
      ...derived,
    }, root);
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


/* ---------------- 收起时的拖动条 ---------------- */
// 视频元素被藏起来后，原生进度条就摸不到了。
// 所以在播放条里放一条自己的，只在收起时显示。
(function bindFoldSeek() {
  const sk = document.getElementById('foldSeek');
  const tm = document.getElementById('foldTime');
  if (!sk || !tm || !el.video) return;

  let dragging = false;

  el.video.addEventListener('timeupdate', () => {
    if (dragging) return;
    const d = el.video.duration || 0;
    if (!d) return;
    sk.value = Math.round(el.video.currentTime / d * 1000);
    tm.textContent = fmt(el.video.currentTime);
  });
  el.video.addEventListener('loadedmetadata', () => {
    sk.value = 0;
    tm.textContent = fmt(0);
  });

  sk.addEventListener('input', () => {
    dragging = true;
    const d = el.video.duration || 0;
    if (!d) return;
    tm.textContent = fmt(sk.value / 1000 * d);
  });
  sk.addEventListener('change', () => {
    const d = el.video.duration || 0;
    if (d) el.video.currentTime = sk.value / 1000 * d;
    dragging = false;
  });
  // 拖动时别被 timeupdate 抢回去
  sk.addEventListener('pointerdown', () => { dragging = true; });
  sk.addEventListener('pointerup', () => { dragging = false; });
})();


/* ---------------- 诊断面板：网址后面加 ?diag=1 ---------------- */
// 用来在现场看真实数字：帧率、节点数、内存、长任务。
// 单位自己心里有数：60fps = 每帧 16.7ms，超过 32ms 就是掉帧。
(function initDiag() {
  if (!/[?&]diag=1/.test(location.search)) return;

  const box = document.createElement('div');
  box.id = 'diagBox';
  box.style.cssText = [
    'position:fixed', 'left:8px', 'bottom:8px', 'z-index:9999',
    'background:rgba(8,12,20,.92)', 'color:#9fe8b0', 'border:1px solid #2b3a52',
    'border-radius:8px', 'padding:8px 10px', 'font:11px/1.7 ui-monospace,monospace',
    'white-space:pre', 'pointer-events:none', 'max-width:94vw',
  ].join(';');
  document.body.appendChild(box);

  const lt = [];
  try {
    new PerformanceObserver(l => {
      for (const e of l.getEntries()) lt.push(Math.round(e.duration));
    }).observe({ entryTypes: ['longtask'] });
  } catch {}

  // 每秒统计一次帧间隔
  let frames = 0, slow = 0, worst = 0, last = performance.now(), t0 = last;
  let fps = 0, slowPerSec = 0, worstMs = 0;

  function tick(now) {
    const d = now - last;
    last = now;
    frames++;
    if (d > 32) slow++;
    if (d > worst) worst = d;
    if (now - t0 >= 1000) {
      fps = Math.round(frames * 1000 / (now - t0));
      slowPerSec = slow;
      worstMs = Math.round(worst);
      frames = 0; slow = 0; worst = 0; t0 = now;
    }
    requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);

  function layoutSnap() {
    const de = document.documentElement;
    const app = document.getElementById('app');
    const st = document.getElementById('stage');
    const pn = document.getElementById('panel');
    const bar = document.querySelector('#stage .video-bar');
    const li = document.querySelector('#subsList li');
    const tx = li ? (li.querySelector('.tx') || li) : null;
    const r = (el) => {
      if (!el) return '-';
      const b = el.getBoundingClientRect();
      return [Math.round(b.left), Math.round(b.top),
              Math.round(b.width), Math.round(b.height)].join(',');
    };
    return {
      vw: window.innerWidth, vh: window.innerHeight,
      docW: de.scrollWidth, docH: de.scrollHeight,
      appCls: app ? app.className : '',
      cols: app ? getComputedStyle(app).gridTemplateColumns : '',
      rows: app ? getComputedStyle(app).gridTemplateRows : '',
      stage: r(st), panel: r(pn),
      barH: bar ? Math.round(bar.getBoundingClientRect().height) : -1,
      subs: tx ? (tx.scrollWidth + '/' + tx.clientWidth) : '',
    };
  }

  let reported = false;
  function report() {
    if (reported) return;
    const base = signBase();
    if (!base) return;
    reported = true;
    const snap = layoutSnap();
    let sid = '';
    try {
      sid = localStorage.getItem('cp.sid') || '';
      if (!sid) {
        sid = 'd' + Math.random().toString(36).slice(2, 10);
        localStorage.setItem('cp.sid', sid);
      }
    } catch {}
    const body = {
      action: 'diag', sid: sid || 'd000',
      course: S.data ? S.data.course : '', ep: S.ep,
      ua: navigator.userAgent, dpr: window.devicePixelRatio || 1,
      build: window.__BUILD__ || '',
      firstEpMs: PAGE_T.firstEpMs || -1,
      dataMs: PAGE_T.dataMs || -1,
      ...snap,
    };
    fetch(base, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }).catch(() => {});
  }

  setInterval(() => {
    const nodes = document.getElementsByTagName('*').length;
    const m = performance.memory;
    const heap = m ? Math.round(m.usedJSHeapSize / 1048576) : '?';
    const cues = (S.cueNodes || []).length;
    const ltLast = lt.slice(-1)[0] ?? 0;
    const L = layoutSnap();
    let dataInfo = '';
    try {
      const res = (performance.getEntriesByType('resource') || [])
        .filter(e => /data\.(enc|json)/.test(e.name))[0];
      if (res) {
        const kb = (n) => Math.round((n || 0) / 1024);
        dataInfo = `${kb(res.transferSize)}KB/${kb(res.decodedBodySize)}KB`
          + (res.transferSize === 0 ? '(缓存)' : '')
          + ` ${Math.round(res.duration)}ms`;
      }
    } catch (e) {}
    box.textContent =
      `版本   ${window.__BUILD__ || '?'}   首屏 ${PAGE_T.firstEpMs || '?'}ms\n`
      + `数据   ${dataInfo || '?'}   解密后 ${PAGE_T.dataMs || '?'}ms\n`
      + `帧率   ${fps} fps      掉帧 ${slowPerSec}/秒   最慢 ${worstMs}ms\n`
      + `节点   ${nodes.toLocaleString()}     字幕节点 ${cues.toLocaleString()}\n`
      + `JS堆   ${heap} MB       最近长任务 ${ltLast}ms\n`
      + `标签   ${S.tab || '-'}   本集 ${S.ep + 1}/${S.data ? S.data.episodes.length : 0} 集\n`
      + `视口   ${L.vw}×${L.vh}    文档 ${L.docW}×${L.docH}${L.docW > L.vw ? '  ← 横向溢出' : ''}\n`
      + `布局   ${L.appCls || '普通'}  cols ${L.cols}\n`
      + `       rows ${L.rows}\n`
      + `播放区 ${L.stage}   条高 ${L.barH}\n`
      + `字幕   ${L.subs || '-'}（宽/可见宽）\n`
      + `── 有问题把这个截图发我`;
  }, 1000);

  // 打开 5 秒后自动上传一次，省得靠截图
  setTimeout(report, 5000);
})();

/* ---------------- 课件 ---------------- */
// 资料是 build_materials.py 预先处理好的：缩略图 + 大图 + materials.json
let MATS = null;          // {groups, items}
let MAT_FLAT = [];        // 拍平成一维，方便左右翻页
let MAT_IDX = -1;

async function loadMats() {
  if (MATS !== null) return MATS;
  try {
    const r = await fetch('materials/materials.json', { cache: 'no-store' });
    if (!r.ok) throw 0;
    MATS = await r.json();
    // 完整信息在顶层 items 里（thumb/big/w/h/page），
    // groups[].items 只存了 id。这里按 group 补上分组名。
    const gname = {};
    (MATS.groups || []).forEach(g => { gname[g.id] = g.name; });
    MAT_FLAT = (MATS.items || []).map(it => ({
      ...it, gname: gname[it.group] || '',
    }));
  } catch {
    MATS = { groups: [], items: [] };
    MAT_FLAT = [];
  }
  return MATS;
}

// 一次渲染多少张。659 张全画出来会解码 240 张图 ≈ 154 MB 内存，
// 而且切到别的页签也不释放 —— 就是「鼠标发卡」的来源。
// 所以分批渲染，切走时整块清掉。
const MAT_PAGE = 96;
let MAT_SHOWN = 0;

function bindMatCells(box) {
  box.querySelectorAll('.mat-cell').forEach(b => {
    b.onclick = () => openMat(MAT_FLAT.findIndex(x => x.id === b.dataset.id));
  });
}

function matsChunk(box, d, upto) {
  // 把 MAT_FLAT 里第 MAT_SHOWN 到 upto 张按分组追加进去
  let h = '';
  const groups = (d.groups || []);
  for (const g of groups) {
    const all = MAT_FLAT.filter(x => x.group === g.id);
    const want = all.slice(0, upto).filter(it =>
      MAT_FLAT.indexOf(it) >= MAT_SHOWN);
    if (!want.length) continue;
    let grid = box.querySelector(`.mats-grid[data-g="${g.id}"]`);
    if (!grid) {
      const sec = document.createElement('div');
      sec.className = 'mats-group';
      sec.innerHTML = `<div class="mats-title">${esc(g.name)}
        <span>${all.length}</span></div>
        <div class="mats-grid" data-g="${g.id}"></div>`;
      box.appendChild(sec);
      grid = sec.querySelector('.mats-grid');
    }
    for (const it of want) {
      h += `<button class="mat-cell" data-id="${it.id}">
        <img loading="lazy" src="materials/${it.thumb}" alt="">
        ${it.page ? `<i>P${it.page}</i>` : ''}
      </button>`;
    }
    grid.insertAdjacentHTML('beforeend', h);
    h = '';
  }
  MAT_SHOWN = Math.min(upto, MAT_FLAT.length);
  bindMatCells(box);
  updateMatMore(box, d);
}

function updateMatMore(box, d) {
  let more = box.querySelector('.mats-more');
  const rest = MAT_FLAT.length - MAT_SHOWN;
  if (rest <= 0) { if (more) more.remove(); return; }
  if (!more) {
    more = document.createElement('button');
    more.className = 'mats-more';
    more.onclick = () => matsChunk(box, d, MAT_SHOWN + MAT_PAGE);
    box.appendChild(more);
  }
  more.textContent = `还有 ${rest} 张，点这里继续（已显示 ${MAT_SHOWN}/${MAT_FLAT.length}）`;
}

async function renderMats() {
  if (!el.tabMats) return;
  const box = el.tabMats;
  if (box.dataset.rendered === '1') return;   // 已经画过，别重复
  box.innerHTML = '<div class="empty">正在加载课件…</div>';
  const d = await loadMats();

  // 没有资料就把这个页签藏起来，别碍眼
  if (!MAT_FLAT.length) {
    if (el.tabMatsBtn) el.tabMatsBtn.hidden = true;
    box.innerHTML = '<div class="empty">这门课没有课件资料</div>';
    return;
  }

  box.innerHTML = `<div class="mats-head">共 ${MAT_FLAT.length} 张 ·
    <span style="color:var(--dim)">点开可放大，左右方向键翻页</span></div>`;
  MAT_SHOWN = 0;
  matsChunk(box, d, MAT_PAGE);
  box.dataset.rendered = '1';
}

/** 离开课件页签时把图清掉 —— 浏览器才会释放那些解码后的图片内存 */
function unloadMats() {
  if (!el.tabMats) return;
  if (el.tabMats.dataset.rendered !== '1') return;
  el.tabMats.innerHTML = '';
  delete el.tabMats.dataset.rendered;
  MAT_SHOWN = 0;
}

function openMat(i) {
  if (i < 0 || i >= MAT_FLAT.length) return;
  MAT_IDX = i;
  const it = MAT_FLAT[i];
  const v = $('#matView');
  $('#mvImg').src = 'materials/' + it.big;
  $('#mvInfo').textContent = `${i + 1} / ${MAT_FLAT.length} · ${it.gname}` +
    (it.page ? ` · 第 ${it.page} 页` : '');
  v.hidden = false;
  document.body.classList.add('mat-open');
}

function closeMat() {
  $('#matView').hidden = true;
  document.body.classList.remove('mat-open');
  MAT_IDX = -1;
}

function stepMat(d) {
  if (MAT_IDX < 0) return;
  let i = MAT_IDX + d;
  if (i < 0) i = MAT_FLAT.length - 1;
  if (i >= MAT_FLAT.length) i = 0;
  openMat(i);
}

(function bindMat() {
  const v = $('#matView');
  if (!v) return;
  $('#mvClose').onclick = closeMat;
  $('#mvPrev').onclick = () => stepMat(-1);
  $('#mvNext').onclick = () => stepMat(1);
  v.onclick = (ev) => { if (ev.target === v || ev.target.id === 'mvStage') closeMat(); };
})();

/* ---------------- 笔记 ---------------- */
el.noteArea.oninput = () => {
  const e = cur(); if (!e) return;
  LS.set(K('note.' + epId(e, S.ep)), el.noteArea.value);
};

el.btnNoteDownload.onclick = () => {
  const e = cur(); if (!e) return;
  const id = epId(e, S.ep);
  const md = `# ${e.title || '第' + id + '集'}\n\n`
    + `- 课程：${S.data.course || ''}\n- 集数：${id}\n`
    + `- 状态：${ST_NAME[+LS.get(K('status.' + id), 0)] || '初学'}\n\n`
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
if (el.btnRestore2) el.btnRestore2.onclick = reGrantFolder;

// 退出登录：忘掉这台设备上记住的密码（手机被别人拿去时用）
if (el.btnLockOut) el.btnLockOut.onclick = () => {
  if (window.CPLock && window.CPLock.lockOut) window.CPLock.lockOut();
  else showToast('这个部署没有密码门');
};

/* 导出学习记录：学员查过哪些术语、哪些词没收录。
   纯本地记录，点一下就下载一个 json，发给助教做统计。 */
if (el.btnStudyLog) el.btnStudyLog.onclick = () => {
  if (!window.CpTerm) return;
  const log = window.CpTerm.exportLog();
  const payload = {
    kind: 'study-log',
    version: 1,
    exportedAt: new Date().toISOString(),
    course: S.data ? S.data.course : '',
    ...log,
  };
  const blob = new Blob([JSON.stringify(payload, null, 1)],
    { type: 'application/json;charset=utf-8' });
  const a2 = document.createElement('a');
  const d = new Date();
  const stamp = `${d.getFullYear()}${String(d.getMonth()+1).padStart(2,'0')}${String(d.getDate()).padStart(2,'0')}`
    + `-${String(d.getHours()).padStart(2,'0')}${String(d.getMinutes()).padStart(2,'0')}`;
  a2.href = URL.createObjectURL(blob);
  a2.download = `学习记录-${stamp}.json`;
  a2.click();
  setTimeout(() => URL.revokeObjectURL(a2.href), 4000);
  showToast('学习记录已下载，发给助教就行');
};

// 调试用：在控制台能手动调
window.__CP__ = { ingestFiles, LOCAL, matchEpisode, probeDuration, scanDir, get S() { return S; } };

/* ---------------- 启动 ---------------- */
// 让浏览器别在空间紧张时清理我们的 IndexedDB —— 里面存着「上次选的文件夹」，
// 清掉就只能重新选了。
if (navigator.storage && navigator.storage.persist) {
  navigator.storage.persist().catch(() => {});
}

loadData()
  .then(() => restoreFolderFS())     // 上次选过的文件夹自动接上
  .then(() => bootExtras())          // 术语表 + 手机折叠
  .catch(err => {
    el.courseName.textContent = '加载失败';
    el.courseSub.textContent = String(err.message || err);
    console.error(err);
  });

})();
