"""记录便携版的资料位置，由本机启动器在停机期间迁移。"""

import filecmp
import shutil
import stat
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from digital_life.update_records import read_record, write_record

RECEIPT = ".digital-life-move.json"
TRANSIENT = {
    Path(): {RECEIPT, "application.lock", "console", "startup.failed"},
    Path("desktop"): {"installed", "runtime"},
}


class StorageError(RuntimeError):
    pass


def initialized(directory: Path) -> bool:
    return all(
        (directory / name).is_file()
        for name in (".env", "postgres-password", "postgres16/PG_VERSION")
    )


def copy_contents(source: Path, destination: Path, relative: Path = Path()) -> None:
    for item in source.iterdir():
        if item.name in TRANSIENT.get(relative, ()):
            continue
        attributes = item.lstat()
        if getattr(attributes, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise StorageError("storage_link_unsupported")
        target = destination / item.name
        if stat.S_ISDIR(attributes.st_mode):
            target.mkdir()
            copy_contents(item, target, relative / item.name)
        elif stat.S_ISREG(attributes.st_mode):
            shutil.copy2(item, target)
            if not filecmp.cmp(item, target, shallow=False):
                raise StorageError("storage_copy_invalid")
        else:
            raise StorageError("storage_link_unsupported")


class PortableStorage:
    def __init__(self, home: Path):
        self.home = home.resolve()
        self.record = self.home / "storage.json"

    def current(self, state: dict | None = None) -> Path:
        if state is None:
            state = read_record(self.record)
        directory = Path(state["directory"]) if "directory" in state else self.home / "data"
        # 自定义盘符不可用时保留设置，避免在空目录启动一个新角色。
        if "directory" in state and (not directory.is_absolute() or not initialized(directory)):
            raise StorageError("storage_current_unavailable")
        return directory

    def status(self) -> dict:
        state = read_record(self.record)
        return {"directory": str(self.current(state)), "move": state.get("move")}

    def pending(self) -> bool:
        return read_record(self.record).get("move", {}).get("status") == "pending"

    def validate(self, source: Path, path: str) -> Path:
        # 只处理本机目录，盘符和真实目录都需要明确。
        if any(ord(character) < 32 for character in path):
            raise StorageError("storage_path_invalid")
        target = Path(path)
        if not target.is_absolute() or path.startswith("\\\\"):
            raise StorageError("storage_path_invalid")
        target = target.resolve()
        source = source.resolve()
        if str(target).startswith("\\\\"):
            raise StorageError("storage_path_invalid")
        if target == source:
            raise StorageError("storage_path_unchanged")
        protected = (
            source,
            self.home / "app",
            self.record,
            self.home / "application.lock",
            self.home / "storage-move.log",
        )
        if self.home.is_relative_to(target) or any(
            target.is_relative_to(path) or path.is_relative_to(target) for path in protected
        ):
            raise StorageError("storage_path_overlap")
        if not target.parent.is_dir():
            raise StorageError("storage_parent_missing")
        return target

    @staticmethod
    def require_empty(target: Path) -> None:
        if target.exists() and (not target.is_dir() or any(target.iterdir())):
            raise StorageError("storage_destination_not_empty")

    def request(self, path: str) -> dict:
        state = read_record(self.record)
        if state.get("move", {}).get("status") == "pending":
            raise StorageError("storage_move_pending")
        source = self.current(state)
        target = self.validate(source, path)
        self.require_empty(target)
        move = {
            "id": uuid4().hex,
            "status": "pending",
            "source": str(source),
            "destination": str(target),
        }
        write_record(self.record, {**state, "move": move})
        return move

    def apply_pending(self, *, protect, verify) -> Path:
        state = read_record(self.record)
        source = self.current(state)
        move = state.get("move", {})
        if move.get("status") != "pending":
            return source
        try:
            target = self.validate(source, move["destination"])
            if source != Path(move["source"]) or not initialized(source):
                raise StorageError("storage_current_unavailable")
            if (source / "postgres16" / "postmaster.pid").exists():
                raise StorageError("storage_database_running")
            receipt = {"id": move["id"]}
            if read_record(target / RECEIPT) != receipt:
                self.require_empty(target)
                # 暂存与目标同盘，复制中途退出也不会把不完整的资料切为当前资料。
                with TemporaryDirectory(prefix=".digital-life-", dir=target.parent) as work:
                    stage = Path(work) / "data"
                    stage.mkdir()
                    protect(stage)
                    copy_contents(source, stage)
                    write_record(stage / RECEIPT, receipt)
                    if self.validate(source, str(target)) != target:
                        raise StorageError("storage_path_invalid")
                    if target.exists():
                        target.rmdir()  # 只能移除空目录，保护复制期间新增的任何文件。
                    stage.rename(target)
            verify(target)
            write_record(
                self.record, {"directory": str(target), "move": {**move, "status": "done"}}
            )
            return target
        except (OSError, RuntimeError, ValueError) as error:
            code = str(error) if isinstance(error, StorageError) else "storage_move_failed"
            print(f"资料迁移失败（{code}）：{error}", flush=True)
            write_record(
                self.record, {**state, "move": {**move, "status": "failed", "error": code}}
            )
            return source
