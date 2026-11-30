"""Windows DPAPI protection for user-configured API keys.

Falls back to an explicit, clearly reported unencrypted mode on non-Windows
platforms.  Secrets are never logged.
"""
from __future__ import annotations

import base64
import ctypes
import sys
from ctypes import wintypes

from app.core.logging import get_logger

logger = get_logger(__name__)

IS_WINDOWS = sys.platform == "win32"
PREFIX = "dpapi:"


class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> DATA_BLOB:
    buffer = ctypes.create_string_buffer(data, len(data))
    return DATA_BLOB(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))


def _blob_bytes(blob: DATA_BLOB) -> bytes:
    return ctypes.string_at(blob.pbData, blob.cbData)


def protect(secret: str) -> str:
    if not secret:
        return ""
    if not IS_WINDOWS:
        logger.warning("DPAPI unavailable: API key stored without OS encryption")
        return secret
    try:
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        blob_in = _blob(secret.encode("utf-8"))
        blob_out = DATA_BLOB()
        if not crypt32.CryptProtectData(
            ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
        ):
            raise ctypes.WinError()
        encrypted = _blob_bytes(blob_out)
        kernel32.LocalFree(blob_out.pbData)
        return PREFIX + base64.b64encode(encrypted).decode("ascii")
    except Exception as exc:
        logger.error("DPAPI encryption failed: %s", exc)
        raise


def unprotect(value: str) -> str:
    if not value:
        return ""
    if not value.startswith(PREFIX):
        return value
    if not IS_WINDOWS:
        return ""
    try:
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        raw = base64.b64decode(value[len(PREFIX):])
        blob_in = _blob(raw)
        blob_out = DATA_BLOB()
        if not crypt32.CryptUnprotectData(
            ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
        ):
            raise ctypes.WinError()
        decrypted = _blob_bytes(blob_out)
        kernel32.LocalFree(blob_out.pbData)
        return decrypted.decode("utf-8")
    except Exception as exc:
        logger.error("DPAPI decryption failed: %s", exc)
        return ""
