/* 术语表：加载 glossary.json，把正文里的专业词标出来，点一下弹解释。
 *
 * 为什么离线表而不是实时查：
 *   网页是纯静态的，把 DeepSeek 的 key 放前端等于送人。
 *   所以术语一次性生成好，前端只查表 —— 零延迟、零费用。
 *
 * 查表里没有的词怎么办：
 *   弹窗里告诉你「还没收录」，同时把这个词记进本地待补清单，
 *   下次跑 build_glossary.py 会自动带上。
 *
 * 学员点了什么会记在 localStorage，可以导出，用来分析哪些词最陌生。
 */
(function () {
  'use strict';

  const G = {
    ready: false,
    map: new Map(),      // 词(小写) → 词条
    words: [],           // 按长度倒序，长词先匹配
    regex: null,
  };

  // ══════════ 本地记录 ══════════
  const LOG_KEY = 'cp.termLog';
  const MISS_KEY = 'cp.termMissing';

  function readJSON(k, d) {
    try { return JSON.parse(localStorage.getItem(k) || 'null') ?? d; }
    catch { return d; }
  }
  function writeJSON(k, v) {
    try { localStorage.setItem(k, JSON.stringify(v)); } catch {}
  }

  /** 记一次点击：{词: {n: 次数, last: 时间, eps: [集号]}} */
  function logHit(term, epId) {
    const m = readJSON(LOG_KEY, {});
    const k = term.toLowerCase();
    const r = m[k] || { term: term, n: 0, eps: [] };
    r.n += 1;
    r.last = Date.now();
    if (epId && !r.eps.includes(epId)) r.eps.push(epId);
    m[k] = r;
    writeJSON(LOG_KEY, m);
    report(false);
  }

  function logMissing(term, epId) {
    const m = readJSON(MISS_KEY, {});
    const k = term.toLowerCase();
    const r = m[k] || { term: term, n: 0, eps: [] };
    r.n += 1;
    if (epId && !r.eps.includes(epId)) r.eps.push(epId);
    m[k] = r;
    writeJSON(MISS_KEY, m);
    report(false);
  }

  // ══════════ 自动上报 ══════════
  // 网址是打包时注入的（window.__STUDY_LOG_URL__）。
  // 没有就不上报，学员完全无感，也不会报错。
  const SID_KEY = 'cp.sid';
  let _pending = null;
  let _lastSent = 0;

  function sid() {
    let v = '';
    try { v = localStorage.getItem(SID_KEY) || ''; } catch {}
    if (!v) {
      v = 'u' + Math.random().toString(36).slice(2, 10)
        + Date.now().toString(36).slice(-4);
      try { localStorage.setItem(SID_KEY, v); } catch {}
    }
    return v;
  }

  /** 攒一下再发，别点一下发一次请求。 */
  function report(force) {
    const url = window.__STUDY_LOG_URL__;
    if (!url) return;
    const now = Date.now();
    if (!force && now - _lastSent < 30000) {
      if (_pending) clearTimeout(_pending);
      _pending = setTimeout(() => { _pending = null; report(true); }, 30000);
      return;
    }
    _lastSent = now;
    const payload = {
      sid: sid(),
      hits: readJSON(LOG_KEY, {}),
      missing: readJSON(MISS_KEY, {}),
    };
    // keepalive 让页面关闭时也能发出去
    try {
      fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        keepalive: true,
        mode: 'cors',
      }).catch(() => {});
    } catch {}
  }

  // 离开页面时补发一次
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') report(true);
  });
  window.addEventListener('pagehide', () => report(true));

  // ══════════ 加载 ══════════
  async function load() {
    if (G.ready) return true;
    const urls = [
      'glossary.json?_=' + Date.now(),
      // 单文件打包时数据内联在这里
      null,
    ];
    if (window.__GLOSSARY__) {
      build(window.__GLOSSARY__);
      return true;
    }
    try {
      const r = await fetch(urls[0], { cache: 'no-store' });
      if (!r.ok) throw new Error(r.status);
      build(await r.json());
      return true;
    } catch {
      return false;
    }
  }

  function build(data) {
    const list = Array.isArray(data) ? data : (data && data.terms) || [];
    G.map.clear();
    G.words = [];
    for (const x of list) {
      if (!x || !x.term) continue;
      const names = [x.term, ...(x.aliases || [])].filter(Boolean);
      for (const n of names) {
        const k = n.toLowerCase();
        if (!G.map.has(k)) G.map.set(k, x);
      }
      G.words.push(x.term);
    }
    // 长词优先：「曝光进入率」要在「曝光」之前匹配
    G.words.sort((a, b) => b.length - a.length);
    const esc = G.words.map(w => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
    // 英文词加边界，避免 ROI 命中 ROIS 里的 ROI
    const parts = esc.map(w =>
      /^[A-Za-z0-9\-]+$/.test(w) ? `(?<![A-Za-z0-9])${w}(?![A-Za-z0-9])` : w);
    G.regex = parts.length ? new RegExp('(' + parts.join('|') + ')', 'g') : null;
    G.ready = true;
  }

  /** 把一段纯文本包成带术语标记的 HTML。已经处理过的不会再套一层。 */
  function markup(text) {
    if (!G.ready || !G.regex || !text) return null;
    G.regex.lastIndex = 0;
    const out = [];
    let last = 0, hit = false;
    let m;
    while ((m = G.regex.exec(text)) !== null) {
      const w = m[0];
      const ent = G.map.get(w.toLowerCase());
      if (!ent) continue;
      hit = true;
      if (m.index > last) out.push(escapeHtml(text.slice(last, m.index)));
      out.push(`<span class="term lv-${ent.level === '进阶' ? 'adv' : 'basic'}"`
        + ` data-w="${escapeAttr(w)}">${escapeHtml(w)}</span>`);
      last = m.index + w.length;
    }
    if (!hit) return null;
    if (last < text.length) out.push(escapeHtml(text.slice(last)));
    return out.join('');
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"]/g,
      c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  }
  function escapeAttr(s) { return escapeHtml(s).replace(/'/g, '&#39;'); }

  // ══════════ 弹窗 ══════════
  const CSS = `
#cpTerm{position:fixed;inset:0;z-index:99999;display:flex;align-items:flex-end;
  justify-content:center;background:rgba(0,0,0,.55);padding:0}
#cpTerm[hidden]{display:none!important}
@media(min-width:640px){#cpTerm{align-items:center;padding:24px}}
#cpTerm .tx{width:min(100%,560px);max-height:78vh;overflow:auto;
  background:#151b26;color:#e6edf3;border:1px solid #2a3547;
  border-radius:16px 16px 0 0;padding:20px 20px 26px;
  font-family:system-ui,-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;
  box-shadow:0 -8px 40px rgba(0,0,0,.5)}
@media(min-width:640px){#cpTerm .tx{border-radius:16px}}
#cpTerm h3{margin:0 0 4px;font-size:19px;display:flex;align-items:center;gap:8px}
#cpTerm .alias{font-size:12px;color:#8b98ab;margin-bottom:10px}
#cpTerm .short{font-size:15px;line-height:1.6;color:#e6edf3;margin:0 0 12px;
  padding:10px 12px;background:#0e1420;border-radius:9px;border-left:3px solid #444CFF}
#cpTerm .detail{font-size:14px;line-height:1.8;color:#c3cfdd;margin:0 0 12px}
#cpTerm .row{font-size:13px;line-height:1.7;color:#9fb0c4;margin:8px 0}
#cpTerm .row b{color:#8ab4ff;font-weight:600;margin-right:6px}
#cpTerm .badge{font-size:11px;padding:2px 8px;border-radius:20px;
  background:#2a3547;color:#9fb0c4;font-weight:500}
#cpTerm .badge.adv{background:#3a2f18;color:#ffc45c}
#cpTerm .close{float:right;font-size:22px;line-height:1;color:#6b7a8f;
  cursor:pointer;padding:0 4px}
#cpTerm .miss{color:#ffc45c;font-size:13.5px;line-height:1.7}
.term{color:#8ab4ff;border-bottom:1px dashed rgba(138,180,255,.55);
  cursor:pointer;padding:0 1px}
.term:hover{background:rgba(138,180,255,.14);border-radius:3px}
.term.lv-adv{color:#ffc45c;border-bottom-color:rgba(255,196,92,.55)}
.term.lv-adv:hover{background:rgba(255,196,92,.14)}
`;

  function ensureCSS() {
    if (document.getElementById('cpTermCss')) return;
    const st = document.createElement('style');
    st.id = 'cpTermCss';
    st.textContent = CSS;
    document.head.appendChild(st);
  }

  let curEp = null;
  function setEpisode(id) { curEp = id; }

  function show(word) {
    ensureCSS();
    const ent = G.map.get(String(word).toLowerCase());
    let box = document.getElementById('cpTerm');
    if (!box) {
      box = document.createElement('div');
      box.id = 'cpTerm';
      box.hidden = true;
      box.addEventListener('click', e => {
        if (e.target === box || e.target.classList.contains('close')) hide();
      });
      document.body.appendChild(box);
    }
    if (ent) {
      logHit(ent.term, curEp);
      box.innerHTML = `
<div class="tx">
  <span class="close">×</span>
  <h3>${escapeHtml(ent.term)}
    <span class="badge ${ent.level === '进阶' ? 'adv' : ''}">${escapeHtml(ent.level || '基础')}</span>
  </h3>
  ${(ent.aliases || []).length ? `<div class="alias">也叫：${ent.aliases.map(escapeHtml).join('、')}</div>` : ''}
  <p class="short">${escapeHtml(ent.short || '')}</p>
  ${ent.detail ? `<p class="detail">${escapeHtml(ent.detail)}</p>` : ''}
  ${ent.official ? `<div class="row"><b>官方口径</b>${escapeHtml(ent.official)}</div>` : ''}
  ${ent.inCourse ? `<div class="row"><b>课里怎么用</b>${escapeHtml(ent.inCourse)}</div>` : ''}
</div>`;
    } else {
      logMissing(word, curEp);
      box.innerHTML = `
<div class="tx">
  <span class="close">×</span>
  <h3>${escapeHtml(word)}</h3>
  <p class="miss">这个词还没收录。<br>
  已经记下来了，下次更新术语表会补上。<br><br>
  想马上知道的话，可以直接问课程助教。</p>
</div>`;
    }
    box.hidden = false;
  }

  function hide() {
    const box = document.getElementById('cpTerm');
    if (box) box.hidden = true;
  }

  document.addEventListener('keydown', e => { if (e.key === 'Escape') hide(); });

  /** 全局委托：点 .term 就弹窗 */
  document.addEventListener('click', e => {
    const t = e.target.closest('.term');
    if (!t) return;
    e.preventDefault();
    e.stopPropagation();
    show(t.dataset.w || t.textContent);
  }, true);

  // ══════════ 对外 ══════════
  window.CpTerm = {
    load, markup, show, hide, setEpisode,
    reset() {
      G.map.clear(); G.words = []; G.regex = null; G.ready = false;
      load();
    },
    /** 学员的点击记录，给「导出学习记录」用 */
    exportLog() {
      return {
        hits: readJSON(LOG_KEY, {}),
        missing: readJSON(MISS_KEY, {}),
        at: new Date().toISOString(),
      };
    },
    clearLog() { writeJSON(LOG_KEY, {}); writeJSON(MISS_KEY, {}); },
    report,
    count() { return G.map.size; },
  };
})();
