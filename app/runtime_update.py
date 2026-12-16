"""YouTube 需要的 JS 运行时（Deno）：按需下载到数据目录，不打进安装包。

yt-dlp 从 2025.11 起解 YouTube 的验证要靠外部 JS 运行时（推荐 Deno）。普通用户的电脑上既没有 Deno 也没有 Node.js，
YouTube 就会少清晰度或者直接失败。Deno 约 40 MB（解压后 110 MB），所以第一次解析 YouTube 时才下载一次：
从 Deno 官方 GitHub Releases 下载当前平台的 zip，用 GitHub API 给出的 sha256（asset.digest）核对后解压到
用户数据目录的 runtime 文件夹。之后每周检查一次新版本，启动后第一次使用前也会再次核对可执行文件的哈希。
"""
import hashlib
import json
import os
import platform
import re
import threading
import time
import urllib.request
import zipfile

from .config import DATA

RUNTIME_DIR = os.path.join(DATA, 'runtime')
DENO = os.path.join(RUNTIME_DIR, 'deno')
META = os.path.join(RUNTIME_DIR, 'runtime.json')
CHECK_EVERY = 7 * 86400

_REPO = 'denoland/deno'
_API = f'https://api.github.com/repos/{_REPO}/releases/latest'
_UA = {'User-Agent': 'LinkDownloader-runtime', 'Accept': 'application/vnd.github+json'}
_lock = threading.Lock()
_install_lock = threading.Lock()
_verified = None            # 这次启动后已经核对过哈希的文件
log = None                  # 可选：log(level, msg)，由界面接到日志页


def _log(level, msg):
    if log:
        try:
            log(level, msg)
        except Exception:  # noqa: BLE001
            pass


def _asset_name():
    arch = {'arm64': 'aarch64', 'aarch64': 'aarch64', 'amd64': 'x86_64', 'x86_64': 'x86_64'}.get(platform.machine().lower())
    return f'deno-{arch}-apple-darwin.zip' if arch else None


def supported():
    return _asset_name() is not None


def _opener(proxy=''):
    if proxy:
        return urllib.request.build_opener(urllib.request.ProxyHandler({'http': proxy, 'https': proxy}))
    return urllib.request.build_opener()


def _load_meta():
    try:
        with open(META, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_meta(meta):
    os.makedirs(RUNTIME_DIR, exist_ok=True)
    tmp = META + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(meta, f)
    os.replace(tmp, META)


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def installed_version():
    return (_load_meta().get('deno') or {}).get('version') if os.path.isfile(DENO) else None


def deno_path():
    """返回数据目录里已通过校验的 Deno 路径。"""
    global _verified
    with _lock:
        try:
            st = os.stat(DENO)
        except OSError:
            return None
        if not os.path.isfile(DENO) or not os.access(DENO, os.X_OK):
            return None
        key = (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size)
        if _verified == key:
            return DENO
        want = (_load_meta().get('deno') or {}).get('sha256')
        try:
            ok = bool(want) and _sha256(DENO) == want
        except OSError:
            ok = False
        if not ok:
            _log('warning', 'YouTube 组件与安装时的校验值不符，已删除，下次解析 YouTube 时重新下载')
            try:
                os.remove(DENO)
            except OSError:
                pass
            return None
        _verified = key
    return DENO


def latest(proxy='', timeout=20):
    """GitHub 上最新的 Deno：(版本号, 下载地址, zip 的 sha256, 大小)。"""
    name = _asset_name()
    if not name:
        raise RuntimeError('未提供适用于此系统架构的 Deno')
    op = _opener(proxy)
    try:
        with op.open(urllib.request.Request(_API, headers=_UA), timeout=timeout) as r:
            data = json.load(r)
        asset = next((a for a in data.get('assets') or [] if a.get('name') == name), None)
        digest = (asset or {}).get('digest') or ''
        if asset and digest.startswith('sha256:'):
            return ((data.get('tag_name') or '').lstrip('v'), asset['browser_download_url'], digest[7:].lower(),
                    int(asset.get('size') or 0))
    except Exception as e:  # noqa: BLE001 - API 有每小时次数限制，失败时走下面的备用办法
        _log('info', f'GitHub API 没有取到 Deno 的版本信息（{e}），改用发布页的校验文件')
    # 备用：发布页上和 zip 放在一起的 .sha256sum 文件
    base = f'https://github.com/{_REPO}/releases/latest/download/{name}'
    with op.open(urllib.request.Request(base + '.sha256sum', headers=_UA), timeout=timeout) as r:
        text = r.read(4096).decode('utf-8', 'replace')
        final = r.geturl()
    m = re.search(r'\b([0-9a-fA-F]{64})\b', text)
    if not m:
        raise RuntimeError('没有取到 Deno 的校验值')
    ver = re.search(r'/download/v?([\d.]+)/', final)
    return (ver.group(1) if ver else ''), base, m.group(1).lower(), 0


def install(progress=None, proxy=''):
    """下载并安装最新的 Deno。progress(0~1)。校验不通过绝不安装。返回版本号。"""
    with _install_lock:
        return _install(latest(proxy), progress, proxy)


def _install(release, progress, proxy):
    global _verified
    version, url, sha, size = release
    os.makedirs(RUNTIME_DIR, exist_ok=True)
    part = os.path.join(RUNTIME_DIR, 'deno.zip.part')
    h = hashlib.sha256()
    try:
        with _opener(proxy).open(urllib.request.Request(url, headers={'User-Agent': _UA['User-Agent']}),
                                 timeout=60) as r, open(part, 'wb') as f:
            total = int(r.headers.get('Content-Length') or 0) or size
            done = 0
            while chunk := r.read(256 * 1024):
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress and total:
                    progress(min(0.98, done / total))
        if h.hexdigest().lower() != sha:
            raise RuntimeError('下载的 YouTube 组件校验不通过（可能下载不完整），请重试')
        tmp_exe = DENO + '.new'
        with zipfile.ZipFile(part) as z, z.open(os.path.basename(DENO)) as src, open(tmp_exe, 'wb') as dst:
            while chunk := src.read(1024 * 1024):
                dst.write(chunk)
        exe_sha = _sha256(tmp_exe)
        os.chmod(tmp_exe, 0o755)
        with _lock:
            os.replace(tmp_exe, DENO)
            meta = _load_meta()
            meta['deno'] = {'version': version, 'sha256': exe_sha, 'checked': time.time()}
            _save_meta(meta)
            _verified = None
    finally:
        for p in (part, DENO + '.new'):
            try:
                os.remove(p)
            except OSError:
                pass
    if progress:
        progress(1.0)
    _log('info', f'YouTube 组件（Deno {version}）已安装到 {DENO}')
    return version


def ensure(progress=None, proxy=''):
    """按需下载并返回 Deno 路径。多个并行解析可以共用一次下载。"""
    path = deno_path()
    if path:
        return path
    with _install_lock:
        path = deno_path()
        if not path:
            _install(latest(proxy), progress, proxy)
            path = deno_path()
    return path


def check_update(proxy='', force=False):
    """装过 Deno 的话每周看一次有没有新版本，有就换上。返回新版本号（没更新返回 None）。"""
    if not supported() or not os.path.isfile(DENO):
        return None
    with _install_lock:
        meta = _load_meta()
        info = meta.get('deno') or {}
        if not force and time.time() - (info.get('checked') or 0) < CHECK_EVERY:
            return None
        release = latest(proxy)
        version = release[0]
        if version and version != info.get('version'):
            return _install(release, None, proxy)
        info['checked'] = time.time()
        meta['deno'] = info
        _save_meta(meta)
    return None
