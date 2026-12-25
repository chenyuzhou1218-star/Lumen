"""AES for password-protected PDFs, from the OpenSSL that Python itself carries (libcrypto), so that nothing has to be installed; on a Mac from the
system (CommonCrypto); a slow one in plain Python stands in where neither can be found. pypdf asks for it through install()."""
from __future__ import annotations

import ctypes
import ctypes.util
import os
from pathlib import Path
import secrets
import sys

_LIB = None


def _lib():
    global _LIB
    if _LIB is None and sys.platform == 'darwin':  # never libcrypto here: the Mac ends every program that loads the one it has
        _LIB = False
        try:
            lib = ctypes.CDLL('/usr/lib/libSystem.B.dylib')
            lib.CCCrypt.restype = ctypes.c_int32
            lib.CCCrypt.argtypes = [ctypes.c_uint32] * 3 + [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
            _LIB = lib
        except (OSError, AttributeError):
            pass
    elif _LIB is None:
        _LIB = False
        names = [Path(sys.base_prefix) / 'DLLs' / 'libcrypto-3.dll', Path(sys.executable).parent / 'libcrypto-3.dll', Path(sys.base_prefix) / 'libcrypto-3.dll', Path(sys.base_prefix) / 'lib' / 'libcrypto.so.3',
                 ctypes.util.find_library('crypto'), 'libcrypto.so.3', 'libcrypto.so.1.1']
        for name in names:
            try:
                if not name or (isinstance(name, Path) and not name.is_file()):
                    continue
                lib = ctypes.CDLL(str(name))
                lib.EVP_CIPHER_CTX_new.restype = ctypes.c_void_p
                for f in ('aes_128_cbc', 'aes_256_cbc', 'aes_128_ecb', 'aes_256_ecb'):
                    getattr(lib, f'EVP_{f}').restype = ctypes.c_void_p
                lib.EVP_CipherInit_ex.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
                lib.EVP_CIPHER_CTX_set_padding.argtypes = [ctypes.c_void_p, ctypes.c_int]
                lib.EVP_CipherUpdate.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_int), ctypes.c_char_p, ctypes.c_int]
                lib.EVP_CIPHER_CTX_free.argtypes = [ctypes.c_void_p]
                _LIB = lib
                break
            except (OSError, AttributeError):
                continue
    return _LIB


def _run(mode: str, key: bytes, iv: bytes | None, data: bytes, encrypt: bool) -> bytes:
    if not data:
        return b''
    lib = _lib()
    if not lib:
        return _plain(mode, key, iv, data, encrypt)
    if sys.platform == 'darwin':
        out, n = ctypes.create_string_buffer(len(data)), ctypes.c_size_t(0)
        if lib.CCCrypt(0 if encrypt else 1, 0, 2 if mode == 'ecb' else 0, key, len(key), iv, data, len(data), out, len(data), ctypes.byref(n)) != 0:
            raise ValueError('AES')
        return out.raw[:n.value]
    ctx = lib.EVP_CIPHER_CTX_new()
    try:
        out, n = ctypes.create_string_buffer(len(data) + 32), ctypes.c_int(0)
        if not lib.EVP_CipherInit_ex(ctx, getattr(lib, f'EVP_aes_{len(key) * 8}_{mode}')(), None, key, iv, int(encrypt)):
            raise ValueError('AES')
        lib.EVP_CIPHER_CTX_set_padding(ctx, 0)
        lib.EVP_CipherUpdate(ctx, out, ctypes.byref(n), data, len(data))
        return out.raw[:n.value]
    finally:
        lib.EVP_CIPHER_CTX_free(ctx)


# ---- the same in Python, for a computer without the library

def _tables():
    p, q, box = 1, 1, [0] * 256
    while True:
        p = p ^ (p << 1) & 0xff ^ (0x1b if p & 0x80 else 0)
        q ^= q << 1
        q ^= q << 2
        q ^= q << 4
        q &= 0xff
        q ^= 0x09 if q & 0x80 else 0
        rot = lambda v, n: (v << n | v >> (8 - n)) & 0xff  # noqa: E731
        box[p] = q ^ rot(q, 1) ^ rot(q, 2) ^ rot(q, 3) ^ rot(q, 4) ^ 0x63
        if p == 1:
            break
    box[0] = 0x63
    back = [0] * 256
    for i, v in enumerate(box):
        back[v] = i
    return box, back


