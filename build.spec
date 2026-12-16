import json
import os
import re
import subprocess
import sys
import sysconfig
from importlib import metadata
from pathlib import Path
from runpy import run_path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules
from yt_dlp.version import __version__ as ytdlp_version


root = Path(SPECPATH)
if sys.platform != 'darwin':
    raise SystemExit('LinkDownloader.app must be built on macOS.')
version = run_path(str(root / 'app' / '__init__.py'))['APP_VERSION']

hiddenimports = collect_submodules('yt_dlp_ejs') + ['curl_cffi', 'zxingcpp', 'Cryptodome.Cipher.AES']
datas = [('app/icon.png', 'app'), ('app/fonts', 'app/fonts')] + collect_data_files('yt_dlp_ejs')

# 判断可在线更新的解析内核是否和打包版依赖兼容。
meta_dir = Path(workpath) / 'bundled'
meta_dir.mkdir(parents=True, exist_ok=True)
deps = {}
for name in ('curl-cffi', 'websockets', 'requests', 'urllib3', 'certifi', 'brotli', 'mutagen', 'pycryptodomex'):
    try:
        deps[name] = metadata.version(name)
    except metadata.PackageNotFoundError:
        pass
(meta_dir / 'ytdlp_version.txt').write_text(ytdlp_version, encoding='utf-8')
(meta_dir / 'bundled_deps.json').write_text(json.dumps(deps), encoding='utf-8')
datas += [(str(meta_dir / name), '.') for name in ('ytdlp_version.txt', 'bundled_deps.json')]

excludes = ['tkinter', 'unittest', 'pydoc', 'PySide6.QtNetwork', 'PySide6.QtQml', 'PySide6.QtQuick',
            'PySide6.QtSql', 'PySide6.QtTest', 'PySide6.QtXml', 'PySide6.QtOpenGL', 'PySide6.QtPdf',
            'PySide6.QtDBus', 'PySide6.QtConcurrent', 'PySide6.QtPrintSupport']

ffmpeg_dir = Path(os.environ['LINK_DOWNLOADER_FFMPEG_DIR'])
binaries = [('pan/bin/pan-engine', '.')]
binaries += [(str((ffmpeg_dir / name).resolve(strict=True)), 'ffmpeg') for name in ('ffmpeg', 'ffprobe')]

a = Analysis(['main.py'], pathex=[str(root)], hiddenimports=hiddenimports, datas=datas,
             binaries=binaries, excludes=excludes)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='LinkDownloader', console=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name='LinkDownloader', upx=False)

minimum_versions = ['14.0', sysconfig.get_config_var('MACOSX_DEPLOYMENT_TARGET') or '14.0']
for name in ('ffmpeg', 'ffprobe'):
    build_info = subprocess.check_output(
        ['/usr/bin/xcrun', 'vtool', '-arch', coll.target_arch, '-show-build', ffmpeg_dir / name],
        text=True,
    )
    minimum_versions.extend(re.findall(r'(?:minos|LC_VERSION_MIN_MACOSX\s+cmdsize \d+\s+version)\s+(\d+(?:\.\d+)*)',
                                       build_info))
minimum_system = max(minimum_versions, key=lambda value: tuple(map(int, value.split('.'))))
app = BUNDLE(
    coll,
    name='LinkDownloader.app',
    icon=os.environ['LINK_DOWNLOADER_BUILD_ICON'],
    bundle_identifier='dev.linkdownloader.mac',
    version=version,
    info_plist={
        'CFBundleDisplayName': '链接解析下载器',
        'CFBundleVersion': version,
        'LSMinimumSystemVersion': minimum_system,
    },
)
