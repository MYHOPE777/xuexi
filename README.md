# 课程播放器

把一堆录播视频变成**能听、能查、能复习**的课程库。

视频转码成人人能播的 mp4 → 语音识别成字幕 → AI 整理成两个视角的笔记 → 网页上看、飞书上留档。

---

## 三分钟上手

### 现在这套东西在哪

```
网页      https://xuexi.bzfeicui.com        （密码在 keys.env 的 SITE_PASSWORD）
飞书      15 篇课程笔记
本地视频  E:\转码完成\                       15 个 mp4，34 GB
字幕      字幕\                              15 个 srt + txt
原始数据  data.json                         字幕、总结全在里面
```

### 想加新课程：一条命令

```powershell
python import_course.py --src "E:\新课程"
```

它会依次干完七件事，中间不需要你管：

```
① 转码        mov/hevc → 720p mp4（显卡，2 路并发）
② 识别        阿里云 Qwen，出字幕
③ 整理        DeepSeek，出运营视角 + 主播视角
④ 改名        按内容起名字，顺便把章节里的顺序排对
⑤ 跨课对照    找出跟已有课程说法不一致的地方
⑥ 网页        打包 + 传到腾讯云
⑦ 飞书        一集一篇推上去
```

不想跑某一步就关掉：

```powershell
python import_course.py --src "E:\新课程" --no-feishu    # 不推飞书
python import_course.py --src "E:\新课程" --dry          # 只看看会做什么
```

**或者更省事**：双击 `一键启动-Windows.bat` → 选 **A 导入新课程** →
把目录拖进窗口，回车。

> 注意：网盘还没下载完的文件（后缀 `.baiduyun.p.downloading`）会被跳过。
> 等下载完再跑，不然只入库了一部分。

### 片段被切碎了？先合并

录屏软件经常把一节课切成好几个文件。先看一眼会怎么合：

```powershell
python merge_plan.py --src "E:\课程"          # 只看
python merge_plan.py --src "E:\课程" --do     # 真合，输出到 源目录\_合并
```

它按文件名里的开始时间排序，算每个文件的 [开始, 结束]，
上一个结束到下一个开始间隔 ≤ 5 分钟的算同一场，拼成一集。

**时间上重叠的文件不合并** —— 那是重复录制（手机录一遍、电脑又录一遍），
拼起来内容会重复。会单独标出来让你判断。

合并后对这个目录跑 import_course.py 就行。

### 疑似录了两遍？字幕出来再查

合并和查重是两回事：

```
时间上连续   →  merge_plan.py 拼成一集
时间上重叠   →  不拼（会重复），但可能是同一节课录了两遍
```

时间重叠的到底是不是重复，**要看字幕才能确定**。识别完之后：

```powershell
python dedupe_episodes.py            # 只看报告
python dedupe_episodes.py --drop     # 确认了再删
```

它拿两集的字幕比，算「包含度」——A 的碎片有多少比例出现在 B 里。

```
≥ 85%   几乎肯定是同一节课录了两遍，建议删掉短的
60~85%  高度相似，可能重复，也可能老师在相邻两段重讲了同一件事
        —— 这个不自动删，你自己判断
```

阈值是拿真数据试出来的：同一门课连续两段讲同一个主题能到 78%，
那不是重复，是老师重讲。真正的重复录制会高得多。

**查重不花钱** —— 只比本地字幕，不调模型。

### 想一步步来

```powershell
# ① 转码 + 识别 + 整理    （三个一次性做完）
python pipeline.py --src "D:\新课" --out "E:\转码完成"

#    默认 720p crf26 + 并发（转码 2 路、识别 4 路）
#    实测 10 小时课程约 45 分钟跑完
#    想要 1080p：加 --height 1080 --crf 23（慢 2.5 倍，文件大 3 倍）

# ② 跨课对照    （把新课的说法和已有的比一遍，找矛盾）
python cross_check.py

# ③ 推飞书
python feishu_push.py
```

三条命令跑完，网页和飞书都有了。

---

## 每一步在干什么

```
源视频 .mov/.mp4
      │
      │ ① 转码   显卡硬解硬编，10bit HEVC 也能转成通用 mp4
      ↓
  E:\转码完成\*.mp4
      │
      │ ② 识别   阿里云 Qwen-Audio-ASR，23 倍速，带词级时间戳
      ↓
  data.json 里的 cues（每句都有起止秒数）
      │
      │ ③ 整理   DeepSeek，同一集出两份：运营视角 + 主播视角
      ↓
  data.json 里的 ai
      │
      ├──→ 网页     本地选视频文件，字幕自动对上
      ├──→ 飞书     每集一篇，含原文、总结、跨课对照
      └──→ 字幕\    每集一个 srt，能拖进剪映
```

