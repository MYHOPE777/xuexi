/**
 * 验一下 package.py 加密出来的 data.enc 能不能用浏览器那套算法解开。
 *
 * lock.js 用的是：PBKDF2-SHA256(密码, salt, 250000 次) → AES-256-GCM
 * Node 的 crypto 照做一遍，能解出 JSON 就说明 salt / iv / 密钥长度都对。
 *
 * 用法：node tools/check_enc.js <data.enc 路径> <密码>
 */
'use strict';

const fs = require('fs');
const crypto = require('crypto');

const file = process.argv[2];
const pw = process.argv[3];
if (!file || !pw) {
  console.error('用法: node tools/check_enc.js <data.enc> <密码>');
  process.exit(2);
}

const blob = JSON.parse(fs.readFileSync(file, 'utf8'));
if (!blob.__encrypted) {
  console.error('这个文件不是加密格式');
  process.exit(1);
}

const salt = Buffer.from(blob.salt, 'base64');
const iv = Buffer.from(blob.iv, 'base64');
const ct = Buffer.from(blob.ct, 'base64');   // Python 端把 16 字节 tag 拼在末尾

const key = crypto.pbkdf2Sync(Buffer.from(pw, 'utf8'), salt,
  blob.iter || 250000, 32, 'sha256');

let text;
try {
  const d = crypto.createDecipheriv('aes-256-gcm', key, iv);
  d.setAuthTag(ct.subarray(ct.length - 16));
  let out = Buffer.concat([d.update(ct.subarray(0, ct.length - 16)), d.final()]);
  if (blob.gz) out = require('zlib').gunzipSync(out);   // v2：先压后加密
  text = out.toString('utf8');
} catch (e) {
  console.error('解密失败：' + e.message);
  console.error('（密码不对？或者参数跟浏览器那边不一致）');
  process.exit(1);
}

const data = JSON.parse(text);
console.log('解密成功');
console.log('  课程      :', data.course);
console.log('  集数      :', (data.episodes || []).length);
console.log('  videoMode :', data.videoMode);
console.log('  第一集    :', (data.episodes || [])[0] && data.episodes[0].title);
const e0 = (data.episodes || [])[0] || {};
console.log('  videoWeb  :', e0.videoWeb || '(无)');
console.log('  hls       :', e0.hls || '(无)');
console.log('  明文字节  :', Buffer.byteLength(text, 'utf8'));
console.log('  密文字节  :', ct.length);
console.log('  是否先压  :', blob.gz ? `是（压到 ${(ct.length / (blob.rawBytes || 1) * 100).toFixed(0)}%）` : '否');
