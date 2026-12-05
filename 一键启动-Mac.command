#!/bin/bash
# 璇玑学习 · 一键启动（macOS）
# 双击这个文件就行。第一次双击如果没反应，看 怎么用.txt 里的两条命令。

cd "$(dirname "$0")" || exit 1
export PYTHONIOENCODING=utf-8
export PYTHONUNBUFFERED=1

# ── 读密钥 ──
if [ -f keys.env ]; then
  set -a
  . ./keys.env
  set +a
fi

# ── 找 python ──
PY=""
if [ -x ".venv/bin/python" ]; then
  PY=".venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PY="python3"
elif command -v python >/dev/null 2>&1; then
  PY="python"
fi

if [ -z "$PY" ]; then
  echo
  echo "  ✗ 没找到 Python"
  echo
  echo "  去 https://www.python.org/downloads/macos/ 装一个"
  echo "  或者在终端里跑： brew install python"
  echo
  read -r -p "  按回车退出" _
  exit 1
fi

show_menu() {
  clear 2>/dev/null
  echo
  echo "  ============================================"
  echo "     璇玑学习 · 一键启动"
  echo "  ============================================"
  echo
  echo "    1. 打开学习页面      本机看，手机连同一个 WiFi 也能看"
  echo "    2. 打开管理后台      上传视频、改字幕、改总结"
  echo "    3. 环境体检          哪儿不对先跑这个"
  echo "    4. 处理课程          转码 + 识别 + 生成总结，很慢"
  echo "    5. 打包成网站        生成 dist/ 文件夹"
  echo "    6. 上传到服务器      传到腾讯云 COS"
  echo "    7. 改访问密码        改完自动打包上传"
  echo "    8. 网盘转码          网盘里的 mov 转 mp4 再传回去"
  echo "    9. 装依赖            新电脑上第一次用先跑这个"
  echo
  echo "    0. 退出"
  echo
}

yes_no() {
  read -r -p "  $1 (y/n) " a
  case "$a" in
    [Yy]*) return 0 ;;
    *) return 1 ;;
  esac
}

do_action() {
  case "$1" in
    1)
      echo
      echo "  正在启动本地服务器…"
      echo "  关掉这个窗口 = 停止服务"
      echo
      "$PY" serve.py --open
      ;;
    2)
      echo
      echo "  正在打开管理后台，浏览器会自动弹出"
      echo "  关掉这个窗口 = 停止后台"
      echo
      "$PY" admin.py --open --port 8800
      ;;
    3)
      echo
      "$PY" doctor.py
      ;;
    4)
      echo
      echo "  这一步会转码 + 语音识别 + 生成总结，很慢。"
      echo "  视频要放在 课程/ 文件夹里。"
      echo
      yes_no "继续吗？" || return 0
      "$PY" build.py --transcribe --summarize
      ;;
    5)
      echo
      "$PY" package.py
      ;;
    6)
      echo
      echo "  会把 dist/ 传到腾讯云，并删掉云端多余的文件。"
      echo
      yes_no "确定上传吗？" || return 0
      "$PY" cos_deploy.py --prune
      ;;
    7)
      echo
      read -r -p "  新的访问密码（直接回车 = 取消）： " np
      [ -z "$np" ] && return 0
      "$PY" setpass.py "$np" --push
      ;;
    8)
      echo
      echo "  视频在百度网盘里、本机硬盘又小的话，这一步能自动干完："
      echo "  下载 → 转 mp4 → 删掉本地 mov → mp4 传回原目录 → 下一个"
      echo
      echo "  1 = 本机文件夹（网盘客户端的下载目录）"
      echo "  2 = 百度网盘（要先装 bypy 并登录一次）"
      read -r -p "  选哪个（直接回车 = 1）： " b
      echo
      if [ "$b" = "2" ]; then
        read -r -p "  网盘目录（在「我的应用数据/bypy」下面，直接回车 = 根目录）： " src
        [ -z "$src" ] && src="/"
        "$PY" baidu_convert.py --src "$src" --backend bypy
      else
        read -r -p "  本机文件夹路径（网盘客户端的下载目录）： " src
        [ -z "$src" ] && return 0
        "$PY" baidu_convert.py --src "$src" --backend local
      fi
      ;;
    9)
      echo
      echo "  正在装依赖，装一次就够"
      echo
      "$PY" -m pip install --upgrade pip
      "$PY" -m pip install -r requirements.txt -r requirements-asr.txt -r requirements-cos.txt
      echo
      echo "  装完了。跑一下 3（环境体检）确认没问题。"
      ;;
    *)
      echo
      echo "  没有这个选项：$1"
      ;;
  esac
}

# 带参数就直接执行（方便脚本调用）
if [ -n "$1" ]; then
  do_action "$1"
  exit $?
fi

while true; do
  show_menu
  read -r -p "  输入数字后回车（直接回车 = 1）： " k
  [ -z "$k" ] && k=1
  [ "$k" = "0" ] && exit 0
  do_action "$k"
  echo
  read -r -p "  按回车回菜单" _
done
