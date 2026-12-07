# 学习数据收集：部署说明

学员在网页上点术语的记录，现在默认存在**他自己浏览器里**，可以点「📊 导出学习记录」下载。
把 json 通过微信发给你，用 `merge_study_log.py` 合并就行 —— **这条路今天就能用，不需要服务器。**

如果想**自动汇总**（学员不用发文件，你在后台就能看到），需要一个接收端。
下面是最省事的做法：一个云函数，5 分钟部署完。

---

## 为什么不直接在前端调 DeepSeek / 直接写 COS

```
· 前端放 API key = 把密钥送给每一个访问者
· COS 静态网站只能读不能写，浏览器直接 PUT 需要签名
· 所以必须有个中间人：云函数
```

---

## 部署（腾讯云云函数 SCF）

### 前提

云函数的密钥权限和 COS 是分开的。现在 `keys.env` 里那把只能操作 COS，
调 SCF 会报 `UnauthorizedOperation`。

两个办法二选一：

**A. 给现有密钥加权限**（推荐，一次搞定）

```
腾讯云控制台 → 访问管理 → 用户 → 找到这把密钥所属的子用户
→ 关联策略 → 搜索 QcloudSCFFullAccess → 勾上
```

**B. 直接用控制台建，不走 API**

不用改权限，见下面「控制台建法」。

---

### 控制台建法（最简单，不用命令行）

```
1. 打开 https://console.cloud.tencent.com/scf
2. 新建函数 → 选「从头开始」
      函数名    course-collect
      运行环境  Nodejs18.x
      地域      和 COS 桶一样（ap-chengdu）
3. 把 cloud/collect/index.js 的内容整段粘进「函数代码」
4. 左边「依赖管理」→ 添加依赖：cos-nodejs-sdk-v5
   （或者上传一个带 node_modules 的 zip）
5. 环境变量：
      COS_BUCKET   = 你的桶名（cos.json 里的 bucket）
      COS_REGION   = ap-chengdu
      LOG_PREFIX   = study-logs/
      ALLOW_ORIGIN = https://xuexi.bzfeicui.com
6. 函数配置 → 执行角色：要给「QcloudCOSDataFullControl」或自定义的可写 COS 策略
7. 触发器 → 添加「API 网关触发器」
      请求方法  POST（同时勾 OPTIONS）
      拿到一个形如 https://xxxx.apigw.tencentcs.com/release/
8. 把这个地址填进 keys.env：
      STUDY_LOG_URL=https://xxxx.apigw.tencentcs.com/release/
9. 重新打包上传网页：
      python package.py && python cos_deploy.py --prune
```

---

### 命令行部署（权限批下来之后）

```powershell
python deploy_scf.py --check          # 先看有没有权限
python deploy_scf.py --deploy         # 部署
```

---

## 数据长什么样

函数每天每个学员存一个文件：

```
study-logs/2026-12-07/a1b2c3d4.json

{
  "sid": "a1b2c3d4",
  "at": "2026-12-07T06:12:00.000Z",
  "hits":    { "ecpm": { "term": "eCPM", "n": 9, "eps": ["01","05"] } },
  "missing": { "麻比": { "term": "麻比", "n": 4, "eps": ["07"] } }
}
```

`sid` 是前端随机生成的一串字符，**不含任何个人信息**（没收手机号、没收设备号）。

同一个学员同一天多次上报会**覆盖**，所以文件数 = 学员数 × 天数，不会爆炸。

---

## 分析

把桶里的 `study-logs/` 整个下下来，然后：

```powershell
python merge_study_log.py --dir 下载的目录
```

会输出：

```
查得最多的词：
   次数   人数  级别    词 / 涉及的集
     22    2   基础    千次   01、02、05、07
     14    2   进阶    eCPM   01、02、05

⚠ 术语表里没有、但学员查了的词：
     6 次  麻比
     3 次  黄线

★ 建议单独讲一节的（多人反复查）：
   · 千次   2 人查过，共 22 次
   · eCPM   2 人查过，共 14 次
```

同时写一份 `学情报告.md`。

**查得最多、且多人都查的词 = 大家都陌生**，这时候开一场公开课，比每个人各自去查高效得多。

---

## 先不部署也能用

不部署云函数，学员照样能学，只是记录只在本地：

```
学员点「📊 导出学习记录」→ 下载 json → 微信发给你
你攒几个之后 → python merge_study_log.py 学习记录*.json
```

差别只是「手动收」和「自动收」。
