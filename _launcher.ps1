# 璇玑学习 · 一键启动（Windows）
# 双击 一键启动-Windows.bat 就行，不用直接跑这个文件。
param([string]$Action = '')

Set-Location $PSScriptRoot
$ErrorActionPreference = 'Continue'
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUNBUFFERED = '1'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }

# ══════════ 读密钥 ══════════
$keysFile = Join-Path $PSScriptRoot 'keys.env'
if (Test-Path $keysFile) {
    Get-Content $keysFile -Encoding UTF8 | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith('#')) {
            $i = $line.IndexOf('=')
            if ($i -gt 0) {
                $k = $line.Substring(0, $i).Trim()
                $v = $line.Substring($i + 1)
                [Environment]::SetEnvironmentVariable($k, $v, 'Process')
            }
        }
    }
}

# ══════════ 找 Python ══════════
function Find-Python {
    $venv = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if (Test-Path $venv) { return @{ exe = $venv; pre = @() } }
    $c = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($c) { return @{ exe = $c.Source; pre = @() } }
    $c = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($c) { return @{ exe = $c.Source; pre = @('-3') } }
    return $null
}

$script:Py = Find-Python
if (-not $script:Py) {
    Write-Host ''
    Write-Host '  ✗ 没找到 Python' -ForegroundColor Red
    Write-Host ''
    Write-Host '  去 https://www.python.org/downloads/ 装一个'
    Write-Host '  安装时一定要勾上 "Add python.exe to PATH"'
    Write-Host ''
    Read-Host '  按回车退出'
    exit 1
}

function Py {
    param([Parameter(ValueFromRemainingArguments = $true)] [string[]]$a)
    & $script:Py.exe @($script:Py.pre) @a
}

# ══════════ 菜单 ══════════
$MENU = @(
    @{ k = '1'; t = '打开学习页面'; d = '本机看，手机连同一个 WiFi 也能看' }
    @{ k = '2'; t = '打开管理后台'; d = '上传视频、改字幕、改总结' }
    @{ k = '3'; t = '环境体检';     d = '哪儿不对先跑这个' }
    @{ k = 'A'; t = '导入新课程';   d = '指一个目录，转码+识别+总结+改名+上线，全自动' }
    @{ k = '4'; t = '处理课程';     d = '老的入口：只处理 课程\ 文件夹' }
    @{ k = '5'; t = '打包成网站';   d = '生成 dist\ 文件夹' }
    @{ k = '6'; t = '上传到服务器'; d = '传到腾讯云 COS' }
    @{ k = '7'; t = '改访问密码';   d = '改完自动打包上传' }
    @{ k = '8'; t = '网盘转码';     d = '网盘里的 mov 转 mp4 再传回去' }
    @{ k = '9'; t = '装依赖';       d = '新电脑上第一次用先跑这个' }
)

# 中文字符占两格，补空格让右边那列对上
function Pad-CJK([string]$s, [int]$width) {
    $len = 0
    foreach ($ch in $s.ToCharArray()) {
        if ([int]$ch -gt 127) { $len += 2 } else { $len += 1 }
    }
    if ($len -ge $width) { return $s + '  ' }
    return $s + (' ' * ($width - $len))
}
function Show-Menu {
    Clear-Host
    Write-Host ''
    Write-Host '  ============================================' -ForegroundColor Cyan
    Write-Host '     璇玑学习 · 一键启动' -ForegroundColor Cyan
    Write-Host '  ============================================' -ForegroundColor Cyan
    Write-Host ''
    foreach ($m in $MENU) {
        Write-Host ("    {0}. {1}" -f $m.k, (Pad-CJK $m.t 16)) -NoNewline
        Write-Host $m.d -ForegroundColor DarkGray
    }
    Write-Host ''
    Write-Host '    0. 退出' -ForegroundColor DarkGray
    Write-Host ''
}

