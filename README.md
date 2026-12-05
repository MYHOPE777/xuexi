# 课程学习系统

把一堆录屏课程，变成**能边看边查、能复盘、能做笔记**的学习工具。

视频左边放，字幕右边跟，点一句话就跳过去；再自动生成总结、思维导图、问答卡片。

> 视频可以放在服务器上，也可以完全不放 —— 用户自己选本地文件，服务器只出文字。**一套 300 KB 的静态站就能跑起来。**

---

## 特性

**学习播放器**
- 左边视频 / 右边字幕，播放时自动高亮当前句
- 点任意一句直接跳转到那个时间点
- 字幕搜索、倍速、上一集下一集、学习状态标记
- 笔记存本地，可导出 Markdown

**AI 生成**
- 每集一句话总结 + 分段要点
- 思维导图（markmap 渲染）
- 问答卡片（可导出成 Anki 用的 CSV）
- 易错点清单

**复盘分析页**
- 数据看板：互动、停留、传播、转化指标
- 高频词云、语速曲线、内容结构占比、口头禅统计
- 逐段原文 + 时间轴跳转

**工程能力**
- 本地转写（faster-whisper）或云端转写（火山豆包 / 硅基流 / OpenAI / Groq）
- 转写结果按**内容指纹**缓存，改文件名、挪位置都不重转
- 自动转码成浏览器能播的 MP4（支持 NVENC 显卡加速）
- 批量选视频 / 选整个文件夹，自动认出每个文件是第几集
- 打开要输访问密码；需要真保密时可以把内容整块加密
- PWA，装到主屏幕后离线可用

---

## 快速开始

### 先装环境（一条命令）

**Windows**

```powershell
powershell -ExecutionPolicy Bypass -File setup.ps1
```

**macOS / Linux**

```bash
chmod +x setup.sh && ./setup.sh
```

脚本会检查 Python、装 ffmpeg、建虚拟环境、装依赖，最后自动跑一次体检。

### 然后开始用

```bash
# 网页管理后台（推荐，Windows / Mac 都一样）
./run.sh admin          # Windows: .\run.ps1 admin

# 或者纯命令行
./run.sh build          # 转码 + 转写 + 总结
./run.sh serve          # 起本地服务器看效果
```

第一步先把视频放进 `课程/` 目录（什么格式都行，会自动转码）。

默认用**本地模型**转写，不需要任何 API key。想用云端就加 `--asr cloud`。

---

## 管理后台（推荐用这个）

```bash
python admin.py --open          # 或 .\run.ps1 admin / ./run.sh admin
```

浏览器打开 `http://127.0.0.1:8800`，**Windows 和 Mac 完全一样**，不用装别的东西。

能做什么：

| 功能 | 说明 |
|---|---|
| **上传视频** | 点「上传视频」或直接拖文件进来，支持多选 |
| **一键处理** | 转码 → 转写 → 总结，实时看进度日志 |
| **改标题** | 每集标题、课程名，点进去就能改 |
| **改字幕** | 逐句编辑，点时间码还能调时间轴 |
| **改总结** | 一句话总结、关键词、分段要点、易错点，增删改都行 |
| **改导图** | 直接编辑 markmap 的 Markdown |
| **改卡片** | 问答增删改 |
| **改原始 JSON** | 想批量改的时候直接改 JSON，点「应用」 |
| **打包 / 部署** | 菜单里一键打包成静态站、上传到 COS |

改完按 **Ctrl+S** 保存，写回 `data.json`。

> 只监听 `127.0.0.1`，外面访问不到。

---

## 换电脑怎么办

依赖只有三样：**Python**、**ffmpeg**、几个 pip 包。

### 拿到的项目拷过去

```bash
# 新电脑上
git clone https://github.com/MYHOPE777/xuexi.git
cd xuexi

# 把视频放进去
mkdir courses  # 或者用已有的目录

# 装环境
./setup.sh              # Mac
.\setup.ps1             # Windows
```

### 环境体检

```bash
python doctor.py
```

它会逐项检查并告诉你缺什么，**缺什么直接给对应系统的安装命令**：

