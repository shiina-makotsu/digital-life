"""Recover this Windows user's existing Digital Life authorization."""

import json
import logging
import os
import re
import sys
from collections.abc import Iterable, Iterator
from functools import cached_property
from itertools import chain
from pathlib import Path
from threading import Lock

from digital_life.adapters.models.chatgpt_plan import ChatGPTPlan
from digital_life.adapters.models.windows_vault import portable_key
from digital_life.config import FIXTURE_CHARACTER, FIXTURE_OWNER, Settings
from digital_life.errors import ApplicationError
from digital_life.portable_storage import PortableStorage, StorageError, initialized
from digital_life.update_records import version_key

OWNER_SCOPE = json.dumps([FIXTURE_OWNER, FIXTURE_CHARACTER])
CURSOR_LINE = re.compile(r"""\s*DL_CURSOR_KEY\s*=\s*["']?([A-Za-z0-9_-]{43}=)["']?\s*""")
LOGGER = logging.getLogger(__name__)


def uses_windows_vault(settings: Settings) -> bool:
    return (
        sys.platform == "win32"
        and settings.portable_home is not None
        and settings.local_console_dir is not None
        and settings.console_origin is None
        and settings.chatgpt_plan_dir is None
    )


def local_directory(path: Path) -> bool:
    return (
        path.is_absolute()
        and not str(path).startswith("\\\\")
        and not (path.is_symlink() or path.is_junction())
        and path.is_dir()
    )


def installed_payloads(home: Path) -> Iterator[Path]:
    programs = home / "app"
    if not local_directory(home) or not local_directory(programs):
        return
    for payload in programs.glob("*"):
        if (
            version_key(payload.name)
            and local_directory(payload)
            and all((payload / name).is_file() for name in ("payload.ready", "portable_windows.py"))
        ):
            yield payload


def data_locations(home: Path) -> Iterator[Path]:
    try:
        yield PortableStorage(home).current()
    except (OSError, StorageError, ValueError, TypeError):
        pass
    yield home / "data"


def legacy_cursor(data: Path) -> bytes | None:
    try:
        if not local_directory(data) or not initialized(data):
            return None
        config = data / ".env"
        if config.is_symlink():
            return None
        with config.open(encoding="utf-8-sig") as stream:
            content = stream.read(65537)
        if len(content) <= 65536:
            for line in content.splitlines():
                if match := CURSOR_LINE.fullmatch(line):
                    return match[1].encode("ascii")
    except (OSError, ValueError):
        pass
    return None


def nearby_data(home: Path) -> Iterator[Path]:
    # 旧版曾把资料放在本机应用数据内。独立目录只识别同一层的数字生命安装。
    if appdata := os.getenv("LOCALAPPDATA"):
        yield Path(appdata) / "DigitalLife" / "data"
    if local_directory(home.parent):
        for sibling in home.parent.glob("*"):
            if sibling != home and next(installed_payloads(sibling), None) is not None:
                yield from data_locations(sibling)


class ChatGPTStores:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.legacy = ChatGPTPlan(settings.chatgpt_plan_dir, settings.cursor_key)
        self.uses_vault = uses_windows_vault(settings)
        self._checked_owner = False
        self._recovery_lock = Lock()

    @cached_property
    def active(self) -> ChatGPTPlan:
        if not self.uses_vault:
            return self.legacy
        directory = self.legacy.path.parent.parent / "windows-user"
        return ChatGPTPlan(directory, portable_key(directory))

    def _recover_owner(self, plan: ChatGPTPlan) -> None:
        home = self.settings.portable_home
        assert home is not None
        if plan.status(OWNER_SCOPE)["accounts"] or plan.import_legacy(OWNER_SCOPE, self.legacy):
            return
        checked = {self.legacy.path, plan.path}

        def eligible(directories: Iterable[Path]) -> Iterator[ChatGPTPlan]:
            for data in directories:
                cursor = legacy_cursor(data)
                if not cursor:
                    continue
                candidate = ChatGPTPlan(None, cursor)
                if candidate.path in checked:
                    continue
                checked.add(candidate.path)
                try:
                    if candidate.status(OWNER_SCOPE)["connected"]:
                        yield candidate
                except (ApplicationError, ValueError, TypeError):
                    continue

        for candidate in eligible(data_locations(home)):
            if plan.import_legacy(OWNER_SCOPE, candidate):
                return
        nested = (data for payload in installed_payloads(home) for data in data_locations(payload))
        # 独立安装可能授权了不同账号。只有候选唯一时才接回那份会话。
        candidates = eligible(chain(nested, nearby_data(home)))
        first = next(candidates, None)
        if first is not None and next(candidates, None) is None:
            plan.import_legacy(OWNER_SCOPE, first)

    def for_scope(self, scope: str) -> ChatGPTPlan:
        plan = self.active
        if self.uses_vault:
            if scope == OWNER_SCOPE:
                with self._recovery_lock:
                    if not self._checked_owner:
                        self._recover_owner(plan)
                        self._checked_owner = True
            else:
                plan.import_legacy(scope, self.legacy)
        return plan

    def recover_on_start(self) -> None:
        try:
            self.for_scope(OWNER_SCOPE)
        except (ApplicationError, OSError, ValueError, TypeError):
            LOGGER.warning("Could not open the local ChatGPT authorization store")
