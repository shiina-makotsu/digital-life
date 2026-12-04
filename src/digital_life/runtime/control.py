import logging
import os
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.engine import Engine

from digital_life.errors import ApplicationError
from digital_life.runtime.store import ALARM_COMMANDS, RuntimeTransaction, alarm_view, read_alarm
from digital_life.runtime.worker import expire_owner

LOGGER = logging.getLogger(__name__)


class LocalLauncher:
    """Start the fixed worker entry point and reap exited local child processes."""

    def __init__(self):
        self.children: dict[str, subprocess.Popen] = {}

    def __call__(self, character: str) -> None:
        existing = self.children.get(character)
        if existing is None or existing.poll() is not None:
            if existing is not None:
                existing.stdin.close()
            windows_flags = 0
            if os.name == "nt":
                windows_flags = subprocess.CREATE_NEW_PROCESS_GROUP
                if os.getenv("DL_LOCAL_CONSOLE_DIR"):
                    windows_flags |= subprocess.CREATE_NO_WINDOW
            self.children[character] = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "digital_life.entrypoints.worker",
                    "--character-id",
                    character,
                ],
                stdin=subprocess.PIPE,
                env={**os.environ, "DL_MANAGED_WORKER": "1"},
                creationflags=windows_flags,
                start_new_session=os.name != "nt",
            )

    def close(self) -> None:
        # API 退出时关闭管道，唤醒后重新启动的运行器也会正常释放租约。
        for child in self.children.values():
            child.stdin.close()
        for child in self.children.values():
            try:
                child.wait(timeout=6)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        self.children.clear()


class ControlPlane:
    def __init__(
        self,
        engine: Engine,
        launch: Callable[[str], None],
        *,
        alarm_grace: timedelta,
        launch_lease: timedelta,
        maintenance: Callable[[RuntimeTransaction], None] | None = None,
    ):
        self.engine = engine
        self.launch = launch
        self.alarm_grace = alarm_grace
        self.launch_lease = launch_lease
        self.maintenance = maintenance

    def tick(self, now: datetime) -> None:
        with self.engine.connect() as connection:
            characters = list(
                connection.execute(text("SELECT character_id FROM characters")).scalars()
            )
        for character in characters:
            if self.check_character(character, now):
                try:
                    self.launch(character)
                except OSError:
                    LOGGER.exception("Worker launch failed; will retry after its lease")

    def check_character(self, character: str, now: datetime) -> bool:
        with self.engine.begin() as connection:
            tx = RuntimeTransaction(connection, character, now)
            if self.maintenance is not None:
                self.maintenance(tx)
            expire_owner(tx)
            command = tx.queued(ALARM_COMMANDS)
            if command is not None:
                self.apply_alarm_command(tx, command)
            alarm = read_alarm(connection, character)
            if alarm is not None and alarm["status"] == "armed" and alarm["wake_at"] <= tx.now:
                if tx.now <= alarm["wake_at"] + self.alarm_grace:
                    tx.resolve_alarm(alarm, "fired")
                    tx.write(wake_pending=True)
                else:
                    tx.resolve_alarm(alarm, "missed")
            if tx.state["runtime_owner"] is not None:
                return False
            wake = tx.queued(("wake",))
            if wake is not None:
                try:
                    tx.authorize(wake)
                except ApplicationError as error:
                    tx.complete(wake, error=error)
                    wake = None
            if not tx.state["wake_pending"] and wake is None:
                return False
            if tx.state["launch_after"] is not None and tx.state["launch_after"] > tx.now:
                return False
            tx.set_runtime_status("starting", launch_after=tx.now + self.launch_lease)
            return True

    @staticmethod
    def apply_alarm_command(tx: RuntimeTransaction, command) -> None:
        try:
            tx.authorize(command)
            payload = command["payload"]
            if payload["type"] == "set_wake_alarm":
                result = tx.set_alarm(datetime.fromisoformat(payload["args"]["wake_at"]))
            else:
                alarm = read_alarm(tx.connection, tx.character, payload["args"]["alarm_id"])
                if alarm is None:
                    raise ApplicationError(404, "wake_alarm_not_found")
                if alarm["status"] == "armed":
                    result = tx.resolve_alarm(alarm, "cancelled")
                elif alarm["status"] == "cancelled":
                    result = alarm_view(alarm)
                else:
                    code = (
                        "wake_alarm_already_fired"
                        if alarm["status"] == "fired"
                        else "wake_alarm_missed"
                    )
                    raise ApplicationError(409, code)
        except ApplicationError as error:
            tx.complete(command, error=error)
        else:
            tx.complete(command, result={"alarm": result})
