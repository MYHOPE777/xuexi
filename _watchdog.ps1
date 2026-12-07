$ErrorActionPreference = 'Continue'
Set-Location 'C:\Users\Administrator\Documents\deepseek-harness\projects\course-player'
$log = 'C:\Users\Administrator\Documents\deepseek-harness\projects\course-player\_关机监控.log'
function Log($m) {
    Add-Content -Path $log -Value ("{0}  {1}" -f (Get-Date -Format 'HH:mm:ss'), $m) -Encoding UTF8
}

Log '=== 监工启动，等导入跑完 ==='
$deadline = (Get-Date).AddHours(4)

while ((Get-Date) -lt $deadline) {
    $p = Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
         Where-Object { $_.CommandLine -match 'import_course|pipeline' }
    if (-not $p) { break }
    Start-Sleep -Seconds 30
}

$timedOut = $false
$p = Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
     Where-Object { $_.CommandLine -match 'import_course|pipeline' }
if ($p) { $timedOut = $true; Log '超时了但 python 还在跑，不当成成功' }

Log 'python 进程已退出，等 30 秒让文件落盘'
Start-Sleep -Seconds 30

# ── 检查结果 ──
$ok = $false
$reason = ''
try {
    $d = Get-Content 'data.json' -Raw -Encoding UTF8 | ConvertFrom-Json
    $total = @($d.episodes).Count
    $new = @($d.episodes | Where-Object { [int]([string]$_.id) -gt 19 })
    $withAi = @($new | Where-Object {
        $_.ai -and $_.ai.views -and $_.ai.views.operator -and
        @($_.ai.views.operator.sections).Count -gt 0
    })
    Log ("总 {0} 集，新增 {1} 集，其中 {2} 集有双视角总结" -f $total, $new.Count, $withAi.Count)

    if ($new.Count -lt 15) {
        $reason = "只入库了 $($new.Count) 集，少于预期的 21 集"
    } elseif ($withAi.Count -ne $new.Count) {
        $reason = "有 $($new.Count - $withAi.Count) 集没有总结"
    } else {
        $ok = $true
    }
} catch {
    $reason = "读 data.json 出错：$_"
}

# ── 顺手把结果写一份报告，醒来能看 ──
try {
    $rep = 'C:\Users\Administrator\Documents\deepseek-harness\projects\course-player\_今晚报告.txt'
    $d = Get-Content 'data.json' -Raw -Encoding UTF8 | ConvertFrom-Json
    $lines = @()
    $lines += '课程入库报告  ' + (Get-Date -Format 'yyyy-MM-dd HH:mm')
    $lines += ''
    $lines += ('总集数 ' + @($d.episodes).Count)
    $lines += ''
    foreach ($e in $d.episodes) {
        $sec = [int]($e.duration)
        $lines += ('{0}  {1,3}:{2:00}  {3}  [{4}]' -f $e.id, [math]::Floor($sec/60), ($sec%60), $e.title, $e.chapter)
    }
    $set = [System.IO.File]::WriteAllLines($rep, $lines, (New-Object System.Text.UTF8Encoding($false)))
    Log "报告写好了：$rep"
} catch {
    Log "写报告失败：$_"
}

# ── 决定关不关 ──
if ($ok -and -not $timedOut) {
    Log '判定：成功，120 秒后关机（想取消就 shutdown /a）'
    & shutdown /s /t 120 /c '课程入库完成，自动关机'
} else {
    Log ("判定：不关机 —— " + $reason)
    Log '等你自己回来看'
}
