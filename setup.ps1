# ============================================================
#  一键装环境（Windows）
#
#  用法：右键 → 用 PowerShell 运行
#     或者： powershell -ExecutionPolicy Bypass -File setup.ps1
#
#  做四件事：
#    1. 检查 Python
#    2. 检查 / 安装 ffmpeg
#    3. 建虚拟环境并装依赖
#    4. 跑一次体检
# ============================================================

$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
Set-Location $here

function Say($msg, $color = 'Gray') { Write-Host "  $msg" -ForegroundColor $color }
function Title($t) {
    Write-Host ''
    Write-Host ('  ' + ('─' * 56)) -ForegroundColor DarkGray
    Write-Host "  $t" -ForegroundColor Cyan
    Write-Host ('  ' + ('─' * 56)) -ForegroundColor DarkGray
}

Title '1/4 检查 Python'

$py = $null
foreach ($cmd in 'python', 'python3', 'py') {
    $c = Get-Command $cmd -ErrorAction SilentlyContinue
    if ($c) { $py = $c.Source; break }
}
if (-not $py) {
    Say '没找到 Python' 'Red'
    Say '去 https://www.python.org/downloads/ 装 3.11 或更高' 'Yellow'
    Say '安装时记得勾选「Add Python to PATH」' 'Yellow'
    Read-Host '装好后按回车重试'
    exit 1
}
$ver = & $py --version 2>&1
Say "$ver  ($py)" 'Green'

$majorMinor = (& $py -c "import sys;print(f'{sys.version_info.major}.{sys.version_info.minor}')").Trim()
if ([version]$majorMinor -lt [version]'3.9') {
    Say "版本太老，要 3.9 以上（当前 $majorMinor）" 'Red'
    exit 1
}

Title '2/4 检查 ffmpeg'

$ff = Get-Command ffmpeg -ErrorAction SilentlyContinue
if ($ff) {
    Say "已安装  $($ff.Source)" 'Green'
} else {
    Say '没装 ffmpeg，尝试用 winget 装…' 'Yellow'
    $wg = Get-Command winget -ErrorAction SilentlyContinue
    if ($wg) {
        & winget install --id Gyan.FFmpeg --silent --accept-package-agreements --accept-source-agreements
        Say '装完了。注意：要重开一个终端 ffmpeg 才会生效' 'Yellow'
    } else {
        Say '没有 winget，只能手动装：' 'Yellow'
        Say '  1. 打开 https://www.gyan.dev/ffmpeg/builds/' 'Yellow'
        Say '  2. 下 ffmpeg-release-essentials.zip' 'Yellow'
        Say '  3. 解压，把里面的 bin 目录加进系统 PATH' 'Yellow'
    }
}

Title '3/4 装 Python 依赖'

$venv = Join-Path $here '.venv'
if (-not (Test-Path $venv)) {
    Say '创建虚拟环境 .venv …'
    & $py -m venv $venv
}

$vpy = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path $vpy)) { $vpy = $py }

Say '升级 pip …'
& $vpy -m pip install --quiet --upgrade pip 2>&1 | Out-Null

Say '装核心依赖 …'
& $vpy -m pip install --quiet -r (Join-Path $here 'requirements.txt')
Say '  requests' 'Green'

Say '装加密依赖 …'
& $vpy -m pip install --quiet -r (Join-Path $here 'requirements-crypto.txt')
Say '  cryptography' 'Green'

$ans = Read-Host '要装本地语音识别吗？（约 200 MB，不装就只能用云端）[y/N]'
if ($ans -match '^[Yy]') {
    Say '装 faster-whisper …（可能要几分钟）'
    & $vpy -m pip install -r (Join-Path $here 'requirements-asr.txt')
}

$ans = Read-Host '要装腾讯云 COS 部署工具吗？[y/N]'
if ($ans -match '^[Yy]') {
    Say '装 cos-python-sdk-v5 …'
    & $vpy -m pip install -r (Join-Path $here 'requirements-cos.txt')
}

Title '4/4 环境体检'

& $vpy (Join-Path $here 'doctor.py')

Write-Host ''
Say '完成。以后用这个虚拟环境跑：' 'Green'
Say '  .\.venv\Scripts\python.exe admin.py --open' 'White'
Say ''
Say '懒得打长命令的话，用这两个：' 'White'
Say '  .\run-admin.ps1      打开管理后台' 'White'
Say '  .\run-build.ps1      处理课程' 'White'
Write-Host ''
