# 把大容量视频目录「挂」进播放器，不搬文件、不占 C 盘
#
#   powershell -ExecutionPolicy Bypass -File setup-storage.ps1 -Path "D:\课程视频"
#   powershell -ExecutionPolicy Bypass -File setup-storage.ps1 -Path "E:\我的课" -Name 课程
#
# 原理：目录联接（Junction）—— 一个「传送门」文件夹，
#       路径还在播放器里，实际文件躺在你指定的盘上。

param(
    [Parameter(Mandatory = $true)][string]$Path,
    [string]$Name = '课程'
)

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$link = Join-Path $here $Name

Write-Host ""

# ── 1. 目标目录 ──────────────────────────────
if (-not [System.IO.Path]::IsPathRooted($Path)) {
    $Path = Join-Path (Get-Location).Path $Path
}
$Path = [System.IO.Path]::GetFullPath($Path)

if (-not (Test-Path $Path)) {
    New-Item -ItemType Directory -Path $Path -Force | Out-Null
    Write-Host "  新建存储目录：$Path" -ForegroundColor Green
} else {
    Write-Host "  存储目录已存在：$Path"
}

if (-not (Test-Path $Path -PathType Container)) {
    throw "目标不是文件夹：$Path"
}

# ── 2. 空间体检 ──────────────────────────────
$driveLetter = (Get-Item $Path).PSDrive.Name
$vol = Get-Volume -DriveLetter $driveLetter -ErrorAction SilentlyContinue
if ($vol) {
    $freeGB = [math]::Round($vol.SizeRemaining / 1GB, 1)
    Write-Host "  该盘剩余空间：$freeGB GB" -ForegroundColor $(if ($freeGB -lt 30) { 'Yellow' } else { 'Gray' })
    if ($freeGB -lt 30) {
        Write-Host "  ⚠ 空间偏紧。1080p 录屏课约 300~600 MB/小时，" -ForegroundColor Yellow
        Write-Host "    加一份 iPad 720p 版本再占约 1/4。" -ForegroundColor Yellow
    }
}

# ── 3. 处理已有的联接 / 目录 ─────────────────
if (Test-Path $link) {
    $item = Get-Item $link -Force
    if ($item.LinkType -eq 'Junction') {
        $old = @($item.Target)[0]
        if ($old -eq $Path) {
            Write-Host ""
            Write-Host "  已经就是这个联接了，不用改。" -ForegroundColor Green
            Write-Host "  $link  →  $Path"
            Write-Host ""
            exit 0
        }
        Write-Host "  已有联接指向 $old，先拆掉再重挂。" -ForegroundColor Yellow
        cmd /c rmdir "$link" | Out-Null
    }
    else {
        # 是普通文件夹：可能里面已经有视频了
        $files = @(Get-ChildItem $link -File -Recurse -ErrorAction SilentlyContinue)
        if ($files.Count -gt 0) {
            Write-Host ""
            Write-Host "  停一下：$link 是一个真正的文件夹，里面有 $($files.Count) 个文件。" -ForegroundColor Red
            Write-Host "  直接换成联接会让这些文件「消失」（其实没删，但会找不到）。" -ForegroundColor Red
            Write-Host ""
            Write-Host "  先手动把里面的东西挪到 $Path ，再删掉空文件夹，然后重跑本脚本。" -ForegroundColor Yellow
            Write-Host ""
            exit 1
        }
        Remove-Item $link -Force
        Write-Host "  已清掉空文件夹：$link"
    }
}

# ── 4. 建联接 ────────────────────────────────
cmd /c mklink /J "$link" "$Path" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "创建联接失败（可能需要管理员权限，或目标盘不可写）" }

$made = Get-Item $link -Force
if ($made.LinkType -ne 'Junction') { throw "创建后校验失败" }

Write-Host ""
Write-Host "  搞定" -ForegroundColor Green
Write-Host "  ──────────────────────────────────"
Write-Host "  播放器里的路径：$link"
Write-Host "  实际存放位置  ：$Path"
Write-Host ""
Write-Host "  下一步："
Write-Host "    1) 把视频放进 $Path"
Write-Host "    2) python build.py --transcribe --summarize --ipad"
Write-Host "    3) python serve.py --open"
Write-Host ""
