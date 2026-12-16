"""登录信息加密保存。

B站登录、网站 Cookie 这类能直接当成账号用的东西不落明文：
使用 AES-GCM 加密，应用密钥保存在当前用户的 macOS 钥匙串里。
文件格式：4 字节标记 + 密文。读出来只放在内存里，不写临时文件。
"""
import hmac
import http.cookiejar
import json
import os
import threading

MAGIC = b'VDS1'             # 自定义加密后端的格式标记
MAGIC_MAC = b'VDM1'         # macOS 钥匙串密钥 + AES-GCM
MAGIC_PLAIN = b'VDS0'       # 旧版明文格式，只读兼容

_backend = None             # (加密函数, 解密函数)：bytes -> bytes
_lock = threading.Lock()
_key_lock = threading.Lock()
_mac_master_key = None


def set_backend(protect_fn, unprotect_fn):
    """用指定的加解密实现代替系统实现。"""
    global _backend
    _backend = (protect_fn, unprotect_fn)


def _load_keychain_key(create):
    from .macos_keychain import load_key
    return load_key(create)


def _mac_key(purpose, create):
    global _mac_master_key
    with _key_lock:
        if _mac_master_key is None:
            _mac_master_key = _load_keychain_key(create)
        return hmac.digest(_mac_master_key, purpose, 'sha256')


def pan_engine_key():
    """为网盘后台进程派生专用的 AES 密钥。"""
    return _mac_key(b'pan-engine-account-v1', create=True).hex()


def protect(data):
    if _backend:
        return MAGIC + _backend[0](data)
    from Cryptodome.Cipher import AES

    cipher = AES.new(_mac_key(b'python-credential-v1', create=True), AES.MODE_GCM, nonce=os.urandom(12))
    cipher.update(MAGIC_MAC)
    ciphertext, tag = cipher.encrypt_and_digest(data)
    return MAGIC_MAC + cipher.nonce + tag + ciphertext


def unprotect(blob):
    head, body = blob[:4], blob[4:]
    if head == MAGIC_PLAIN:
        return body
    if head == MAGIC_MAC:
        if len(body) < 28:
            raise OSError('这台设备解不开这个文件')
        from Cryptodome.Cipher import AES
        cipher = AES.new(_mac_key(b'python-credential-v1', create=False), AES.MODE_GCM, nonce=body[:12])
        cipher.update(MAGIC_MAC)
        return cipher.decrypt_and_verify(body[28:], body[12:28])
    if head == MAGIC and _backend:
        return _backend[1](body)
    raise ValueError('无法读取此登录信息文件')


# ---------------------------------------------------------------- 文件
def write(path, data):
    """加密后写入（先写临时文件再替换，写到一半断电也不会坏）。"""
    blob = protect(data)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with _lock:
        with open(tmp, 'wb') as f:
            f.write(blob)
        os.replace(tmp, path)


def read(path):
    """读出并解密；文件不存在、解不开（换了电脑 / 换了系统用户）返回 None。"""
    try:
        with open(path, 'rb') as f:
            blob = f.read()
        return unprotect(blob)
    except (OSError, ValueError):
        return None


def write_json(path, obj):
    write(path, json.dumps(obj, ensure_ascii=False).encode('utf-8'))


def read_json(path, default=None):
    data = read(path)
    if data is None:
        return default
    try:
        return json.loads(data.decode('utf-8'))
    except ValueError:
        return default


def remove(path):
    for p in (path, path + '.tmp'):
        try:
            os.remove(p)
        except OSError:
            pass


# ---------------------------------------------------------------- Cookie（Netscape 格式的文本 <-> Cookie 对象）
_HEADER = '# Netscape HTTP Cookie File\n'


def parse_cookies(text):
    """Netscape 格式（浏览器扩展导出的 cookies.txt）→ Cookie 列表。
    兼容没有文件头、CRLF 换行、UTF-8 BOM、#HttpOnly_ 前缀；格式不对的行跳过。"""
    out = []
    for line in text.lstrip(chr(0xFEFF)).replace('\r\n', '\n').replace('\r', '\n').split('\n'):
        http_only = line.startswith('#HttpOnly_')
        if http_only:
            line = line[len('#HttpOnly_'):]
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        parts = line.split('\t')
        if len(parts) == 6:             # 值为空的 cookie：名字在最后一列
            parts.append('')
        if len(parts) != 7:
            continue
        domain, domain_specified, path, secure, expires, name, value = parts
        if not name:                    # 旧浏览器的写法：只有值没有名字
            name, value = value, None
        try:
            exp = int(float(expires)) if expires.strip() else None
        except ValueError:
            exp = None
        out.append(http.cookiejar.Cookie(
            0, name, value, None, False, domain, domain_specified.upper() == 'TRUE', domain.startswith('.'),
            path, True, secure.upper() == 'TRUE', exp or None, not exp, None, None,
            {'HttpOnly': None} if http_only else {}))
    return out


def dump_cookies(cookies):
    lines = [_HEADER, '# 由链接解析下载器保存\n\n']
    for c in cookies:
        name, value = (c.name, c.value) if c.value is not None else ('', c.name)
        prefix = '#HttpOnly_' if c.has_nonstandard_attr('HttpOnly') else ''
        lines.append('\t'.join((
            prefix + c.domain, 'TRUE' if c.domain.startswith('.') else 'FALSE', c.path or '/',
            'TRUE' if c.secure else 'FALSE', str(int(c.expires)) if c.expires else '0', name, value or '')) + '\n')
    return ''.join(lines)


_cookie_cache = {}          # 路径 -> (修改时间, Cookie 列表)


def load_cookies(path):
    """读加密保存的 Cookie（按文件修改时间缓存，避免每次解析 / 下载都解密一遍）。"""
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        _cookie_cache.pop(path, None)
        return []
    cached = _cookie_cache.get(path)
    if not cached or cached[0] != mtime:
        data = read(path)
        cached = (mtime, parse_cookies(data.decode('utf-8', 'replace')) if data else [])
        _cookie_cache[path] = cached
    return list(cached[1])


def save_cookies(path, cookies):
    write(path, dump_cookies(cookies).encode('utf-8'))
    _cookie_cache.pop(path, None)


def forget(path):
    _cookie_cache.pop(path, None)


def import_plain_cookies(txt_path, bin_path):
    """把明文的 cookies.txt 加密保存成 bin_path，然后删掉明文文件。返回导入了多少条。
    读不出来返回 -1、里面没有 cookie 返回 0，这两种情况文件都留着不动；加密失败抛 OSError（明文也留着）。"""
    try:
        with open(txt_path, 'rb') as f:
            cookies = parse_cookies(f.read().decode('utf-8-sig', 'replace'))
    except OSError:
        return -1
    if not cookies:
        return 0
    try:
        st = os.stat(txt_path)
    except OSError:
        st = None
    save_cookies(bin_path, cookies)
    try:
        if st is not None:      # 保留原来的时间：界面上显示的「几天前导入」不会因为加密了一下就变成今天
            os.utime(bin_path, (st.st_atime, st.st_mtime))
        os.remove(txt_path)
    except OSError:
        pass
    return len(cookies)
