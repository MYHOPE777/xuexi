/* ═══════════════════════════════════════════════
   访问门锁
   ─────────────────────────────────────────────
   两种模式，自动识别，不用配：

   ① 明文 data.json + gate.json   ← 平时用这个
      门口问一句密码，对指纹就放行。
      改密码只要换 gate.json 一个小文件，几秒钟。
      挡住随手点进来的人和搜索引擎；
      挡不住铁了心的人（他直接下 data.json）。

   ② 加密 data.enc               ← 需要真保密时用
      整个课程数据 AES-GCM 加密，没有密码只能拿到乱码。
      改密码要把整块数据重新加密。

   密码本身永远不上传，只在浏览器本地算。
   ═══════════════════════════════════════════════ */
(function (global) {
  'use strict';

  const PW_KEY = 'cp.pw';        // 记住密码，省得每次输
  const PW_SESSION = 'cp.pw.s';  // 不记住时的临时副本（关掉标签页就没了）
  const PW_DAYS = 7;             // 记住几天。改成 0 = 永远不记住，每次都问
  let rememberMe = true;         // 登录框那个勾选，默认勾上

  /* 读密码：过期的当没有；旧的纯字符串格式顺手升级成带有效期的 */
  function readPW() {
    let pw = '';
    try {
      const raw = localStorage.getItem(PW_KEY) || '';
      if (raw) {
        if (raw.charAt(0) === '{') {
          const o = JSON.parse(raw) || {};
          if (o.exp && Date.now() > o.exp) {
            localStorage.removeItem(PW_KEY);       // 到期了，重新问
          } else if (o.pw) {
            pw = o.pw;
          }
        } else {
          pw = raw;                                 // 老格式
          writePW(pw, true);                        // 补上有效期
        }
      }
    } catch (e) {}
    if (!pw) {
      try { pw = sessionStorage.getItem(PW_SESSION) || ''; } catch (e) {}
    }
    return pw;
  }

  /* 写密码：记住就存 localStorage（带有效期），不记住只存本标签页 */
  function writePW(pw, remember) {
    const keep = (remember === undefined ? rememberMe : remember) && PW_DAYS > 0;
    try {
      if (keep) {
        localStorage.setItem(PW_KEY,
          JSON.stringify({ pw: pw, exp: Date.now() + PW_DAYS * 86400000 }));
        sessionStorage.removeItem(PW_SESSION);
      } else {
        localStorage.removeItem(PW_KEY);
        sessionStorage.setItem(PW_SESSION, pw);
      }
    } catch (e) {}
  }

  function clearPW() {
    try { localStorage.removeItem(PW_KEY); } catch (e) {}
    try { sessionStorage.removeItem(PW_SESSION); } catch (e) {}
  }

  /* ---------- 样式（自己注入，两个页面都能用） ---------- */
  const CSS = `
#cpLock{
  position:fixed; inset:0; z-index:99999;
  display:flex; align-items:center; justify-content:center;
  background:#080c14;                 /* 不用毛玻璃：低端机和无头浏览器会卡 */
  font-family:system-ui,-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;
}
#cpLock[hidden]{ display:none !important; }
#cpLock .lock-card{
  width:min(92vw,340px); padding:28px 24px 24px;
  background:#151b26; border:1px solid #253044; border-radius:16px;
  box-shadow:0 24px 64px rgba(0,0,0,.6); text-align:center; color:#e6edf3;
}
#cpLock .lock-icon{ font-size:30px; line-height:1; margin-bottom:12px; }
#cpLock .lock-title{ font-size:17px; font-weight:600; margin-bottom:4px; }
#cpLock .lock-sub{ font-size:12.5px; color:#8b98ab; margin-bottom:18px; }
#cpLock input[type="password"]{
  width:100%; box-sizing:border-box; padding:11px 13px; font-size:14px;
  background:#0e1420; border:1px solid #2a3547; border-radius:9px;
  color:#e6edf3; outline:none; transition:border-color .15s;
}
#cpLock input[type="password"]:focus{ border-color:#444CFF; }
#cpLock .lock-remember{
  display:flex; align-items:center; gap:7px; justify-content:center;
  margin:10px 0 2px; font-size:12.5px; color:#8b98ab; cursor:pointer;
  user-select:none;
}
#cpLock .lock-remember input{
  width:14px; height:14px; margin:0; accent-color:#444CFF; cursor:pointer;
}
/* 蜜罐：真人看不见，脚本会傻乎乎地填 */
#cpLock .lock-trap{
  position:absolute; left:-9999px; width:1px; height:1px;
  overflow:hidden; opacity:0;
}
#cpLock .lock-err{
  min-height:17px; margin:9px 0 4px; font-size:12px; color:#ff7b72;
}
#cpLock button{
  width:100%; padding:11px 0; font-size:14px; font-weight:600;
  background:#444CFF; color:#fff; border:0; border-radius:9px; cursor:pointer;
  transition:background .15s;
}
#cpLock button:hover:not(:disabled){ background:#5760ff; }
#cpLock button:disabled{ opacity:.6; cursor:default; }
`;
  function ensureStyles() {
    if (document.getElementById('cpLockCss')) return;
    const s = document.createElement('style');
    s.id = 'cpLockCss';
    s.textContent = CSS;
    document.head.appendChild(s);
  }

  /* ---------- base64 <-> ArrayBuffer ---------- */
  function b64ToBuf(b64) {
    const bin = atob(b64);
    const buf = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);
    return buf;
  }

  /* ---------- 用密码派生出 AES 密钥 ---------- */
  async function deriveKey(password, saltBuf, iterations) {
    const enc = new TextEncoder();
    const base = await crypto.subtle.importKey(
      'raw', enc.encode(password), 'PBKDF2', false, ['deriveKey']
    );
    return crypto.subtle.deriveKey(
      { name: 'PBKDF2', salt: saltBuf, iterations: iterations || 250000, hash: 'SHA-256' },
      base,
      { name: 'AES-GCM', length: 256 },
      false,
      ['decrypt']
    );
  }

  /* ---------- 解密 ---------- */
  /** gzip 解压（数据在加密前压过，体积能小到 1/5） */
  async function gunzip(buf) {
    if (typeof DecompressionStream === 'undefined') {
      throw new Error('这个浏览器不支持解压课程数据，请升级系统或换个浏览器');
    }
    const s = new Blob([buf]).stream().pipeThrough(new DecompressionStream('gzip'));
    return new Response(s).arrayBuffer();
  }

  async function decrypt(blob, password) {
    if (!global.crypto || !crypto.subtle) {
      throw new Error('这个环境不支持解密（需要 HTTPS 或 localhost）');
    }
    const key = await deriveKey(password, b64ToBuf(blob.salt), blob.iter);
    let plain = await crypto.subtle.decrypt(
      { name: 'AES-GCM', iv: b64ToBuf(blob.iv) },
      key,
      b64ToBuf(blob.ct)
    );
    if (blob.gz) plain = await gunzip(plain);      // v2：先压后加密
    return JSON.parse(new TextDecoder().decode(plain));
  }

  /* ---------- 密码输入界面 ---------- */
  function askPassword(hint) {
    ensureStyles();
    return new Promise(resolve => {
      let box = document.getElementById('cpLock');
      if (!box) {
        box = document.createElement('div');
        box.id = 'cpLock';
        box.innerHTML =
          '<div class="lock-card">' +
          '  <div class="lock-icon">🔒</div>' +
          '  <div class="lock-title">课程库</div>' +
          '  <div class="lock-sub">需要访问密码</div>' +
          '  <input id="cpLockInput" type="password" placeholder="输入密码" ' +
          '         autocomplete="current-password" spellcheck="false">' +
          '  <label class="lock-remember">' +
          '    <input id="cpLockRemember" type="checkbox" checked>' +
          '    <span>在这台设备上记住 ' + PW_DAYS + ' 天</span>' +
          '  </label>' +
          '  <div class="lock-trap" aria-hidden="true">' +
          '    <input id="cpLockTrap" type="text" tabindex="-1" autocomplete="off">' +
          '  </div>' +
          '  <div class="lock-err" id="cpLockErr"></div>' +
          '  <button id="cpLockBtn">进入</button>' +
          '</div>';
        document.body.appendChild(box);

        const input = box.querySelector('#cpLockInput');
        const btn = box.querySelector('#cpLockBtn');
        const err = box.querySelector('#cpLockErr');
        const rem = box.querySelector('#cpLockRemember');
        const trap = box.querySelector('#cpLockTrap');
        if (rem) {
          rem.addEventListener('change', () => { rememberMe = !!rem.checked; });
        }
        box.__trap = trap;

        const submit = () => {
          const v = input.value.trim();
          if (!v) { err.textContent = '请输入密码'; return; }
          // 蜜罐被填了 → 脚本；填得太快（<700ms）→ 也是脚本
          if (trap && trap.value) {
            trap.value = '';
            err.textContent = '验证没通过，请再试一次';
            return;
          }
          if (box.__t0 && Date.now() - box.__t0 < 700) {
            err.textContent = '验证没通过，请再试一次';
            box.__t0 = Date.now();
            return;
          }
          err.textContent = '';
          btn.disabled = true;
          btn.textContent = '验证中…';
          const done = box.__resolve;
          box.__resolve = null;
          // 交回去，外面验证完再决定要不要关
          done(v);
        };

        btn.addEventListener('click', submit);
        input.addEventListener('keydown', e => { if (e.key === 'Enter') submit(); });
        box.__submit = submit;
        box.__input = input;
        box.__btn = btn;
        box.__err = err;
      }

      box.hidden = false;
      box.__t0 = Date.now();          // 记下出现的时间，判断"填得太快"
      box.__resolve = resolve;
      box.__input.value = '';
      box.__btn.disabled = false;
      box.__btn.textContent = '进入';
      box.__err.textContent = hint || '';
      setTimeout(() => box.__input.focus(), 50);
    });
  }

  function showLockError(msg) {
    const box = document.getElementById('cpLock');
    if (!box) return;
    box.__err.textContent = msg;
    box.__btn.disabled = false;
    box.__btn.textContent = '进入';
    box.__input.focus();
    box.__input.select();
  }

  function closeLock() {
    const box = document.getElementById('cpLock');
    if (box) box.hidden = true;
  }

  /* ---------- 取一个 json，取不到就返回 null ---------- */
  async function tryJson(name) {
    try {
      // 只有门口密码（几百字节）需要每次问新的。
      // data.enc / data.json 有几 MB —— 必须让浏览器用缓存：
      // COS 给的是 no-cache + ETag，带上 If-None-Match 会回 304，
      // 这样就不用每次打开都重下 5 MB（手机上那是几十秒）。
      const tiny = name === 'gate.json';
      const url = tiny ? name + '?_=' + Date.now() : name;
      const r = await fetch(url, { cache: tiny ? 'no-store' : 'default' });
      if (!r.ok) return null;
      const j = await r.json();
      return (j && typeof j === 'object' && !Array.isArray(j)) ? j : null;
    } catch (e) {
      return null;
    }
  }

  /* ---------- 主入口：拿到课程数据 ---------- */
  async function load() {
    // ① 单文件模式：数据已经在页面里了
    if (global.__COURSE_DATA__) {
      const d = global.__COURSE_DATA__;
      if (d && d.__encrypted) return unlockLoop(d);
      return d;
    }

    // ① 明文 data.json + 门口密码 gate.json（平时用这个，最先试）
    //    只挡门口，爬虫和随手点进来的人进不去；铁了心的人还是能直接下 data.json
    const gate = await tryJson('gate.json');
    if (gate && gate.hash) await gateLoop(gate);

    const plain = await tryJson('data.json');
    if (plain && plain.episodes && plain.episodes.length) return plain;

    // ② 整块加密的 data.enc —— 最高保密，改了密码要重新加密
    //    （这种部署没有 data.json，所以走到这里说明是加密模式）
    const enc = await tryJson('data.enc');
    if (enc && enc.ct) return await unlockLoop(enc);

    // ③ 什么都没有
    throw new Error('找不到课程数据');
  }

  /* ---------- 门口密码：只验指纹，不解密 ---------- */
  async function checkGate(gate, password) {
    if (!global.crypto || !crypto.subtle) {
      throw new Error('这个环境不支持校验密码（需要 HTTPS 或 localhost）');
    }
    const base = await crypto.subtle.importKey(
      'raw', new TextEncoder().encode(password), 'PBKDF2', false, ['deriveBits']
    );
    const bits = await crypto.subtle.deriveBits(
      { name: 'PBKDF2', salt: b64ToBuf(gate.salt),
        iterations: gate.iter || 100000, hash: 'SHA-256' },
      base, 256
    );
    const got = b64OfBuf(new Uint8Array(bits));
    // 长度一样才逐字比，避免 timing 泄漏（门口锁，做足不难）
    const a = gate.hash, b = got;
    if (a.length !== b.length) return false;
    let diff = 0;
    for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
    return diff === 0;
  }

  function b64OfBuf(buf) {
    let s = '';
    for (let i = 0; i < buf.length; i++) s += String.fromCharCode(buf[i]);
    return btoa(s);
  }

  /* ---------- 反复问密码，直到指纹对上 ---------- */
  async function gateLoop(gate) {
    let pw = readPW();

    let hint = '';
    for (let tries = 0; tries < 8; tries++) {
      if (!pw) {
        closeLock();
        pw = await askPassword(hint);
      }
      if (await checkGate(gate, pw)) {
        writePW(pw);
        closeLock();
        return;
      }
      clearPW();
      pw = '';
      hint = '密码不对，再试一次';
      showLockError(hint);
      const box = document.getElementById('cpLock');
      if (box) box.hidden = false;
    }
    throw new Error('密码试错次数太多');
  }

  /* ---------- 反复问密码直到正确 ---------- */
  async function unlockLoop(blob) {
    let pw = readPW();

    let hint = '';
    for (let tries = 0; tries < 8; tries++) {
      if (!pw) {
        closeLock();
        pw = await askPassword(hint);
      }
      try {
        const data = await decrypt(blob, pw);
        writePW(pw);
        closeLock();
        return data;
      } catch (e) {
        // 环境不支持（没有 WebCrypto / 没有 DecompressionStream）就别当密码错，
        // 否则会让人反复输密码，还以为是自己记错了
        if (e && /不支持(解压|解密)/.test(String(e.message))) throw e;
        clearPW();
        pw = '';
        hint = '密码不对，再试一次';
        showLockError(hint);
        // 下一轮会重新问
        const box = document.getElementById('cpLock');
        if (box) box.hidden = false;
      }
    }
    throw new Error('密码试错次数太多');
  }

  /* ---------- 退出：清掉记住的密码 ---------- */
  function lockOut() {
    clearPW();
    location.reload();
  }

  global.CPLock = {
    load, lockOut, decrypt, askPassword,
    // 给测试用（tools/check_lock.js），页面里用不到
    __pw: { read: readPW, write: writePW, clear: clearPW, days: () => PW_DAYS },
  };
})(window);