BOX, BACK = _tables()


def _mul(a: int, b: int) -> int:
    r = 0
    while b:
        r ^= a if b & 1 else 0
        a = (a << 1) ^ (0x11b if a & 0x80 else 0)
        b >>= 1
    return r


def _keys(key: bytes) -> list:
    n = len(key) // 4
    w = [list(key[i * 4:i * 4 + 4]) for i in range(n)]
    rc = 1
    for i in range(n, 4 * (n + 7)):
        t = list(w[-1])
        if i % n == 0:
            t = [BOX[x] for x in t[1:] + t[:1]]
            t[0] ^= rc
            rc = _mul(rc, 2)
        elif n > 6 and i % n == 4:
            t = [BOX[x] for x in t]
        w.append([a ^ b for a, b in zip(w[i - n], t)])
    return [sum(w[i:i + 4], []) for i in range(0, len(w), 4)]


def _block(b: bytes, keys: list, encrypt: bool) -> bytes:
    s = [x ^ k for x, k in zip(b, keys[0] if encrypt else keys[-1])]
    for r in range(1, len(keys)):
        if encrypt:
            s = [BOX[s[(i + 4 * (i % 4)) % 16]] for i in range(16)]
            if r < len(keys) - 1:
                s = [_mul(s[c + i], 2) ^ _mul(s[c + (i + 1) % 4], 3) ^ s[c + (i + 2) % 4] ^ s[c + (i + 3) % 4] for c in range(0, 16, 4) for i in range(4)]
            s = [x ^ k for x, k in zip(s, keys[r])]
        else:
            s = [BACK[s[(i - 4 * (i % 4)) % 16]] for i in range(16)]
            s = [x ^ k for x, k in zip(s, keys[-1 - r])]
            if r < len(keys) - 1:
                s = [_mul(s[c + i], 14) ^ _mul(s[c + (i + 1) % 4], 11) ^ _mul(s[c + (i + 2) % 4], 13) ^ _mul(s[c + (i + 3) % 4], 9) for c in range(0, 16, 4) for i in range(4)]
    return bytes(s)


def _plain(mode: str, key: bytes, iv: bytes | None, data: bytes, encrypt: bool) -> bytes:
    keys, out, last = _keys(key), [], iv or bytes(16)
    for i in range(0, len(data) - 15, 16):
        b = data[i:i + 16]
        if mode == 'ecb':
            out.append(_block(b, keys, encrypt))
        elif encrypt:
            last = _block(bytes(x ^ y for x, y in zip(b, last)), keys, True)
            out.append(last)
        else:
            out.append(bytes(x ^ y for x, y in zip(_block(b, keys, False), last)))
            last = b
    return b''.join(out)


def install() -> None:
    """Gives pypdf an AES when it has none of its own."""
    import pypdf._encryption as enc
    from pypdf._crypt_providers import crypt_provider

    if crypt_provider[0] in ('cryptography', 'pycryptodome'):
        return
    base = enc.CryptBase

    class CryptAES(base):
        def __init__(self, key: bytes) -> None:
            self.key = key

        def encrypt(self, data: bytes) -> bytes:
            iv, pad = secrets.token_bytes(16), 16 - len(data) % 16
            return iv + _run('cbc', self.key, iv, data + bytes([pad]) * pad, True)

        def decrypt(self, data: bytes, strict: bool = False) -> bytes:
            iv, body = data[:16], data[16:]
            if not body:
                return body
            plain = _run('cbc', self.key, iv, body[:len(body) - len(body) % 16], False)
            return plain[:-plain[-1]] if plain and 1 <= plain[-1] <= 16 else plain

    enc.CryptAES = CryptAES
    enc.aes_ecb_encrypt = lambda key, data: _run('ecb', key, None, data, True)
    enc.aes_ecb_decrypt = lambda key, data: _run('ecb', key, None, data, False)
    enc.aes_cbc_encrypt = lambda key, iv, data: _run('cbc', key, iv, data, True)
    enc.aes_cbc_decrypt = lambda key, iv, data: _run('cbc', key, iv, data, False)


if os.environ.get('CODEPDF_SLOW_AES'):
    _LIB = False
