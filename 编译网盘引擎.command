#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/pan"

if ! command -v go >/dev/null; then
    printf '%s\n' '需要 Go 1.27 或更新版本，请安装后重试。' >&2
    exit 1
fi

case "$(uname -m)" in
    arm64) go_arch=arm64 ;;
    x86_64) go_arch=amd64 ;;
    *) printf '%s\n' '当前机器架构无法编译 macOS 网盘引擎。' >&2; exit 1 ;;
esac

mkdir -p bin
stage="bin/.pan-engine.$$"
trap 'rm -f "$stage"' EXIT
GOOS=darwin GOARCH="$go_arch" CGO_ENABLED=0 go build -mod=readonly -tags nowebtorrent,purego_utp \
    -trimpath -ldflags '-s -w' -o "$stage" ./cmd/pan-engine
mv -f "$stage" bin/pan-engine
