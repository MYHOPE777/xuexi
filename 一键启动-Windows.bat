@echo off
rem Xuexi one-click launcher. ASCII only, so any codepage works.
rem All the Chinese messages live in _launcher.ps1 (UTF-8 with BOM).
chcp 65001 >nul 2>nul
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0_launcher.ps1" %*
if errorlevel 1 pause