---

## 转码参数错了怎么办

源文件转完就删了，万一参数选错（比如 720p 字幕看不清想要 1080p），
得有办法查和补。

**三样东西留底：**

```
data.json 每集里的 transcode 字段
    这一集用的什么参数（高度、crf、编码器）、源文件叫什么、多大

_源文件清单.json
    删过哪些源文件、原来在哪个目录、什么时候删的
    → 照着这个名单去网盘重下

show_transcode.py
    把它们列出来
```

```powershell
python show_transcode.py              # 全部参数
python show_transcode.py --mismatch   # 只看跟大多数不一样的
python show_transcode.py --sources    # 看删掉的源文件清单
```

**参数变了会提醒**：同一批跑的时候，如果这次的参数跟上一批不同，
开跑前会说出来：

```
! ⚠ 参数跟上一批不一样：
       上一批  720p  crf 26  nvenc
       这一批  1080p  crf 23  nvenc
       如果只是想统一，忽略这句就行
```

这样不会稀里糊涂混进两种参数，以后整理时才发现。

**真后悔了怎么办：**

```powershell
python show_transcode.py --mismatch    # 看哪几集参数不对
python show_transcode.py --sources     # 看要重下哪些源文件
# 从网盘重下 → 用对的参数重跑
```

或者第一次跑新课程时直接加 `--keep-video`，源文件全留着，
看过效果满意再手动删。

## 磁盘：边转边删

转完一集就把它的源文件删掉，不等全部跑完。

```
原来：全部转完 → 全部识别 → 最后才删
      峰值要同时放 29 GB 源 + 10 GB 产出 = 39 GB

现在：转完一个删一个
      峰值只有「剩下的源 + 已产出」，两批不会叠在一起
```

跑的时候每个文件的完成行会带上腾出来的空间：

```
✓ [1/21] 片段1.mov   446 MB｜25.2 分钟｜H264 8bit 720p｜已删源 1572 MB
```

不放心就先加 `--keep-video`，源文件留着不删。

> 有一个坑要注意：主循环还要 probe 源文件来取时长写进 data.json。
> 源文件提前删了 probe 就失败，时长会写成 0，网页上全是 0 分钟。
> 所以现在主循环改成「源文件没了就 probe 转好的 mp4」。

## 速度实测

同一台机器（i5-12490F + RTX 3070），同一段 1080p 30fps 视频转 120 秒：

| 设置 | 速度 | 输出 | 说明 |
|---|---|---|---|
| CPU（libx264） | 3.2× | 38 MB | 不用显卡 |
| 1080p crf23 `tune hq` + AQ + lookahead | 6.9× | 91 MB | 原来默认，慢 |
| 1080p crf23 `preset p1` | 23.5× | 115 MB | 快但文件大 |
| **720p crf26（现在默认）** | **15.4×** | **27 MB** | 又快又小 |

并发实测（4 个 120 秒片段）：

| | 转码阶段 | 识别阶段 | 总 |
|---|---|---|---|
| 全串行 | 33 秒 | 21 秒 | 54 秒 |
| 转码 2 路 + 识别 4 路 | 32 秒 | **6 秒** | **39 秒** |

**结论：并发只对识别有效（3.7 倍），对转码没用** ——
NVENC 是显卡上一块固定的编码芯片，一个任务就能吃满，
开两个只会互相抢，实测 1 路 33.5 秒、2 路 31 秒，几乎没区别。

真正的提速来自 720p：**6.9× → 15.4×，文件还小 3 倍**。

## 新手看不看得懂：术语表 + 点开就解释

课里到处是「千次」「eCPM」「A3」「7-3」这种词，新手根本接不上。
所以把 40 集里出现的专业词一次性查好，存成 `glossary.json`：

```powershell
python build_glossary.py              # 全量生成（281 个词）
python build_glossary.py --add "新词"  # 补一个
python build_glossary.py --missing    # 看还缺哪些
```

每个词长这样：

```json
{
  "term": "拉流",
  "aliases": ["引流", "拉流量"],
  "level": "基础",
  "short": "想办法把更多人拉进直播间",
  "detail": "拉流指通过投广告、发短视频、憋单、福袋等方式给直播间带人…",
  "official": "",
  "inCourse": "开播第一阶段要做的事"
}
```

