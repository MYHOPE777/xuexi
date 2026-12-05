#!/usr/bin/env bash
# 快捷入口（macOS / Linux）
#
#   ./run.sh admin            打开管理后台
#   ./run.sh build            转码 + 转写 + 总结
#   ./run.sh build --asr local
#   ./run.sh serve            起本地服务器
#   ./run.sh doctor           环境体检
#   ./run.sh package          打包静态站
#   ./run.sh deploy           部署到 COS
#   ./run.sh py xxx.py        用虚拟环境跑任意脚本

set -e
cd "$(dirname "$0")"

PY=".venv/bin/python"
[ -x "$PY" ] || PY="python3"
command -v "$PY" >/dev/null 2>&1 || PY="python"

case "${1:-}" in
  admin)   shift; exec "$PY" admin.py --open "$@" ;;
  build)   shift; exec "$PY" build.py --transcribe --summarize "$@" ;;
  serve)   shift; exec "$PY" serve.py --open "$@" ;;
  doctor)  shift; exec "$PY" doctor.py "$@" ;;
  package) shift; exec "$PY" package.py "$@" ;;
  deploy)  shift; exec "$PY" cos_deploy.py "$@" ;;
  py)      shift; exec "$PY" "$@" ;;
  *)
    cat <<'EOF'
  用法：./run.sh <命令> [参数...]

    admin     打开管理后台（浏览器界面）
    build     转码 + 转写 + 总结
    serve     起本地服务器看效果
    doctor    环境体检
    package   打包静态站
    deploy    部署到腾讯云 COS
    py        用虚拟环境跑任意脚本

  例子：
    ./run.sh admin
    ./run.sh build --asr cloud
    ./run.sh package --password "我的密码"
    ./run.sh py tools/verify_content.py
EOF
    ;;
esac
