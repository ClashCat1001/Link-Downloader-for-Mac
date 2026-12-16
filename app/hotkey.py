"""系统全局快捷键，可在窗口隐藏时响应。"""
from PySide6.QtCore import QObject, Signal

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_COMMAND = 0x1, 0x2, 0x4, 0x8
_MODS = {'ctrl': MOD_CONTROL, 'control': MOD_CONTROL, 'alt': MOD_ALT, 'option': MOD_ALT,
         'shift': MOD_SHIFT, 'cmd': MOD_COMMAND, 'command': MOD_COMMAND, 'win': MOD_COMMAND}
HOTKEY_ID = 0xB17E


def parse(seq):
    """'Ctrl+Option+D' → (修饰键, 虚拟键码)；格式不对返回 None。"""
    parts = [p.strip().lower() for p in (seq or '').replace(' ', '').split('+') if p.strip()]
    if len(parts) < 2:
        return None
    mods = 0
    for p in parts[:-1]:
        if p not in _MODS:
            return None
        mods |= _MODS[p]
    key = parts[-1].upper()
    if len(key) == 1 and key.isascii() and key.isalnum():
        vk = ord(key)
    elif key.startswith('F') and key[1:].isdigit() and 1 <= int(key[1:]) <= 12:
        vk = 0x70 + int(key[1:]) - 1
    else:
        return None
    if not mods & (MOD_CONTROL | MOD_ALT | MOD_COMMAND):
        return None          # 至少要有 Ctrl / Option / Command，避免和普通打字冲突
    return mods, vk


class GlobalHotkey(QObject):
    activated = Signal()

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.current = ''
        self._mac = None

    def register(self, seq):
        """注册快捷键，格式无效或系统拒绝注册时返回 False。"""
        self.unregister()
        parsed = parse(seq)
        if not parsed:
            return False
        from .mac_hotkey import MacHotkey

        try:
            hotkey = MacHotkey(HOTKEY_ID, self.activated.emit)
            if not hotkey.register(*parsed):
                return False
        except OSError:
            return False
        self._mac = hotkey
        self.current = seq
        return True

    def unregister(self):
        if self._mac is not None:
            self._mac.close()
            self._mac = None
        self.current = ''