**网页上自动高亮**：基础词蓝色，进阶词橙色，点一下就弹解释。

**为什么不在线查**：网页是纯静态的，把 DeepSeek 的 key 放前端等于送人。
所以术语离线生成，前端只查表 —— 零延迟、零费用、不需要服务器。

**没收录的词**：弹窗会说明并记进本地清单，下次 `build_glossary.py` 自动带上。

**学员点了什么会记下来**（localStorage），可以导出：

```js
CpTerm.exportLog()   // { hits: {词: {n: 次数, eps: [集号]}}, missing: {...} }
```

点了很多次的词 = 大概率是没听过的概念，可以拿去开公开课讲。

## 纯音频课：视频换成音频

有的课画面没内容（老师在台上讲话），视频流纯属浪费空间和流量。

```powershell
python build_audio.py sds --dry             # 看看会转成什么
python build_audio.py sds                   # 转码，不动原文件
python build_audio.py sds --delete-source --yes   # 验证通过后删原 mp4
python build_audio.py sds --upload          # 传到 COS，data.json 写 audio 地址
```

实测（扫地僧那门 15.24 小时）：

```
1658 MB 的 mp4  →  423 MB 的 m4a（AAC 64k 单声道）   25.5%
5 集时长差全部 0.00 秒
```

安全措施：

```
· 转完先比时长，差超过 2 秒算失败
· 全部成功之后才删原文件
· 删之前把清单写进 _音频转换记录.json，删错了能查
```

转完 `data.json` 里会多两个字段：

```json
{ "audio": "https://xuexi.bzfeicui.com/media/sds/01 ….m4a",
  "audioWeb": "E:/转码完成/…/01 ….m4a" }
```

`audio` 是公网地址（会打包上线），`audioWeb` 是本机路径（上线前会被抹掉）。

播放器检测到 `audio` 就直接播，用户不用选文件 —— **手机上也能直接听**。

COS 上这些文件放在 `media/<课程id>/`，`cos_deploy.py --prune` 不会删它们。

## 学情报表：https://xuexi.bzfeicui.com/report

一条命令刷新线上报表：

```powershell
python report.py --publish
```

它会：拉 COS 上的记录 → 算好汇总 → 打包网站 → 上传。

报表上能看到：

```
总览      多少学员、查了多少次、多少天
建议讲    多人反复查的词（最该开课讲的）
排行      查得最多的词，带条形图
未收录    术语表里没有、但学员查了的
趋势      每天的查询量
按集      哪几集的术语被查得多（说明概念密集）
```

**为什么要先生成再上传**：COS 静态网站能读单个文件，但不能列目录。
页面没法自己去 `study-logs/` 里翻有哪些文件，所以在本机算好一份
`report_data.json`，页面只读这一个。

只看看不发布：

```powershell
python report.py            # 生成本地文件
python report.py --dry      # 只打印，不写
```

## 学员学情：查得最多的词就是要讲的东西

学员点术语的记录存在浏览器本地，可以导出：

```
侧边栏「📊 导出学习记录」→ 下载一个 json
```

把几个学员的 json 收上来，合并分析：

```powershell
python merge_study_log.py --dir 学习记录/
```

输出：

```
查得最多的词：
   次数   人数  级别    词 / 涉及的集
     22    2   基础    千次   01、02、05、07
     14    2   进阶    eCPM   01、02、05

⚠ 术语表里没有、但学员查了的词：
     6 次  麻比

★ 建议单独讲一节的（多人反复查）：
   · 千次   2 人查过，共 22 次
```

同时写一份 `学情报告.md`。

**多人反复查的词 = 大家都陌生**，开一场公开课比每个人各自去查高效得多。

### 想自动汇总？要加个云函数

不想每次手动收 json，就需要一个接收端。代码和部署步骤都写好了：

```
cloud/collect/index.js     腾讯云云函数（Node 18）
cloud/collect/DEPLOY.md    部署步骤（控制台 5 分钟，或命令行）
deploy_scf.py              命令行部署 / 查权限
```

**但现在跑不了** —— `keys.env` 里那把密钥只能操作 COS，
调云函数接口会报 `UnauthorizedOperation`。要去控制台给子用户加
`QcloudSCFFullAccess` 策略。

不改权限也行 —— 控制台建函数不需要 API 权限，步骤见 DEPLOY.md。

**不部署也完全能用**，只是「手动收 json」和「自动收」的区别。

## 手机上看：视频能收起

