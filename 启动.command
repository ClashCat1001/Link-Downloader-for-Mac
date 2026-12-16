#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"

python="${LINK_DOWNLOADER_PYTHON:-.venv/bin/python}"
if ! command -v "$python" >/dev/null; then
    printf '%s\n' '请按使用文档/开发说明.md 创建 .venv 并安装依赖。' >&2
    exit 1
fi

if [[ ! -x pan/bin/pan-engine ]] || ! lipo pan/bin/pan-engine -verify_arch "$(uname -m)" >/dev/null 2>&1; then
    ./编译网盘引擎.command
fi

exec "$python" main.py "$@"
