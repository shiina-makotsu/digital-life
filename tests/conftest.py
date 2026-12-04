import os
import socket
import threading
import time
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
import uvicorn
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from psycopg import sql
from sqlalchemy.engine import make_url

from digital_life.adapters.storage.database import make_engine
from digital_life.api.app import create_app
from digital_life.config import SYNTHETIC_ANCHOR, Settings
from digital_life.entrypoints.seed import seed_fixture

START = SYNTHETIC_ANCHOR
ROOT = Path(__file__).resolve().parents[1]
TOKENS = (
    ("fixture-owner", b"x" * 32),
    ("fixture-reader", b"y" * 32),
    ("fixture-channel", b"z" * 32),
)


@pytest.fixture
def database(monkeypatch):
    configured = os.getenv("DL_TEST_DATABASE_URL")
    if not configured:
        pytest.skip("DL_TEST_DATABASE_URL is required for PostgreSQL integration tests")
    database_name = "dl_test_" + uuid4().hex
    admin = make_engine(configured)
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.connection.driver_connection.execute(
            sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database_name))
        )
    test_url = (
        make_url(configured).set(database=database_name).render_as_string(hide_password=False)
    )
    monkeypatch.setenv("DL_DATABASE_URL", test_url)
    engine = make_engine(test_url)
    try:
        config = Config(str(ROOT / "alembic.ini"))
        command.upgrade(config, "head")
        command.upgrade(config, "head")
        with engine.begin() as connection:
            seed_fixture(connection)
            seed_fixture(connection)
        yield admin, engine, database_name, Settings(test_url, Fernet.generate_key(), TOKENS)
    finally:
        engine.dispose()
        with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            connection.connection.driver_connection.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database_name))
            )
        admin.dispose()


@contextmanager
def start_http(settings, *, clock=lambda: START, launch_worker=None):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        address, port = listener.getsockname()
        app = create_app(replace(settings, api_port=port), clock=clock, launch_worker=launch_worker)
        server = uvicorn.Server(
            uvicorn.Config(app, log_level="critical", timeout_graceful_shutdown=2)
        )
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 6
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                threading.Event().wait(0.02)
            if not server.started:
                raise RuntimeError("HTTP service failed to start")
            with httpx.Client(
                base_url=f"http://{address}:{port}", timeout=6, trust_env=False
            ) as client:
                yield client
        finally:
            server.should_exit = True
            thread.join(timeout=7)
            if thread.is_alive():
                raise RuntimeError("HTTP service failed to stop")


def fixture_header(index: int) -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKENS[index][1].decode()}"}
