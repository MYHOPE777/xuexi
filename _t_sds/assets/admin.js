/* ═══════════════════════════════════════════
   课程管理后台 —— 交互逻辑
   ═══════════════════════════════════════════ */
(function () {
  'use strict';

  const $ = s => document.querySelector(s);
  const $$ = s => [...document.querySelectorAll(s)];

  const S = {
    course: '',
    episodes: [],
    videos: [],
    cur: -1,        // 当前编辑第几集
    dirty: false,
    tab: 'subs',
    jobTimer: null,
    folded: new Set(),   // 折叠起来的章节名
  };

  /* ---------------- 小工具 ---------------- */
  let toastTimer = null;
  function toast(msg) {
    const t = $('#toast');
    t.textContent = msg;
    t.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove('show'), 3200);
  }

  function fmtDur(sec) {
    if (!sec) return '—';
    const m = Math.floor(sec / 60), s = Math.round(sec % 60);
    return `${m} 分 ${s} 秒`;
  }

  function fmtTime(sec) {
    const m = Math.floor(sec / 60), s = Math.floor(sec % 60);
    return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  }

  function fmtSize(b) {
    if (b > 1 << 30) return (b / (1 << 30)).toFixed(1) + ' GB';
    return Math.round(b / 1048576) + ' MB';
  }

  function esc(s) {
    return String(s ?? '').replace(/[&<>"]/g, c =>
      ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  }

  function markDirty() {
    S.dirty = true;
    document.title = '● 课程管理后台';
  }
  function clearDirty() {
    S.dirty = false;
    document.title = '课程管理后台';
  }

  async function api(path, opt) {
    const r = await fetch(path, opt);
    const txt = await r.text();
    let j;
    try { j = JSON.parse(txt); } catch { throw new Error(txt.slice(0, 200) || '返回不是 JSON'); }
    if (!r.ok || j.ok === false) throw new Error(j.error || ('HTTP ' + r.status));
    return j;
  }

  /* ---------------- 读取状态 ---------------- */
  async function loadState() {
    try {
      const j = await api('/api/state');
      S.course = j.course || '我的课程';
      S.episodes = j.episodes || [];
      S.videos = j.videos || [];
      $('#courseName').value = S.course;
      renderEps();
      renderVideos();
      if (S.cur >= 0 && S.cur < S.episodes.length) selectEp(S.cur);
      else if (S.episodes.length) selectEp(0);
      else showEmpty();
      clearDirty();
    } catch (e) {
      toast('读取失败：' + e.message);
    }
  }

  /* ---------------- 左侧：集列表 ---------------- */
  function epStatus(e) {
    const f = [];
    if (!e.cues || !e.cues.length) f.push('无字幕');
    if (!e.ai) f.push('无总结');
    return f;
  }

  const NO_CHAP = '（未分章节）';

  function chaptersOf() {
    // 按出现顺序收集章节名，空章节归到「未分章节」
    const seen = [];
    S.episodes.forEach(e => {
      const c = (e.chapter || '').trim() || NO_CHAP;
      if (!seen.includes(c)) seen.push(c);
    });
    return seen;
  }

  function renderChapterOptions() {
    const dl = $('#chapterOptions');
    if (!dl) return;
    dl.innerHTML = chaptersOf()
      .filter(c => c !== NO_CHAP)
      .map(c => `<option value="${esc(c)}"></option>`)
      .join('');
  }

  function renderEps() {
    const ul = $('#epList');
    ul.innerHTML = '';
    $('#epCount').textContent = S.episodes.length + ' 集';
    renderChapterOptions();

    // 两层：章节 → 集
    const order = chaptersOf();
    order.forEach(ch => {
      const items = [];
      S.episodes.forEach((e, i) => {
        const c = (e.chapter || '').trim() || NO_CHAP;
        if (c === ch) items.push([e, i]);
      });

      // 章节头（可点折叠）
      const head = document.createElement('li');
      head.className = 'chap-head';
      const closed = S.folded.has(ch);
      head.innerHTML =
        `<span class="caret">${closed ? '▸' : '▾'}</span>` +
        `<span class="chap-name">${esc(ch)}</span>` +
        `<span class="chap-n">${items.length}</span>`;
      head.onclick = () => {
        if (S.folded.has(ch)) S.folded.delete(ch); else S.folded.add(ch);
        renderEps();
      };
      ul.appendChild(head);

      if (closed) return;

      items.forEach(([e, i]) => {
        const li = document.createElement('li');
        li.className = 'ep-item';
        if (i === S.cur) li.classList.add('active');
        const miss = epStatus(e);
        li.innerHTML =
          `<span class="num">${esc(e.id || (i + 1))}</span>` +
          `<span class="t">${esc(e.title || '(无标题)')}</span>` +
          (miss.length ? `<span class="flag" title="${esc(miss.join('、'))}">⚠</span>` : '');
        li.onclick = () => selectEp(i);
        ul.appendChild(li);
      });
    });
  }

  /* ---------------- 左侧：视频文件 ---------------- */
  function renderVideos() {
    const ul = $('#vidList');
    ul.innerHTML = '';
    $('#vidCount').textContent = `(${S.videos.length})`;

    if (!S.videos.length) {
      ul.innerHTML = '<li class="dim">课程/ 目录里没有视频</li>';
      return;
    }
    S.videos.forEach(v => {
      const li = document.createElement('li');
      li.innerHTML =
        `<span class="vn" title="${esc(v.rel)}">${esc(v.name)}</span>` +
        `<span class="vs">${fmtSize(v.size)}</span>` +
        `<button class="mini danger" title="删掉这个文件">✕</button>`;
      li.querySelector('button').onclick = async (ev) => {
        ev.stopPropagation();
        if (!confirm(`确定删除视频文件？\n\n${v.rel}`)) return;
        try {
          await api('/api/delete-video', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ rel: v.rel }),
          });
          toast('已删除');
          loadState();
        } catch (e) { toast('删除失败：' + e.message); }
      };
      ul.appendChild(li);
    });
  }

  /* ---------------- 选中一集 ---------------- */
  function showEmpty() {
    $('#empty').hidden = false;
    $('#editor').hidden = true;
    S.cur = -1;
  }

  function selectEp(i) {
    if (i < 0 || i >= S.episodes.length) return;
    S.cur = i;
    const e = S.episodes[i];

    $('#empty').hidden = true;
    $('#editor').hidden = false;

    $('#epTitle').value = e.title || '';
    $('#epChapter').value = e.chapter || '';
    // 原文件名只给看不给改：改标题不该动磁盘上的文件
    const src = e.video || e.videoWeb || '';
    $('#epFile').textContent = src ? src.split('/').pop() : '（没有关联文件）';
    $('#epFile').title = src || '没有关联文件';
    $('#epId').textContent = '第 ' + (e.id || (i + 1)) + ' 集';
    $('#epDur').textContent = fmtDur(e.duration);

    renderSubs();
    renderSummary();
    renderMap();
    renderCards();
    renderRaw();
    renderEps();
    setTab(S.tab);
  }

  /* ---------------- 字幕 ---------------- */
  function renderSubs() {
    const e = S.episodes[S.cur];
    const box = $('#subsList');
    box.innerHTML = '';
    const cues = e?.cues || [];
    $('#cntSubs').textContent = cues.length;

    const q = ($('#subsFilter').value || '').trim().toLowerCase();

    cues.forEach((c, i) => {
      if (q && !String(c.text || '').toLowerCase().includes(q)) return;

      const row = document.createElement('div');
      row.className = 'sub-row';

      const t = document.createElement('span');
      t.className = 'sub-t';
      t.textContent = fmtTime(c.s || 0);
      t.title = `${c.s} → ${c.e} 秒（点一下改时间）`;
      t.onclick = () => editTime(c, t);

      // 用 contenteditable 而不是 textarea：
      // textarea 在某些渲染环境下文字会带一条横线，而且不能自动长高
      const tx = document.createElement('div');
      tx.className = 'sub-x';
      tx.contentEditable = 'true';
      tx.spellcheck = false;
      tx.textContent = c.text || '';
      tx.oninput = () => {
        c.text = tx.textContent;      // 只取纯文本，防止粘进 HTML
        markDirty();
      };
      tx.onpaste = ev => {
        // 粘贴时去掉所有格式
        ev.preventDefault();
        const txt = (ev.clipboardData || window.clipboardData).getData('text');
        document.execCommand('insertText', false, txt);
      };

      row.appendChild(t);
      row.appendChild(tx);
      box.appendChild(row);
    });

    if (!cues.length) {
      box.innerHTML = '<p class="dim">这一集还没有字幕。点右上角「处理」跑一次转写。</p>';
    }
  }

  function editTime(c, span) {
    const v = prompt('起始秒数', c.s);
    if (v === null) return;
    const n = parseFloat(v);
    if (isNaN(n) || n < 0) return toast('要填数字');
    const dur = (c.e || 0) - (c.s || 0);
    c.s = n;
    c.e = n + dur;
    span.textContent = fmtTime(n);
    markDirty();
  }

  $('#subsFilter').addEventListener('input', () => renderSubs());

  /* ---------------- 总结 ---------------- */
  function ensureAi(e) {
    if (!e.ai) e.ai = { oneLine: '', keywords: [], sections: [], questions: [], pitfalls: [], mindmap: '' };
    const ai = e.ai;
    ai.keywords = ai.keywords || [];
    ai.sections = ai.sections || [];
    ai.questions = ai.questions || [];
    ai.pitfalls = ai.pitfalls || [];
    ai.mindmap = ai.mindmap || '';
    return ai;
  }

  function renderSummary() {
    const e = S.episodes[S.cur];
    const ai = ensureAi(e);

    $('#aiOneLine').value = ai.oneLine || '';
    $('#aiKeywords').value = (ai.keywords || []).join('、');

    $('#cntSum').textContent = ai.sections.length;
    $('#cntCards').textContent = ai.questions.length;

    // 分段
    const box = $('#secList');
    box.innerHTML = '';
    ai.sections.forEach((sec, si) => {
      const d = document.createElement('div');
      d.className = 'sec';
      d.innerHTML =
        `<div class="sec-top">
           <input class="input" value="${esc(sec.title || '')}" placeholder="段落标题">
           <button class="mini danger">删</button>
         </div>
         <div class="sec-points"></div>
         <button class="mini add-pt" style="margin-top:7px">＋ 加一条要点</button>`;

      const ti = d.querySelector('input');
      ti.oninput = () => { sec.title = ti.value; markDirty(); };
      d.querySelector('.mini.danger').onclick = () => {
        ai.sections.splice(si, 1); renderSummary(); markDirty();
      };

      const pts = d.querySelector('.sec-points');
      (sec.points || []).forEach((p, pi) => {
        const r = document.createElement('div');
        r.className = 'pt-row';
        const inp = document.createElement('input');
        inp.className = 'input';
        inp.value = p;
        inp.oninput = () => { sec.points[pi] = inp.value; markDirty(); };
        const del = document.createElement('button');
        del.className = 'mini danger';
        del.textContent = '✕';
        del.onclick = () => { sec.points.splice(pi, 1); renderSummary(); markDirty(); };
        r.appendChild(inp); r.appendChild(del);
        pts.appendChild(r);
      });

      d.querySelector('.add-pt').onclick = () => {
        sec.points = sec.points || [];
        sec.points.push('');
        renderSummary(); markDirty();
      };

      box.appendChild(d);
    });

    // 坑点
    const pl = $('#pitList');
    pl.innerHTML = '';
    ai.pitfalls.forEach((p, pi) => {
      const r = document.createElement('div');
      r.className = 'pit-row';
      const inp = document.createElement('input');
      inp.className = 'input';
      inp.value = p;
      inp.oninput = () => { ai.pitfalls[pi] = inp.value; markDirty(); };
      const del = document.createElement('button');
      del.className = 'mini danger';
      del.textContent = '✕';
      del.onclick = () => { ai.pitfalls.splice(pi, 1); renderSummary(); markDirty(); };
      r.appendChild(inp); r.appendChild(del);
      pl.appendChild(r);
    });
  }

  $('#aiOneLine').addEventListener('input', e => {
    ensureAi(S.episodes[S.cur]).oneLine = e.target.value; markDirty();
  });
  $('#aiKeywords').addEventListener('input', e => {
    const ai = ensureAi(S.episodes[S.cur]);
    ai.keywords = e.target.value.split(/[、,，\s]+/).filter(Boolean);
    markDirty();
  });
  $('#btnAddSec').onclick = () => {
    ensureAi(S.episodes[S.cur]).sections.push({ title: '', points: [''] });
    renderSummary(); markDirty();
  };
  $('#btnAddPit').onclick = () => {
    ensureAi(S.episodes[S.cur]).pitfalls.push('');
    renderSummary(); markDirty();
  };

  /* ---------------- 导图 ---------------- */
  function renderMap() {
    const ai = ensureAi(S.episodes[S.cur]);
    $('#mindmap').value = ai.mindmap || '';
  }
  $('#mindmap').addEventListener('input', e => {
    ensureAi(S.episodes[S.cur]).mindmap = e.target.value;
    markDirty();
  });

  /* ---------------- 卡片 ---------------- */
  function renderCards() {
    const ai = ensureAi(S.episodes[S.cur]);
    const box = $('#cardList');
    box.innerHTML = '';

    ai.questions.forEach((q, qi) => {
      const d = document.createElement('div');
      d.className = 'card';

      const ta = document.createElement('textarea');
      ta.placeholder = '问题';
      ta.value = q.q || q.title || '';
      ta.oninput = () => {
        if (q.q !== undefined) q.q = ta.value; else q.title = ta.value;
        markDirty();
      };

      const tb = document.createElement('textarea');
      tb.placeholder = '答案';
      tb.value = q.a || q.answer || '';
      tb.oninput = () => {
        if (q.a !== undefined) q.a = tb.value; else q.answer = tb.value;
        markDirty();
      };

      const del = document.createElement('button');
      del.className = 'mini danger';
      del.textContent = '✕';
      del.onclick = () => { ai.questions.splice(qi, 1); renderCards(); markDirty(); };

      d.appendChild(ta); d.appendChild(tb); d.appendChild(del);
      box.appendChild(d);
    });

    if (!ai.questions.length) {
      box.innerHTML = '<p class="dim">还没有卡片。点上面的「＋ 加一张」，或者跑一次「处理」自动生成。</p>';
    }
  }

  $('#btnAddCard').onclick = () => {
    ensureAi(S.episodes[S.cur]).questions.push({ q: '', a: '' });
    renderCards(); markDirty();
  };

  /* ---------------- 原始 JSON ---------------- */
  function renderRaw() {
    $('#rawJson').value = JSON.stringify(S.episodes[S.cur], null, 2);
  }
  $('#btnApplyRaw').onclick = () => {
    try {
      const v = JSON.parse($('#rawJson').value);
      S.episodes[S.cur] = v;
      selectEp(S.cur);
      markDirty();
      toast('已应用');
    } catch (e) { toast('JSON 格式不对：' + e.message); }
  };

  /* ---------------- 标签页 ---------------- */
  function setTab(name) {
    S.tab = name;
    $$('.tab').forEach(t => t.classList.toggle('active', t.dataset.tab === name));
    $$('.pane').forEach(p => p.classList.toggle('active', p.id === 'pane-' + name));
  }
  $$('.tab').forEach(t => t.onclick = () => setTab(t.dataset.tab));

  /* ---------------- 保存 ---------------- */
  async function save() {
    try {
      await api('/api/save', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ course: $('#courseName').value, episodes: S.episodes }),
      });
      S.course = $('#courseName').value;
      clearDirty();
      renderEps();
      toast('已保存');
    } catch (e) { toast('保存失败：' + e.message); }
  }
  $('#btnSave').onclick = save;

  $('#courseName').addEventListener('input', markDirty);

  document.addEventListener('keydown', e => {
    if ((e.ctrlKey || e.metaKey) && e.key === 's') {
      e.preventDefault();
      save();
    }
  });

  window.addEventListener('beforeunload', e => {
    if (S.dirty) { e.preventDefault(); e.returnValue = ''; }
  });

  /* ---------------- 上传 ---------------- */
  const upQueue = [];

  function renderUpload() {
    const panel = $('#uploadPanel');
    const list = $('#upList');
    if (!upQueue.length) { panel.hidden = true; return; }
    panel.hidden = false;
    list.innerHTML = '';
    upQueue.forEach(u => {
      const r = document.createElement('div');
      r.className = 'up-row';
      const pct = u.total ? Math.round(u.done * 100 / u.total) : 0;
      r.innerHTML =
        `<span class="un">${esc(u.name)}</span>` +
        `<span class="up">${u.state === 'done' ? '✓' :
          u.state === 'error' ? '✗' : pct + '%'}</span>`;
      list.appendChild(r);
    });
  }

  function uploadOne(file) {
    return new Promise(resolve => {
      const item = { name: file.name, done: 0, total: file.size, state: 'up' };
      upQueue.push(item);
      renderUpload();

      const xhr = new XMLHttpRequest();
      xhr.open('POST', '/api/upload?name=' + encodeURIComponent(file.name));
      xhr.upload.onprogress = ev => {
        if (ev.lengthComputable) { item.done = ev.loaded; renderUpload(); }
      };
      xhr.onload = () => {
        if (xhr.status === 200) { item.state = 'done'; }
        else { item.state = 'error'; }
        renderUpload();
        resolve();
      };
      xhr.onerror = () => { item.state = 'error'; renderUpload(); resolve(); };
      xhr.send(file);
    });
  }

  $('#fileInput').addEventListener('change', async e => {
    const files = [...e.target.files];
    e.target.value = '';
    if (!files.length) return;
    $('#upTitle').textContent = `上传 ${files.length} 个文件`;
    for (const f of files) await uploadOne(f);
    toast(`上传完成，${files.length} 个文件`);
    setTimeout(() => { upQueue.length = 0; renderUpload(); }, 3000);
    loadState();
  });

  $('#upClose').onclick = () => { upQueue.length = 0; renderUpload(); };

  // 拖拽上传
  document.addEventListener('dragover', e => { e.preventDefault(); });
  document.addEventListener('drop', async e => {
    e.preventDefault();
    const files = [...(e.dataTransfer?.files || [])].filter(f =>
      f.type.startsWith('video/') || /\.(mp4|mov|mkv|m4v|avi|flv|ts|webm)$/i.test(f.name));
    if (!files.length) return;
    $('#upTitle').textContent = `上传 ${files.length} 个文件`;
    for (const f of files) await uploadOne(f);
    toast(`上传完成，${files.length} 个文件`);
    setTimeout(() => { upQueue.length = 0; renderUpload(); }, 3000);
    loadState();
  });

  /* ---------------- 处理任务 ---------------- */
  function showJob(jobId, label) {
    $('#jobPanel').hidden = false;
    $('#jobLabel').textContent = label || '处理中…';
    $('#jobFill').style.width = '0%';
    $('#jobLog').textContent = '';

    clearInterval(S.jobTimer);
    S.jobTimer = setInterval(async () => {
      try {
        const j = await api('/api/job/' + jobId);
        $('#jobFill').style.width = (j.percent || 0) + '%';
        $('#jobLog').textContent = (j.log || []).join('\n');
        $('#jobLog').scrollTop = $('#jobLog').scrollHeight;

        if (j.state !== 'running') {
          clearInterval(S.jobTimer);
          $('#jobLabel').textContent =
            j.state === 'done' ? '✓ 完成：' + (label || '') : '✗ 失败：' + (label || '');
          if (j.state === 'done') {
            toast('处理完成');
            loadState();
          } else {
            toast('处理失败，看日志');
          }
        }
      } catch (e) { /* 轮询失败就下次再试 */ }
    }, 900);
  }
  $('#jobClose').onclick = () => { $('#jobPanel').hidden = true; clearInterval(S.jobTimer); };

  async function process(steps, extra) {
    try {
      const j = await api('/api/process', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ steps, ...(extra || {}) }),
      });
      const tag = extra?.tier === 'standard' ? '（标准版）' : '';
      showJob(j.job, steps.join(' + ') + tag);
    } catch (e) { toast('启动失败：' + e.message); }
  }

  $('#btnProcess').onclick = () => {
    const e = S.episodes[S.cur];
    const only = e?.video ? nameOf(e.video) : '';
    process(['convert', 'transcribe', 'summarize'],
            { only, asr: 'cloud', overwrite: false });
  };

  function nameOf(videoPath) {
    const n = String(videoPath).split(/[\\/]/).pop() || '';
    return n.replace(/\.[^.]+$/, '');
  }

  /* ---------------- 更多菜单 ---------------- */
  $('#btnMore').onclick = e => {
    e.stopPropagation();
    const m = $('#moreMenu');
    m.hidden = !m.hidden;
  };
  document.addEventListener('click', () => { $('#moreMenu').hidden = true; });

  $('#moreMenu').addEventListener('click', async e => {
    const act = e.target.dataset?.act;
    if (!act) return;
    $('#moreMenu').hidden = true;

    if (act === 'process-all') {
      return process(['convert', 'transcribe', 'summarize'], { asr: 'cloud' });
    }
    if (act === 'process-all-std') {
      if (!confirm('标准版要配好阿里云 OSS（临时中转音频）。\n确定用标准版处理全部？')) return;
      return process(['convert', 'transcribe', 'summarize'],
                     { asr: 'cloud', tier: 'standard' });
    }
    if (act === 'proofread') {
      return process(['proofread', 'summarize'], {});
    }
    if (act === 'setpass') {
      const pw = prompt('新的访问密码（留空 = 取消密码，谁点开都能看）', '');
      if (pw === null) return;
      const off = !pw.trim();
      if (!confirm(off
        ? '确定去掉访问密码？之后谁拿到网址都能看。'
        : `把访问密码改成「${pw.trim()}」？\n\n会顺便重新打包 + 传到 COS，大概十几秒。`)) return;
      try {
        const j = await api('/api/setpass', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(off ? { off: true, push: true } : { password: pw.trim(), push: true }),
        });
        showJob(j.job, '改访问密码');
      } catch (err) { toast('改密码失败：' + err.message); }
      return;
    }
    if (act === 'package') {
      const pw = prompt('访问密码（留空 = 用现有的 gate.json；不填也不会加密内容）', '');
      if (pw === null) return;
      try {
        const j = await api('/api/package', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ password: pw }),
        });
        showJob(j.job, '打包');
      } catch (err) { toast('打包失败：' + err.message); }
      return;
    }
    if (act === 'deploy') {
      if (!confirm('把 dist/ 上传到 COS？（会先清掉云端多余文件）')) return;
      try {
        const j = await api('/api/deploy', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ prune: true }),
        });
        showJob(j.job, '部署');
      } catch (err) { toast('部署失败：' + err.message); }
      return;
    }
    if (act === 'export-json') {
      const blob = new Blob([JSON.stringify({ course: S.course, episodes: S.episodes }, null, 1)],
                            { type: 'application/json' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'data.json';
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 3000);
      return;
    }
    if (act === 'reload') {
      if (S.dirty && !confirm('有未保存的修改，确定重新读？')) return;
      loadState();
      toast('已重新读取');
    }
  });

  /* ---------------- 加 / 删 一集 ---------------- */
  $('#btnNewEp').onclick = () => {
    const id = String(S.episodes.length + 1).padStart(2, '0');
    S.episodes.push({
      id, title: '新的一集', duration: 0,
      cues: [],
      ai: { oneLine: '', keywords: [], sections: [], questions: [], pitfalls: [], mindmap: '' },
    });
    markDirty();
    renderEps();
    selectEp(S.episodes.length - 1);
    toast('加了一集，记得保存');
  };

  $('#btnDelEp').onclick = () => {
    const e = S.episodes[S.cur];
    if (!e) return;
    if (!confirm(`确定删掉「${e.title || e.id}」这一集？\n（只删数据，不删视频文件）`)) return;
    S.episodes.splice(S.cur, 1);
    markDirty();
    if (S.episodes.length) selectEp(Math.min(S.cur, S.episodes.length - 1));
    else showEmpty();
    renderEps();
    toast('已删除，记得保存');
  };

  /* ---------------- 标题 / 章节编辑 ---------------- */
  $('#epTitle').addEventListener('input', e => {
    if (S.cur < 0) return;
    S.episodes[S.cur].title = e.target.value;
    S.episodes[S.cur].titleEdited = true;   // 打了标记，重建时不会被文件名冲掉
    markDirty();
    renderEps();
  });

  $('#epChapter').addEventListener('input', e => {
    if (S.cur < 0) return;
    const v = e.target.value.trim();
    S.episodes[S.cur].chapter = v;
    S.episodes[S.cur].chapterEdited = true;  // 同上
    markDirty();
    renderEps();
  });

  /* ---------------- 启动 ---------------- */
  loadState();
})();