手机屏幕小，但大部分课**其实不用看画面，听就行**。点播放条上的 📻：

```
收起后：视频隐藏，字幕和总结占满整屏
        声音继续放（<video> 元素保留，只是不显示）
        再点 🎬 展开
```

选择记在本地，下次进来还是收起的。

## 视频在自己硬盘上：只选一次文件夹

微客那门 44 GB 视频没上云（太大），网页要靠你自己磁盘上的文件。
第一次要选一次文件夹，之后**不用再翻**。

为什么不能真的「零点击」：Chrome 的规矩是「文件授权的有效期 = 这次页面打开期间」。
你换一门课 = 页面重新打开，授权作废。这是浏览器的规定，网页绕不过去。
但**文件夹本身是记住的**，所以只需要点一下确认。

看到的应该是这个：

```
中间那块（没视频时）：
  接着用上次那个文件夹就行
  点下面蓝色按钮，不用再翻文件夹
  ┌─────────────────────────┐
  │ 上次用的文件夹：微客千川     │
  │   📂 继续用这个文件夹      │   ← 点这个
  └─────────────────────────┘
     📁 选择本地视频
     📂 选择整个文件夹
```

点蓝色按钮 → 浏览器问一句「允许查看文件吗」→ 允许 → 40 集自动对上，进度接着上次。

左边抽屉底部也有一个 `📂 继续用「微客千川」`，同一个功能。

几个细节：

| 情况 | 会怎样 |
|---|---|
| 同一门课里刷新页面 | 多半直接接上，连按钮都不出现 |
| 换到别的课再换回来 | 出现蓝色按钮，点一下就好 |
| 蓝色按钮没出现 | 说明浏览器把记录清了 → 只能再选一次，之后又记住 |
| 文件夹改名/挪走了 | 点了会说恢复失败 → 重新选一次 |
| 换了另一门本地视频课 | 每门课各记各的，互不干扰 |

## 视频放云上：一条链接谁都能开（推荐）

不装任何软件、不用选文件夹、手机电脑同事全都能开 —— 代价是按流量付费。

**先把视频压小**（这一步决定了长期花多少钱）：

```powershell
# 45 GB → 约 12 GB，40 分钟（显卡编码，19 倍速）
python make_small.py --course weike --out E:\weike-720p
```

实测规格 `720p / 24fps / cq28 / 声音 64k 单声道`，手机上跟原件几乎看不出区别。
每小时体积从 1.9 GB 降到 0.5 GB，流量费从 0.96 元/小时降到 0.25 元/小时。

**传上去**：

```powershell
python upload_media.py --course weike --dir E:\weike-720p
# 分片 + 4 线程；已经传过的比大小跳过，中断了重跑就行
```

落到 `media/weike/` 下。这个前缀在 `cos_deploy.py` 的 `PROTECTED` 名单里，
`--prune` 不会删它。

**把地址写进课程数据**：

```powershell
python build_courses.py weike --media-url https://xuexi.bzfeicui.com
python cos_deploy.py --prune
```

改完 `data.json` 里每集就带上了 `https://xuexi.bzfeicui.com/media/weike/01%20….mp4`，
`videoMode` 变成 `server` —— 点开就播，**不再提示选文件夹**。

> 电脑上想看清原件怎么办？照旧选文件夹就行：
> 本地文件优先级高于云地址，选了就放本地那份 1080p。

**顺带说钱**（按存储 0.118、出网 0.5 元/GB 算）：

| | 存储/月 | 看 1 小时 | 全课看一遍 |
|---|---|---|---|
| 原件 45 GB | 5.4 元 | 0.96 元 | 22.8 元 |
| **压到 720p 12 GB** | **1.4 元** | **0.25 元** | **6.0 元** |

## 别让人白嫖流量：私有 + 签名 + 防盗链

`media/` 下的视频音频是**私有读**的：直接拼地址会 403，必须带签名。

```
浏览器 → 云函数（POST {action:"sign", keys:[...]}）
       → 拿到带 q-signature 的地址（6 小时有效）
       → <video> 用这个地址播
```

签名逻辑在 `assets/app.js` 的 `mediaUrl()`，云函数在 `cloud/collect/index.js`
的 `handleSign()`。改了有效期就改函数环境变量 `SIGN_EXPIRE`（秒）。

上传时自动带上私有权限：

```powershell
python upload_media.py --course weike --dir E:\weike-720p     # 默认 ACL=private
python tools/set_media_private.py --course weike              # 补救已有的对象
python tools/set_media_private.py --course weike --public     # 后悔药
```