```
────────────────────────────────────────────────
系统
────────────────────────────────────────────────
✓ 操作系统  macOS  (arm64)
✓ Python    3.12.3

────────────────────────────────────────────────
ffmpeg（转码和抽音频要它）
────────────────────────────────────────────────
✗ 缺少 ffmpeg
   → brew install ffmpeg

────────────────────────────────────────────────
Python 包
────────────────────────────────────────────────
✓ requests          2.34.2   (核心)
✗ faster-whisper    没装      (本地识别) —— 可选
   → pip install -r requirements-asr.txt
```

### 依赖清单

| 文件 | 内容 | 什么时候要 |
|---|---|---|
| `requirements.txt` | `requests` | 必需 |
| `requirements-crypto.txt` | `cryptography` | 要加密打包时 |
| `requirements-asr.txt` | `faster-whisper` | 要本地识别时（约 200 MB） |
| `requirements-cos.txt` | `cos-python-sdk-v5` | 要部署到腾讯云时 |

### Windows / Mac 差异

| | Windows | macOS |
|---|---|---|
| 装 ffmpeg | `winget install Gyan.FFmpeg` | `brew install ffmpeg` |
| 虚拟环境路径 | `.venv\Scripts\python.exe` | `.venv/bin/python` |
| 设环境变量 | `setx ASR_API_KEY "xxx"` | `echo 'export ASR_API_KEY="xxx"' >> ~/.zshrc` |
| 快捷脚本 | `.\run.ps1 admin` | `./run.sh admin` |
| 显卡加速 | CUDA（要装 `nvidia-cublas-cu12` + `nvidia-cudnn-cu12`） | 不用管，Apple 芯片走 CPU 够快 |

**代码本身两边完全一样**，不用改任何东西。

---

## 需要什么

