"""Open downloaded files with the system and locate them in the file manager."""
import logging
import os
import subprocess

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

log = logging.getLogger(__name__)


def open_path(path):
    if not path:
        return False
    try:
        return QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.abspath(path)))
    except OSError:
        log.warning('无法打开文件或文件夹：%s', path, exc_info=True)
        return False


def reveal_path(path):
    if not path:
        return False
    path = os.path.abspath(path)
    try:
        if os.path.isfile(path):
            subprocess.Popen(['/usr/bin/open', '-R', path])
            return True
        while not os.path.isdir(path):
            parent = os.path.dirname(path)
            if parent == path:
                return False
            path = parent
        return open_path(path)
    except OSError:
        log.warning('无法在文件管理器中显示：%s', path, exc_info=True)
        return False