**Referer 防盗链**（挡「别人把地址嵌到自己网页里」）需要在控制台点一下，
因为现在的密钥只有数据权限，改不了桶配置：

```
COS 控制台 → 你的桶 → 安全管理 → 防盗链
  状态        启用
  名单类型    白名单
  域名        *.bzfeicui.com
  空 Referer  允许        ← 必须允许，否则地址栏直接打开会被拦
```

有 `QcloudCOSFullAccess` 权限的话也可以跑 `python tools/set_referer.py --domains '*.bzfeicui.com'`。

## 彻底的解法：站和视频搬到同一台机器（NAS）

上面那个「点一下」已经是网页能做到的极限了 —— 因为文件和网页不在同一个源。
**想彻底不用点，就把它们放到一起。**

```powershell
python build_courses.py --nas E:\学习站-nas      # 另外打一份，视频填站内相对地址
```

它会生成一个自包含的文件夹：网页 + `weike/media/` 里 40 个视频（用**硬链接**，不占额外磁盘）+ `sds/media/` 里 5 个音频。

拷到 NAS，用 `deploy/nas/` 里的 nginx 配置起一个容器，浏览器打开 `http://NAS的IP:8080/` ——
**点开就播，一次都不用选文件夹。**

详细步骤（绿联 UGOS 点哪里、远程访问怎么配、出问题看哪张表）见
[deploy/nas/部署清单.md](deploy/nas/部署清单.md)。

## 给复盘工具 / 投流系统的数据包

```powershell
python export_api.py            # 生成 api/
python export_api.py --no-rules # 不重新抽规则（省钱）
```

```
api/index.json      元信息 + 各文件 sha256
api/episodes.json   每集结构化数据（时间轴、双视角要点、原话）
api/rules.json      判定规则：if → then → action
api/glossary.json   术语
api/conflicts.json  跨课分歧
```

`rules.json` 是重点，每条长这样：

```json
{
  "id": "r002",
  "if": "用户互动中 10 个人里精准用户少于 2 个",
  "then": "互动人群不精准，真实精准用户占比低",
  "action": "检查话术是否触达精准人群，调整话术吸引更多精准用户",
  "kind": "阈值",
  "confidence": "多源一致 | 单源 | 有分歧",
  "sources": [{"ep": "01", "t": 351, "quote": "10个人互动里至少有两个是精准的…"}],
  "conflicts": ["曝光精准区间"],
  "usageNote": "仅作提醒依据，不自动执行；点开 sources 可核对原视频"
}
```

**定位：提醒用，不自动执行。**

- 每条都带 `sources`，人能点回原视频核对
- `confidence` 标了是几个来源说的
- 标了 `conflicts` 的表示不同课说法不一致，**不能当硬标准**

## 两个视角是什么意思

同一个老师讲课，**投手和主播关心的完全是两回事**。

| | 运营视角 | 主播视角 |
|---|---|---|
| 谁看 | 投手、运营 | 主播、场控 |
| 关心 | 流量结构、人群标签、出价、指标阈值 | 什么时机说什么、怎么接、冷场怎么救 |
| 例子 | 「曝光 7~11 是极度精准，20 以上标签就飞了」 | 「没人拍就说『我看到李哥明哥已经下了，我老慌啊』」 |

网页上有个切换按钮，飞书上分成两个大章节。

---

## 跨课对照是什么

不同的课讲同一个概念，说法经常不一样。学员听到哪集信哪集，这是真问题。

`cross_check.py` 把 15 集里的具体断言抽出来，按主题归类，标出三种状态：

```
✓ 一致      数字、区间、标准都对得上
~ 部分一致   大方向一样，具体数值有出入
⚠ 矛盾      同一个问题给了互相冲突的结论
```

实测 15 集找出 16 个跨集主题，其中 **8 个矛盾**。比如：

```
⚠ ROAS 调整   第04集说一天最多两次
              第05集说 4 小时只能一次
              第06集说以 25% 比例调

⚠ 停留标准    第04集说前三秒看粘性
              第08集说 38~45 秒
              第11集说 0~5 秒
```

**不给「置信度 87%」这种数字** —— 那是编的。只把双方原话和时间戳都摆出来，自己判断。

---

## 文件说明

### 入口

