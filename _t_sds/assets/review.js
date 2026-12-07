/* ═══════════════════════════════════════════════════
   课程复盘分析 —— 数据装配
   ═══════════════════════════════════════════════════ */
(() => {
'use strict';

const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];

let DATA = null;
let EP = null;
let EPI = 0;
let cues = [];
let curIdx = -1;

const fmt = t => {
  t = Math.max(0, Math.floor(t || 0));
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = t % 60;
  const p = n => String(n).padStart(2, '0');
  return h ? `${h}:${p(m)}:${p(s)}` : `${p(m)}:${p(s)}`;
};
const esc = s => String(s ?? '').replace(/[&<>"]/g,
  c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

/* ── 读取数据 ── */
async function boot() {
  let raw;
  // 走统一的取数入口：明文 / 加密 / 单文件内联都能处理
  if (window.CPLock) {
    try { raw = await window.CPLock.load(); } catch (e) { console.error(e); }
  }
  if (!raw) {
    if (window.__COURSE_DATA__ && window.__COURSE_DATA__.episodes) {
      raw = window.__COURSE_DATA__;
    } else {
      try {
        const r = await fetch('data.json', { cache: 'no-store' });
        if (!r.ok) throw new Error(r.status);
        raw = await r.json();
      } catch {
        const r2 = await fetch('data.demo.json', { cache: 'no-store' });
        raw = await r2.json();
      }
    }
  }
  DATA = raw;

  // 支持 ?ep=01
  const want = new URLSearchParams(location.search).get('ep');
  EPI = want ? Math.max(0, raw.episodes.findIndex(e => e.id === want)) : 0;
  if (EPI < 0) EPI = 0;

  load(EPI);
  bindUI();
}

function load(i) {
  EPI = i;
  EP = DATA.episodes[i];
  cues = EP.cues || [];
  curIdx = -1;

  const id = EP.id || String(i + 1).padStart(2, '0');
  $('#epName').textContent = EP.title || `第 ${id} 集`;
  $('#epIdx').textContent = `第 ${id} 集`;
  $('#epDur').textContent =
    EP.duration ? `${Math.floor(EP.duration / 60)} 分 ${Math.round(EP.duration % 60)} 秒` : '—';

  // 网盘下载按钮
  const dl = $('#btnDl');
  if (dl) {
    if (EP.downloadUrl) {
      dl.href = EP.downloadUrl;
      dl.hidden = false;
      dl.textContent = '⬇ 下载本集视频'
        + (EP.downloadCode ? `（提取码 ${EP.downloadCode}）` : '');
      if (EP.downloadSize) dl.title = '大小 ' + EP.downloadSize;
    } else {
      dl.hidden = true;
      dl.removeAttribute('href');
    }
  }

  // 视频
  const v = $('#video'), empty = $('#videoEmpty');
  const src = EP.videoWeb || EP.video;
  if (src) {
    empty.hidden = true;
    v.style.display = '';
    v.src = src;
  } else {
    v.removeAttribute('src');
    v.style.display = 'none';
    empty.hidden = false;
  }

  renderTranscript();
  renderScript();
  renderRaw();
  renderMetrics();
  renderWords();
  renderSpeedChart();
  renderStruct();
  renderTics();
}

/* ── 分钟段落：按 60 秒切段 ── */
function buildParagraphs() {
  const out = [];
  let cur = null;
  for (const c of cues) {
    const m = Math.floor(c.s / 60);
    if (!cur || cur.m !== m) {
      if (cur) out.push(cur);
      cur = { m, s: c.s, e: c.e, text: [] };
    }
    cur.e = c.e;
    cur.text.push(c.text);
  }
  if (cur) out.push(cur);
  return out.map((p, i) => ({
    ...p,
    idx: i + 1,
    body: p.text.join(' '),
    speed: Math.round((p.text.join('').length) / Math.max(1, (p.e - p.s) / 60)),
  }));
}

function renderTranscript() {
  const box = $('#transcript');
  if (!cues.length) {
    box.innerHTML = `<p class="dm-empty" style="padding:40px 0">这一集还没有字幕</p>`;
    return;
  }
  const paras = buildParagraphs();
  box.innerHTML = paras.map(p => `
    <div class="para" data-i="${p.idx - 1}" data-s="${p.s}">
      <div class="pt"><b>${fmt(p.s)}</b>段落 ${p.idx}</div>
      <div class="pc">${esc(p.body)}</div>
      <div class="pm"><b>${p.speed} 字/分</b>${fmt(p.e)}</div>
    </div>`).join('');

  box.querySelectorAll('.para').forEach(el => {
    el.onclick = () => {
      const s = +el.dataset.s;
      if (v().getAttribute('src')) {
        v().currentTime = s;
        v().play().catch(() => {});
      }
      box.querySelectorAll('.para').forEach(x => x.classList.remove('cur'));
      el.classList.add('cur');
    };
  });
}

/* ── 字幕流（左列） ── */
function renderDanmu() {
  const box = $('#danmu');
  if (!cues.length) {
    box.innerHTML = `<p class="dm-empty">暂无字幕</p>`;
    return;
  }
  box.innerHTML = cues.map((c, i) =>
    `<div class="dm-line" data-i="${i}"><span class="t">${fmt(c.s)}</span>
     <span class="x">${esc(c.text)}</span></div>`).join('');
  box.querySelectorAll('.dm-line').forEach(el => {
    el.onclick = () => {
      const i = +el.dataset.i;
      if (v().getAttribute('src')) { v().currentTime = cues[i].s; v().play().catch(() => {}); }
    };
  });
}

/* ── AI 脚本拆解 ── */
function renderScript() {
  const box = $('#scriptBody');
  const ai = EP.ai;
  if (!ai || !(ai.sections || []).length) {
    box.innerHTML = `<p class="dm-empty" style="padding:40px 0;text-align:center">
      还没有脚本拆解<br><span style="font-size:11px">跑 <code>build.py --summarize</code> 生成</span></p>`;
    return;
  }
  let h = '';
  if (ai.oneLine) {
    h += `<div class="sc-card" style="background:#EEF1FF;border-color:#D9DEFB">
            <h4>一句话总结</h4>
            <div style="font-size:13px;line-height:1.8">${esc(ai.oneLine)}</div></div>`;
  }
  for (const s of ai.sections) {
    h += `<div class="sc-card">
      <h4><span class="ts" data-t="${s.t}">${fmt(s.t)}</span>${esc(s.title || '')}</h4>
      <ul>${(s.points || []).map(p =>
        `<li>${esc(typeof p === 'string' ? p : (p.text || ''))}</li>`).join('')}</ul>
    </div>`;
  }
  box.innerHTML = h;
  box.querySelectorAll('.ts').forEach(b => {
    b.onclick = () => {
      if (v().getAttribute('src')) { v().currentTime = +b.dataset.t; v().play().catch(() => {}); }
    };
  });
}

/* ── 优化原文 ── */
function renderRaw() {
  const box = $('#rawBody');
  if (!cues.length) { box.textContent = '暂无字幕'; return; }
  box.textContent = cues.map(c => c.text).join('');
}

/* ── 指标 ── */
function renderMetrics() {
  const totalChar = cues.reduce((n, c) => n + (c.text || '').length, 0);
  const dur = EP.duration || (cues.length ? cues[cues.length - 1].e : 0);
  const paras = buildParagraphs();

  $('#mWords').textContent = totalChar ? totalChar.toLocaleString() : '—';
  $('#mParas').textContent = cues.length ? paras.length : '—';
  $('#mSpeed').textContent = dur > 0 ? Math.round(totalChar / (dur / 60)) + ' 字/分' : '—';
  $('#mDur').textContent = dur > 0 ? `${Math.floor(dur / 60)} 分` : '—';

  // 口头禅检测（高频 2~4 字短语，简单统计）
  const freq = {};
  const stop = new Set(['我们', '你们', '他们', '这个', '那个', '就是', '然后', '因为', '所以',
    '但是', '可以', '什么', '没有', '一个', '这样', '现在', '知道', '不是']);
  for (const c of cues) {
    const t = (c.text || '').replace(/[^\u4e00-\u9fa5]/g, '');
    for (let n = 2; n <= 4; n++) {
      for (let i = 0; i + n <= t.length; i++) {
        const w = t.slice(i, i + n);
        if (stop.has(w)) continue;
        freq[w] = (freq[w] || 0) + 1;
      }
    }
  }
  const tics = Object.entries(freq).filter(([, n]) => n >= 8)
    .sort((a, b) => b[1] - a[1]).slice(0, 6);

  $('#mTic').textContent = tics.length
    ? `${tics[0][0]} ×${tics[0][1]}` : '—';

  // 讲解 / 举例 / 互动 占比（按句子标记粗分，够用）
  const hit = re => cues.filter(c => re.test(c.text || '')).length;
  const caseCues = hit(/比如|比如说|举个例子|打个比方|就好比|像我们|你看/);
  const interCues = hit(/对不对|是不是|对吧|你们说|懂了吗|有没有|明白吗/);
  const totalCues = Math.max(1, cues.length);
  const teachCues = Math.max(0, totalCues - caseCues - interCues);
  const pct = n => Math.round(n / totalCues * 100) + '%';

  $('#mTeach').textContent = pct(teachCues);
  $('#mCase').textContent = pct(caseCues);
  $('#mInter').textContent = pct(interCues);

  // 重点段落：字数最多的 3 段
  const top = [...paras].sort((a, b) => b.body.length - a.body.length).slice(0, 3);
  $('#mKey').textContent = top.length ? top.map(p => fmt(p.s)).join(' / ') : '—';
  $('#mReview').textContent = top.length ? `共 ${top.length} 段` : '—';
}

/* ══════════ 中文词频提取（不依赖分词库）══════════
   思路：先数 2~5 字的连读片段，再按「高频优先」把被更长词包住的碎片删掉。
   中文没有空格，这样切出来的词够用了。 */

const STOP_HEAD = new Set([...'的了是在我你他她它这那就都也很不有和与或但而且所以然后如果因为虽然可以什么怎么一个我们你们他们自己时候东西问题']);
const STOP_WORD = new Set([
  '这个', '那个', '就是', '然后', '因为', '所以', '但是', '可以', '什么', '没有',
  '一个', '这样', '那样', '现在', '知道', '不是', '还是', '应该', '可能', '觉得',
  '他们', '我们', '你们', '自己', '其实', '真的', '一定', '这些', '那些', '时候',
  '东西', '地方', '一起', '出来', '起来', '下来', '过去', '回来', '的话', '是不',
  '怎么', '那么', '这么', '多么', '为什', '样的', '样子', '一种', '一些', '好像',
]);
// 词首/词尾是这些字，基本就是切碎的碎片
const BAD_HEAD = new Set([...'的了是在就也都很不个些么着面']);
const BAD_TAIL = new Set([...'去了过来着吧呢啊呀嘛儿得地']);

function okWord(w) {
  if (STOP_WORD.has(w)) return false;
  if (/[的了]/.test(w)) return false;          // 「的人」「的时候」这类
  if (BAD_HEAD.has(w[0])) return false;
  if (BAD_TAIL.has(w[w.length - 1])) return false;
  return true;
}

function cleanText(t) {
  return String(t || '').replace(/[^\u4e00-\u9fa5A-Za-z0-9]/g, '');
}

/** 返回 [[词, 次数, 覆盖句数], …]，按次数降序 */
function extractWords(cues, maxN = 4, minCount = 4) {
  const freq = new Map();     // 词 -> 次数
  const cover = new Map();    // 词 -> 出现在多少句里

  for (const c of cues) {
    const t = cleanText(c.text);
    if (t.length < 2) continue;
    const seen = new Set();
    for (let n = 2; n <= maxN; n++) {
      for (let i = 0; i + n <= t.length; i++) {
        const w = t.slice(i, i + n);
        if (!okWord(w)) continue;
        freq.set(w, (freq.get(w) || 0) + 1);
        if (!seen.has(w)) { seen.add(w); cover.set(w, (cover.get(w) || 0) + 1); }
      }
    }
  }

  // 候选：够频繁，且出现在至少 2 句里（排除单句里反复出现的碎片）
  let items = [...freq.entries()]
    .filter(([w, n]) => n >= minCount && (cover.get(w) || 0) >= 2 && !STOP_WORD.has(w))
    .map(([w, n]) => [w, n, cover.get(w) || 0])
    .sort((a, b) => b[1] - a[1] || b[0].length - a[0].length);

  // 去掉被更长高词包住的碎片
  const kept = [];
  for (const it of items) {
    const [w, n] = it;
    let drop = false;
    for (const k of kept) {
      const kw = k[0], kn = k[1];
      if (kw.includes(w)) { drop = true; break; }          // 被更长的词包住
      if (w.includes(kw) && n <= kn * 1.2) { drop = true; break; }  // 只是它的延长版
    }
    if (!drop) kept.push(it);
    if (kept.length >= 300) break;
  }
  return kept;
}

/* 词语分类 */
const CAT = {
  term:  { name: '术语',   re: /千川|憋单|曝光|转化|流量|停留|场均|排品|话术|直播间|主播|投流|投产|ROI|点击|UV|GMV|自然流|付费|拉流|承接|人货场/i },
  tone:  { name: '口头禅', re: /^(啊|呀|吧|呢|嘛|哦|呃|嗯|对不对|是不是|对吧|然后|就是|这个|那个|其实|反正|就说|知道吧|好不好|行不行|懂了吗)$/ },
  inter: { name: '互动',   re: /你们|咱们|大家|家人们|兄弟|姐妹|有没有|听懂|明白|告诉我|评论区|扣个|打一/ },
  case:  { name: '举例',   re: /比如|例子|比方|好比|假设|举个例子|像我们|你看|前两天/ },
};

function catOf(w) {
  for (const [k, v] of Object.entries(CAT)) if (v.re.test(w)) return k;
  return 'term';
}

let WORDS = [];
let WORD_FILTER = 'all';

function renderWords() {
  WORDS = cues.length ? extractWords(cues) : [];

  // 分类统计
  const byCat = { all: WORDS.length, term: 0, tone: 0, inter: 0, case: 0 };
  for (const w of WORDS) byCat[catOf(w[0])]++;

  const chips = [{ k: 'all', n: '全部' }, ...Object.entries(CAT).map(([k, v]) => ({ k, n: v.name }))];
  $('#wChips').innerHTML = chips.map(c =>
    `<button class="wchip ${WORD_FILTER === c.k ? 'active' : ''}" data-c="${c.k}">${c.n}<b>${byCat[c.k] || 0}</b></button>`
  ).join('');
  $('#wChips').querySelectorAll('.wchip').forEach(b => {
    b.onclick = () => { WORD_FILTER = b.dataset.c; renderWords(); };
  });

  const list = WORD_FILTER === 'all' ? WORDS : WORDS.filter(w => catOf(w[0]) === WORD_FILTER);
  const top = list.slice(0, 60);
  const max = top.length ? top[0][1] : 1;

  $('#wHint').textContent = list.length
    ? `共 ${list.length} 个词，点一个跳到首次出现的位置`
    : '';

  if (!top.length) {
    $('#wList').innerHTML = `<p class="dm-empty" style="grid-column:1/-1;text-align:center;padding:24px 0">
      这一集还没有字幕，跑 build.py --transcribe 生成后就有词频了</p>`;
    return;
  }

  $('#wList').innerHTML = top.map(([w, n, c]) => `
    <div class="wrow ${catOf(w)}" data-w="${esc(w)}">
      <span class="wname" title="${esc(w)}">${esc(w)}</span>
      <span class="wbar"><i style="width:${Math.max(4, n / max * 100)}%"></i></span>
      <span class="wnum">${n}</span>
    </div>`).join('');

  $('#wList').querySelectorAll('.wrow').forEach(el => {
    el.onclick = () => {
      const w = el.dataset.w;
      const i = cues.findIndex(c => cleanText(c.text).includes(w));
      if (i < 0) return;
      if (v().getAttribute('src')) { v().currentTime = cues[i].s; v().play().catch(() => {}); }
      // 同时切到分钟段落并高亮那一行
      const tag = $$('.ptab').find(t => t.dataset.ptab === 'para');
      if (tag) tag.click();
      setTimeout(() => {
        const para = $(`#transcript .para[data-s]`);
        const target = [...$$('#transcript .para')].find(p => +p.dataset.s <= cues[i].s);
        if (target) {
          $$('#transcript .para').forEach(x => x.classList.remove('cur'));
          target.classList.add('cur');
          target.scrollIntoView({ block: 'center', behavior: 'smooth' });
        }
      }, 60);
    };
  });
}

/* ══════════ 语速曲线 ══════════ */
function renderSpeedChart() {
  const box = $('#speedChart');
  const note = $('#speedNote');
  if (!cues.length) {
    box.innerHTML = `<p class="dm-empty" style="text-align:center;padding:30px 0">没有字幕数据</p>`;
    note.textContent = '';
    return;
  }

  const W = 1000, H = 190, PAD = 10;
  const bucket = 60;                                  // 每 60 秒一个点
  const dur = Math.max(1, EP.duration || cues[cues.length - 1].e);
  const n = Math.max(2, Math.ceil(dur / bucket));
  const per = new Array(n).fill(0);

  for (const c of cues) {
    const i = Math.min(n - 1, Math.floor(c.s / bucket));
    per[i] += cleanText(c.text).length;
  }

  const maxV = Math.max(60, ...per);
  const pts = per.map((v, i) => {
    const x = PAD + (i / (n - 1)) * (W - PAD * 2);
    const y = H - PAD - (v / maxV) * (H - PAD * 2);
    return [x, y, v];
  });

  const line = pts.map(p => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ');
  const area = `${PAD},${H - PAD} ${line} ${(W - PAD).toFixed(1)},${H - PAD}`;

  box.innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
      <defs>
        <linearGradient id="spg" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="#444CFF" stop-opacity=".28"/>
          <stop offset="1" stop-color="#444CFF" stop-opacity="0"/>
        </linearGradient>
      </defs>
      <line x1="0" y1="${H - PAD}" x2="${W}" y2="${H - PAD}" stroke="#E4E7ED" stroke-width="1"
            vector-effect="non-scaling-stroke"/>
      <polygon points="${area}" fill="url(#spg)"/>
      <polyline points="${line}" fill="none" stroke="#444CFF" stroke-width="2"
                stroke-linejoin="round" vector-effect="non-scaling-stroke"/>
      ${pts.filter((_, i) => i % Math.max(1, Math.floor(n / 30)) === 0).map(p => `
        <circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="2.6" fill="#fff"
                stroke="#444CFF" stroke-width="1.6" vector-effect="non-scaling-stroke"/>`).join('')}
    </svg>`;

  const avg = Math.round(per.reduce((a, b) => a + b, 0) / n);
  const peak = Math.max(...per);
  const peakAt = per.indexOf(peak);
  note.textContent = `平均 ${avg} 字/分 · 最快 ${peak} 字/分（第 ${peakAt + 1} 分钟）· 每格 1 分钟`;
}

/* ══════════ 结构占比 ══════════ */
const STRUCT = [
  { k: 'case',  name: '举例',   color: '#8A5CFF', re: /比如|比如说|举个例子|打个比方|就好比|像我们|你看|假设|前两天/ },
  { k: 'inter', name: '互动',   color: '#22B394', re: /对不对|是不是|对吧|你们说|懂了吗|有没有|明白吗|告诉我|评论区/ },
  { k: 'trans', name: '过渡',   color: '#FF9F2E', re: /^(那么|接下来|然后|好|OK|行|那|接着|下面|首先|其次|最后)/ },
];
const STRUCT_TEACH = { k: 'teach', name: '讲解', color: '#444CFF' };

function renderStruct() {
  const bar = $('#structBar');
  const legend = $('#structLegend');
  if (!cues.length) {
    bar.innerHTML = '';
    legend.innerHTML = `<span class="dm-empty">没有字幕数据</span>`;
    return;
  }

  const cnt = { teach: 0, case: 0, inter: 0, trans: 0 };
  for (const c of cues) {
    const t = (c.text || '').trim();
    let hit = null;
    for (const s of STRUCT) { if (s.re.test(t)) { hit = s.k; break; } }
    cnt[hit || 'teach']++;
  }
  const total = cues.length;
  const all = [STRUCT_TEACH, ...STRUCT];

  bar.innerHTML = all.map(s => {
    const pct = cnt[s.k] / total * 100;
    if (pct < 0.5) return '';
    return `<div class="seg" style="flex:${pct};background:${s.color}" title="${s.name} ${pct.toFixed(1)}%">
      ${pct >= 8 ? pct.toFixed(0) + '%' : ''}</div>`;
  }).join('');

  legend.innerHTML = all.map(s => {
    const pct = cnt[s.k] / total * 100;
    return `<span class="lg">
      <i style="background:${s.color}"></i>${s.name}
      <b>${pct.toFixed(1)}%</b><span>(${cnt[s.k]} 句)</span>
    </span>`;
  }).join('');
}

/* ══════════ 口头禅 ══════════ */
function renderTics() {
  const box = $('#ticList');
  if (!cues.length) {
    box.innerHTML = `<p class="dm-empty" style="grid-column:1/-1;text-align:center;padding:24px 0">没有字幕数据</p>`;
    return;
  }

  // 只挑语气词/填充词，看老师有没有废话太多
  const FILLER = ['啊', '呀', '吧', '呢', '嘛', '哦', '呃', '嗯', '那么', '这个', '那个',
    '就是说', '然后', '其实', '反正', '对不对', '是不是', '对吧', '知道吧', '好不好',
    '行不行', '懂了吗', '你看', '明白吗', '对不对啊'];

  const rows = [];
  for (const w of FILLER) {
    let n = 0;
    for (const c of cues) {
      const t = cleanText(c.text);
      let i = t.indexOf(w);
      while (i >= 0) { n++; i = t.indexOf(w, i + 1); }
    }
    if (n > 0) rows.push([w, n]);
  }
  rows.sort((a, b) => b[1] - a[1]);

  if (!rows.length) {
    box.innerHTML = `<p class="dm-empty" style="grid-column:1/-1;text-align:center;padding:24px 0">
      很干净，没抓到明显的口头禅</p>`;
    return;
  }

  const total = rows.reduce((a, b) => a + b[1], 0);
  const dur = (EP.duration || cues[cues.length - 1].e || 1) / 60;
  const max = rows[0][1];

  box.innerHTML = rows.slice(0, 24).map(([w, n]) => `
    <div class="wrow tone" data-w="${esc(w)}">
      <span class="wname" title="${esc(w)}">${esc(w)}</span>
      <span class="wbar"><i style="width:${Math.max(4, n / max * 100)}%"></i></span>
      <span class="wnum">${n}</span>
    </div>`).join('')
    + `<p class="dm-empty" style="grid-column:1/-1;text-align:center;padding:10px 0;font-size:11px">
       合计 ${total} 处 · 平均每分钟 ${(total / dur).toFixed(1)} 处
       ${total / dur > 8 ? '（偏多，听众会觉得啰嗦）' : '（密度正常）'}
      </p>`;
}

/* ── 进度条跟视频 ── */
function v() { return $('#video'); }

function tick() {
  const vid = v();
  if (!vid.getAttribute('src') || !cues.length) return;
  const t = vid.currentTime;
  if (cues.length) {
    const total = EP.duration || cues[cues.length - 1].e || 1;
    $('#seekDot').style.left = Math.min(100, (t / total) * 100) + '%';
  }
  // 高亮左侧字幕
  let i = curIdx < 0 ? 0 : curIdx;
  while (i > 0 && cues[i].s > t) i--;
  while (i < cues.length - 1 && cues[i + 1].s <= t) i++;
  if (i !== curIdx) {
    const prev = $('#danmu .dm-line.cur');
    if (prev) prev.classList.remove('cur');
    const node = $(`#danmu .dm-line[data-i="${i}"]`);
    if (node) {
      node.classList.add('cur');
      const box = $('#danmu');
      const top = node.offsetTop - box.clientHeight * 0.4;
      if (Math.abs(box.scrollTop - top) > 40) box.scrollTop = top;
    }
    curIdx = i;
  }
}

/* ── 交互 ── */
function bindUI() {
  $$('.ptab').forEach(b => {
    b.onclick = () => {
      $$('.ptab').forEach(x => x.classList.toggle('active', x === b));
      ['para', 'script', 'raw'].forEach(k =>
        $('#pane-' + k).classList.toggle('active', k === b.dataset.ptab));
    };
  });

  // 看板分页
  $$('.btab').forEach(b => {
    b.onclick = () => {
      $$('.btab').forEach(x => x.classList.toggle('active', x === b));
      ['dash', 'words', 'speed', 'struct', 'tics'].forEach(k => {
        const p = document.getElementById('b-' + k);
        if (p) p.classList.toggle('active', k === b.dataset.btab);
      });
    };
  });

  v().addEventListener('timeupdate', tick);
  v().addEventListener('seeked', tick);

  // 支持 ?btab=words / ?tab=sum 直接打开某个分页（方便截图和分享）
  const qs = new URLSearchParams(location.search);
  const wantB = qs.get('btab');
  if (wantB) {
    const b = $(`.btab[data-btab="${wantB}"]`);
    if (b) b.click();
  }
  const wantT = qs.get('ptab');
  if (wantT) {
    const t = $$('.ptab').find(x => x.dataset.ptab === wantT);
    if (t) t.click();
  }
  addEventListener('keydown', e => {
    if (e.target.tagName === 'INPUT') return;
    if (e.key === 'ArrowLeft' && e.altKey) { load(Math.max(0, EPI - 1)); }
    if (e.key === 'ArrowRight' && e.altKey) { load(Math.min(DATA.episodes.length - 1, EPI + 1)); }
  });

  renderDanmu();
}

boot().catch(e => {
  $('#epName').textContent = '加载失败：' + e.message;
});
})();
