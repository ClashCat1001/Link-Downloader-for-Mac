"""按数据目录限制单实例，并通知已打开的窗口。"""
import fcntl
import os

from .config import DATA


class SingleInstance:
    def __init__(self):
        self._lock_fd = None
        self.primary = True
        self._activation = os.path.join(DATA, '.activate')
        fd = os.open(os.path.join(DATA, '.instance.lock'), os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            self.primary = False
            os.close(os.open(self._activation, os.O_CREAT | os.O_WRONLY, 0o600))
        except OSError:
            os.close(fd)
            raise
        else:
            self._lock_fd = fd

    def activation_requested(self):
        if self._lock_fd is not None:
            try:
                os.unlink(self._activation)
            except FileNotFoundError:
                return False
            return True
        return False

    def close(self):
        if self._lock_fd is not None:
            os.close(self._lock_fd)
            self._lock_fd = None
