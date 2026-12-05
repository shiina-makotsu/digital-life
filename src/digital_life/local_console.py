"""在用户目录中交接一次性的本机控制台登录凭证。"""

import hashlib
import re
import secrets
from pathlib import Path
from time import time

LIFETIME = 180
TICKET = re.compile(r"[A-Za-z0-9_-]{43}\Z")


def _ticket_path(directory: Path, value: str) -> Path:
    return directory / ("login-" + hashlib.sha256(value.encode("ascii")).hexdigest())


def login_url(origin: str, directory: Path, *, storage_page: bool = False) -> str:
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink():
        raise OSError("Local console directory must be private.")
    for path in directory.glob("login-*"):
        try:
            if time() - path.stat().st_mtime > LIFETIME:
                path.unlink(missing_ok=True)
        except FileNotFoundError:
            pass
    value = secrets.token_urlsafe(32)
    _ticket_path(directory, value).touch(mode=0o600, exist_ok=False)
    # 浏览器只在页面片段接收凭证，避免它出现在 HTTP 请求地址和访问日志。
    suffix = "&page=storage" if storage_page else ""
    return f"{origin}/login#ticket={value}{suffix}"


def redeem(directory: Path, value: str) -> bool:
    if not TICKET.fullmatch(value):
        return False
    path = _ticket_path(directory, value)
    try:
        age = time() - path.stat().st_mtime
        path.unlink()
    except FileNotFoundError:
        return False
    return 0 <= age <= LIFETIME
