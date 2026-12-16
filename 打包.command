#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"

python="${LINK_DOWNLOADER_PYTHON:-.venv/bin/python}"
if ! command -v "$python" >/dev/null; then
    printf '%s\n' '请按使用文档/开发说明.md 创建 .venv 并安装依赖。' >&2
    exit 1
fi

arch="$(uname -m)"
if [[ "$("$python" -c 'import platform; print(platform.machine())')" != "$arch" ]]; then
    printf '%s\n' 'Python 的架构与当前构建环境不同，请使用本机架构的 Python。' >&2
    exit 1
fi

ffmpeg_dir="${LINK_DOWNLOADER_FFMPEG_DIR:-}"
if [[ -z "$ffmpeg_dir" && -x "$PWD/ffmpeg/ffmpeg" && -x "$PWD/ffmpeg/ffprobe" ]]; then
    ffmpeg_dir="$PWD/ffmpeg"
fi
if [[ -z "$ffmpeg_dir" ]] && command -v brew >/dev/null; then
    full_prefix="$(brew --prefix ffmpeg-full 2>/dev/null || true)"
    if [[ -n "$full_prefix" && -x "$full_prefix/bin/ffmpeg" && -x "$full_prefix/bin/ffprobe" ]]; then
        ffmpeg_dir="$full_prefix/bin"
    fi
fi
if [[ -z "$ffmpeg_dir" ]]; then
    ffmpeg_binary="$(command -v ffmpeg || true)"
    if [[ -n "$ffmpeg_binary" ]]; then
        ffmpeg_dir="$(dirname "$ffmpeg_binary")"
    fi
fi
for binary in ffmpeg ffprobe; do
    if [[ -z "$ffmpeg_dir" ]] || ! lipo "$ffmpeg_dir/$binary" -verify_arch "$arch" >/dev/null 2>&1; then
        printf '%s\n' '请安装匹配本机架构的 FFmpeg 与 ffprobe，或通过 LINK_DOWNLOADER_FFMPEG_DIR 指定二者所在目录。' >&2
        exit 1
    fi
done
export LINK_DOWNLOADER_FFMPEG_DIR="$ffmpeg_dir"

./编译网盘引擎.command
build_dir="${LINK_DOWNLOADER_BUILD_DIR:-$PWD/build}"
dist_dir="${LINK_DOWNLOADER_DIST_DIR:-$PWD/dist}"
iconset="$build_dir/LinkDownloader.iconset"
mkdir -p "$iconset"
for size in 16 32 128 256 512; do
    sips -z "$size" "$size" "app/icon.png" \
        --out "$iconset/icon_${size}x${size}.png" >/dev/null
    doubled=$((size * 2))
    sips -z "$doubled" "$doubled" "app/icon.png" \
        --out "$iconset/icon_${size}x${size}@2x.png" >/dev/null
done
export LINK_DOWNLOADER_BUILD_ICON="$build_dir/LinkDownloader.icns"
iconutil -c icns "$iconset" -o "$LINK_DOWNLOADER_BUILD_ICON"

"$python" -m PyInstaller --noconfirm --distpath "$dist_dir" --workpath "$build_dir/pyinstaller" build.spec
app="$dist_dir/LinkDownloader.app"
codesign --verify --deep --strict "$app"
for binary in ffmpeg ffprobe; do
    "$app/Contents/Frameworks/ffmpeg/$binary" -version >/dev/null
done

version="$("$python" -c 'from app import APP_VERSION; print(APP_VERSION)')"
archive="$dist_dir/LinkDownloader-$version-macos-$arch.zip"
temporary_archive="$archive.$$.zip"
trap 'rm -f "$temporary_archive"' EXIT
ditto -c -k --keepParent "$app" "$temporary_archive"
mv -f "$temporary_archive" "$archive"
printf '%s\n' "$app" "$archive"