| 文件 | 干什么 |
|---|---|
| `pipeline.py` | 一条龙：转码 → 识别 → 整理 → 写 data.json |
| `cross_check.py` | 跨课对照，找矛盾 |
| `feishu_push.py` | 把 data.json 推成飞书文档 |
| `export_srt.py` | 导出 srt / txt |
| `package.py` | 打包成能上传的静态站 |
| `cos_deploy.py` | 传到腾讯云 COS |
| `admin.py` | 网页管理后台（改标题、章节、密码） |
| `serve.py` | 本地起服务器看效果 |
| `doctor.py` | 环境体检 |

### 底层

| 文件 | 干什么 |
|---|---|
| `build.py` | 老的完整流程（转码/转写/总结/提示词都在这里） |
| `batch_convert.py` | 批量转码，被 pipeline 复用 |
| `asr_cloud.py` | 云端识别，支持 Qwen 和火山 |
| `asr_funasr.py` | 本地识别（不联网，兜底用） |
| `feishu_doc.py` | 飞书接口封装 |
| `envfile.py` | 读 keys.env |

### 网页

```
index.html          播放器
review.html         复盘页
admin.html          管理后台
assets/app.js       播放器逻辑
assets/lock.js      密码门
assets/style.css    样式
sw.js               Service Worker（离线缓存）
```

### 数据

| 文件 | 内容 | 进仓库吗 |
|---|---|---|
| `data.json` | 全部课程数据（字幕 + 总结） | ❌ |
| `cross.json` | 跨课对照结果 | ❌ |
| `gate.json` | 密码哈希 | ❌ |
| `keys.env` | 所有密钥 | ❌ |
| `data.demo.json` | 空壳演示数据 | ✅ |
| `字幕\` | 导出的 srt / txt | ❌ |

---

## 密钥

全在 `keys.env`，脚本自动读。换机器拷这一个文件就够。

```ini
# 识别
ASR_PROVIDER=qwen
ASR_API_KEY=sk-...
QWEN_ASR_MODEL=qwen-audio-3.1-asr-flash
QWEN_ASR_SEG=280
ASR_HOTWORD=话术 逼单 拉流 千次 罗盘 洗透 封单
ASR_CONTEXT=这是一节抖音千川投放、直播间话术课

# 总结
LLM_API_KEY=sk-...
LLM_MODEL=deepseek-chat

# 飞书
FEISHU_APP_ID=cli_...
FEISHU_APP_SECRET=...
FEISHU_WIKI_TOKEN=...

# 腾讯云 COS（部署网页）
COS_SECRET_ID=...
COS_SECRET_KEY=...
COS_BUCKET=...
COS_REGION=...
COS_DOMAIN=https://...

# 网站密码
SITE_PASSWORD=xuanji
```

`*.env` 和 `keys.env` 都在 `.gitignore` 里，不会被推到 GitHub。

---

## 踩过的坑（免得再踩）

**转码**
- `.mov` 只是壳，里面的编码才是关键。HEVC **10bit** 才是真放不了的原因，跟壳无关
- `-hwaccel_output_format cuda` 加 `hwdownload` 会报 `Invalid output format nv12`（10bit 解出来是 p010）
- 输出到 `.part` 临时文件时必须显式 `-f mp4`，否则 ffmpeg 不认扩展名

**Qwen 识别**
- `parameters.format` 是必填，漏了报 `UNSUPPORTED_FORMAT: format is empty`，看这句根本猜不到
- 单次请求音频不能超 **300 秒**，报 `AUDIO_DURATION_TOO_LONG`
- audio 字段的写法文档没给全：`{"type":"input_audio","input_audio":{"data":"data:audio/mpeg;base64,..."}}`

**飞书**
- wiki token ≠ doc token，要先查 `/wiki/v2/spaces/get_node`
- 文档**不能被删空**，最后一个块删不掉
- **标题块改不了**，`update_heading1_elements` 一律 `1770001`
- 新建文档子块是 0 个，直接写正文的话第一个标题会卡死在首块，永远改不掉
  → 解决：先塞一个零宽字符占位

**DeepSeek**
- `max_tokens` 上限 8192。长课的双视角 JSON 会超，超了就从中间断掉
- JSON 截断时 `extract_json` 会按括号栈倒序补齐抢救，能保住完整的部分

**Windows**
- `.bat` 里有中文会解析失败 → `.bat` 只放 ASCII，中文放 `.ps1`
- `.ps1` 必须带 BOM，否则 PowerShell 5.1 按 GBK 读会乱
- `os.path.relpath` 跨盘符抛 `ValueError` → 用 `show_path()` 包一层

---

## 授权

MIT
