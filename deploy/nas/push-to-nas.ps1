# 把做好的 NAS 站点同步到绿联 NAS
#
# 用法（在 Windows 上执行）：
#   # 全量（第一次，45 GB，千兆网约 10~15 分钟）
#   powershell -ExecutionPolicy Bypass -File deploy\nas\push-to-nas.ps1 `
#       -Nas '\\192.168.1.50\学习站\site'
#
#   # 以后只同步网页和小文件，不动几十 GB 视频（几秒钟）
#   powershell -ExecutionPolicy Bypass -File deploy\nas\push-to-nas.ps1 `
#       -Nas '\\192.168.1.50\学习站\site' -SiteOnly
#
#   # 先看看会动哪些文件，不真拷
#   powershell -ExecutionPolicy Bypass -File deploy\nas\push-to-nas.ps1 `
#       -Nas '\\192.168.1.50\学习站\site' -DryRun
#
# 说明：
#   · 用的是 robocopy /MIR，目标端多出来的旧文件会被删掉（保持和源头一致）
#   · 视频用 /J 无缓冲大文件拷贝，比拖资源管理器稳
#   · 断了可以重跑，会跳过已经拷好的

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Nas,

    [string]$Source = 'E:\学习站-nas',

    # 只同步网页、字幕、课件图，跳过 media（视频/音频）
    [switch]$SiteOnly,

    # 只列出要做什么，不实际拷贝
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'

function Say($msg, $tag = '·') { Write-Host ("  {0} {1}" -f $tag, $msg) }

if (-not (Test-Path -LiteralPath $Source)) {
    Write-Host "  找不到源目录：$Source" -ForegroundColor Red
    Write-Host "  先在项目目录跑： python build_courses.py --nas `"$Source`"" -ForegroundColor Yellow
    exit 1
}

Say "源：$Source" '▸'
Say "目标：$Nas" '▸'
if ($SiteOnly) { Say "只同步网页和小文件，跳过 media/" '▸' }
if ($DryRun)   { Say "试运行，不会真的拷" '▸' }

# 目标不存在就试着建（共享没连上会在这里报错）
if (-not (Test-Path -LiteralPath $Nas)) {
    try {
        New-Item -ItemType Directory -Path $Nas -Force | Out-Null
        Say "目标目录已创建" '✓'
    } catch {
        Write-Host "  连不上目标：$Nas" -ForegroundColor Red
        Write-Host "  先在资源管理器里打开一次共享、输账号密码，再回来跑这个脚本" -ForegroundColor Yellow
        exit 1
    }
}

# 统计一下有多大，心里有数
$files = Get-ChildItem -LiteralPath $Source -Recurse -File -ErrorAction SilentlyContinue
if ($SiteOnly) { $files = $files | Where-Object { $_.FullName -notmatch '\\media\\' } }
$files = @($files)     # 只有一个文件时也要能取 .Count
$bytes = ($files | Measure-Object -Property Length -Sum).Sum
Say ("要拷 {0:N0} 个文件，合计 {1:N1} GB" -f $files.Count, ($bytes / 1GB)) '▸'

$rcArgs = @(
    $Source,
    $Nas,
    '/MIR',            # 镜像：让目标跟源一致
    '/J',              # 无缓冲 I/O，大文件更稳
    '/R:2',            # 出错重试 2 次
    '/W:3',            # 每次等 3 秒
    '/MT:8',           # 8 线程
    '/NP',             # 不显示进度百分比（日志干净）
    '/NDL',            # 不列目录
    '/NFL'             # 不列每个文件
)
if ($SiteOnly) { $rcArgs += @('/XD', 'media') }
if ($DryRun)   { $rcArgs += '/L' }

$sw = [Diagnostics.Stopwatch]::StartNew()
& robocopy.exe @rcArgs | Out-Null
$code = $LASTEXITCODE
$sw.Stop()

# robocopy 的退出码：0~7 都算成功（8 以上才是真的出错）
if ($code -ge 8) {
    Write-Host ("  拷贝出错，robocopy 退出码 {0}" -f $code) -ForegroundColor Red
    Write-Host "  常见原因：共享断了、目标盘满了、文件名太长" -ForegroundColor Yellow
    exit 1
}

Say ("完成，用时 {0:N0} 秒（robocopy 退出码 {1}）" -f $sw.Elapsed.TotalSeconds, $code) '✓'
Write-Host ''
Say "接下来：浏览器打开 http://NAS的IP:8080/ 验收" '→'
