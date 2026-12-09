/* ═══════════════════════════════════════════════
   Service Worker —— 让页面离线可用
   策略：网络优先，断网才用缓存。
   这样一改内容，用户刷新就能看到最新版；
   只有真的没网时才回落到上次存下的副本。
   视频永远走网络，不缓存（太大）。
   ═══════════════════════════════════════════════ */

const CACHE = 'course-shell-v6';   // 换版本号 = 旧缓存自动清掉

const SHELL = [
  './',
  './index.html',
  './review.html',
  './manifest.webmanifest',
  // 课程数据不再预缓存：加密模式下是 data.enc（没有密码解不开，
  // 存下来没意义），明文模式下它也会被后面的网络优先策略接管。
  './assets/lock.js',
  './assets/app.js',
  './assets/review.js',
  './assets/style.css',
  './assets/review.css',
  './assets/icon-180.png',
];

/* ---- 安装：预存一份，供断网时用 ---- */
self.addEventListener('install', e => {
  e.waitUntil(
    caches.open(CACHE).then(c =>
      Promise.all(SHELL.map(u =>
        c.add(new Request(u, { cache: 'reload' })).catch(() => null)
      ))
    ).then(() => self.skipWaiting())     // 立刻接管，不等旧页面关掉
  );
});

/* ---- 激活：清掉所有旧版本缓存 ---- */
self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

/* ---- 取东西：先问网络，失败才看缓存 ---- */
self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;

  const url = new URL(req.url);

  // 视频/音频不缓存，也不拦截（走浏览器的 Range 请求）
  // 注意 .m4a 也要在这里：它带 Range 时是 206 半截响应，
  // 被缓存下来下次就会当成完整文件用，声音会断。
  // .enc 也不拦：课程数据有几 MB，交给浏览器 HTTP 缓存（COS 会回 304），
  // 这里用 no-store 硬拉的话，每次打开都要重下几 MB。
  if (/\.(mp4|m4v|m4a|webm|mov|mkv|avi|ts|mp3|aac|enc)$/i.test(url.pathname)) return;

  // 只管自己域下的
  if (url.origin !== self.location.origin) return;

  // 图片：缓存优先（体积固定，很少变）
  if (/\.(png|jpg|jpeg|svg|ico|webp)$/i.test(url.pathname)) {
    e.respondWith(
      caches.match(req).then(hit => hit || fetch(req).then(res => {
        if (res.ok) {
          const copy = res.clone();
          caches.open(CACHE).then(c => c.put(req, copy)).catch(() => {});
        }
        return res;
      }))
    );
    return;
  }

  // 其它（html / js / css / json）：网络优先，断网回落缓存
  e.respondWith(
    fetch(req, { cache: 'no-store' })
      .then(res => {
        if (res && res.ok && res.type === 'basic') {
          const copy = res.clone();
          caches.open(CACHE).then(c => c.put(req, copy)).catch(() => {});
        }
        return res;
      })
      .catch(async () => {
        const hit = await caches.match(req);
        if (hit) return hit;
        // 导航请求断网时，兜底给首页
        if (req.mode === 'navigate') {
          const home = await caches.match('./index.html');
          if (home) return home;
        }
        return new Response('离线，而且这个资源没有缓存', {
          status: 503,
          headers: { 'Content-Type': 'text/plain; charset=utf-8' },
        });
      })
  );
});
