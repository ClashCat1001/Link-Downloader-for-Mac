import os
import sys

# 给从访达打开的应用提供标准输出与错误流。
if sys.stdout is None or sys.stderr is None:
    _devnull = open(os.devnull, 'w', encoding='utf-8')
    sys.stdout = sys.stdout or _devnull
    sys.stderr = sys.stderr or _devnull

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def selftest(out_path, urls):
    """--selftest 输出文件 链接...：不启动界面，解析链接并把清晰度列表写入文件（排查打包问题用）。"""
    import threading
    from app import core
    from app.config import Settings, ffmpeg_dir
    settings = Settings.load()
    from app import core_update
    core.preload()
    lines = [f'ffmpeg: {ffmpeg_dir()}', f'yt-dlp: {core_update.current_version()}']
    lock = threading.Lock()
    done = threading.Semaphore(0)

    def ok(url, v):
        with lock:
            lines.append(f'OK [{v.platform}] {v.title[:60]} | ' + ' ; '.join(o.label for o in v.options))
        done.release()

    def err(url, msg, raw):
        with lock:
            lines.append(f'FAIL {url} | {msg} | {raw[:300]}')
        done.release()

    parser = core.Parser(lambda: settings, lambda level, msg: None)
    for u in urls:
        parser.submit(u, ok, err, lambda url, subs: (lines.append(f'EXPAND {url} -> {len(subs)}'), done.release()))
    for _ in urls:
        done.acquire(timeout=300)
    # 解析 YouTube 时如果电脑上没有 JS 运行时，会先把 Deno 下载到数据目录：放在解析之后再看
    lines.insert(1, f'js runtimes: {core._js_runtimes()}')
    # 检查浏览器与凭据组件是否包含在打包版中。
    from app import browser, proc_job
    proc_job.install()
    try:
        if browser.available():
            lines.insert(2, f'browser: {browser.find_browser()[1]} ok, {len(browser.read_cookies())} cookies')
        else:
            lines.insert(2, 'browser: 没有找到 Edge、Chrome 或 Brave')
    except Exception as e:  # noqa: BLE001
        lines.insert(2, f'browser: FAIL {type(e).__name__}: {e}')
    finally:
        browser.shutdown()
    try:
        from Cryptodome.Cipher import AES
        from app.macos_keychain import _frameworks
        _frameworks()
        # 自检用临时密钥验证加密库。
        cipher = AES.new(os.urandom(32), AES.MODE_GCM)
        cipher.encrypt_and_digest(b'selftest')
        lines.insert(3, 'secure store: macOS Keychain framework and AES-GCM ok')
    except Exception as e:  # noqa: BLE001
        lines.insert(3, f'secure store: FAIL {type(e).__name__}: {e}')
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    if sys.platform != 'darwin':
        sys.exit('此项目面向 macOS。')
    from app.single_instance import SingleInstance
    instance = SingleInstance()
    try:
        if instance.primary:
            from app.config import prepare_data
            prepare_data()
            if getattr(sys, 'frozen', False):
                # 在导入 yt_dlp 或打开界面前应用更新，并持有数据目录的单实例锁。
                from app import core_update
                core_update.install_override()
            if len(sys.argv) > 2 and sys.argv[1] == '--selftest':
                selftest(sys.argv[2], sys.argv[3:])
            else:
                from app.gui import run
                run(instance)
    finally:
        instance.close()
