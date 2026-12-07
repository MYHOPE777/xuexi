/**
 * 本地测一下签名接口，不部署也能验。
 *
 * 用法（PowerShell，先把 keys.env 读进环境变量）：
 *   node tools/test_sign.js "media/weike/01 流量xxx.mp4"
 */
'use strict';

const path = require('path');
const fn = require(path.join(__dirname, '..', 'cloud', 'collect', 'index.js'));

(async () => {
  const key = process.argv[2] || '';
  if (!key) {
    console.error('缺少 key 参数');
    process.exit(2);
  }
  const r = await fn.main_handler({
    httpMethod: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ action: 'sign', keys: [key] }),
  });
  console.log('状态码:', r.statusCode);
  console.log('返回  :', r.body);
})();
