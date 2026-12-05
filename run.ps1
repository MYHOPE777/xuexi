# ============================================================
#  快捷入口（Windows）
#
#    .\run.ps1 admin              打开管理后台
#    .\run.ps1 build              转码 + 转写 + 总结
#    .\run.ps1 build --asr local
#    .\run.ps1 serve              起本地服务器
#    .\run.ps1 doctor             环境体检
#    .\run.ps1 package            打包静态站
#    .\run.ps1 deploy             部署到 COS
#    .\run.ps1 py xxx.py          用虚拟环境跑任意脚本
#
#  如果提示「禁止运行脚本」，先跑一次：
#    Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
# ============================================================

param(
    [Parameter(Position = 0)][string]$Cmd = '',
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$Rest
)

$here = $PSScriptRoot
Set-Location $here

$py = Join-Path $here '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) {
    $c = Get-Command python -ErrorAction SilentlyContinue
    if (-not $c) {
        Write-Host '  没找到 Python，先跑 setup.ps1' -ForegroundColor Red
        exit 1
    }
    $py = $c.Source
}

switch ($Cmd) {
    'admin'   { & $py admin.py --open @Rest }
    'build'   { & $py build.py --transcribe --summarize @Rest }
    'serve'   { & $py serve.py --open @Rest }
    'doctor'  { & $py doctor.py @Rest }
    'package' { & $py package.py @Rest }
    'deploy'  { & $py cos_deploy.py @Rest }
    'py'      { & $py @Rest }
    default {
        Write-Host ''
        Write-Host '  用法： .\run.ps1 <命令> [参数...]' -ForegroundColor Cyan
        Write-Host ''
        Write-Host '    admin     打开管理后台（浏览器界面）'
        Write-Host '    build     转码 + 转写 + 总结'
        Write-Host '    serve     起本地服务器看效果'
        Write-Host '    doctor    环境体检'
        Write-Host '    package   打包静态站'
        Write-Host '    deploy    部署到腾讯云 COS'
        Write-Host '    py        用虚拟环境跑任意脚本'
        Write-Host ''
        Write-Host '  例子：'
        Write-Host '    .\run.ps1 admin'
        Write-Host '    .\run.ps1 build --asr cloud'
        Write-Host '    .\run.ps1 package --password "我的密码"'
        Write-Host ''
    }
}
