"""macOS global hotkey bindings for the existing shortcut parser."""
import ctypes as ct

from .hotkey import MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_COMMAND

# The kVK_ANSI_* virtual codes identify physical key positions.
_KEY_CODES = {
    'A': 0x00, 'B': 0x0B, 'C': 0x08, 'D': 0x02, 'E': 0x0E, 'F': 0x03, 'G': 0x05,
    'H': 0x04, 'I': 0x22, 'J': 0x26, 'K': 0x28, 'L': 0x25, 'M': 0x2E, 'N': 0x2D,
    'O': 0x1F, 'P': 0x23, 'Q': 0x0C, 'R': 0x0F, 'S': 0x01, 'T': 0x11, 'U': 0x20,
    'V': 0x09, 'W': 0x0D, 'X': 0x07, 'Y': 0x10, 'Z': 0x06,
    '0': 0x1D, '1': 0x12, '2': 0x13, '3': 0x14, '4': 0x15,
    '5': 0x17, '6': 0x16, '7': 0x1A, '8': 0x1C, '9': 0x19,
}
_FUNCTION_KEYS = (0x7A, 0x78, 0x63, 0x76, 0x60, 0x61, 0x62, 0x64, 0x65, 0x6D, 0x67, 0x6F)
_MODIFIERS = {MOD_COMMAND: 1 << 8, MOD_SHIFT: 1 << 9, MOD_ALT: 1 << 11, MOD_CONTROL: 1 << 12}
_SIGNATURE = int.from_bytes(b'LkDl', 'big')
_KEYBOARD_EVENT = int.from_bytes(b'keyb', 'big')
_DIRECT_OBJECT = int.from_bytes(b'----', 'big')
_HOTKEY_ID_TYPE = int.from_bytes(b'hkid', 'big')
_PRESSED = 5
_EXCLUSIVE = 1
_NOT_HANDLED = -9874
_Handler = ct.CFUNCTYPE(ct.c_int32, ct.c_void_p, ct.c_void_p, ct.c_void_p)


class _EventType(ct.Structure):
    _fields_ = [('event_class', ct.c_uint32), ('kind', ct.c_uint32)]


class _HotkeyID(ct.Structure):
    _fields_ = [('signature', ct.c_uint32), ('id', ct.c_uint32)]


class MacHotkey:
    def __init__(self, hotkey_id, activate):
        self._id = _HotkeyID(_SIGNATURE, hotkey_id)
        self._activate = activate
        self._callback = _Handler(self._event)
        self._handler = ct.c_void_p()
        self._hotkey = ct.c_void_p()
        carbon = self._carbon = ct.CDLL('/System/Library/Frameworks/Carbon.framework/Carbon')
        carbon.GetApplicationEventTarget.argtypes = []
        carbon.GetApplicationEventTarget.restype = ct.c_void_p
        carbon.InstallEventHandler.argtypes = [ct.c_void_p, _Handler, ct.c_uint32, ct.POINTER(_EventType),
                                               ct.c_void_p, ct.POINTER(ct.c_void_p)]
        carbon.RegisterEventHotKey.argtypes = [ct.c_uint32, ct.c_uint32, _HotkeyID, ct.c_void_p, ct.c_uint32,
                                               ct.POINTER(ct.c_void_p)]
        carbon.GetEventParameter.argtypes = [ct.c_void_p, ct.c_uint32, ct.c_uint32, ct.c_void_p, ct.c_uint32,
                                             ct.c_void_p, ct.POINTER(_HotkeyID)]
        carbon.UnregisterEventHotKey.argtypes = [ct.c_void_p]
        carbon.RemoveEventHandler.argtypes = [ct.c_void_p]

    def _event(self, _next, event, _user_data):
        pressed = _HotkeyID()
        status = self._carbon.GetEventParameter(event, _DIRECT_OBJECT, _HOTKEY_ID_TYPE, None, ct.sizeof(pressed),
                                                None, ct.byref(pressed))
        if status or (pressed.signature, pressed.id) != (self._id.signature, self._id.id):
            return _NOT_HANDLED
        self._activate()
        return 0

    def register(self, modifiers, key):
        code = _FUNCTION_KEYS[key - 0x70] if 0x70 <= key <= 0x7B else _KEY_CODES[chr(key)]
        flags = sum(native for mask, native in _MODIFIERS.items() if modifiers & mask)
        target = self._carbon.GetApplicationEventTarget()
        event_type = _EventType(_KEYBOARD_EVENT, _PRESSED)
        if self._carbon.InstallEventHandler(target, self._callback, 1, ct.byref(event_type), None,
                                            ct.byref(self._handler)):
            return False
        if self._carbon.RegisterEventHotKey(code, flags, self._id, target, _EXCLUSIVE, ct.byref(self._hotkey)):
            self.close()
            return False
        return True

    def close(self):
        if self._hotkey:
            self._carbon.UnregisterEventHotKey(self._hotkey)
            self._hotkey = ct.c_void_p()
        if self._handler:
            self._carbon.RemoveEventHandler(self._handler)
            self._handler = ct.c_void_p()