function Do-Action {
    param([string]$k)

    switch ($k) {
        '1' {
            Write-Host ''
            Write-Host '  正在启动本地服务器…' -ForegroundColor Green
            Write-Host '  关掉这个窗口 = 停止服务' -ForegroundColor DarkGray
            Write-Host ''
            Py serve.py --open
        }
        '2' {
            Write-Host ''
            Write-Host '  正在打开管理后台，浏览器会自动弹出' -ForegroundColor Green
            Write-Host '  关掉这个窗口 = 停止后台' -ForegroundColor DarkGray
            Write-Host ''
            Py admin.py --open --port 8800
        }
        '3' {
            Write-Host ''
            Py doctor.py
        }
        'A' {
            Write-Host ''
            Write-Host '  把一整个目录的课程入库：转码 → 识别 → 总结 → 改名 → 上线。' -ForegroundColor Green
            Write-Host '  原视频处理完会删掉（网盘里还有就别担心）。' -ForegroundColor DarkGray
            Write-Host ''
            Write-Host '  管理员窗口不能拖拽文件进来（Windows 的限制），' -ForegroundColor Yellow
            Write-Host '  直接输编号、或者右键粘贴路径都行。' -ForegroundColor Yellow
            Write-Host ''

            # 扫一遍常见位置，把「有视频的目录」列出来，省得手打
            $cands = @()
            foreach ($root in @('E:\', 'D:\')) {
                if (-not (Test-Path $root)) { continue }
                foreach ($d in (Get-ChildItem $root -Directory -ErrorAction SilentlyContinue)) {
                    try {
                        $n = @(Get-ChildItem $d.FullName -File -ErrorAction SilentlyContinue |
                               Where-Object { $_.Extension -match '^\.(mov|mp4|mkv|m4v)$' })
                        if ($n.Count -gt 0) {
                            $cands += [PSCustomObject]@{
                                Path = $d.FullName
                                N    = $n.Count
                                Busy = @($n | Where-Object { $_.Name -like '*.downloading' }).Count
                                T    = $d.LastWriteTime
                            }
                        }
                    } catch { }
                }
            }
            # 输出目录和软件目录不能当候选，不然容易自己导自己
            $cands = $cands | Where-Object {
                $_.Path -notmatch '转码完成|璇玑学习|360Downloads|rrdownload|皮皮动漫|hypit|aifupan|judian|wps|qq'
            }
            $cands = $cands | Sort-Object T -Descending | Select-Object -First 8

            if ($cands.Count -gt 0) {
                Write-Host '  最近动过的视频目录：' -ForegroundColor Cyan
                for ($i = 0; $i -lt $cands.Count; $i++) {
                    $c = $cands[$i]
                    $mark = if ($c.Busy -gt 0) { "  ⚠ 其中 $($c.Busy) 个还在下载" } else { '' }
                    $short = $c.Path
                    if ($short.Length -gt 46) { $short = $short.Substring(0, 44) + '…' }
                    Write-Host ("    {0}. {1}  ({2} 个视频){3}" -f ($i + 1), $short, $c.N, $mark)
                }
                Write-Host ''
            }

            $p = Read-Host '  输编号，或粘贴路径，然后回车'
            $p = $p.Trim('"', "'", ' ').TrimEnd('\')
            if (-not $p) { return }

            # 输的是数字就当成上面那个编号
            $num = 0
            if ([int]::TryParse($p, [ref]$num) -and $num -ge 1 -and $num -le $cands.Count) {
                $p = $cands[$num - 1].Path
                Write-Host "  选了：$p" -ForegroundColor Green
            }

            if (-not (Test-Path $p)) {
                Write-Host "  找不到这个目录：$p" -ForegroundColor Red
                return
            }

            # 有没下完的，提醒一下
            $busy = @(Get-ChildItem $p -File -ErrorAction SilentlyContinue |
                      Where-Object { $_.Name -like '*.downloading' })
            if ($busy.Count -gt 0) {
                Write-Host ''
                Write-Host "  ⚠ 这个目录里有 $($busy.Count) 个文件还没下载完（后缀 .downloading）。" -ForegroundColor Yellow
                Write-Host "    这次会跳过它们，只处理已经下完的。" -ForegroundColor Yellow
            }

            Write-Host ''
            Py import_course.py --src $p --dry
            Write-Host ''
            if ((Read-Host '  确认开始？(y/n)') -notmatch '^[Yy]') { return }
            Py import_course.py --src $p --yes
        }
        '4' {
            Write-Host ''
            Write-Host '  这一步会转码 + 语音识别 + 生成总结，很慢。' -ForegroundColor Yellow
            Write-Host '  视频要放在 课程\ 文件夹里。' -ForegroundColor DarkGray
            Write-Host ''
            if ((Read-Host '  继续吗？(y/n)') -notmatch '^[Yy]') { return }
            Py build.py --transcribe --summarize
        }
        '5' {
            Write-Host ''
            Py package.py
        }
        '6' {
            Write-Host ''
            Write-Host '  会把 dist\ 传到腾讯云，并删掉云端多余的文件。' -ForegroundColor Yellow
            Write-Host ''
            if ((Read-Host '  确定上传吗？(y/n)') -notmatch '^[Yy]') { return }
            Py cos_deploy.py --prune
        }
        '7' {
            Write-Host ''
            $np = Read-Host '  新的访问密码（直接回车 = 取消）'
            if (-not $np) { return }
            Py setpass.py $np --push
        }
        '8' {
            Write-Host ''
            Write-Host '  把整个文件夹的 mov 批量转成 mp4，按原目录分好，转完删掉 mov。' -ForegroundColor DarkGray
            Write-Host '  转好的直接拖回网盘对应文件夹就行。' -ForegroundColor DarkGray
            Write-Host ''
            $src = Read-Host '  要转哪个文件夹（比如 D:\微客千川2）'
            if (-not $src) { return }
            $out = Read-Host '  转好的放哪（直接回车 = 程序目录下的 转码完成）'
            Write-Host ''
            Write-Host '  画质：1 = 1080p 原样（大一点）   2 = 720p 省一半多'
            $q = Read-Host '  选哪个（直接回车 = 1）'
            Write-Host ''
            $argv = @('batch_convert.py', '--src', $src)
            if ($out) { $argv += @('--out', $out) }
            if ($q -eq '2') { $argv += @('--height', '720', '--crf', '26') }
            Py @argv
        }
        '9' {
            Write-Host ''
            Write-Host '  正在装依赖，装一次就够' -ForegroundColor Green
            Write-Host ''
            Py -m pip install --upgrade pip
            Py -m pip install -r requirements.txt -r requirements-asr.txt -r requirements-cos.txt
            Write-Host ''
            Write-Host '  装完了。跑一下 3（环境体检）确认没问题。' -ForegroundColor Green
        }
        default {
            Write-Host ''
            Write-Host ("  没有这个选项：{0}" -f $k) -ForegroundColor Red
        }
    }
}

# ══════════ 入口 ══════════
if ($Action) {
    Do-Action $Action
    exit $LASTEXITCODE
}

while ($true) {
    Show-Menu
    $k = Read-Host '  输入数字后回车（直接回车 = 1）'
    if (-not $k) { $k = '1' }
    if ($k -eq '0') { exit 0 }
    Do-Action $k
    Write-Host ''
    Read-Host '  按回车回菜单' | Out-Null
}