| 用途 | 东西 | 必需 |
|---|---|---|
| 转码 / 抽音频 | [FFmpeg](https://ffmpeg.org/download.html) | ✅ |
| 转写 | `pip install faster-whisper` | 二选一 |
| | 云端 API key（见下） | |
| AI 总结 | 任何兼容 OpenAI 协议的模型 | 可选 |
| 显卡加速 | NVIDIA 显卡 + CUDA | 可选 |

FFmpeg 要能在命令行直接调用（加进 PATH）。

---

## 工作流程

```
课程视频（任意格式）
      │
      ├─ ① 转码 ──→ MP4 (H.264)，浏览器能播
      │
      ├─ ② 抽音频 ──→ 16kHz 单声道 WAV
      │
      ├─ ③ 语音转文字 ──→ 带时间戳的句子列表
      │                    ├─ 本地：faster-whisper
      │                    └─ 云端：豆包 / 硅基流 / OpenAI / Groq
      │
      ├─ ④ 大模型总结 ──→ 要点 / 导图 / 卡片 / 易错点
      │
      └─ ⑤ 写进 data.json ──→ 网页读这个
```

转写结果会按 **`文件大小 + 时长 + 编码 + 分辨率`** 算一个指纹存进 `asr_cache/`。
**同一个视频改名、换目录，都不会重新转写。**

---

## 网盘里的 mov，转完再传回去

视频在百度网盘里，本机硬盘又小，一趟一趟手点很烦。用 `baidu_convert.py`：

```bash
# 全自动：下载一个 → 转 mp4 → 删本地 mov → mp4 传回原目录 → 下一个
python baidu_convert.py --src /课程/微客千川2 --backend bypy

# 先看看它打算干啥，不动手
python baidu_convert.py --src /课程/微客千川2 --backend bypy --dry
```

### 它一次只碰一个文件

```
① 看网盘里有没有同名 mp4   →  有就跳过（不会重复传）
② 算空间够不够              →  不够就停，不塞满磁盘
③ 下载这个 mov
④ 转成 H.264 mp4（显卡加速）
⑤ 校验：时长对不对、有没有视频流
⑥ 上传回网盘原目录
⑦ 核对云端大小              →  对不上就报错，原始 mov 不动
⑧ 删本地 mov                →  空间还回来
```

**关键：转出来的 mp4 没在云端确认好之前，原始 mov 绝不删。**
中途断了、断电了、网断了，重跑一次接着来，做过的不会重复做。

### 两种后端

| | 要配什么 | 能看哪些目录 |
|---|---|---|
| `local`（默认） | 什么都不用配 | 本机任意文件夹 |
| `bypy` | `pip install bypy`，再登录一次 | **只有「我的应用数据 / bypy」** |

**`local` 怎么用**：网盘客户端的下载目录就是它。

```bash
# 客户端里把课程下载到 E:\网盘下载，然后：
python baidu_convert.py --src "E:\网盘下载" --work "E:\网盘临时" --height 720 --crf 26
```

转好的 mp4 就躺在 `E:\网盘下载` 里，拖回网盘上传即可。

**`bypy` 怎么用**（真正全自动）：

```bash
pip install bypy
python -m bypy whoami      # 第一次：浏览器授权 → 粘回授权码
python baidu_convert.py --src /课程/微客千川2 --backend bypy
```

> ⚠️ bypy 只能看到网盘里 **`我的应用数据 / bypy`** 这个目录。
> 课程不在里面的话，先在网盘里把它挪进去（服务端移动，不耗流量）。

### 常用参数

```bash
--height 720 --crf 26     # 更小，课程录屏够用（默认 1080 / 23）
--delete-cloud-mov        # 云端那份 mov 也删掉（默认只删本地的）
--fast                    # 转完立刻删 mov，不等上传
--keep-mp4                # 本地 mp4 留着
--limit 1                 # 先试一个
--match 框架              # 只处理文件名含「框架」的
--work D:\临时            # 临时目录换到空间大的盘
```

> 为什么默认要「先上传、后删 mov」：转出来的东西万一有问题，原始 mov 还在。
> 想省空间就加 `--fast`，代价是原片早点没。

---

## 两种用法

### A. 视频放服务器上

```bash
python build.py --transcribe --summarize
python serve.py
```

局域网内打开 `http://你的内网IP:8000`，视频直接从服务器加载。
`serve.py` 支持 Range 请求，拖进度条没问题。

### B. 视频不放服务器（省成本）

用户自己下载视频到本地，网页只传文字。

```bash
python package.py --out dist        # 打包成 300 KB 的静态站
```

部署 `dist/` 到任何静态托管，用户打开后：

1. 点 **📁 选择本地视频**（可多选）
2. 或点 **📂 选择整个文件夹**（会递归扫子目录，Chrome 还能记住）
3. 自动认出每个文件是第几集，字幕立刻出现

**视频不经过服务器，流量费基本为 0。**

---

## 部署

先设个访问密码（不设也能用，只是谁拿到网址都能看）：

```bash
python setpass.py 你的密码
```

然后打个包，传上去：

```bash
python package.py --out dist
```

`dist/` 里只有几样东西：

```
index.html          review.html
sw.js               manifest.webmanifest
data.json           gate.json
robots.txt          assets/
README.txt
```

合计 **340 KB 左右**。

放到哪都行：

- Nginx / Apache（内网机器）
- GitHub Pages / Cloudflare Pages
- 阿里云 OSS / 腾讯云 COS 静态托管

> ⚠️ 必须通过 `http://` 或 `https://` 访问。直接双击 HTML 打开会因为浏览器的安全策略读不到数据。
> 想要双击可用，用 `python package.py --single-file`。

### 一键传到腾讯云 COS

```bash
python cos_deploy.py --check      # 先测连通
python cos_deploy.py              # 上传
python cos_deploy.py --prune      # 顺便删掉云端多余文件
```

会按文件类型自动设好缓存头 —— `sw.js` 和 `data.json` 设 `no-cache`，图片设长缓存。

密钥可以填在 `cos.json` 里，也可以走环境变量（某几项空着就用环境变量补上）：

```bash
COS_SECRET_ID / COS_SECRET_KEY / COS_BUCKET / COS_REGION / COS_DOMAIN
```

把密钥全放一个 `keys.env` 里，比往代码目录塞 `cos.json` 更省心 —— 换机器、备份代码都不用带着密钥文件跑。

### 改密码

**一条命令：**

```bash
python setpass.py 你的密码 --push
```

`--push` = 顺便重新打包 + 传到 COS。不带它就是只改本地文件，等你自己打包。

**它是怎么挡人的**

```
你输密码 → 浏览器拿密码算出一串指纹 → 跟 gate.json 里的指纹比
一样 → 放进去；不一样 → 提示密码不对
```

密码本身**存都存不下来**，`gate.json` 里只有一坨算出来的乱码。看源码也看不出密码是什么。

所以改密码只是换一个 **0.2 KB 的小文件**，跟课程数据一点关系都没有，几秒钟的事。

> **它挡得住谁、挡不住谁**
>
> 挡得住：随手点进来的人、聊天记录里翻到链接的人、搜索引擎和爬虫。
> 挡不住：知道 `data.json` 这个路径、会打开浏览器开发者工具的人 —— 他直接下那个文件就绕过去了。
>
> 课程内容不敏感，这样就够。真要连那种人也挡住，见下面「整块加密」。

顺手验一下（会开真浏览器，输错一次、输对一次）：

```bash
python tools/e2e_password.py 你的密码 旧密码
```

> 已经在看的人不用管 —— 浏览器里存着旧密码，会先试一次、失败、自动清掉，然后弹出输入框让你输新的。

### 想要更强的保密：整块加密

```bash
python package.py --password "密码"
```

这样 `data.json` 会被加密成 `data.enc`，**没有密码只能拿到一堆乱码**，知道路径也没用。

代价：改密码必须重新加密整块数据（因为密钥是密码现算出来的），也就是重新打包 + 重新上传 180 KB。改一次不痛，经常改就烦。

两种模式程序自动识别，不用配：有 `gate.json` 走门口密码，有 `data.enc` 走整块加密。

---

## 配置

全部通过环境变量，**不需要改代码**。

### 云端语音识别

**默认就是云端**，不用装任何本地模型。

**火山引擎豆包**（推荐，中文口语和直播话术识别效果好）

```bash
setx ASR_PROVIDER volcengine
setx ASR_API_KEY  "你的 API Key"
```

新版 API 只需要 `x-api-key` 一个头。老版账号（AppID + Access Token）再设一个 `ASR_APP_ID` 就行，代码自动选鉴权方式。

#### 两个版本，按需要选

| | 极速版 `flash` | 标准版 `standard` |
|---|---|---|
| 音频怎么给 | base64 塞进请求体 | **一个公网 URL**，服务端自己下 |
| 返回方式 | 同步，一次拿结果 | 异步，提交后轮询 |
| 单文件限制 | 2 小时 / 100 MB | **5 小时 / 512 MB** |
| 长音频 | 要切段 | **不用切，整段传** |
| 价格 | 4.5 元/小时 | **2.3 元/小时** |
| 额外依赖 | 无 | **要配一个对象存储** |

```bash
# 用极速版（默认，最省事）
setx ASR_TIER flash

# 用标准版（便宜一半，但要配 OSS）
setx ASR_TIER standard
```

也可以用命令行临时指定：

```bash
python build.py --transcribe --asr cloud --asr-tier standard
```

#### 标准版要配阿里云 OSS

标准版不吃 base64，它要一个**公网能访问的音频地址**，自己去下载。
所以先把音频传到 OSS，生成一个 1 小时有效的签名链接给它，识别完立刻删掉。

**为什么要用 OSS 做中转**：服务端在境内，链接必须国内能访问。
临时文件托管（`0x0.st` 之类）会把课程音频公开挂在网上，不行。

**配置步骤：**

```
① 开通 OSS      https://oss.console.aliyun.com
② 建一个 Bucket  地域选离你近的（如 oss-cn-hangzhou）
                 读写权限选「私有」就行 —— 签名链接照样能读
③ 创建 AccessKey  右上角头像 → AccessKey 管理 → 创建
④ 设环境变量
```

```bash
setx OSS_ACCESS_KEY_ID     "LTAI..."
setx OSS_ACCESS_KEY_SECRET "xxxx"
setx OSS_BUCKET            "你的bucket名"
setx OSS_ENDPOINT          "oss-cn-hangzhou.aliyuncs.com"
```

装一下依赖：

```bash
pip install -r requirements-oss.txt
```

**成本**：42 分钟的音频转成 mp3 约 20 MB，上传 + 删除，一个月跑几十集也就几分钱。

检查配好没：

```bash
python tools/check_standard.py
```

**其它服务商**

```bash
setx ASR_PROVIDER siliconflow   # 硅基流
setx ASR_PROVIDER openai        # OpenAI Whisper
setx ASR_PROVIDER groq          # Groq（便宜快）
setx ASR_API_KEY  "sk-..."
```

#### 还想用本地模型？

```bash
pip install -r requirements-asr.txt
python build.py --transcribe --asr local
```

但中文口语效果不如云端，而且慢 10 倍以上。**不推荐。**

### AI 总结

任何兼容 OpenAI 协议的服务：

```bash
setx LLM_API_KEY  "sk-..."
setx LLM_BASE_URL "https://api.deepseek.com"
setx LLM_MODEL    "deepseek-chat"
```

设完**开新终端**才生效。

---

## 常用命令

```bash
python build.py                          # 转码 + 读已有字幕
python build.py --transcribe             # 没有字幕的转写
python build.py --transcribe --asr cloud # 用云端转写
python build.py --summarize              # 生成总结 / 导图 / 卡片
python build.py --proofread              # 校对错别字（不动时间轴）
python build.py --overwrite-srt          # 换 ASR 时强制重认
python build.py --only 第02课            # 只处理文件名含这几个字的
python build.py --web-height 720 --crf 26  # 转成 720p 省空间

python serve.py --open                   # 起本地服务器
python serve.py --port 9000              # 换端口

python baidu_convert.py --src D:\网盘下载 --backend local   # mov 转 mp4 再传回去
python package.py --out dist             # 打包静态站
python package.py --single-file          # 单个 HTML，双击能用
python setpass.py 你的密码               # 设访问密码
python setpass.py 你的密码 --push        # 设密码 + 打包 + 上传，一条命令
python package.py --password "xxx"       # 换个更狠的：整块加密
```

---

## 适配别的行业

内置的词表和提示词是按 **抖音直播带货** 调的，换成别的行业要改三个地方：

| 位置 | 改什么 |
|---|---|
| `build.py` 的 `PROOF_PROMPT` | 校对提示词里的行业术语 |
| `assets/review.js` 的 `CAT.term` | 复盘页识别「术语密度」的正则 |
| `prompt.md` | 生成总结的提示词 |

其余部分（转码、转写、播放器、部署）都是通用的。

---

## 项目结构

```
build.py            构建流水线：转码 → 转写 → 总结 → 写数据
asr_cloud.py        云端语音识别（火山 / 硅基流 / OpenAI / Groq）
serve.py            本地服务器（支持 Range，拖进度条要用）
baidu_convert.py    网盘 mov → mp4 往返（下载/转码/删除/回传）
package.py          打包成静态站，可加密
setpass.py          改访问密码（一条命令）
publish.py          管理员一键：处理 + 校验 + 推送到 NAS
cos_deploy.py       上传到腾讯云 COS

index.html          学习播放器
review.html         复盘分析页
sw.js               Service Worker（离线缓存）
assets/
  app.js            播放器逻辑
  review.js         复盘页逻辑
  lock.js           访问密码 + 内容解密
  style.css         播放器样式
  review.css        复盘页样式

data.json           课程数据（字幕 / 总结 / 卡片）
data.demo.json      演示数据，没有课程时用它
gate.json           访问密码的指纹（不是密码本身，可以随便看）
pan.json            网盘下载地址（可选）
prompt.md           生成总结的提示词
tools/              排查和验证脚本
```

### 自检脚本

改完东西，跑这几个确认没坏：

```bash
python tools/verify_content.py <密码>          # 线上的数据和密码对不对得上
python tools/verify_lock.py                    # 字幕原文、音视频这些能不能被直接下载
python tools/e2e_password.py <新密码> <旧密码>  # 真浏览器走一遍：旧密码被拒、新密码能进
node   tools/test_crypto.js <密码>             # 整块加密模式下，两边算法对不对得上
python tools/audit_public.py                   # 扫一遍要提交的文件，看有没有漏出去的密钥、密码
```

想测线上站点，加个环境变量：

```bash
E2E_BASE=https://你的域名 python tools/e2e_password.py <密码>
```

---

## 常见问题

**视频拖进度条没反应？**
用 `serve.py` 起服务，别用 `python -m http.server` —— 后者不支持 Range 请求。

**`.mov` / `.mkv` 在安卓和 Windows 上播不了？**
HEVC 编码 + QuickTime 容器的格式，只有苹果设备原生支持。
跑 `python build.py` 会自动转成 H.264 的 MP4。

**页面能打开但没字幕？**
检查 `data.json` 和 `gate.json` 是不是都传上去了。用了 `--password` 整块加密的话，是 `data.enc`。

**更新了内容但用户看到的还是旧的？**
`sw.js` 或 `data.json` 的缓存头没设 `no-cache`。用 `cos_deploy.py` 上传会自动设好。

**字幕质量不满意？**
本地 whisper 对中文口语有天花板。换云端 ASR 会有明显提升 —— 尤其是数字、行业黑话、带口音的语音。

---

## License

[MIT](LICENSE)
