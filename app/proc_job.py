"""为媒体工具和 JS 运行时建立独立进程组，退出时清理仍在运行的进程组。"""
import atexit
import os
import signal
import subprocess
import tempfile
import threading
from contextlib import contextmanager

_local = threading.local()

_MANAGED_TOOLS = {'ffmpeg', 'ffprobe', 'deno', 'node', 'bun', 'caffeinate'}
_installed = False
_closing = False
_children = {}
_child_lock = threading.Lock()


def _program(args):
    """要启动的程序名（小写），认不出时返回空字符串"""
    first = (args[0] if args else '') if isinstance(args, (list, tuple)) else args
    if isinstance(first, bytes):
        first = first.decode(errors='ignore')
    if not isinstance(first, (str, os.PathLike)):
        return ''
    first = os.fspath(first)
    if isinstance(args, str):        # 整条命令写成一个字符串：取第一段（可能带引号）
        first = first[1:].split('"', 1)[0] if first.startswith('"') else first.split(' ', 1)[0]
    return os.path.basename(first).lower()


def install():
    """程序启动时安装子进程管理。"""
    global _installed
    if _installed:
        return True
    original = subprocess.Popen.__init__

    def init(self, *args, **kwargs):
        cmd = args[0] if args else kwargs.get('args')
        if (_program(cmd) not in _MANAGED_TOOLS or getattr(_local, 'detached', 0)
                or kwargs.get('process_group', -1) != -1 or len(args) > 15):
            original(self, *args, **kwargs)
            return
        kwargs['start_new_session'] = True
        with _child_lock:
            if _closing:
                raise OSError('软件正在退出')
            original(self, *args, **kwargs)
            ended = [pid for pid, child in _children.items() if child.poll() is not None]
            for pid in ended:
                del _children[pid]
            _children[self.pid] = self

    subprocess.Popen.__init__ = init
    _installed = True
    atexit.register(shutdown)
    return True


def shutdown():
    """关闭此进程启动且仍在运行的媒体与运行时进程组。"""
    global _closing
    if not _installed:
        return
    with _child_lock:
        _closing = True
        for child in _children.values():
            if child.poll() is None:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except OSError:
                    pass
        _children.clear()


def run_ffmpeg(cmd, cwd=None, should_stop=None):
    """运行一条 ffmpeg 命令直到结束。出错时抛 RuntimeError（带 ffmpeg 最后几行报错）；
    should_stop() 变成真（用户点了取消 / 暂停）时结束它、抛 InterruptedError。"""
    with tempfile.TemporaryFile() as err:
        p = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err)
        while True:
            try:
                p.wait(0.2)
                break
            except subprocess.TimeoutExpired:
                if should_stop and should_stop():
                    p.kill()
                    p.wait()
                    raise InterruptedError('cancelled') from None
        if p.returncode:
            err.seek(0)
            raise RuntimeError(err.read().decode('utf-8', 'replace').strip()[-300:] or f'ffmpeg 退出码 {p.returncode}')


def stay_awake():
    """告诉系统「还在干活」：重新计「多久不用就睡眠」的时间。下载、录直播、合并时隔一会儿叫一次，电脑就不会下到一半
    自己睡着（屏幕照常会关）；没有数据在传了就不再叫，该睡还是会睡。"""
    try:
        subprocess.Popen(['/usr/bin/caffeinate', '-i', '-t', '30', '-w', str(os.getpid())],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


@contextmanager
def detached():
    """在这个上下文内启动的子进程可在软件退出后继续运行。"""
    _local.detached = getattr(_local, 'detached', 0) + 1
    try:
        yield
    finally:
        _local.detached -= 1
