"""macOS 钥匙串中的应用加密密钥。"""
import ctypes as ct
import functools
import secrets


_SERVICE = b'dev.linkdownloader.mac'
_ACCOUNT = b'credential-encryption-v1'
_DUPLICATE = -25299
_NOT_FOUND = -25300


@functools.lru_cache(maxsize=1)
def _frameworks():
    cf = ct.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
    sec = ct.CDLL('/System/Library/Frameworks/Security.framework/Security')
    ptr = ct.c_void_p
    cf.CFDictionaryCreateMutable.argtypes = (ptr, ct.c_long, ptr, ptr)
    cf.CFDictionaryCreateMutable.restype = ptr
    cf.CFDictionarySetValue.argtypes = (ptr, ptr, ptr)
    cf.CFDictionarySetValue.restype = None
    cf.CFStringCreateWithCString.argtypes = (ptr, ct.c_char_p, ct.c_uint32)
    cf.CFStringCreateWithCString.restype = ptr
    cf.CFDataCreate.argtypes = (ptr, ct.c_char_p, ct.c_long)
    cf.CFDataCreate.restype = ptr
    cf.CFDataGetBytePtr.argtypes = (ptr,)
    cf.CFDataGetBytePtr.restype = ptr
    cf.CFDataGetLength.argtypes = (ptr,)
    cf.CFDataGetLength.restype = ct.c_long
    cf.CFRelease.argtypes = (ptr,)
    cf.CFRelease.restype = None
    cf.CFGetTypeID.argtypes = (ptr,)
    cf.CFGetTypeID.restype = ct.c_ulong
    cf.CFDataGetTypeID.restype = ct.c_ulong
    sec.SecItemCopyMatching.argtypes = (ptr, ct.POINTER(ptr))
    sec.SecItemCopyMatching.restype = ct.c_int32
    sec.SecItemAdd.argtypes = (ptr, ptr)
    sec.SecItemAdd.restype = ct.c_int32
    return cf, sec


def _item(key=None):
    cf, sec = _frameworks()
    key_callbacks = ct.addressof(ct.c_byte.in_dll(cf, 'kCFTypeDictionaryKeyCallBacks'))
    value_callbacks = ct.addressof(ct.c_byte.in_dll(cf, 'kCFTypeDictionaryValueCallBacks'))
    query = cf.CFDictionaryCreateMutable(None, 0, key_callbacks, value_callbacks)
    if not query:
        raise OSError('无法创建 macOS 钥匙串查询')

    def set_value(name, value):
        cf.CFDictionarySetValue(query, ct.c_void_p.in_dll(sec, name), value)

    def set_created_value(name, value):
        if not value:
            raise OSError('无法创建 macOS 钥匙串数据')
        try:
            set_value(name, value)
        finally:
            cf.CFRelease(value)

    try:
        set_value('kSecClass', ct.c_void_p.in_dll(sec, 'kSecClassGenericPassword'))
        set_created_value('kSecAttrService', cf.CFStringCreateWithCString(None, _SERVICE, 0x08000100))
        set_created_value('kSecAttrAccount', cf.CFStringCreateWithCString(None, _ACCOUNT, 0x08000100))
        if key is not None:
            set_created_value('kSecValueData', cf.CFDataCreate(None, key, len(key)))
            status = sec.SecItemAdd(query, None)
            if status in (0, _DUPLICATE):
                return status == 0
        else:
            set_value('kSecReturnData', ct.c_void_p.in_dll(cf, 'kCFBooleanTrue'))
            result = ct.c_void_p()
            status = sec.SecItemCopyMatching(query, ct.byref(result))
            if status == _NOT_FOUND:
                return None
            if status == 0 and result.value:
                try:
                    if cf.CFGetTypeID(result) != cf.CFDataGetTypeID() or cf.CFDataGetLength(result) != 32:
                        raise OSError('macOS 钥匙串中的应用密钥格式无效')
                    return ct.string_at(cf.CFDataGetBytePtr(result), 32)
                finally:
                    cf.CFRelease(result)
        raise OSError(f'无法访问 macOS 钥匙串（错误 {status}）')
    finally:
        cf.CFRelease(query)


def load_key(create):
    key = _item()
    if key is None and create:
        candidate = secrets.token_bytes(32)
        key = candidate if _item(candidate) else _item()
    if key is None:
        raise OSError('macOS 钥匙串中找不到应用密钥')
    return key
