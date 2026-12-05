#!/usr/bin/env bash
# ============================================================
#  一键装环境（macOS / Linux）
#
#  用法：
#     chmod +x setup.sh
#     ./setup.sh
#
#  做四件事：
#    1. 检查 Python
#    2. 检查 / 安装 ffmpeg
#    3. 建虚拟环境并装依赖
#    4. 跑一次体检
# ============================================================

set -e
cd "$(dirname "$0")"

say()  { printf "  %s\n" "$1"; }
ok()   { printf "  \033[92m%s\033[0m\n" "$1"; }
warn() { printf "  \033[93m%s\033[0m\n" "$1"; }
err()  { printf "  \033[91m%s\033[0m\n" "$1"; }
title(){ printf "\n  %s\n  \033[96m%s\033[0m\n  %s\n" \
         "────────────────────────────────────────────────────────" "$1" \
         "────────────────────────────────────────────────────────"; }

title "1/4 检查 Python"

PY=""
for c in python3 python; do
  if command -v "$c" >/dev/null 2>&1; then PY="$c"; break; fi
done

if [ -z "$PY" ]; then
  err "没找到 Python"
  if [ "$(uname)" = "Darwin" ]; then
    say "先装 Homebrew，再装 Python："
    say '  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"'
    say "  brew install python@3.12"
  else
    say "  sudo apt install python3 python3-venv python3-pip"
  fi
  exit 1
fi

ok "$($PY --version)  ($(command -v $PY))"

VER=$($PY -c 'import sys;print(f"{sys.version_info.major}.{sys.version_info.minor}")')
if [ "$(printf '%s\n3.9\n' "$VER" | sort -V | head -1)" != "3.9" ]; then
  err "版本太老，要 3.9 以上（当前 $VER）"
  exit 1
fi

title "2/4 检查 ffmpeg"

if command -v ffmpeg >/dev/null 2>&1; then
  ok "已安装  $(command -v ffmpeg)"
else
  warn "没装 ffmpeg"
  if [ "$(uname)" = "Darwin" ]; then
    if command -v brew >/dev/null 2>&1; then
      say "用 Homebrew 装…"
      brew install ffmpeg
    else
      err "没有 Homebrew。先装 Homebrew："
      say '  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"'
      say "再跑一次这个脚本"
      exit 1
    fi
  else
    say "  sudo apt install ffmpeg"
  fi
fi

title "3/4 装 Python 依赖"

if [ ! -d .venv ]; then
  say "创建虚拟环境 .venv …"
  "$PY" -m venv .venv
fi

VPY=".venv/bin/python"
[ -x "$VPY" ] || VPY="$PY"

say "升级 pip …"
"$VPY" -m pip install --quiet --upgrade pip

say "装核心依赖 …"
"$VPY" -m pip install --quiet -r requirements.txt
ok "  requests"

say "装加密依赖 …"
"$VPY" -m pip install --quiet -r requirements-crypto.txt
ok "  cryptography"

read -r -p "  要装本地语音识别吗？（约 200 MB，不装就只能用云端）[y/N] " ans
case "$ans" in
  [Yy]*) say "装 faster-whisper …（可能要几分钟）"; "$VPY" -m pip install -r requirements-asr.txt ;;
esac

read -r -p "  要装腾讯云 COS 部署工具吗？[y/N] " ans
case "$ans" in
  [Yy]*) say "装 cos-python-sdk-v5 …"; "$VPY" -m pip install -r requirements-cos.txt ;;
esac

title "4/4 环境体检"

"$VPY" doctor.py || true

echo ""
ok "完成。以后这样用："
say "  ./run.sh admin      打开管理后台"
say "  ./run.sh build      处理课程"
say "  ./run.sh doctor     再体检一次"
echo ""
