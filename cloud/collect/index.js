/**
 * 学习行为收集（腾讯云云函数 SCF，Node 18）
 *
 * 干什么：
 *   网页把学员点术语的记录 POST 上来，这里存成一个对象到 COS。
 *   攒够之后用 merge_study_log.py 分析，看哪些词最陌生。
 *
 * 为什么需要它：
 *   网页是纯静态的，localStorage 只存在学员自己手机里。
 *   要自动汇总就得有个地方能接收 —— 就是这个函数。
 *
 * 部署：见同目录 DEPLOY.md，或者跑 python deploy_scf.py
 *
 * 环境变量（在函数配置里设）：
 *   COS_BUCKET   桶名，形如 course-1251234567
 *   COS_REGION   地域，形如 ap-chengdu
 *   LOG_PREFIX   日志前缀，默认 study-logs/
 *   ALLOW_ORIGIN 跨域来源，填你的网站域名
 *
 * 注意：这个函数用「函数运行时自带的密钥」（SCF 会注入 TENCENTCLOUD_SECRETID
 *      / TENCENTCLOUD_SECRETKEY），不需要把密钥写进代码。
 */
'use strict';

const COS = require('cos-nodejs-sdk-v5');

const BUCKET = process.env.COS_BUCKET;
const REGION = process.env.COS_REGION || 'ap-chengdu';
const PREFIX = process.env.LOG_PREFIX || 'study-logs/';
const ORIGIN = process.env.ALLOW_ORIGIN || '*';

