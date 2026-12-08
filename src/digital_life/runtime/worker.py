from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy.engine import Engine

from digital_life.errors import ApplicationError
from digital_life.runtime.store import RuntimeTransaction

WORKER_COMMANDS = ("prepare_shutdown", "force_sleep", "resume", "set_mode", "wake")


@dataclass(frozen=True)
class Lease:
    owner: str
    epoch: int


def expire_owner(tx: RuntimeTransaction) -> None:
    state = tx.state
    if state["runtime_lease_until"] is None or state["runtime_lease_until"] > tx.now:
        return
    if state["sleep_cause"] != "manual" and state["runtime_status"] != "stopping":
        tx.sleep("forced_sleep", "unexpected_stop", estimated_since=state["settled_at"])
    tx.set_runtime_status("offline", runtime_owner=None, runtime_lease_until=None)


class RuntimeWorker:
    def __init__(
        self,
        engine: Engine,
        character: str,
        *,
        lease_time: timedelta,
        advance: Callable[[RuntimeTransaction], None] | None = None,
    ):
        self.engine = engine
        self.character = character
        self.lease_time = lease_time
        self.advance = advance

    def acquire(self, now: datetime) -> Lease | None:
        with self.engine.begin() as connection:
            tx = RuntimeTransaction(connection, self.character, now)
            expire_owner(tx)
            if tx.state["runtime_owner"] is not None:
                return None
            lease = Lease(uuid4().hex, tx.state["runtime_epoch"] + 1)
            tx.set_runtime_status(
                "running",
                runtime_epoch=lease.epoch,
                runtime_owner=lease.owner,
                runtime_lease_until=tx.now + self.lease_time,
                launch_after=None,
            )
            return lease

    @staticmethod
    def owns(tx: RuntimeTransaction, lease: Lease) -> bool:
        return (
            tx.state["runtime_owner"] == lease.owner
            and tx.state["runtime_epoch"] == lease.epoch
            and tx.state["runtime_lease_until"] > tx.now
        )

    def tick(self, lease: Lease, now: datetime) -> bool:
        with self.engine.begin() as connection:
            tx = RuntimeTransaction(connection, self.character, now)
            if not self.owns(tx, lease) or tx.state["runtime_status"] == "stopping":
                return False
            tx.write(runtime_lease_until=tx.now + self.lease_time, settled_at=tx.now)
            command = tx.queued(WORKER_COMMANDS)
            if command is not None:
                self.apply_command(tx, command)
            if tx.state["runtime_status"] == "stopping":
                return False
            if tx.state["wake_pending"]:
                tx.sleep("awake")
                tx.write(wake_pending=False)
            if self.advance is not None:
                self.advance(tx)
            return True

    @staticmethod
    def apply_command(tx: RuntimeTransaction, command) -> None:
        command_type = command["payload"]["type"]
        try:
            tx.authorize(command)
            if command_type == "set_mode":
                mode = command["payload"]["args"]["mode"]
                if mode != tx.state["mode"]:
                    revision = tx.change(mode=mode)
                    tx.emit("mode.changed", {"mode": mode}, revision)
            elif command_type == "force_sleep":
                tx.sleep("forced_sleep", "manual")
                tx.write(wake_pending=False)
            elif command_type == "resume":
                if tx.state["sleep_cause"] != "manual":
                    raise ApplicationError(409, "resume_unavailable")
                tx.sleep("awake")
            elif command_type == "prepare_shutdown":
                if tx.state["sleep_cause"] != "manual":
                    tx.sleep("forced_sleep", "planned_stop")
                tx.set_runtime_status("stopping")
            elif command_type == "wake":
                tx.sleep("awake")
        except ApplicationError as error:
            tx.complete(command, error=error)
        else:
            tx.complete(command, result={"state_revision": tx.state["state_revision"]})

    def release(self, lease: Lease, now: datetime) -> None:
        with self.engine.begin() as connection:
            tx = RuntimeTransaction(connection, self.character, now)
            if not self.owns(tx, lease):
                return
            if tx.state["runtime_status"] != "stopping" and tx.state["sleep_cause"] != "manual":
                tx.sleep("forced_sleep", "unexpected_stop")
            tx.set_runtime_status("offline", runtime_owner=None, runtime_lease_until=None)
