# 截取指定窗口的图，存成 PNG
# 用法: .\shot.ps1 -ProcessName ReviewAnalysis -Out C:\temp\shot.png

param(
    [string]$ProcessName = 'ReviewAnalysis',
    [string]$Out = "$env:TEMP\window.png",
    [int]$WaitSec = 0
)

Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Windows.Forms

$sig = @'
using System;
using System.Runtime.InteropServices;
public class Win32Shot {
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hwnd, IntPtr hdcBlt, uint nFlags);
    [StructLayout(LayoutKind.Sequential)]
    public struct RECT { public int Left, Top, Right, Bottom; }
}
'@
if (-not ('Win32Shot' -as [type])) { Add-Type -TypeDefinition $sig }

if ($WaitSec -gt 0) { Start-Sleep -Seconds $WaitSec }

$procs = Get-Process -Name $ProcessName -ErrorAction SilentlyContinue
if (-not $procs) { Write-Output "NO_PROCESS"; exit 1 }

$target = $null
foreach ($p in $procs) {
    if ($p.MainWindowHandle -ne 0) { $target = $p; break }
}
if (-not $target) {
    Write-Output "NO_WINDOW"
    $procs | ForEach-Object { Write-Output ("  pid={0} handle={1} title='{2}'" -f $_.Id, $_.MainWindowHandle, $_.MainWindowTitle) }
    exit 2
}

$h = $target.MainWindowHandle
[Win32Shot]::ShowWindow($h, 9) | Out-Null      # SW_RESTORE
Start-Sleep -Milliseconds 600
[Win32Shot]::SetForegroundWindow($h) | Out-Null
Start-Sleep -Milliseconds 600

$rect = New-Object Win32Shot+RECT
[Win32Shot]::GetWindowRect($h, [ref]$rect) | Out-Null
$w = $rect.Right - $rect.Left
$hh = $rect.Bottom - $rect.Top

Write-Output ("WINDOW pid={0} title='{1}' rect={2},{3} {4}x{5}" -f $target.Id, $target.MainWindowTitle, $rect.Left, $rect.Top, $w, $hh)

if ($w -le 0 -or $hh -le 0) { Write-Output "BAD_RECT"; exit 3 }

$bmp = New-Object System.Drawing.Bitmap $w, $hh
$g = [System.Drawing.Graphics]::FromImage($bmp)

# 先试 PrintWindow（窗口被遮挡也能拿到）
$hdc = $g.GetHdc()
$ok = [Win32Shot]::PrintWindow($h, $hdc, 2)   # PW_RENDERFULLCONTENT
$g.ReleaseHdc($hdc)

if (-not $ok) {
    # 退回屏幕拷贝
    $g.CopyFromScreen($rect.Left, $rect.Top, 0, 0, (New-Object System.Drawing.Size $w, $hh))
}

$g.Dispose()
$dir = Split-Path -Parent $Out
if ($dir -and -not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()

Write-Output ("SAVED {0} ({1:N0} KB)" -f $Out, ((Get-Item $Out).Length / 1KB))