// 视频/音频的签名：桶里 media/ 下的对象是「私有」的，
// 想播就得带签名，签名几小时后自动失效 —— 链接被转发出去也白搭。
// 域名优先用 MEDIA_DOMAIN，没配就从 ALLOW_ORIGIN 里剥出来。
const MEDIA_DOMAIN = (process.env.MEDIA_DOMAIN
  || String(ORIGIN).replace(/^https?:\/\//, '')).replace(/\/+$/, '');
const SIGN_EXPIRE = Math.min(86400, Math.max(300,
  parseInt(process.env.SIGN_EXPIRE || '21600', 10) || 21600));
const MEDIA_PREFIX = process.env.MEDIA_PREFIX || 'media/';

function cors() {
  return {
    'Access-Control-Allow-Origin': ORIGIN,
    'Access-Control-Allow-Methods': 'POST, OPTIONS',
    'Access-Control-Allow-Headers': 'Content-Type',
    'Access-Control-Max-Age': '86400',
  };
}

function reply(statusCode, body) {
  return {
    statusCode,
    headers: { 'Content-Type': 'application/json;charset=utf-8', ...cors() },
    body: JSON.stringify(body),
  };
}

// ── 防机器人 ──
// 静态站没有 WAF，做不了 IP 限流；但脚本/爬虫的特征很好认：
//   · UA 是 curl / python-requests / scrapy / headless 之类
//   · 浏览器跨域 POST 一定带 Origin，而且得是我们自己的域名
// 真浏览器 + 我们自己页面的组合能过，机器脚本过不去。
const UA_BAD = /(curl|wget|python|aiohttp|httpx|requests|scrapy|go-http-client|okhttp|java\/|libwww|httpclient|headlesschrome|puppeteer|playwright|phantomjs|selenium|bot\b|spider|crawler|slurp|wget)/i;

function lowerHeaders(h) {
  const out = {};
  for (const k of Object.keys(h || {})) out[String(k).toLowerCase()] = h[k];
  return out;
}

function botReason(event) {
  const h = lowerHeaders(event.headers);
  const ua = String(h['user-agent'] || '');
  const origin = String(h['origin'] || '');
  // ① 连 UA 都没有 / UA 是脚本 → 拦
  if (!ua) return 'no-ua';
  if (UA_BAD.test(ua)) return 'ua';
  // ② 带了一个"别人家"的 Origin → 拦（真浏览器不会这么做）
  //    注意：没带 Origin 不拦。有些隐私设置和本地页面不发这个头，
  //    拦掉会误伤真人；而机器人本来就能伪造，所以这一条只当加分项。
  if (origin && ORIGIN && ORIGIN !== '*' && origin !== ORIGIN) return 'origin';
  return '';
}

/** 只留需要的字段，别把无关的东西存进桶里 */
function clean(d) {
  const hits = {};
  for (const [k, v] of Object.entries(d.hits || {}).slice(0, 500)) {
    hits[String(k).slice(0, 40)] = {
      term: String((v && v.term) || k).slice(0, 40),
      n: Math.min(9999, Number(v && v.n) || 1),
      eps: (Array.isArray(v && v.eps) ? v.eps : []).slice(0, 50).map(String),
    };
  }
  const missing = {};
  for (const [k, v] of Object.entries(d.missing || {}).slice(0, 500)) {
    missing[String(k).slice(0, 40)] = {
      term: String((v && v.term) || k).slice(0, 40),
      n: Math.min(9999, Number(v && v.n) || 1),
      eps: (Array.isArray(v && v.eps) ? v.eps : []).slice(0, 50).map(String),
    };
  }
  return { hits, missing };
}

/**
 * 给 media/ 下的对象出签名地址。
 * 只签 media/ 前缀，别的路径一律不签 —— 免得这个接口变成万能钥匙。
 */
function signOne(cos, key) {
  return new Promise((resolve, reject) => {
    cos.getObjectUrl({
      Bucket: BUCKET,
      Region: REGION,
      Key: key,
      Sign: true,
      Expires: SIGN_EXPIRE,
      Protocol: 'https:',
      Domain: MEDIA_DOMAIN || undefined,   // 用我们的域名，跨域和省事
      ForceSignHost: false,                // host 不参与签名，换域名也能用
    }, (err, data) => (err ? reject(err) : resolve(data && data.Url)));
  });
}

async function handleSign(cos, body) {
  // HLS 一集有几百上千个分片，一次多签一些，省得来回好几趟
  // （音频课一集就 1400 多片，按 80 一片地签要跑十几趟，用户会等）
  const keys = Array.isArray(body.keys) ? body.keys.slice(0, 2000) : [];
  const urls = {};
  for (const raw of keys) {
    const key = String(raw || '').replace(/^\/+/, '');
    if (!key.startsWith(MEDIA_PREFIX) || key.includes('..')) continue;
    try {
      const u = await signOne(cos, key);
      if (u) urls[key] = u;
    } catch (e) {
      // 单个失败不影响别的
    }
  }
  return reply(200, {
    ok: true,
    exp: Math.floor(Date.now() / 1000) + SIGN_EXPIRE,
    urls,
  });
}

exports.main_handler = async (event) => {
  const method = (event.httpMethod || '').toUpperCase();
  if (method === 'OPTIONS') return reply(204, {});
  if (method !== 'POST') return reply(405, { ok: false, error: 'only POST' });

  const why = botReason(event);
  if (why) return reply(403, { ok: false, error: 'blocked', why });

  let body;
  try {
    const raw = event.isBase64Encoded
      ? Buffer.from(event.body || '', 'base64').toString('utf8')
      : (event.body || '{}');
    body = JSON.parse(raw);
  } catch (e) {
    return reply(400, { ok: false, error: 'bad json' });
  }

  // 两种取密钥的方式，先看函数有没有配「运行角色」：
  //   配了角色  → 运行时会注入 TENCENTCLOUD_SECRETID / SECRETKEY（临时密钥，更安全）
  //   没配角色  → 退回到环境变量里的 COS_SECRET_ID / COS_SECRET_KEY（长期密钥）
  // 没配角色也能跑，省了在 CAM 里建角色的步骤。
  const cos = new COS({
    SecretId: process.env.TENCENTCLOUD_SECRETID || process.env.COS_SECRET_ID,
    SecretKey: process.env.TENCENTCLOUD_SECRETKEY || process.env.COS_SECRET_KEY,
    SessionToken: process.env.TENCENTCLOUD_SESSIONTOKEN || undefined,
  });

  // ① 要视频地址（带签名）
  if (body.action === 'sign') {
    try {
      return await handleSign(cos, body);
    } catch (e) {
      return reply(500, { ok: false, error: String((e && e.message) || e).slice(0, 200) });
    }
  }

  // ② 手机端布局诊断：把页面量到的东西存一份（?diag=1 才会发）
  if (body.action === 'diag') {
    const dsid = String(body.sid || '').replace(/[^A-Za-z0-9_-]/g, '').slice(0, 40) || 'anon';
    const dkey = `study-logs/diag/${Date.now()}-${dsid}.json`;
    const payload = { at: new Date().toISOString() };
    for (const k of Object.keys(body)) {
      if (k === 'action' || k === 'sid') continue;
      payload[k] = typeof body[k] === 'string'
        ? String(body[k]).slice(0, 400) : body[k];
    }
    try {
      await new Promise((resolve, reject) => {
        cos.putObject({
          Bucket: BUCKET, Region: REGION, Key: dkey,
          Body: JSON.stringify(payload),
          ContentType: 'application/json',
        }, (err, d) => (err ? reject(err) : resolve(d)));
      });
      return reply(200, { ok: true, key: dkey });
    } catch (e) {
      return reply(500, { ok: false, error: String((e && e.message) || e).slice(0, 200) });
    }
  }

  // 学员标识：前端生成一个随机串存在 localStorage 里，不涉及个人信息
  const sid = String(body.sid || '').replace(/[^A-Za-z0-9_-]/g, '').slice(0, 40);
  if (!sid) return reply(400, { ok: false, error: 'missing sid' });

  const data = clean(body);
  const day = new Date().toISOString().slice(0, 10);
  // 一个学员一天一个文件，覆盖写；体积可控，也方便直接看
  const key = `${PREFIX}${day}/${sid}.json`;

  try {
    await new Promise((resolve, reject) => {
      cos.putObject({
        Bucket: BUCKET,
        Region: REGION,
        Key: key,
        Body: JSON.stringify({ sid, at: new Date().toISOString(), ...data }),
        ContentType: 'application/json',
      }, (err, d) => (err ? reject(err) : resolve(d)));
    });
    return reply(200, { ok: true, key });
  } catch (e) {
    return reply(500, { ok: false, error: String(e && e.message || e).slice(0, 200) });
  }
};
