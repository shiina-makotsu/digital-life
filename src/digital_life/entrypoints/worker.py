import argparse
import logging
import os
import signal
import sys
from datetime import UTC, datetime, timedelta
from threading import Event, Thread

from sqlalchemy.exc import DBAPIError

from digital_life.adapters.storage.database import make_engine, verify_database
from digital_life.cognition.persona import Persona
from digital_life.config import FIXTURE_CHARACTER, Settings
from digital_life.runtime.life import advance_life
from digital_life.runtime.store import RuntimeTransaction
from digital_life.runtime.worker import RuntimeWorker

LOGGER = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a Digital Life character.")
    parser.add_argument("--character-id", default=FIXTURE_CHARACTER)
    args = parser.parse_args()
    settings = Settings.from_environment()
    persona = Persona.load(settings.persona_path)
    engine = make_engine(settings.database_url)
    stop = Event()

    def request_stop(*_args):
        stop.set()

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    if os.getenv("DL_MANAGED_WORKER") == "1":

        def wait_for_launcher() -> None:
            # Windows 的强制结束不会执行 finally。管道关闭后主动释放角色租约。
            try:
                os.read(sys.stdin.fileno(), 1)
            finally:
                stop.set()

        Thread(target=wait_for_launcher, daemon=True).start()

    def life_tick(tx: RuntimeTransaction) -> None:
        advance_life(
            tx,
            simulated_social=settings.simulated_social_enabled,
            cat_enabled=settings.cat_enabled,
            game_side=persona.preferred_game_side,
            strategy=settings.life_policy,
            persona=persona,
        )

    worker = RuntimeWorker(
        engine,
        args.character_id,
        lease_time=timedelta(seconds=settings.lease_seconds),
        advance=life_tick if settings.life_enabled else None,
    )
    lease = None
    try:
        verify_database(engine)
        lease = worker.acquire(datetime.now(UTC))
        if lease is None:
            return
        while not stop.is_set():
            try:
                if not worker.tick(lease, datetime.now(UTC)):
                    break
            except DBAPIError:
                LOGGER.warning("Role worker temporarily lost its database connection")
            stop.wait(settings.poll_seconds)
    finally:
        try:
            if lease is not None:
                worker.release(lease, datetime.now(UTC))
        except DBAPIError:
            LOGGER.warning("Role worker will expire its lease through the control service")
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
