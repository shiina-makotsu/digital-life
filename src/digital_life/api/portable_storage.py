"""本机控制台的资料迁移入口和 Windows 文件夹选择框。"""

import ctypes
from ctypes import wintypes
from threading import Lock
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import StringConstraints

from digital_life.api.console_auth import ConsoleSessions
from digital_life.api.model_settings import Form
from digital_life.errors import ApplicationError
from digital_life.portable_storage import PortableStorage, StorageError


class StorageDestination(Form):
    path: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1024)]


def choose_folder() -> str | None:
    class BrowseInfo(ctypes.Structure):
        _fields_ = [
            ("owner", wintypes.HWND),
            ("root", ctypes.c_void_p),
            ("display", wintypes.LPWSTR),
            ("title", wintypes.LPCWSTR),
            ("flags", wintypes.UINT),
            ("callback", ctypes.c_void_p),
            ("parameter", wintypes.LPARAM),
            ("image", ctypes.c_int),
        ]

    shell, ole = ctypes.windll.shell32, ctypes.windll.ole32
    shell.SHBrowseForFolderW.restype = ctypes.c_void_p
    shell.SHGetPathFromIDListEx.argtypes = (
        ctypes.c_void_p,
        wintypes.LPWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
    )
    ole.CoTaskMemFree.argtypes = (ctypes.c_void_p,)
    # 新样式的文件夹选择框需要在当前线程初始化单线程 COM。
    if ole.CoInitializeEx(None, 2) < 0:
        raise OSError("Unable to initialize the Windows folder picker.")
    try:
        name = ctypes.create_unicode_buffer(260)
        browse = BrowseInfo(None, None, name, "选择角色资料的新文件夹", 0x51)
        folder = shell.SHBrowseForFolderW(ctypes.byref(browse))
        if not folder:
            return None
        try:
            path = ctypes.create_unicode_buffer(32768)
            if not shell.SHGetPathFromIDListEx(folder, path, len(path), 0):
                raise OSError("Unable to read the selected folder.")
            return path.value
        finally:
            ole.CoTaskMemFree(folder)
    finally:
        ole.CoUninitialize()


def mount_portable_storage(app: FastAPI, sessions: ConsoleSessions, require_session) -> None:
    home, local = sessions.settings.portable_home, sessions.settings.local_console_dir
    assert home is not None and local is not None
    storage = PortableStorage(home)
    request_lock = Lock()
    chooser_lock = Lock()

    def require_local_owner(request: Request, _session: dict = Depends(require_session)) -> None:
        sessions.require_local_console(request)

    route = dict(include_in_schema=False, dependencies=[Depends(require_local_owner)])

    @app.post("/console/api/storage/status", **route)
    def status() -> JSONResponse:
        try:
            return JSONResponse(
                {
                    **storage.status(),
                    "program_directory": str(sessions.settings.portable_app_dir or home),
                },
                headers={"Cache-Control": "no-store"},
            )
        except (OSError, ValueError, StorageError) as error:
            raise ApplicationError(409, "storage_current_unavailable") from error

    @app.post("/console/api/storage/choose", **route)
    def choose() -> dict:
        if not chooser_lock.acquire(blocking=False):
            raise ApplicationError(409, "storage_picker_open")
        try:
            return {"path": choose_folder()}
        except OSError as error:
            raise ApplicationError(503, "storage_picker_unavailable") from error
        finally:
            chooser_lock.release()

    @app.post("/console/api/storage/move", status_code=202, **route)
    def move(form: StorageDestination) -> dict:
        try:
            with request_lock:
                return storage.request(form.path)
        except StorageError as error:
            raise ApplicationError(409, str(error)) from error
        except (OSError, ValueError) as error:
            raise ApplicationError(409, "storage_path_unavailable") from error
