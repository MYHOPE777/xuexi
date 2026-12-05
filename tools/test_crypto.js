// 用 Node 的 Web Crypto 验证：Python 加密的数据能不能用同样算法解开
//
// 用法：node tools/test_crypto.js <密码> [data.enc 路径]
//   不传密码会提示用法（仓库是公开的，密码不写进代码）
//   不传路径默认读 dist/data.enc
const fs = require('fs');
const path = require('path');

const PW = process.argv[2];
if (!PW) {
  console.log('');
  console.log('  用法：node tools/test_crypto.js <站点密码> [data.enc 路径]');
  console.log('  密码不会存进代码，每次都要传。');
  console.log('');
  process.exit(1);
}

const encPath = process.argv[3]
  ? path.resolve(process.argv[3])
  : path.join(__dirname, '..', 'dist', 'data.enc');

const blob = JSON.parse(fs.readFileSync(encPath, 'utf8'));
const b64ToBuf = b64 => new Uint8Array(Buffer.from(b64, 'base64'));

async function decrypt(password) {
  const baseKey = await crypto.subtle.importKey(
    'raw', new TextEncoder().encode(password), 'PBKDF2', false, ['deriveKey']
  );
  const key = await crypto.subtle.deriveKey(
    { name: 'PBKDF2', salt: b64ToBuf(blob.salt), iterations: blob.iter, hash: 'SHA-256' },
    baseKey,
    { name: 'AES-GCM', length: 256 },
    false,
    ['decrypt']
  );
  const plain = await crypto.subtle.decrypt(
    { name: 'AES-GCM', iv: b64ToBuf(blob.iv) },
    key,
    b64ToBuf(blob.ct)
  );
  return JSON.parse(new TextDecoder().decode(plain));
}

(async () => {
  console.log(`  文件：${encPath}`);
  console.log('  blob 参数：');
  console.log(`    alg=${blob.alg}  kdf=${blob.kdf}  iter=${blob.iter}`);
  console.log(`    salt=${blob.salt.length} 字符  iv=${blob.iv.length} 字符  ct=${blob.ct.length} 字符`);
  console.log('');

  console.log('  ① 用你给的密码解：');
  try {
    const d = await decrypt(PW);
    console.log(`    ✓ 成功   课程="${d.course}"   集数=${d.episodes.length}`);
    d.episodes.forEach(e => {
      console.log(`      第${e.id}集 ${e.title}  字幕 ${e.cues?.length || 0} 句  总结 ${e.ai?.sections?.length || 0} 段`);
    });
  } catch (e) {
    console.log('    ✗ 失败:', e.message);
    console.log('    密码不对，或者 data.enc 是别的密码加密的。');
    process.exit(1);
  }

  console.log('');
  console.log('  ② 用错误密码 "__wrong__" 解（应该失败）：');
  try {
    await decrypt('__wrong__');
    console.log('    ✗ 竟然解开了 —— 加密有问题！');
    process.exit(1);
  } catch (e) {
    console.log('    ✓ 正确拒绝（AES-GCM 校验失败，解不出明文）');
  }

  console.log('');
  console.log('  ══ 加密链路验证通过 ══');
  console.log('  爬虫拿到 data.enc 也只能看到 base64 乱码');
})();
