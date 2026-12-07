"""Protect the portable session key with Windows DPAPI for the current user."""

import ctypes
import secrets
import sqlite3
from contextlib import closing
from ctypes import wintypes
from pathlib import Path

from digital_life.errors import ApplicationError


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def dpapi(data: bytes, *, protect: bool) -> bytes:
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    local_free = ctypes.WinDLL("kernel32", use_last_error=True).LocalFree
    local_free.argtypes = (ctypes.c_void_p,)
    local_free.restype = ctypes.c_void_p
    transform = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    transform.argtypes = (
        ctypes.POINTER(Blob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(Blob),
    )
    transform.restype = wintypes.BOOL
    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source, destination = Blob(len(data), buffer), Blob()
    # CRYPTPROTECT_UI_FORBIDDEN; leave the protection scoped to this Windows user.
    if not transform(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(destination)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(destination.data, destination.size)
    finally:
        local_free(destination.data)


def portable_key(directory: Path) -> bytes:
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(directory / "vault-key.sqlite3", timeout=15)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS vault (id INTEGER PRIMARY KEY, key BLOB NOT NULL)"
            )
            db.execute("BEGIN IMMEDIATE")
            entry = db.execute("SELECT key FROM vault WHERE id=1").fetchone()
            if entry:
                return dpapi(entry[0], protect=False)
            key = secrets.token_bytes(32)
            db.execute("INSERT INTO vault (id,key) VALUES (1,?)", (dpapi(key, protect=True),))
            return key
    except (sqlite3.Error, OSError):
        raise ApplicationError(503, "chatgpt_plan_storage_unavailable") from None
