/**
 * 验「记住密码」的有效期逻辑（不启动浏览器）。
 *
 * 为什么要单独测：
 *   这块逻辑是"密码能用多久"的唯一开关，写错了要么永远记住（原本的问题），
 *   要么每次都得输。用假 localStorage 把几种情况跑一遍最省事。
 *
 * 用法：node tools/check_lock.js
 */
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const store = Object.create(null);
const sess = Object.create(null);
const mk = (bag) => ({
  getItem: (k) => (k in bag ? bag[k] : null),
  setItem: (k, v) => { bag[k] = String(v); },
  removeItem: (k) => { delete bag[k]; },
  clear: () => { for (const k of Object.keys(bag)) delete bag[k]; },
});

const win = {
  localStorage: mk(store),
  sessionStorage: mk(sess),
  crypto: require('crypto').webcrypto,
};
win.window = win;

const src = fs.readFileSync(path.join(__dirname, '..', 'assets', 'lock.js'), 'utf8');
const ctx = vm.createContext({
  window: win, globalThis: win, console, Math, JSON, Promise, Date,
  setTimeout, clearTimeout, TextEncoder, TextDecoder, atob, btoa,
  // 浏览器里 localStorage / sessionStorage 是裸全局，沙箱里也要给一份
  localStorage: win.localStorage,
  sessionStorage: win.sessionStorage,
  crypto: win.crypto,
});
vm.runInContext(src, ctx);

const PW = win.CPLock && win.CPLock.__pw;
if (!PW) {
  console.error('lock.js 没导出 __pw，测试无法进行');
  process.exit(2);
}

let pass = 0, fail = 0;
function ok(name, cond, extra) {
  if (cond) { pass++; console.log('  ✓', name); }
  else { fail++; console.log('  ✗', name, extra === undefined ? '' : JSON.stringify(extra)); }
}

const realNow = Date.now;
let fakeNow = 1700000000000;

function reset() {
  mk(store).clear();
  mk(sess).clear();
  fakeNow = 1700000000000;
  Date.now = () => fakeNow;
}

// ① 记住：存 JSON，带 7 天有效期
reset();
PW.write('xuanji', true);
let raw = store['cp.pw'] || '';
ok('记住时写的是带有效期的 JSON', raw.startsWith('{'), raw);
let o = {};
try { o = JSON.parse(raw); } catch (e) {}
ok('里面存了密码', o.pw === 'xuanji', o);
ok('有效期约 7 天后', Math.abs(o.exp - (fakeNow + 7 * 86400000)) < 5000, o.exp - fakeNow);
ok('记住时不往 sessionStorage 放', sess['cp.pw.s'] === undefined);

// ② 没过期：能读出来
ok('未过期能读到密码', PW.read() === 'xuanji', PW.read());

// ③ 过期：读不到，而且会被清掉
fakeNow += 8 * 86400000;
ok('过期后读不到', PW.read() === '', PW.read());
ok('过期后被清掉了', store['cp.pw'] === undefined);

// ④ 不记住：只进 sessionStorage
reset();
PW.write('xuanji', false);
ok('不记住时不写 localStorage', store['cp.pw'] === undefined);
ok('不记住时写进 sessionStorage', sess['cp.pw.s'] === 'xuanji');
ok('同一个标签页里还能读到', PW.read() === 'xuanji');

// ⑤ 老格式（纯字符串）自动升级成带有效期
reset();
store['cp.pw'] = 'xuanji';
ok('老格式能读出来', PW.read() === 'xuanji', PW.read());
ok('老格式被升级成 JSON', String(store['cp.pw'] || '').startsWith('{'), store['cp.pw']);

// ⑥ 退出：两边都清
reset();
PW.write('xuanji', true);
PW.write('xuanji', false);
PW.clear();
ok('退出后 localStorage 干净', store['cp.pw'] === undefined);
ok('退出后 sessionStorage 干净', sess['cp.pw.s'] === undefined);

// ⑦ 坏数据不能把页面搞崩
reset();
store['cp.pw'] = '{坏掉的 json';
let crashed = false;
let got = null;
try { got = PW.read(); } catch (e) { crashed = true; }
ok('坏数据不抛异常', !crashed);
ok('坏数据当作没记住', got === '', got);

Date.now = realNow;
console.log(`\n  通过 ${pass}，失败 ${fail}`);
process.exit(fail ? 1 : 0);
