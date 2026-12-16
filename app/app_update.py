"""检查与本机架构匹配的 macOS 应用更新。"""
import json
import os
import re
import platform as host_platform
import urllib.request

from . import APP_VERSION

_ASSET = re.compile(r'^LinkDownloader-(\d+(?:\.\d+)*)-(macos-(?:arm64|x86_64))\.zip$')
_MAC_TAGS = ('macOS', 'Mac', '电脑版', '桌面版')
_OTHER_TAGS = ('Windows', 'PC', 'Linux', '安卓', '安卓版', 'Android', '手机版')
_REPOSITORY = re.compile(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+')
GROUPS = ('新功能', '改进', '修复')


def _norm(v):
    return tuple(int(x) for x in re.findall(r'\d+', v or ''))


def parse_notes(body):
    """发布说明 → [{'title': '新功能', 'items': ['…', …]}, …]，只留这个平台的和通用的条目。
    没有按约定分组时返回一组没有标题的普通列表；什么都没有返回 []。"""
    lines = [line.rstrip() for line in (body or '').replace('\r\n', '\n').split('\n')]
    # 只看「## 更新内容」这一节（没有这一节就看全文）
    start = next((i for i, line in enumerate(lines) if re.match(r'##\s*更新内容', line.strip())), None)
    if start is not None:
        end = next((i for i in range(start + 1, len(lines)) if re.match(r'##\s+\S', lines[i].strip())
                    and not lines[i].strip().startswith('###')), len(lines))
        lines = lines[start + 1:end]
    groups, plain = [], []
    cur = None
    skipping = False
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        m = re.match(r'###\s*(.+?)\s*#*$', line)
        if m:
            cur = {'title': m.group(1).strip(), 'items': []}
            groups.append(cur)
            skipping = False
            continue
        if re.match(r'#{1,2}\s', line):
            continue
        m = re.match(r'(?:[-*+•]|\d+[.、])\s+(.*)$', line)
        bullet = bool(m)
        text = (m.group(1) if m else line).strip()
        tag = re.match(r'[\[【(（]\s*([^\]】)）]{1,12})\s*[\]】)）]\s*[:：]?\s*(.*)$', text)
        if not bullet and skipping:
            continue                                # 被跳过的那一条的续行
        skipping = bool(tag and tag.group(1).strip() in _OTHER_TAGS)
        if skipping:
            continue                                # 只适用于另一端的
        if tag and tag.group(1).strip() in _MAC_TAGS:
            text = tag.group(2).strip()
        if not text:
            continue
        target = cur['items'] if cur is not None else plain
        if bullet or not target:
            target.append(text)
        else:
            target[-1] += ' ' + text                # 上一条的续行
    groups = [g for g in groups if g['items']]
    if groups:
        order = {t: i for i, t in enumerate(GROUPS)}
        groups.sort(key=lambda g: order.get(g['title'], len(order)))
        if plain:
            groups.insert(0, {'title': '', 'items': plain})
        return groups
    return [{'title': '', 'items': plain}] if plain else []


def parse_release(data, platform, current=APP_VERSION, page=''):
    """从发布附件中选取匹配本机架构的最新 ZIP。"""
    best, asset = None, None
    for candidate in data.get('assets') or []:
        match = _ASSET.fullmatch(candidate.get('name') or '')
        if not match or match[2] != platform:
            continue
        version = match[1]
        if best is None or _norm(version) > _norm(best):
            best, asset = version, candidate
    if not best or _norm(best) <= _norm(current):
        return None
    digest = asset.get('digest') or ''
    body = data.get('body') or ''
    return {'version': best, 'page': data.get('html_url') or page,
            'download': asset.get('browser_download_url') or '', 'notes': body[:4000],
            'sections': parse_notes(body), 'published': data.get('published_at') or '',
            'size': int(asset.get('size') or 0), 'digest': digest[7:].lower() if digest.startswith('sha256:') else '',
            'name': asset['name']}


def _opener(proxy=''):
    """设置里填了 http(s) 代理就用它；没填（或者是 urllib 不支持的 socks 代理）跟随系统代理。"""
    if proxy and proxy.lower().startswith(('http://', 'https://')):
        return urllib.request.build_opener(urllib.request.ProxyHandler({'http': proxy, 'https': proxy}))
    return urllib.request.build_opener()


def current_platform():
    return f'macos-{host_platform.machine()}'


def release_repository(platform=None):
    platform = current_platform() if platform is None else platform
    repo = (os.environ.get('LINK_DOWNLOADER_RELEASE_REPO') or '').strip()
    if platform in ('macos-arm64', 'macos-x86_64') and _REPOSITORY.fullmatch(repo):
        return repo
    return ''


def check(platform=None, current=APP_VERSION, timeout=10, proxy=''):
    """返回对应平台的新版本。macOS 使用分支自己的 GitHub Release。"""
    platform = current_platform() if platform is None else platform
    repo = release_repository(platform)
    if not repo:
        return None
    api = f'https://api.github.com/repos/{repo}/releases/latest'
    req = urllib.request.Request(api, headers={'User-Agent': 'LinkDownloader-update-check',
                                              'Accept': 'application/vnd.github+json'})
    with _opener(proxy).open(req, timeout=timeout) as response:
        data = json.load(response)
    return parse_release(data, platform, current, page=f'https://github.com/{repo}/releases/latest')
