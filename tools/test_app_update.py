"""用模拟的 GitHub 发布信息检查 macOS 应用更新。"""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app_update  # noqa: E402

NOTES = '''一段开头的话。

## 更新内容

### 修复
- 修了 **一个** 问题
- [安卓版] 旧安卓版说明
  这一行也应跳过
### 新功能
- 自动准备 YouTube 组件
- [电脑版] 内置浏览器登录
  这是上一条的续行
- 【macOS】访达支持
### 改进
* 滚动更顺了

## 下载
- LinkDownloader-2.1.1-macos-arm64.zip
'''


def release(body=NOTES, arm_version='2.1.1', digest='sha256:' + 'ab' * 32):
    def asset(name, size):
        return {'name': name, 'size': size, 'browser_download_url': f'https://example.invalid/{name}', 'digest': digest}

    return {'html_url': 'https://example.invalid/release', 'published_at': '2026-11-10T08:00:00Z', 'body': body,
            'assets': [asset(f'LinkDownloader-{arm_version}-macos-arm64.zip', 50),
                       asset('LinkDownloader-2.0.0-macos-x86_64.zip', 60),
                       asset('LinkDownloader-9.9.9-windows-setup.exe', 100),
                       asset('notes.txt', 1)]}


class ParseRelease(unittest.TestCase):
    def test_asset_matches_native_architecture(self):
        arm = app_update.parse_release(release(), 'macos-arm64', '1.0')
        intel = app_update.parse_release(release(), 'macos-x86_64', '1.0')
        self.assertEqual((arm['version'], intel['version']), ('2.1.1', '2.0.0'))
        self.assertTrue(arm['download'].endswith('-macos-arm64.zip'))
        self.assertTrue(intel['download'].endswith('-macos-x86_64.zip'))
        self.assertEqual((arm['size'], arm['digest'], arm['published']), (50, 'ab' * 32, '2026-11-10T08:00:00Z'))

    def test_not_newer(self):
        self.assertIsNone(app_update.parse_release(release(), 'macos-arm64', '2.1.1'))
        self.assertIsNone(app_update.parse_release(release(), 'macos-arm64', '10.0'))

    def test_no_matching_architecture(self):
        data = release()
        data['assets'] = [asset for asset in data['assets'] if not asset['name'].endswith('-macos-arm64.zip')]
        self.assertIsNone(app_update.parse_release(data, 'macos-arm64', '1.0'))

    def test_version_compare_is_numeric(self):
        self.assertIsNotNone(app_update.parse_release(release(arm_version='2.10.0'), 'macos-arm64', '2.9.0'))

    def test_no_digest(self):
        self.assertEqual(app_update.parse_release(release(digest=None), 'macos-arm64', '1.0')['digest'], '')

    def test_requires_a_release_repository(self):
        with mock.patch.dict(os.environ, {'LINK_DOWNLOADER_RELEASE_REPO': ''}), \
                mock.patch.object(app_update, '_opener') as opener:
            self.assertIsNone(app_update.check('macos-arm64'))
            opener.assert_not_called()

    def test_uses_configured_release_repository(self):
        with mock.patch.dict(os.environ, {'LINK_DOWNLOADER_RELEASE_REPO': 'test-owner/mac-fork'}), \
                mock.patch.object(app_update, '_opener') as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.read.return_value = json.dumps(release()).encode()
            self.assertEqual(app_update.check('macos-arm64', '1.0')['version'], '2.1.1')
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url, 'https://api.github.com/repos/test-owner/mac-fork/releases/latest')


class ParseNotes(unittest.TestCase):
    def test_groups_in_fixed_order_and_platform_filter(self):
        got = app_update.parse_notes(NOTES)
        self.assertEqual([group['title'] for group in got], ['新功能', '改进', '修复'])
        self.assertEqual(got[0]['items'], ['自动准备 YouTube 组件', '内置浏览器登录 这是上一条的续行', '访达支持'])
        self.assertEqual(got[1]['items'], ['滚动更顺了'])
        self.assertEqual(got[2]['items'], ['修了 **一个** 问题'])

    def test_download_section_is_not_included(self):
        text = str(app_update.parse_notes(NOTES))
        self.assertNotIn('LinkDownloader', text)
        self.assertNotIn('开头的话', text)

    def test_fallback_plain_list(self):
        got = app_update.parse_notes('## 更新内容\n- 第一条\n- 第二条\n\n## 别的\n- 不要')
        self.assertEqual(got, [{'title': '', 'items': ['第一条', '第二条']}])

    def test_fallback_without_heading(self):
        got = app_update.parse_notes('修了几个问题\n- 甲\n- 乙')
        self.assertEqual(got, [{'title': '', 'items': ['修了几个问题', '甲', '乙']}])

    def test_empty(self):
        self.assertEqual(app_update.parse_notes(''), [])
        self.assertEqual(app_update.parse_notes(None), [])

    def test_group_only_for_other_platform_is_dropped(self):
        got = app_update.parse_notes('## 更新内容\n### 新功能\n- [安卓版] 手机的\n### 修复\n- 通用的')
        self.assertEqual(got, [{'title': '修复', 'items': ['通用的']}])


if __name__ == '__main__':
    unittest.main(verbosity=1)
